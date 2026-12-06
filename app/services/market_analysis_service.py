from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from app.models.betting import Bet
from app.models.cricket import CricketBet
from app.models.exchange import ExchangeMatch, ExchangeOrder
from app.models.lottery import LotteryBet
from app.models.payment import PaymentOrder, WithdrawalOrder
from app.models.wallet import Wallet, WalletLedger


def _number(value: Any) -> float:
    return float(value or Decimal("0"))


def _range(column, start: datetime | None, end: datetime | None):
    conditions = []
    if start:
        conditions.append(column >= start)
    if end:
        conditions.append(column < end)
    return conditions


class MarketAnalysisService:
    """Read-only aggregates over recorded wagers, fills, payments, and ledgers."""

    @classmethod
    def get_report(cls, session: Session, start: datetime | None = None,
                   end: datetime | None = None) -> dict[str, Any]:
        products = []

        casino_conditions = [Bet.status.in_(("SETTLED", "WON")), Bet.provider_id != "CRICX_LIVE"]
        casino_conditions += _range(Bet.settled_at, start, end)
        casino = session.execute(select(
            func.count(Bet.id), func.coalesce(func.sum(Bet.bet_amount), 0),
            func.coalesce(func.sum(Bet.win_amount), 0),
        ).where(*casino_conditions)).one()
        products.append(cls._product("Casino", *casino))

        lottery_conditions = [LotteryBet.status.in_(("WON", "LOST"))]
        lottery_conditions += _range(LotteryBet.settled_at, start, end)
        lottery = session.execute(select(
            func.count(LotteryBet.id), func.coalesce(func.sum(LotteryBet.bet_amount), 0),
            func.coalesce(func.sum(LotteryBet.win_amount), 0),
        ).where(*lottery_conditions)).one()
        products.append(cls._product("Lottery", *lottery))

        cricket_conditions = [CricketBet.status.in_(("WON", "LOST"))]
        cricket_conditions += _range(CricketBet.settled_at, start, end)
        cricket = session.execute(select(
            func.count(CricketBet.id), func.coalesce(func.sum(CricketBet.bet_amount), 0),
            func.coalesce(func.sum(CricketBet.win_amount), 0),
            func.coalesce(func.sum(func.coalesce(CricketBet.actual_profit_loss, case(
                (and_(CricketBet.status == "WON", CricketBet.bet_type == "LAY"), CricketBet.bet_amount),
                (CricketBet.status == "WON", CricketBet.win_amount - CricketBet.bet_amount),
                (and_(CricketBet.status == "LOST", CricketBet.bet_type == "LAY"), -CricketBet.liability),
                (CricketBet.status == "LOST", -CricketBet.bet_amount),
                else_=0,
            ))), 0),
        ).where(*cricket_conditions)).one()
        # For BACK and LAY, the settlement service records the authoritative signed user P/L.
        products.append(cls._product("Cricket", *cricket[:3], revenue=-_number(cricket[3])))

        deposit_conditions = [PaymentOrder.status.in_(("APPROVED", "SUCCESS"))]
        deposit_conditions += _range(func.coalesce(PaymentOrder.confirmed_at, PaymentOrder.created_at), start, end)
        deposits = session.execute(select(
            func.count(PaymentOrder.order_id), func.coalesce(func.sum(PaymentOrder.amount), 0)
        ).where(*deposit_conditions)).one()

        withdrawal_conditions = [WithdrawalOrder.status.in_(("SUCCESS", "PAID"))]
        withdrawal_conditions += _range(func.coalesce(WithdrawalOrder.paid_at, WithdrawalOrder.settled_at,
                                                       WithdrawalOrder.created_at), start, end)
        withdrawals = session.execute(select(
            func.count(WithdrawalOrder.order_id), func.coalesce(func.sum(WithdrawalOrder.amount), 0)
        ).where(*withdrawal_conditions)).one()

        match_conditions = _range(ExchangeMatch.created_at, start, end)
        exchange_matches = session.execute(select(
            func.count(ExchangeMatch.id), func.coalesce(func.sum(ExchangeMatch.matched_stake), 0)
        ).where(*match_conditions)).one()
        exchange_order_conditions = [ExchangeOrder.status.in_(("OPEN", "PARTIALLY_MATCHED"))]
        open_orders = session.execute(select(
            func.count(ExchangeOrder.id), func.coalesce(func.sum(ExchangeOrder.liability_reserved), 0)
        ).where(*exchange_order_conditions)).one()
        commission_conditions = [WalletLedger.entry_type == "EXCHANGE_COMMISSION"]
        commission_conditions += _range(WalletLedger.created_at, start, end)
        commissions = session.execute(select(
            func.count(WalletLedger.id), func.coalesce(func.sum(WalletLedger.amount), 0)
        ).where(*commission_conditions)).one()

        wallet_balance = session.execute(select(func.coalesce(func.sum(
            Wallet.cash_balance + Wallet.bonus_balance
        ), 0))).scalar_one()

        total_stake = sum(item["stake"] for item in products)
        total_payout = sum(item["payout"] for item in products)
        total_revenue = sum(item["revenue"] for item in products)
        return {
            "period": {"from": start.isoformat() if start else None,
                       "to": end.isoformat() if end else None},
            "products": products,
            "totals": {"settledBets": sum(item["settledBets"] for item in products),
                       "stake": round(total_stake, 2), "payout": round(total_payout, 2),
                       "grossGamingRevenue": round(total_revenue, 2)},
            "payments": {"approvedDeposits": deposits[0], "depositAmount": round(_number(deposits[1]), 2),
                         "paidWithdrawals": withdrawals[0], "withdrawalAmount": round(_number(withdrawals[1]), 2)},
            "exchange": {"fills": exchange_matches[0], "matchedVolume": round(_number(exchange_matches[1]), 2),
                         "openOrders": open_orders[0], "reservedLiability": round(_number(open_orders[1]), 2),
                         "commissionEntries": commissions[0], "commissions": round(_number(commissions[1]), 2)},
            # Current wallet liability is a snapshot and is intentionally not date-filtered.
            "currentWalletBalance": round(_number(wallet_balance), 2),
        }

    @staticmethod
    def _product(name: str, count: int, stake: Any, payout: Any,
                 revenue: float | None = None) -> dict[str, Any]:
        stake_value, payout_value = _number(stake), _number(payout)
        return {"name": name, "settledBets": int(count), "stake": round(stake_value, 2),
                "payout": round(payout_value, 2),
                "revenue": round(revenue if revenue is not None else stake_value - payout_value, 2)}
