"""Append-only wallet movements and reconciliation.

Global lock order: engine/round/game-state row, then bet/order/hold rows, then
wallet rows. When locking multiple bets/orders at one tier, use stable primary-key
order. Lock multiple wallets in ascending user_id order. Never acquire an earlier-
tier row after a later-tier row. Aviator follows game-state -> bet -> wallet.
"""
import hashlib
import json
import logging
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestException
from app.models.wallet import Wallet, WalletEntryType, WalletLedger, WalletHold

BALANCE_FIELDS = {
    "cash_balance", "deposit_balance", "withdrawable_balance", "bonus_balance",
    "gullak_balance", "frozen_withdrawal", "frozen_game",
}
ENTRY_TYPES = {item.value for item in WalletEntryType}
logger = logging.getLogger("sat_gaming.wallet")


def money(value) -> Decimal:
    """Validate and quantize money using the platform's cent rounding rule."""
    try:
        amount = Decimal(str(value))
    except Exception as exc:
        raise BadRequestException("Invalid money amount") from exc
    if not amount.is_finite() or amount <= 0:
        raise BadRequestException("Amount must be greater than zero")
    if amount != amount.quantize(Decimal("0.01")):
        raise BadRequestException("Amount may have at most two decimal places")
    return amount.quantize(Decimal("0.01"))


def assert_lock_order(session: Session, resource: str) -> None:
    """Test helper: assert locks are acquired in global order within a transaction."""
    ranks = {"game": 0, "round": 0, "bet": 1, "order": 1, "hold": 1, "wallet": 2}
    if resource not in ranks:
        raise ValueError(f"Unknown lock resource: {resource}")
    key = "_wallet_lock_order_rank"
    prior = session.info.get(key, -1)
    rank = ranks[resource]
    if rank < prior:
        raise AssertionError(f"Lock order violation: {resource} lock acquired after later-tier lock")
    session.info[key] = rank


