import json
from datetime import timezone
from decimal import Decimal
from typing import Any, Dict, List

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models.betting import Bet
from app.models.cricket import CricketBet, CricketMatch
from app.models.lottery import LotteryBet
from app.models.user import User


def _mask_username(nickname: str | None) -> str:
    value = (nickname or "").strip()
    if not value:
        return "Player***"
    return f"{value[:4] if len(value) > 4 else value[:1]}***"


def _iso_utc(value) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)
    return value.isoformat()


def _amount(value: Any) -> float:
    return float(Decimal(value or 0).quantize(Decimal("0.01")))


def get_recent_live_wins(session: Session, limit: int = 20) -> List[Dict[str, Any]]:
    """Return only settled, positive-net wins persisted by supported game engines."""
    limit = max(1, min(limit, 50))
    entries: List[Dict[str, Any]] = []

    lottery_rows = session.execute(
        select(LotteryBet, User.nickname)
        .join(User, User.id == LotteryBet.user_id)
        .where(
            LotteryBet.status == "WON",
            LotteryBet.settled_at.is_not(None),
            LotteryBet.win_amount > LotteryBet.bet_amount,
        )
        .order_by(LotteryBet.settled_at.desc(), LotteryBet.id.desc())
        .limit(limit)
    ).all()
    for bet, nickname in lottery_rows:
        entries.append({
            "id": f"lottery:{bet.id}",
            "username": _mask_username(nickname),
            "gameName": bet.game_type.replace("_", " ").title(),
            "amount": _amount(Decimal(bet.win_amount) - Decimal(bet.bet_amount)),
            "status": "WON",
            "settledAt": _iso_utc(bet.settled_at),
        })

    cricket_rows = session.execute(
        select(CricketBet, CricketMatch, User.nickname)
        .join(CricketMatch, CricketMatch.id == CricketBet.match_id)
        .join(User, User.id == CricketBet.user_id)
        .where(
            CricketBet.status == "WON",
            CricketBet.settled_at.is_not(None),
            CricketBet.actual_profit_loss > 0,
        )
        .order_by(CricketBet.settled_at.desc(), CricketBet.id.desc())
        .limit(limit)
    ).all()
    for bet, match, nickname in cricket_rows:
        entries.append({
            "id": f"cricket:{bet.id}",
            "username": _mask_username(nickname),
            "gameName": f"Cricket · {match.home_name} vs {match.away_name}",
            "amount": _amount(bet.actual_profit_loss),
            "status": "WON",
            "settledAt": _iso_utc(bet.settled_at),
        })

    # Generic provider callbacks remain disabled until signed provider
    # credentials are configured. Include any persisted generic wins only
    # when the database has an explicit settled timestamp and positive P/L.
    generic_rows = session.execute(
        select(Bet, User.nickname)
        .join(User, User.id == Bet.user_id)
        .where(
            Bet.provider_id != "CRICX_LIVE",
            Bet.status.in_(("SETTLED", "WON")),
            Bet.settled_at.is_not(None),
            or_(
                Bet.actual_profit_loss > 0,
                and_(Bet.actual_profit_loss.is_(None), Bet.win_amount > Bet.bet_amount),
            ),
        )
        .order_by(Bet.settled_at.desc(), Bet.id.desc())
        .limit(limit)
    ).all()
    for bet, nickname in generic_rows:
        profit = bet.actual_profit_loss
        if profit is None:
            profit = Decimal(bet.win_amount) - Decimal(bet.bet_amount)
        entries.append({
            "id": f"casino:{bet.id}",
            "username": _mask_username(nickname),
            "gameName": bet.game_name,
            "amount": _amount(profit),
            "status": "WON",
            "settledAt": _iso_utc(bet.settled_at),
        })

    # Every source is bounded at limit; merging and trimming preserves the
    # globally newest records without duplicating mirrored cricket master rows.
    entries.sort(key=lambda item: (item["settledAt"], item["id"]), reverse=True)
    unique: Dict[str, Dict[str, Any]] = {}
    for entry in entries:
        unique.setdefault(entry["id"], entry)
    return list(unique.values())[:limit]


def live_wins_signature(wins: List[Dict[str, Any]]) -> str:
    return json.dumps(wins, sort_keys=True, separators=(",", ":"))
