"""Cricket probability model + Back/Lay money math (pure functions, no DB, no float money).

Fixes vs. the original:
  * ONE lay-price formula (lay_from_back) used by prices(), the serializer and place_bet,
    so the quote a user sees is exactly the quote the server validates.
  * calculate()/settle() use Decimal with explicit rounding; payout - stake == pnl always.
  * Elo ratings are built once (build_ratings_map) and reused, instead of replaying the
    whole history for every match on every request.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Iterable, Optional

from app.models.cricket import CricketMatch
from app.services.runtime_cache import get_json, set_json

MIN_ODDS = 1.01
MAX_ODDS = 1000.0
DEFAULT_SPREAD = 0.04
CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def money(value: Any) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


# ----------------------------------------------------------------------------- prices
def _spread(spread: float) -> float:
    return min(max(float(spread), 0.0), 0.2)


def lay_from_back(back: float, spread: float = DEFAULT_SPREAD) -> float:
    """Lay quote derived from the (already rounded) back quote. Single source of truth."""
    s = _spread(spread)
    lay = float(back) * (1 + s / 2) / (1 - s / 2)
    return round(min(MAX_ODDS, max(float(back), lay)), 3)


def prices(probability: float, spread: float = DEFAULT_SPREAD) -> dict[str, float]:
    if not math.isfinite(probability) or not 0 < probability < 1:
        raise ValueError("Probability must be finite and between 0 and 1")
    s = _spread(spread)
    fair = 1 / probability
    back = round(min(MAX_ODDS, max(MIN_ODDS, fair * (1 - s / 2))), 3)
    return {"back": back, "lay": lay_from_back(back, s), "fair": round(fair, 3)}


# ----------------------------------------------------------------------------- bet math
def calculate_exact(bet_type: str, stake: Any, odds: Any) -> dict[str, Decimal]:
    bet_type = str(bet_type).upper()
    if bet_type not in {"BACK", "LAY"}:
        raise ValueError("Invalid bet type, stake, or odds")
    try:
        s, o = Decimal(str(stake)), Decimal(str(odds))
    except Exception as exc:  # InvalidOperation
        raise ValueError("Invalid bet type, stake, or odds") from exc
    if not s.is_finite() or not o.is_finite():
        raise ValueError("Invalid bet type, stake, or odds")
    if s <= 0 or not Decimal(str(MIN_ODDS)) <= o <= Decimal(str(MAX_ODDS)):
        raise ValueError("Stake and odds are outside the allowed range")
    if bet_type == "BACK":
        liability, profit = s, s * (o - 1)
    else:
        liability, profit = s * (o - 1), s
    liability, profit = money(liability), money(profit)
    return {"liability": liability, "potentialProfit": profit, "maximumLoss": liability}


def calculate(bet_type: str, stake: float, odds: float) -> dict[str, float]:
    """Float view of calculate_exact for API responses (signature kept for compatibility)."""
    return {k: float(v) for k, v in calculate_exact(bet_type, stake, odds).items()}


def settle(bet_type: str, stake: Decimal, odds: Decimal, liability: Decimal,
           selection_won: bool) -> tuple[Decimal, Decimal]:
    """Return (profit_and_loss, payout_to_wallet).

    The wallet was debited `liability` at placement (BACK: stake, LAY: stake*(odds-1)).
    Invariant: payout - liability == pnl.
        BACK wins : pnl = +stake*(odds-1), payout = stake + pnl
        BACK loses: pnl = -stake,          payout = 0
        LAY  wins (selection LOSES): pnl = +stake,     payout = liability + stake
        LAY  loses (selection WINS): pnl = -liability, payout = 0
    """
    stake, liability = money(stake), money(liability)
    if str(bet_type).upper() == "BACK":
        if selection_won:
            pnl = money(stake * (Decimal(str(odds)) - 1))
            return pnl, stake + pnl
        return -liability, ZERO
    if selection_won:
        return -liability, ZERO
    return stake, liability + stake


def void_refund(cash_stake: Decimal, bonus_stake: Decimal) -> Decimal:
    """What a void returns = exactly what was debited (stake for BACK, liability for LAY)."""
    return money(cash_stake) + money(bonus_stake)


# ----------------------------------------------------------------------------- Elo model
@dataclass
class Ratings:
    elo: dict[str, float] = field(default_factory=dict)
    games: dict[str, int] = field(default_factory=dict)
    wins: dict[str, int] = field(default_factory=dict)
    samples: int = 0


def cached_ratings_map(session, refresh: bool = False, allow_cold_build: bool = False) -> dict[str, Ratings]:
    """Load Elo state from Redis/local cache; rebuild only on cold cache or result change."""
    key = "cricket:elo-ratings:v1"
    cached = None if refresh else get_json(key)
    if cached is not None:
        return {fmt: Ratings(elo=value["elo"], games=value["games"], wins=value["wins"], samples=value["samples"])
                for fmt, value in cached.items()}
    if not refresh and not allow_cold_build:
        return {}
    matches = session.query(CricketMatch).filter(
        CricketMatch.is_completed.is_(True), CricketMatch.match_winner.is_not(None)
    ).all()
    ratings = build_ratings_map(matches)
    set_json(key, {fmt: {"elo": value.elo, "games": value.games, "wins": value.wins, "samples": value.samples}
                   for fmt, value in ratings.items()}, 86400)
    return ratings


def build_ratings_map(matches: Iterable[Any]) -> dict[str, Ratings]:
    """One pass over completed history -> Ratings per match format."""
    by_format: dict[str, list[Any]] = {}
    for m in matches:
        if m.match_winner and m.is_completed:
            by_format.setdefault(m.match_type, []).append(m)
    out: dict[str, Ratings] = {}
    for fmt, items in by_format.items():
        items.sort(key=lambda m: m.scheduled_at or m.updated_at)
        r = Ratings()
        for m in items:
            a, b, w = m.home_code.upper(), m.away_code.upper(), m.match_winner.upper()
            if w not in (a, b):
                continue
            ra, rb = r.elo.get(a, 1500.0), r.elo.get(b, 1500.0)
            exp_a = 1 / (1 + 10 ** ((rb - ra) / 400))
            act_a = 1.0 if w == a else 0.0
            r.elo[a] = ra + 24 * (act_a - exp_a)
            r.elo[b] = rb + 24 * ((1 - act_a) - (1 - exp_a))
            for t in (a, b):
                r.games[t] = r.games.get(t, 0) + 1
            r.wins[w] = r.wins.get(w, 0) + 1
            r.samples += 1
        out[fmt] = r
    return out


def predict_match(matches: Iterable[Any], target: Any,
                  ratings_map: Optional[dict[str, Ratings]] = None) -> dict[str, Any]:
    """Pass `ratings_map` (from build_ratings_map) to avoid replaying history per call."""
    if ratings_map is None:
        ratings_map = build_ratings_map(m for m in matches if m.id != target.id)
    r = ratings_map.get(target.match_type) or Ratings()
    home, away = target.home_code.upper(), target.away_code.upper()
    raw = 1 / (1 + 10 ** ((r.elo.get(away, 1500.0) - r.elo.get(home, 1500.0)) / 400))
    games = r.games.get(home, 0) + r.games.get(away, 0)
    shrink = min(1.0, games / 12.0)
    p_home = min(0.95, max(0.05, 0.5 + (raw - 0.5) * shrink))
    p_away = 1.0 - p_home
    return {
        "matchId": target.id, "format": target.match_type,
        "sampleMatches": r.samples,
        "teamSamples": {home: r.games.get(home, 0), away: r.games.get(away, 0)},
        "wins": {home: r.wins.get(home, 0), away: r.wins.get(away, 0)},
        "probabilities": {home: round(p_home, 6), away: round(p_away, 6)},
        "expectedWinner": home if p_home > p_away else away if p_away > p_home else None,
        "confidence": round(min(0.9, 0.25 + games / 40.0), 3),
        "fairOdds": {home: round(1 / p_home, 3), away: round(1 / p_away, 3)},
        "model": "format-specific Elo with low-sample shrinkage",
    }