def _digest(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _result(row: WalletLedger, replay: bool = False) -> dict:
    return {"ledger_id": row.id, "wallet_id": row.wallet_id, "user_id": row.user_id,
        "field": row.field, "entry_type": row.entry_type, "amount": Decimal(row.amount),
        "balance_before": Decimal(row.balance_before), "balance_after": Decimal(row.balance_after),
        "reference_type": row.reference_type, "reference_id": row.reference_id,
        "idempotency_key": row.idempotency_key}


class WalletLedgerService:
    @staticmethod
    def lock_for_user(session: Session, user_id: int) -> Wallet:
        """Refresh a wallet preloaded by HTTP authentication after acquiring its lock."""
        wallet = session.scalar(select(Wallet).where(Wallet.user_id == user_id)
            .with_for_update().execution_options(populate_existing=True))
        if wallet is None:
            raise BadRequestException("User wallet not found")
        return wallet

    @staticmethod
    def transfer(session: Session, source_wallet_id: int, target_wallet_id: int, field: str,
                 amount, idempotency_key: str, reference_type=None, reference_id=None) -> tuple[dict, dict]:
        """Transfer between wallets while acquiring both wallet locks by user id."""
        amount = money(amount)
        wallets = session.execute(select(Wallet).where(Wallet.id.in_((source_wallet_id, target_wallet_id)))
            .order_by(Wallet.user_id.asc()).with_for_update()).scalars().all()
        if len(wallets) != 2 or source_wallet_id == target_wallet_id:
            raise BadRequestException("Two distinct wallets are required")
        source = next(w for w in wallets if w.id == source_wallet_id)
        target = next(w for w in wallets if w.id == target_wallet_id)
        fingerprint = _digest({"op": "transfer", "source": source_wallet_id, "target": target_wallet_id,
            "field": field, "amount": str(amount), "reference_type": reference_type, "reference_id": reference_id})
        prior = session.execute(select(WalletLedger).where(WalletLedger.wallet_id == source_wallet_id,
            WalletLedger.idempotency_key == idempotency_key + ":out", WalletLedger.field == field)).scalars().first()
        if prior:
            if prior.request_hash != fingerprint:
                raise BadRequestException("Idempotency key was already used with a different payload")
            credit = session.execute(select(WalletLedger).where(WalletLedger.wallet_id == target_wallet_id,
                WalletLedger.idempotency_key == idempotency_key + ":in", WalletLedger.field == field)).scalars().one()
            return _result(prior, True), _result(credit, True)
        debit = WalletLedgerService.debit(session, source.id, field, amount, WalletEntryType.EXCHANGE_MATCH_REFUND.value,
            idempotency_key + ":out", reference_type, f"{reference_id}:{idempotency_key}:out" if reference_id else None)
        credit = WalletLedgerService.credit(session, target.id, field, amount, WalletEntryType.EXCHANGE_MATCH_REFUND.value,
            idempotency_key + ":in", reference_type, f"{reference_id}:{idempotency_key}:in" if reference_id else None)
        for wallet_id, suffix in ((source.id, ":out"), (target.id, ":in")):
            row = session.execute(select(WalletLedger).where(WalletLedger.wallet_id == wallet_id,
                WalletLedger.idempotency_key == idempotency_key + suffix, WalletLedger.field == field)).scalar_one()
            row.request_hash = fingerprint
        session.flush()
        return debit, credit

    @staticmethod
    def _move(session: Session, wallet_id: int, field: str, amount, entry_type: str,
              idempotency_key: str, reference_type: str | None = None,
              reference_id: str | None = None, request: dict | None = None) -> dict:
        try:
            delta = Decimal(str(amount))
        except Exception as exc:
            raise BadRequestException("Invalid money amount") from exc
        if not delta.is_finite() or delta == 0 or delta != delta.quantize(Decimal("0.01")):
            raise BadRequestException("Movement must be non-zero with at most two decimal places")
        if field not in BALANCE_FIELDS or entry_type not in ENTRY_TYPES:
            raise BadRequestException("Unknown wallet field or ledger entry type")
        if not idempotency_key or len(idempotency_key) > 160:
            raise BadRequestException("A valid idempotency key is required")
        request_hash = _digest(request or {"field": field, "amount": str(delta),
            "entry_type": entry_type, "reference_type": reference_type, "reference_id": reference_id})
        try:
            wallet = session.execute(select(Wallet).where(Wallet.id == wallet_id).with_for_update()).scalars().first()
            if wallet is None:
                raise BadRequestException("Wallet not found")
            existing = session.execute(select(WalletLedger).where(WalletLedger.wallet_id == wallet_id,
                WalletLedger.idempotency_key == idempotency_key, WalletLedger.field == field)).scalars().first()
            if existing:
                if existing.request_hash != request_hash:
                    raise BadRequestException("Idempotency key was already used with a different payload")
                return _result(existing, True)
            txid = f"wallet:{wallet_id}:{idempotency_key}:{field}"
            # Keep a unique-key race inside a savepoint so caller work survives.
            with session.begin_nested():
                row = WalletLedgerService._post_locked(session, wallet, field, delta, entry_type,
                    txid, reference_type, reference_id, idempotency_key, request_hash)
            result = _result(row)
            logger.info("wallet.operation operation=%s user_id=%s amount=%s key=%s result=committed",
                entry_type, wallet.user_id, delta, idempotency_key)
            return result
        except IntegrityError as exc:
            row = session.execute(select(WalletLedger).where(WalletLedger.wallet_id == wallet_id,
                WalletLedger.idempotency_key == idempotency_key, WalletLedger.field == field)).scalars().first()
            if row and row.request_hash == request_hash:
                return _result(row, True)
            if row:
                raise BadRequestException("Idempotency key was already used with a different payload") from exc
            raise BadRequestException("Wallet operation conflicted; retry with the same key") from exc

    @staticmethod
    def _post_locked(session: Session, wallet: Wallet, field: str, delta: Decimal,
                     entry_type: str, transaction_id: str, reference_type: str | None,
                     reference_id: str | None, idempotency_key: str,
                     request_hash: str) -> WalletLedger:
        """Append movement for a wallet already locked by _move.

        Keep legacy post() unchanged for existing callers. _move has already
        serialized same-wallet operations and checked the idempotency key, so it
        only needs the transaction-id constraint check before writing.
        """
        existing = session.execute(select(WalletLedger).where(
            WalletLedger.transaction_id == transaction_id,
            WalletLedger.field == field,
        )).scalars().first()
        if existing:
            if (existing.wallet_id != wallet.id or existing.amount != delta
                    or existing.entry_type != entry_type):
                raise BadRequestException("Wallet ledger transaction conflict")
            existing.request_hash = request_hash
            return existing
        before = Decimal(getattr(wallet, field)).quantize(Decimal("0.01"))
        after = (before + delta).quantize(Decimal("0.01"))
        if after < 0:
            raise BadRequestException("Insufficient wallet balance")
        setattr(wallet, field, after)
        row = WalletLedger(user_id=wallet.user_id, wallet_id=wallet.id,
            transaction_id=transaction_id, field=field, entry_type=entry_type,
            amount=delta, balance_before=before, balance_after=after,
            reference_type=reference_type, reference_id=reference_id,
            idempotency_key=idempotency_key, request_hash=request_hash)
        session.add(row)
        session.flush()
        return row

    @staticmethod
    def debit(session: Session, wallet_id: int, field: str, amount, entry_type: str,
              idempotency_key: str, reference_type=None, reference_id=None) -> dict:
        return WalletLedgerService._move(session, wallet_id, field, -money(amount), entry_type,
            idempotency_key, reference_type, reference_id,
            {"op": "debit", "field": field, "amount": str(money(amount)),
             "entry_type": entry_type, "reference_type": reference_type, "reference_id": reference_id})

    @staticmethod
    def credit(session: Session, wallet_id: int, field: str, amount, entry_type: str,
               idempotency_key: str, reference_type=None, reference_id=None) -> dict:
        return WalletLedgerService._move(session, wallet_id, field, money(amount), entry_type,
            idempotency_key, reference_type, reference_id,
            {"op": "credit", "field": field, "amount": str(money(amount)),
             "entry_type": entry_type, "reference_type": reference_type, "reference_id": reference_id})

    @staticmethod
    def refund(session: Session, wallet_id: int, field: str, amount, entry_type: str,
               idempotency_key: str, reference_type=None, reference_id=None) -> dict:
        return WalletLedgerService.credit(session, wallet_id, field, amount, entry_type,
            idempotency_key, reference_type, reference_id)

    @staticmethod
    def adjust(session: Session, wallet_id: int, field: str, amount, entry_type: str,
               idempotency_key: str, *, actor_id: int, reason: str, reference_id=None) -> dict:
        if not actor_id or not reason.strip():
            raise BadRequestException("Admin actor and adjustment reason are required")
        amount = Decimal(str(amount))
        method = WalletLedgerService.credit if amount > 0 else WalletLedgerService.debit
        return method(session, wallet_id, field, abs(amount), entry_type, idempotency_key,
            "ADMIN_ADJUSTMENT", reference_id,
        )

    @staticmethod
    def hold(session: Session, wallet_id: int, amount, idempotency_key: str,
             field: str = "cash_balance", reference_type=None, reference_id=None,
             reserve_entry_type: str = WalletEntryType.WITHDRAW_RESERVE.value) -> dict:
        """Reserve stake S by moving it from the spendable field to frozen_game.

        For a win, payout P is the gross return (stake plus profit). Settlement
        consumes the reserved stake and credits P as a separate movement; it does
        not add the stake to P a second time.

        | Operation | Ledger movements | Terminal rule |
        |---|---|---|
        | hold(S) | field -S; frozen_game +S | available reduced by S |
        | release | frozen_game -S; field +S | once; only ACTIVE |
        | settle loss | frozen_game -S | consumes hold; no payout |
        | settle win(P) | frozen_game -S; cash +P | P is gross stake + profit |
        """
        amount = money(amount)
        wallet = session.execute(select(Wallet).where(Wallet.id == wallet_id).with_for_update()).scalars().one()
        digest_payload = {"op": "hold", "amount": str(amount), "field": field,
            "reference_type": reference_type, "reference_id": reference_id}
        # Keep the historical digest for existing wallet holds; only new callers
        # selecting a distinct reservation ledger type include it in the fingerprint.
        if reserve_entry_type != WalletEntryType.WITHDRAW_RESERVE.value:
            digest_payload["reserve_entry_type"] = reserve_entry_type
        digest = _digest(digest_payload)
        existing = session.execute(select(WalletHold).where(WalletHold.wallet_id == wallet_id,
            WalletHold.idempotency_key == idempotency_key)).scalars().first()
        if existing:
            if existing.request_hash != digest:
                raise BadRequestException("Idempotency key was already used with a different payload")
            return {"hold_id": existing.id, "status": existing.status, "amount": Decimal(existing.amount)}
        if reserve_entry_type not in ENTRY_TYPES:
            raise BadRequestException("Unknown wallet hold entry type")
        WalletLedgerService.debit(session, wallet_id, field, amount, reserve_entry_type,
            idempotency_key + ":debit", reference_type, reference_id)
        WalletLedgerService.credit(session, wallet_id, "frozen_game", amount,
            reserve_entry_type, idempotency_key + ":lock", reference_type, reference_id)
        hold = WalletHold(wallet_id=wallet_id, user_id=wallet.user_id, amount=amount, field=field,
            status="ACTIVE", idempotency_key=idempotency_key, request_hash=digest,
            reference_type=reference_type, reference_id=reference_id)
        session.add(hold)
        session.flush()
        return {"hold_id": hold.id, "status": hold.status, "amount": amount}

    @staticmethod
    def _finish_hold(session: Session, hold_id: int, key: str, settle_as: str | None,
                     payout_field: str = "cash_balance", payout_amount=None,
                     entry_type: str | None = None, settle_amount=None) -> dict:
        if entry_type is not None and entry_type not in ENTRY_TYPES:
            raise BadRequestException("Unknown wallet settlement entry type")
        hold = session.execute(select(WalletHold).where(WalletHold.id == hold_id).with_for_update()).scalars().one()
        session.execute(select(Wallet).where(Wallet.id == hold.wallet_id).with_for_update()).scalars().one()
        desired = "RELEASED" if settle_as is None else "SETTLED"
        if settle_as is not None and settle_amount is not None and money(settle_amount) != money(hold.amount):
            raise BadRequestException("Settlement amount must equal the held amount")
        payout = money(payout_amount) if settle_as == "payout" and payout_amount is not None else hold.amount
        digest = _digest({"op": desired, "hold_id": hold_id, "payout_field": payout_field,
            "payout_amount": str(payout), "entry_type": entry_type, "key": key})
        if hold.status == desired and hold.request_hash == digest:
            return {"hold_id": hold.id, "status": hold.status}
        if hold.status != "ACTIVE":
            raise BadRequestException(f"Cannot {desired.lower()} a {hold.status.lower()} hold")
        if settle_as is None:
            release_type = entry_type or WalletEntryType.WITHDRAW_RELEASE.value
            WalletLedgerService.debit(session, hold.wallet_id, "frozen_game", hold.amount,
                release_type, key + ":unlock", hold.reference_type, hold.reference_id)
            WalletLedgerService.credit(session, hold.wallet_id, hold.field, hold.amount,
                release_type, key + ":return", hold.reference_type, hold.reference_id)
        else:
            WalletLedgerService.debit(session, hold.wallet_id, "frozen_game", hold.amount,
                entry_type or WalletEntryType.WITHDRAW_FINALIZE.value, key + ":consume", hold.reference_type, hold.reference_id)
            if settle_as == "payout":
                WalletLedgerService.credit(session, hold.wallet_id, payout_field, payout,
                    entry_type or WalletEntryType.BET_PAYOUT.value, key + ":payout", hold.reference_type, hold.reference_id)
        hold.status, hold.request_hash = desired, digest
        session.flush()
        return {"hold_id": hold.id, "status": desired}

    @staticmethod
    def release(session: Session, hold_id: int, idempotency_key: str,
                entry_type: str | None = None) -> dict:
        return WalletLedgerService._finish_hold(session, hold_id, idempotency_key, None, entry_type=entry_type)

    @staticmethod
    def settle(session: Session, hold_id: int, idempotency_key: str, *, as_payout: bool = False,
               payout_field: str = "cash_balance", payout_amount=None, settle_amount=None,
               entry_type: str | None = None) -> dict:
        return WalletLedgerService._finish_hold(session, hold_id, idempotency_key,
            "payout" if as_payout else "debit", payout_field, payout_amount, entry_type, settle_amount)

    @staticmethod
    def post(session: Session, wallet_id: int, field: str, amount: Decimal,
             entry_type: str, transaction_id: str, reference_type: Optional[str] = None,
             reference_id: Optional[str] = None, idempotency_key: Optional[str] = None,
             created_at: Optional[datetime] = None) -> WalletLedger:
        """Apply a signed balance delta and append its audit row in the caller transaction."""
        if field not in BALANCE_FIELDS:
            raise BadRequestException("Unknown wallet balance field")
        if entry_type not in ENTRY_TYPES:
            raise BadRequestException("Unknown wallet ledger entry type")
        delta = Decimal(amount).quantize(Decimal("0.01"))
        if idempotency_key:
            existing = session.execute(select(WalletLedger).where(
                WalletLedger.wallet_id == wallet_id,
                WalletLedger.idempotency_key == idempotency_key,
                WalletLedger.field == field,
            )).scalars().first()
            if existing:
                if (existing.amount, existing.entry_type) != (delta, entry_type):
                    raise BadRequestException("Wallet ledger idempotency key conflict")
                return existing
        # transaction_id + field is the database's durable idempotency boundary.
        # It also protects retries from older callers that did not pass a separate
        # idempotency_key (and retries after a process restart).
        existing = session.execute(select(WalletLedger).where(
            WalletLedger.transaction_id == transaction_id,
            WalletLedger.field == field,
        )).scalars().first()
        if existing:
            if (existing.wallet_id != wallet_id or existing.amount != delta
                    or existing.entry_type != entry_type):
                raise BadRequestException("Wallet ledger transaction conflict")
            return existing
        wallet = session.execute(select(Wallet).where(Wallet.id == wallet_id).with_for_update()).scalars().first()
        if not wallet:
            raise BadRequestException("Wallet not found")
        # Another request can pass the first lookup while its transaction is in
        # flight, then commit while this request waits on the wallet row lock.
        # Recheck under that lock before applying the balance delta.
        if idempotency_key:
            existing = session.execute(select(WalletLedger).where(
                WalletLedger.wallet_id == wallet_id,
                WalletLedger.idempotency_key == idempotency_key,
                WalletLedger.field == field,
            )).scalars().first()
            if existing:
                if (existing.amount, existing.entry_type) != (delta, entry_type):
                    raise BadRequestException("Wallet ledger idempotency key conflict")
                return existing
        existing = session.execute(select(WalletLedger).where(
            WalletLedger.transaction_id == transaction_id,
            WalletLedger.field == field,
        )).scalars().first()
        if existing:
            if (existing.wallet_id != wallet_id or existing.amount != delta
                    or existing.entry_type != entry_type):
                raise BadRequestException("Wallet ledger transaction conflict")
            return existing
        before = Decimal(getattr(wallet, field)).quantize(Decimal("0.01"))
        after = (before + delta).quantize(Decimal("0.01"))
        if after < 0:
            raise BadRequestException("Insufficient wallet balance")
        setattr(wallet, field, after)
        row = WalletLedger(user_id=wallet.user_id, wallet_id=wallet.id, transaction_id=transaction_id,
            field=field, entry_type=entry_type, amount=delta, balance_before=before, balance_after=after,
            reference_type=reference_type, reference_id=reference_id,
            idempotency_key=idempotency_key, created_at=created_at or datetime.utcnow())
        session.add(row)
        session.flush()
        return row

    @staticmethod
    def reconcile(session: Session, wallet_id: Optional[int] = None, *, wallet_ids: list[int] | None = None):
        """Compare balances with opening values plus movements in one database snapshot."""
        if wallet_id is not None:
            if wallet_ids is not None:
                raise ValueError("Specify either wallet_id or wallet_ids")
            wallet_ids = [wallet_id]

        # Reduce each bucket to its signed sum and the ID of its opening entry.
        # Bound both sides of the join to the worker's page, even for sparse IDs.
        sums = select(WalletLedger.wallet_id, WalletLedger.field,
                      func.min(WalletLedger.id).label("first_id"),
                      func.sum(WalletLedger.amount).label("movement"))
        if wallet_ids is not None:
            sums = sums.where(WalletLedger.wallet_id.in_(wallet_ids))
        totals = sums.group_by(WalletLedger.wallet_id, WalletLedger.field).subquery()
        query = (select(Wallet, totals.c.field, WalletLedger.balance_before + totals.c.movement)
                 .select_from(Wallet)
                 .outerjoin(totals, totals.c.wallet_id == Wallet.id)
                 .outerjoin(WalletLedger, WalletLedger.id == totals.c.first_id))
        if wallet_ids is not None:
            query = query.where(Wallet.id.in_(wallet_ids))

        balances = {}
        for wallet, field, expected in session.execute(query.order_by(Wallet.id)):
            fields = balances.setdefault(wallet, {})
            if field is not None:
                fields[field] = expected

        report = []
        for wallet, fields in balances.items():
            buckets = {}
            for field in sorted(BALANCE_FIELDS):
                expected = fields.get(field, Decimal("0.00"))
                current = Decimal(getattr(wallet, field)).quantize(Decimal("0.01"))
                buckets[field] = {"wallet": current, "ledger": expected}
            mismatches = {field: values for field, values in buckets.items() if values["wallet"] != values["ledger"]}
            report.append({"walletId": wallet.id, "userId": wallet.user_id,
                "buckets": buckets, "mismatches": mismatches})
        return report
