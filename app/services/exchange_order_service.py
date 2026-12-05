"""Transactional order persistence built on exchange models and the existing bucket ledger."""
from datetime import datetime
from decimal import Decimal
import json
import uuid

from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.core.compliance_guard import ComplianceGuard
from app.core.exceptions import AppException, BadRequestException
from app.models.cricket import CricketMatch
from app.models.exchange import ExchangeAuditLog, ExchangeMarketState, ExchangeMatch, ExchangeOrder
from app.models.user import User
from app.models.wallet import Wallet, WalletEntryType, WalletLedger
from app.services.cricket_exchange import money
from app.services.exchange_math import reserve_for_order, validate_price_on_ladder
from app.services.exchange_matching import plan_matches
from app.services.wallet_ledger_service import WalletLedgerService
from app.services.cricket_live_stream import queue_exchange_event, _book_snapshot


def _dec(value):
    try:
        out = Decimal(str(value))
    except Exception as exc:
        raise BadRequestException("Price and stake must be valid finite numbers", "ERR_EXCHANGE_NUMBER") from exc
    if not out.is_finite():
        raise BadRequestException("Price and stake must be finite", "ERR_EXCHANGE_NUMBER")
    return out


class ExchangeOrderService:
    @staticmethod
    def _post(session, wallet, field, amount, entry, ref_id, suffix):
        return WalletLedgerService.post(session, wallet.id, field, amount, entry,
            f"exchange:{ref_id}:{suffix}", "EXCHANGE_ORDER", str(ref_id), f"exchange:{ref_id}:{suffix}")

    @classmethod
    def place_order(cls, session, user_id, payload, idempotency_key, ip_address=None):
        side = str(payload.get("side", "")).upper()
        tif = str(payload.get("time_in_force", "GTC")).upper()
        match_id, market_type = str(payload["match_id"]), str(payload["market_type"]).upper()
        selection, price = str(payload["selection"]).upper(), _dec(payload["price"])
        stake = money(_dec(payload["stake"]))
        if side not in {"BACK", "LAY"} or tif not in {"GTC", "IOC", "FOK"}:
            raise BadRequestException("Invalid side or time in force", "ERR_EXCHANGE_ORDER")
        if stake < _dec(settings.EXCHANGE_MIN_STAKE) or stake > _dec(settings.EXCHANGE_MAX_STAKE):
            raise BadRequestException("Stake is outside configured limits", "ERR_EXCHANGE_STAKE")
        try:
            validate_price_on_ladder(price)
        except ValueError as exc:
            raise BadRequestException(str(exc), "ERR_EXCHANGE_PRICE") from exc
        match = session.execute(select(CricketMatch).where(CricketMatch.id == match_id).with_for_update()).scalars().first()
        if not match or selection not in {match.home_code.upper(), match.away_code.upper()}:
            raise BadRequestException("Match or selection not found", "ERR_EXCHANGE_SELECTION")
        market = session.execute(select(ExchangeMarketState).where(
            ExchangeMarketState.match_id == match_id, ExchangeMarketState.market_type == market_type
        ).with_for_update()).scalars().first()
        if not market or market.status != "OPEN":
            raise AppException(409, "Exchange market is not open", "ERR_EXCHANGE_MARKET_CLOSED")
        user = session.execute(select(User).where(User.id == user_id)).scalars().first()
        if not user or user.status != "ACTIVE":
            raise AppException(403, "Account is inactive", "ERR_USER_NOT_ACTIVE")
        if not user.age_verified:
            raise AppException(403, "Age verification is required", "ERR_AGE_RESTRICTION")
        ComplianceGuard.verify_jurisdiction(user.state)
        ComplianceGuard.check_self_exclusion(session, user_id)
        reserve = reserve_for_order(side, stake, price)
        if reserve > _dec(settings.EXCHANGE_MAX_LIABILITY_PER_ORDER):
            raise BadRequestException("Order liability limit exceeded", "ERR_EXCHANGE_LIABILITY")
        existing = session.execute(select(ExchangeOrder).where(
            ExchangeOrder.user_id == user_id, ExchangeOrder.idempotency_key == idempotency_key
        )).scalars().first()
        if existing:
            wanted = (match_id, market_type, selection, side, price, stake, tif)
            actual = (existing.match_id, existing.market_type, existing.selection, existing.side,
                      Decimal(existing.price), Decimal(existing.stake), existing.time_in_force)
            if wanted != actual:
                raise BadRequestException("Idempotency key was used for another order", "ERR_IDEMPOTENCY_CONFLICT")
            return cls.order_response(session, existing)
        open_count = session.execute(select(func.count()).select_from(ExchangeOrder).where(
            ExchangeOrder.user_id == user_id,
            ExchangeOrder.status.in_(["OPEN", "PARTIALLY_MATCHED"]))).scalar_one()
        if open_count >= settings.EXCHANGE_MAX_OPEN_ORDERS_PER_USER:
            raise BadRequestException("Open order limit reached", "ERR_EXCHANGE_OPEN_ORDERS")
        wallet = session.execute(select(Wallet).where(Wallet.user_id == user_id).with_for_update()).scalars().first()
        if not wallet:
            raise BadRequestException("Player wallet not found", "ERR_WALLET_NOT_FOUND")
        order_id = str(uuid.uuid4())
        cash = Decimal(wallet.cash_balance)
        bonus = Decimal(wallet.bonus_balance)
        cash_reserve = min(cash, reserve)
        bonus_reserve = reserve - cash_reserve
        if bonus_reserve > bonus:
            raise BadRequestException("Insufficient wallet funds", "ERR_INSUFFICIENT_FUNDS")
        order = ExchangeOrder(order_uuid=order_id, user_id=user_id, match_id=match_id,
            market_type=market_type, selection=selection, side=side, price=price, stake=stake,
            matched_stake=Decimal("0"), unmatched_stake=stake, liability_reserved=reserve,
            status="OPEN", time_in_force=tif, idempotency_key=idempotency_key)
        session.add(order)
        try:
            with session.begin_nested():
                session.flush()
        except IntegrityError:
            duplicate = session.execute(select(ExchangeOrder).where(
                ExchangeOrder.user_id == user_id,
                ExchangeOrder.idempotency_key == idempotency_key)).scalars().first()
            if duplicate:
                return cls.order_response(session, duplicate)
            raise
        entry = WalletEntryType.EXCHANGE_ORDER_RESERVE.value
        if cash_reserve:
            cls._post(session, wallet, "cash_balance", -cash_reserve, entry, order_id, "cash")
        if bonus_reserve:
            cls._post(session, wallet, "bonus_balance", -bonus_reserve, entry, order_id, "bonus")
        resting_rows = session.execute(select(ExchangeOrder).where(
            ExchangeOrder.match_id == match_id, ExchangeOrder.market_type == market_type,
            ExchangeOrder.selection == selection, ExchangeOrder.side != side,
            ExchangeOrder.status.in_(["OPEN", "PARTIALLY_MATCHED"]),
        ).order_by(ExchangeOrder.price.asc() if side == "BACK" else ExchangeOrder.price.desc(),
                   ExchangeOrder.created_at, ExchangeOrder.id).with_for_update()).scalars().all()
        involved = {user_id, *(row.user_id for row in resting_rows)}
        wallets = session.execute(select(Wallet).where(Wallet.user_id.in_(involved)).order_by(Wallet.user_id).with_for_update()).scalars().all()
        _wallets_by_user = {w.user_id: w for w in wallets}
        taker = {"id": order.id, "user_id": user_id, "side": side, "price": price,
                 "stake": stake, "matched_stake": Decimal("0"), "unmatched_stake": stake,
                 "status": "OPEN", "time_in_force": tif, "match_id": match_id,
                 "market_type": market_type, "selection": selection, "created_at": order.created_at or datetime.utcnow()}
        resting = [{"id": r.id, "user_id": r.user_id, "side": r.side, "price": r.price,
                    "stake": r.stake, "matched_stake": r.matched_stake, "unmatched_stake": r.unmatched_stake,
                    "status": r.status, "time_in_force": r.time_in_force, "match_id": r.match_id,
                    "market_type": r.market_type, "selection": r.selection, "created_at": r.created_at} for r in resting_rows]
        plan = plan_matches(taker, resting)
        order.matched_stake = plan["taker"]["matched_stake"]
        order.unmatched_stake = plan["taker"]["unmatched_stake"]
        order.status = plan["taker"]["status"]
        if tif == "FOK" and not plan["fills"]:
            order.status, order.unmatched_stake = "CANCELLED", Decimal("0")
            if cash_reserve:
                cls._post(session, wallet, "cash_balance", cash_reserve, WalletEntryType.EXCHANGE_ORDER_RELEASE.value, order_id, "fok-cash")
            if bonus_reserve:
                cls._post(session, wallet, "bonus_balance", bonus_reserve, WalletEntryType.EXCHANGE_ORDER_RELEASE.value, order_id, "fok-bonus")
        for fill in plan["fills"]:
            resting_order = next(r for r in resting_rows if r.id == fill["resting_order_state"]["id"])
            resting_order.matched_stake = fill["resting_order_state"]["matched_stake"]
            resting_order.unmatched_stake = fill["resting_order_state"]["unmatched_stake"]
            resting_order.status = fill["resting_order_state"]["status"]
            session.add(ExchangeMatch(match_uuid=str(uuid.uuid4()), match_id=match_id,
                market_type=market_type, selection=selection, back_order_id=fill["back_order_id"],
                lay_order_id=fill["lay_order_id"], back_user_id=fill["back_user_id"],
                lay_user_id=fill["lay_user_id"], counterparty_type="USER", price=fill["price"],
                matched_stake=fill["matched_stake"]))
            if fill["lay_refund"]:
                lay_user = fill["lay_user_id"]
                lay_wallet = _wallets_by_user[lay_user]
                lay_order_id = str(fill["lay_order_id"])
                cls._post(session, lay_wallet, "cash_balance", fill["lay_refund"],
                    WalletEntryType.EXCHANGE_ORDER_RELEASE.value, lay_order_id, f"improve-{order_id}-{len(plan['fills'])}")
        market.book_version += 1
        session.add(ExchangeAuditLog(actor_type="user", actor_id=str(user_id), action="PLACE_ORDER",
            entity_type="ORDER", entity_id=order_id, after_json=json.dumps({"status": order.status}), ip_address=ip_address))
        session.flush()
        result = cls.order_response(session, order)
        public_book = _book_snapshot(session, match_id, market_type)
        queue_exchange_event(session, "book", match_id, market.book_version, public_book)
        queue_exchange_event(session, "order", match_id, market.book_version, result, user_id=user_id)
        queue_exchange_event(session, "wallet", match_id, market.book_version, result["balances"], user_id=user_id)
        session.commit()
        # AFTER-COMMIT EVENT HOOK: event publication is intentionally not implemented in Phase 3b.
        return result

    @classmethod
    def cancel_order(cls, session, user_id, order_id):
        order = session.execute(select(ExchangeOrder).where(ExchangeOrder.id == order_id,
            ExchangeOrder.user_id == user_id).with_for_update()).scalars().first()
        if not order:
            raise BadRequestException("Order not found", "ERR_EXCHANGE_ORDER_NOT_FOUND")
        match = session.execute(select(CricketMatch).where(CricketMatch.id == order.match_id).with_for_update()).scalars().first()
        market = session.execute(select(ExchangeMarketState).where(
            ExchangeMarketState.match_id == order.match_id,
            ExchangeMarketState.market_type == order.market_type).with_for_update()).scalars().first()
        if order.status == "CANCELLED":
            return cls.order_response(session, order)
        amount = Decimal(order.unmatched_stake)
        if amount <= 0:
            return cls.order_response(session, order)
        full_reserve = reserve_for_order(order.side, order.stake, order.price)
        matched_reserve = reserve_for_order(order.side, order.matched_stake, order.price) if order.matched_stake else Decimal("0")
        release = max(Decimal("0"), full_reserve - matched_reserve)
        wallet = session.execute(select(Wallet).where(Wallet.user_id == user_id).with_for_update()).scalars().first()
        cash_release = min(release, Decimal(wallet.cash_balance))
        bonus_release = release - cash_release
        # Original reserve funding is cash-first; restore only the amount held as order reserve.
        prior = session.execute(select(WalletLedger).where(
            WalletLedger.user_id == user_id, WalletLedger.reference_type == "EXCHANGE_ORDER",
            WalletLedger.reference_id == order.order_uuid,
            WalletLedger.entry_type == WalletEntryType.EXCHANGE_ORDER_RESERVE.value)).scalars().all()
        held = {"cash_balance": Decimal("0"), "bonus_balance": Decimal("0")}
        for row in prior:
            if row.field in held:
                held[row.field] += max(Decimal("0"), -Decimal(row.amount))
        cash_release = min(release, held["cash_balance"])
        bonus_release = min(release - cash_release, held["bonus_balance"])
        if release:
            if cash_release:
                WalletLedgerService.post(session, wallet.id, "cash_balance", cash_release,
                    WalletEntryType.EXCHANGE_ORDER_RELEASE.value, f"exchange-cancel:{order.order_uuid}:cash",
                    "EXCHANGE_ORDER", str(order.order_uuid), f"exchange-cancel:{order.order_uuid}:cash")
            if bonus_release:
                WalletLedgerService.post(session, wallet.id, "bonus_balance", bonus_release,
                    WalletEntryType.EXCHANGE_ORDER_RELEASE.value, f"exchange-cancel:{order.order_uuid}:bonus",
                    "EXCHANGE_ORDER", str(order.order_uuid), f"exchange-cancel:{order.order_uuid}:bonus")
        order.status, order.unmatched_stake = "CANCELLED", Decimal("0")
        if market:
            market.book_version += 1
        session.add(ExchangeAuditLog(actor_type="user", actor_id=str(user_id), action="CANCEL_ORDER",
            entity_type="ORDER", entity_id=str(order.order_uuid)))
        session.flush()
        result = cls.order_response(session, order)
        if market:
            queue_exchange_event(session, "book", order.match_id, market.book_version,
                                 _book_snapshot(session, order.match_id, order.market_type))
            queue_exchange_event(session, "order", order.match_id, market.book_version,
                                 result, user_id=user_id)
            queue_exchange_event(session, "wallet", order.match_id, market.book_version,
                                 result["balances"], user_id=user_id)
        session.commit()
        # AFTER-COMMIT EVENT HOOK: event publication is intentionally not implemented in Phase 3b.
        return result

    @staticmethod
    def order_response(session, order):
        fills = session.execute(select(ExchangeMatch).where(
            (ExchangeMatch.back_order_id == order.id) | (ExchangeMatch.lay_order_id == order.id))).scalars().all()
        matched = Decimal(order.matched_stake or 0)
        avg = (sum((Decimal(x.price) * Decimal(x.matched_stake) for x in fills), Decimal("0")) / matched) if matched else None
        exposure = reserve_for_order(order.side, matched, avg) if matched else Decimal("0")
        profit = (matched * (avg - 1)) if matched and order.side == "BACK" else matched if matched else Decimal("0")
        wallet = session.execute(select(Wallet).where(Wallet.user_id == order.user_id)).scalars().first()
        return {"id": order.id, "orderUuid": order.order_uuid, "status": order.status,
            "matchedStake": str(matched), "unmatchedStake": str(order.unmatched_stake),
            "averageMatchedPrice": str(avg) if avg else None, "liability": str(exposure),
            "potentialProfit": str(money(profit)),
            "balances": {"cash": str(wallet.cash_balance), "bonus": str(wallet.bonus_balance)} if wallet else None}

    @staticmethod
    def list_orders(session, user_id, status=None, match_id=None, limit=50, offset=0):
        query = select(ExchangeOrder).where(ExchangeOrder.user_id == user_id)
        if status:
            query = query.where(ExchangeOrder.status == status.upper())
        if match_id:
            query = query.where(ExchangeOrder.match_id == match_id)
        rows = session.execute(query.order_by(ExchangeOrder.created_at.desc(), ExchangeOrder.id.desc()).limit(limit).offset(offset)).scalars().all()
        return [ExchangeOrderService.order_response(session, row) for row in rows]
