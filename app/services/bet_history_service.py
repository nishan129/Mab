from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, Optional

from sqlalchemy import Numeric, String, and_, case, cast, func, literal, select, union_all
from sqlalchemy.orm import Session

from app.models.betting import Bet
from app.models.cricket import CricketBet, CricketMatch
from app.models.lottery import LotteryBet, LotteryPeriod


_MONEY = Numeric(15, 2)


def _lottery_game_name(game_type: str) -> str:
    family, _, cadence = game_type.partition("_")
    interval = cadence.replace("min", " min").replace("s", " sec")
    if family == "wingo":
        return f"Win Go {interval}"
    if family == "5d":
        return f"5D {interval}"
    if family == "k3":
        return f"K3 {interval}"
    if family == "motorace":
        return f"MotoRace {interval}"
    return game_type.replace("_", " ").title()


def _history_rows(user_id: int):
    generic_pl = case(
        (Bet.status == "PENDING", literal(0, type_=_MONEY)),
        (Bet.status.in_(("CANCELLED", "REFUNDED")), literal(0, type_=_MONEY)),
        else_=func.coalesce(
            Bet.actual_profit_loss,
            Bet.win_amount - Bet.bet_amount + Bet.refund_amount,
        ),
    )
    generic_status = case(
        (Bet.status == "PENDING", literal("PENDING")),
        (Bet.status.in_(("CANCELLED", "REFUNDED")), literal("REFUNDED")),
        (generic_pl > 0, literal("WIN")),
        else_=literal("LOSS"),
    )
    generic = select(
        literal("CASINO").label("source"),
        cast(Bet.id, String).label("record_id"),
        Bet.game_name.label("game_name"),
        func.coalesce(Bet.game_type, Bet.provider_id).label("game_type"),
        Bet.round_number.label("issue_number"),
        literal(None, type_=String(50)).label("bet_type"),
        Bet.selected_option.label("selected_option"),
        Bet.bet_amount.label("bet_amount"),
        generic_status.label("status"),
        generic_pl.label("profit_loss"),
        case((generic_pl > 0, Bet.win_amount), else_=literal(0, type_=_MONEY)).label("win_amount"),
        Bet.refund_amount.label("refund_amount"),
        case((generic_pl < 0, -generic_pl), else_=literal(0, type_=_MONEY)).label("lost_amount"),
        Bet.placed_at.label("placed_at"),
        Bet.settled_at.label("settled_at"),
        Bet.result.label("result"),
        Bet.multiplier.label("multiplier"),
    ).where(Bet.user_id == user_id, Bet.provider_id != "CRICX_LIVE")

    lottery_pl = case(
        # Stake was debited at placement and win_amount is the later wallet
        # credit, so net profit is payout minus the original stake.
        (LotteryBet.status == "WON", LotteryBet.win_amount - LotteryBet.bet_amount),
        (LotteryBet.status == "LOST", -LotteryBet.bet_amount),
        else_=literal(0, type_=_MONEY),
    )
    lottery_status = case(
        (LotteryBet.status == "PENDING", literal("PENDING")),
        (LotteryBet.status == "WON", literal("WIN")),
        (LotteryBet.status == "LOST", literal("LOSS")),
        else_=literal("REFUNDED"),
    )
    lottery = select(
        literal("LOTTERY").label("source"),
        cast(LotteryBet.id, String).label("record_id"),
        LotteryBet.game_type.label("game_name"),
        LotteryBet.game_type.label("game_type"),
        LotteryBet.issue_number.label("issue_number"),
        LotteryBet.bet_type.label("bet_type"),
        LotteryBet.bet_select.label("selected_option"),
        LotteryBet.bet_amount.label("bet_amount"),
        lottery_status.label("status"),
        lottery_pl.label("profit_loss"),
        LotteryBet.win_amount.label("win_amount"),
        literal(0, type_=_MONEY).label("refund_amount"),
        case((lottery_pl < 0, -lottery_pl), else_=literal(0, type_=_MONEY)).label("lost_amount"),
        LotteryBet.placed_at.label("placed_at"),
        LotteryBet.settled_at.label("settled_at"),
        cast(LotteryPeriod.result_number, String).label("result"),
        cast(LotteryBet.multiple, Numeric(10, 2)).label("multiplier"),
    ).join(LotteryPeriod, LotteryPeriod.id == LotteryBet.period_id).where(LotteryBet.user_id == user_id)

    cricket_pl = func.coalesce(
        CricketBet.actual_profit_loss,
        case(
            (CricketBet.status == "REFUNDED", literal(0, type_=_MONEY)),
            (and_(CricketBet.status == "WON", CricketBet.bet_type == "LAY"), CricketBet.bet_amount),
            (CricketBet.status == "WON", CricketBet.win_amount - CricketBet.bet_amount),
            (and_(CricketBet.status == "LOST", CricketBet.bet_type == "LAY"), -CricketBet.liability),
            (CricketBet.status == "LOST", -CricketBet.bet_amount),
            else_=literal(0, type_=_MONEY),
        ),
    )
    cricket_status = case(
        (CricketBet.status == "PENDING", literal("PENDING")),
        (CricketBet.status == "WON", literal("WIN")),
        (CricketBet.status == "LOST", literal("LOSS")),
        else_=literal("REFUNDED"),
    )
    cricket = select(
        literal("CRICKET").label("source"),
        cast(CricketBet.id, String).label("record_id"),
        (literal("Cricket: ") + CricketMatch.home_code + literal(" vs ") + CricketMatch.away_code).label("game_name"),
        CricketBet.market_type.label("game_type"),
        CricketBet.match_id.label("issue_number"),
        CricketBet.bet_type.label("bet_type"),
        CricketBet.selected_team.label("selected_option"),
        CricketBet.bet_amount.label("bet_amount"),
        cricket_status.label("status"),
        cricket_pl.label("profit_loss"),
        CricketBet.win_amount.label("win_amount"),
        CricketBet.refund_amount.label("refund_amount"),
        case((cricket_pl < 0, -cricket_pl), else_=literal(0, type_=_MONEY)).label("lost_amount"),
        CricketBet.placed_at.label("placed_at"),
        CricketBet.settled_at.label("settled_at"),
        case((CricketBet.status == "REFUNDED", literal("VOID")), else_=CricketBet.winning_team).label("result"),
        cast(CricketBet.multiplier, Numeric(10, 2)).label("multiplier"),
    ).join(CricketMatch, CricketMatch.id == CricketBet.match_id).where(CricketBet.user_id == user_id)

    return union_all(generic, lottery, cricket).subquery()


