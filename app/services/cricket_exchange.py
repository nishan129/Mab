"""Cricket match probability and exchange price calculations.

Only completed, provider-backed results already stored in the database are used.
The model is a conservative Elo estimate shrunk toward 50% when history is thin.
"""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

from app.models.cricket import CricketMatch

MIN_ODDS = 1.01
MAX_ODDS = 1000.0
DEFAULT_SPREAD = 0.04


def predict_match(matches: list[CricketMatch], target: CricketMatch) -> dict[str, Any]:
    history = [m for m in matches if m.id != target.id and m.match_winner
               and m.is_completed and m.match_type == target.match_type]
    history.sort(key=lambda m: m.scheduled_at or m.updated_at)
    ratings: dict[str, float] = defaultdict(lambda: 1500.0)
    team_games: dict[str, int] = defaultdict(int)
    team_wins: dict[str, int] = defaultdict(int)
    for match in history:
        a, b, winner = match.home_code.upper(), match.away_code.upper(), match.match_winner.upper()
        if winner not in {a, b}:
            continue
        expected_a = 1 / (1 + 10 ** ((ratings[b] - ratings[a]) / 400))
        actual_a = 1.0 if winner == a else 0.0
        ratings[a] += 24 * (actual_a - expected_a)
        ratings[b] += 24 * ((1 - actual_a) - (1 - expected_a))
        team_games[a] += 1; team_games[b] += 1
        team_wins[winner] += 1

    home, away = target.home_code.upper(), target.away_code.upper()
    raw = 1 / (1 + 10 ** ((ratings[away] - ratings[home]) / 400))
    games = team_games[home] + team_games[away]
    # Shrink low sample estimates toward an even contest; cap probabilities to avoid false certainty.
    shrink = min(1.0, games / 12.0)
    p_home = min(0.95, max(0.05, 0.5 + (raw - 0.5) * shrink))
    p_away = 1.0 - p_home
    confidence = min(0.9, 0.25 + games / 40.0)
    return {
        "matchId": target.id, "format": target.match_type,
        "sampleMatches": len(history), "teamSamples": {home: team_games[home], away: team_games[away]},
        "wins": {home: team_wins[home], away: team_wins[away]},
        "probabilities": {home: round(p_home, 6), away: round(p_away, 6)},
        "expectedWinner": home if p_home > p_away else away if p_away > p_home else None,
        "confidence": round(confidence, 3),
        "fairOdds": {home: round(1 / p_home, 3), away: round(1 / p_away, 3)},
        "model": "format-specific Elo with low-sample shrinkage",
    }


def prices(probability: float, spread: float = DEFAULT_SPREAD) -> dict[str, float]:
    if not math.isfinite(probability) or not 0 < probability < 1:
        raise ValueError("Probability must be finite and between 0 and 1")
    spread = min(max(float(spread), 0.0), 0.2)
    fair = 1 / probability
    back = min(MAX_ODDS, max(MIN_ODDS, fair * (1 - spread / 2)))
    lay = min(MAX_ODDS, max(back, fair * (1 + spread / 2)))
    return {"back": round(back, 3), "lay": round(lay, 3), "fair": round(fair, 3)}


def calculate(bet_type: str, stake: float, odds: float) -> dict[str, float]:
    if bet_type not in {"BACK", "LAY"} or not math.isfinite(stake) or not math.isfinite(odds):
        raise ValueError("Invalid bet type, stake, or odds")
    if stake <= 0 or not MIN_ODDS <= odds <= MAX_ODDS:
        raise ValueError("Stake and odds are outside the allowed range")
    if bet_type == "BACK":
        liability = stake
        profit = stake * (odds - 1)
    else:
        liability = stake * (odds - 1)
        profit = stake
    return {"liability": round(liability, 2), "potentialProfit": round(profit, 2), "maximumLoss": round(liability, 2)}
