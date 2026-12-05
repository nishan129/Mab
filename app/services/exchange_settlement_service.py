"""Settlement helpers for persisted exchange fills; caller owns the transaction."""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select

from app.models.exchange import ExchangeMarketState, ExchangeMatch, ExchangeOrder
from app.models.wallet import Wallet, WalletEntryType
from app.services.cricket_exchange import money
from app.services.wallet_ledger_service import WalletLedgerService
from app.services.cricket_live_stream import queue_exchange_event


def _pnl(side: str, size: Decimal, price: Decimal, won: bool) -> Decimal:
    size, price = money(size), Decimal(price)
    if side == "BACK":
        return money(size * (price - 1)) if won else -size
    return -money(size * (price - 1)) if won else size


def settle_exchange_market(session, match_id: str, market_type: str,
                           winning_selection: str | None, void: bool = False):
    """Settle unprocessed fills once; requires a verified selection or explicit void."""
    if not void and not winning_selection:
        return []
    market = session.execute(select(ExchangeMarketState).where(
        ExchangeMarketState.match_id == match_id,
        ExchangeMarketState.market_type == market_type).with_for_update()).scalars().first()
    if not market:
        return []
    fills = session.execute(select(ExchangeMatch).where(
        ExchangeMatch.match_id == match_id,
        ExchangeMatch.market_type == market_type,
        ExchangeMatch.settled_at.is_(None)).order_by(ExchangeMatch.id).with_for_update()).scalars().all()
    order_ids = {i for f in fills for i in (f.back_order_id, f.lay_order_id) if i is not None}
    orders = session.execute(select(ExchangeOrder).where(ExchangeOrder.id.in_(order_ids))
                             .order_by(ExchangeOrder.id).with_for_update()).scalars().all() if order_ids else []
    by_id = {o.id: o for o in orders}
    user_ids = sorted({uid for f in fills for uid in (f.back_user_id, f.lay_user_id) if uid is not None})
    wallets = session.execute(select(Wallet).where(Wallet.user_id.in_(user_ids))
                              .order_by(Wallet.user_id).with_for_update()).scalars().all() if user_ids else []
    by_user = {w.user_id: w for w in wallets}
    totals = {uid: Decimal("0.00") for uid in user_ids}
    for fill in fills:
        size, price = Decimal(fill.matched_stake), Decimal(fill.price)
        back_order = by_id.get(fill.back_order_id)
        lay_order = by_id.get(fill.lay_order_id)
        back_pnl = Decimal("0") if void else _pnl("BACK", size, price, fill.selection.casefold() == str(winning_selection).casefold())
        lay_pnl = Decimal("0") if void else _pnl("LAY", size, price, fill.selection.casefold() == str(winning_selection).casefold())
        for uid, pnl, side in ((fill.back_user_id, back_pnl, "BACK"), (fill.lay_user_id, lay_pnl, "LAY")):
            if uid is None:
                continue
            totals[uid] += pnl
            wallet = by_user.get(uid)
            order = back_order if side == "BACK" else lay_order
            if wallet is None or order is None:
                continue
            reserve = size if side == "BACK" else money(size * (price - 1))
            payout = reserve if void else max(Decimal("0"), reserve + pnl)
            if payout:
                txn = (WalletEntryType.EXCHANGE_VOID_REFUND.value if void else
                       WalletEntryType.EXCHANGE_SETTLEMENT_WIN.value if pnl > 0 else
                       WalletEntryType.EXCHANGE_SETTLEMENT_LOSS.value)
                WalletLedgerService.post(session, wallet.id, "cash_balance", money(payout), txn,
                    f"exchange-settlement:{fill.match_uuid}:{uid}", "EXCHANGE_SETTLEMENT",
                    fill.match_uuid, f"settle:{fill.match_uuid}:{uid}")
        fill.settled_at = datetime.utcnow()
    for order in orders:
        order.status = "VOID" if void else "SETTLED"
        order.unmatched_stake = Decimal("0")
    market.status = "VOID" if void else "SETTLED"
    market.book_version += 1
    queue_exchange_event(session, "market", match_id, market.book_version,
                         {"matchId": match_id, "marketType": market_type,
                          "status": market.status})
    for uid in user_ids:
        wallet = by_user.get(uid)
        if wallet:
            queue_exchange_event(session, "wallet", match_id, market.book_version,
                                 {"cash": str(wallet.cash_balance), "bonus": str(wallet.bonus_balance)},
                                 user_id=uid)
    session.flush()
    return [{"userId": uid, "netPnl": str(money(value))} for uid, value in totals.items()]


def void_exchange_market(session, match_id: str, market_type: str):
    """Void an exchange market only when called explicitly by an authorized workflow."""
    return settle_exchange_market(session, match_id, market_type, None, void=True)