def get_user_bet_history(
    session: Session,
    user_id: int,
    *,
    status: str = "ALL",
    page: int = 1,
    page_size: int = 20,
    time_range: Optional[int] = None,
) -> Dict[str, Any]:
    rows = _history_rows(user_id)
    query = select(rows)
    filters = []
    status = status.upper()
    if status in {"WIN", "LOSS", "PENDING", "REFUNDED"}:
        filters.append(rows.c.status == status)
    if time_range in (0, 1, 2):
        now = datetime.utcnow()
        if time_range == 0:
            filters.append(rows.c.placed_at >= datetime(now.year, now.month, now.day))
        elif time_range == 1:
            midnight = datetime(now.year, now.month, now.day)
            filters.extend((rows.c.placed_at >= midnight - timedelta(days=1), rows.c.placed_at < midnight))
        else:
            filters.append(rows.c.placed_at >= now - timedelta(days=7))
    if filters:
        query = query.where(and_(*filters))

    count_query = select(func.count()).select_from(rows)
    if filters:
        count_query = count_query.where(and_(*filters))
    total = int(session.execute(count_query).scalar_one())
    result = session.execute(
        query.order_by(rows.c.placed_at.desc(), rows.c.source.asc(), rows.c.record_id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).mappings().all()

    history = []
    for row in result:
        game_type = row["game_type"] or "UNKNOWN"
        game_name = _lottery_game_name(game_type) if row["source"] == "LOTTERY" else row["game_name"]
        placed_at = row["placed_at"]
        settled_at = row["settled_at"]
        history.append({
            "id": f"{row['source'].lower()}:{row['record_id']}",
            "source": row["source"],
            "name": game_name,
            "gameType": game_type,
            "issueNumber": row["issue_number"],
            "betType": row["bet_type"],
            "selectedOption": row["selected_option"],
            "bet": float(row["bet_amount"] or Decimal(0)),
            "status": row["status"],
            "profitLoss": float(row["profit_loss"] or Decimal(0)),
            "win": float(row["win_amount"] or Decimal(0)),
            "refund": float(row["refund_amount"] or Decimal(0)),
            "lost": float(row["lost_amount"] or Decimal(0)),
            "multiplier": float(row["multiplier"] or Decimal(0)),
            "time": placed_at.replace(tzinfo=timezone.utc).isoformat() if placed_at else None,
            "settledAt": settled_at.replace(tzinfo=timezone.utc).isoformat() if settled_at else None,
            "result": row["result"],
        })

    return {
        "historyList": history,
        "finished": page * page_size >= total,
        "page": page,
        "pageSize": page_size,
        "totalCount": total,
    }
