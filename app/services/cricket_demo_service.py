"""Backend-only, deterministic CSK vs MI live-match demonstration."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestException
from app.models.cricket import CricketDemoMatchState


DEMO_MATCH_ID = "demo-csk-mi-live"
TICK_SECONDS = 4
TARGET = 200
DELIVERIES: tuple[int | str, ...] = (1, 0, 4, 1, 2, 0, "W", 1, 6, 0, 1, 2, 4, 1, 0, 1, "W", 1, 3, 0, 6, 1, 1, 0)
BATTER_NAMES = ("Rohit Sharma", "Ishan Kishan", "Suryakumar Yadav", "Tilak Varma",
                "Hardik Pandya", "Tim David", "Romario Shepherd", "Shardul Thakur",
                "Jasprit Bumrah", "Gerald Coetzee", "Piyush Chawla")
BOWLER_NAMES = ("Deepak Chahar", "Ravindra Jadeja", "Matheesha Pathirana", "Tushar Deshpande")


def _initial_state() -> dict[str, Any]:
    return {
        "demo": True,
        "deliveryIndex": 0,
        "runs": 9,
        "wickets": 0,
        "legalBalls": 7,
        "striker": 0,
        "nextBatter": 2,
        "batters": [
            {"name": "Rohit Sharma", "runs": 4, "balls": 4, "out": False},
            {"name": "Ishan Kishan", "runs": 5, "balls": 3, "out": False},
        ],
        "bowlers": [
            {"name": "Deepak Chahar", "balls": 6, "runs": 9, "wickets": 0},
            {"name": "Ravindra Jadeja", "balls": 1, "runs": 0, "wickets": 0},
        ],
        "bets": [],
    }


def _advance(state: dict[str, Any]) -> None:
    if state["legalBalls"] >= 120 or state["wickets"] >= 10 or state["runs"] >= TARGET:
        return
    event = DELIVERIES[state["deliveryIndex"] % len(DELIVERIES)]
    state["deliveryIndex"] += 1
    state["legalBalls"] += 1
    striker = state["batters"][state["striker"]]
    striker["balls"] += 1
    bowler_index = min((state["legalBalls"] - 1) // 6, len(BOWLER_NAMES) - 1)
    while len(state["bowlers"]) <= bowler_index:
        state["bowlers"].append({"name": BOWLER_NAMES[len(state["bowlers"])], "balls": 0, "runs": 0, "wickets": 0})
    bowler = state["bowlers"][bowler_index]
    bowler["balls"] += 1

    if event == "W":
        striker["out"] = True
        state["wickets"] += 1
        bowler["wickets"] += 1
        if state["nextBatter"] < len(BATTER_NAMES) and state["wickets"] < 10:
            state["batters"].append({"name": BATTER_NAMES[state["nextBatter"]], "runs": 0, "balls": 0, "out": False})
            state["nextBatter"] += 1
            state["striker"] = len(state["batters"]) - 1
    else:
        state["runs"] += event
        striker["runs"] += event
        bowler["runs"] += event
        if event % 2:
            _rotate_strike(state)

    if state["legalBalls"] % 6 == 0 and not (event == "W" and state["wickets"] >= 10):
        _rotate_strike(state)


def _overs(balls: int) -> str:
    return f"{balls // 6}.{balls % 6}"


def _rotate_strike(state: dict[str, Any]) -> None:
    active = [index for index, batter in enumerate(state["batters"]) if not batter["out"]]
    if len(active) > 1 and state["striker"] in active:
        state["striker"] = active[(active.index(state["striker"]) + 1) % len(active)]


def _match_view(state: dict[str, Any], updated_at: datetime) -> dict[str, Any]:
    balls = state["legalBalls"]
    completed = balls >= 120 or state["wickets"] >= 10 or state["runs"] >= TARGET
    remaining_balls = max(0, 120 - balls)
    need = max(0, TARGET - state["runs"])
    status = "DEMO SIMULATION · MATCH COMPLETE" if completed else "DEMO SIMULATION · MI INNINGS 2 · LIVE"

    # These are deliberately simulated display prices, recalculated only on the backend.
    required_rate = (need * 6 / remaining_balls) if remaining_balls else 99
    mi_back = round(min(12.0, max(1.08, 1.22 + state["wickets"] * 0.48 + max(0, required_rate - 8.5) * 0.16)), 2)
    csk_back = round(min(12.0, max(1.12, 1.35 + need / max(1, state["runs"]) * 0.34 + state["wickets"] * 0.09)), 2)
    mi_lay, csk_lay = round(mi_back + max(0.02, mi_back * 0.025), 2), round(csk_back + max(0.02, csk_back * 0.025), 2)
    current_bowler = state["bowlers"][min((balls - 1) // 6, len(state["bowlers"]) - 1)]

    return {
        "id": DEMO_MATCH_ID,
        "isDemoSimulation": True,
        "category": "COMPLETED" if completed else "LIVE",
        "fantasyEnabled": False,
        "tournament": "DEMO SIMULATION · Chennai Super Kings vs Mumbai Indians",
        "matchType": "T20",
        "statusText": status,
        "stadium": "Wankhede Stadium · Demo",
        "stadiumImage": "/images/stadiums/wankhede.jpg",
        "startTime": "Demo match",
        "scheduledAt": None,
        "home": {"code": "CSK", "name": "Chennai Super Kings", "logo": "/images/teams/csk.svg", "score": "160/7 (16 ov)", "flag": "🏏"},
        "away": {"code": "MI", "name": "Mumbai Indians", "logo": "/images/teams/mi.svg", "score": f"{state['runs']}/{state['wickets']} ({_overs(balls)} ov)", "flag": "🏏"},
        "liveSummary": (f"DEMO SIMULATION · MI need {need} from {remaining_balls} balls" if not completed else "DEMO SIMULATION · Result generated by the demo feed"),
        "liveDetails": {
            "firstInnings": {"team": "CSK", "score": "160/7", "overs": "16", "completed": True},
            "currentInnings": 2,
            "batters": [{"name": b["name"], "runs": b["runs"], "balls": b["balls"], "out": b["out"], "onStrike": index == state["striker"]}
                        for index, b in enumerate(state["batters"]) if not b["out"]],
            "bowler": {"name": current_bowler["name"], "overs": _overs(current_bowler["balls"]),
                       "runs": current_bowler["runs"], "wickets": current_bowler["wickets"]},
            "matchStatus": status,
        },
        "lastUpdatedAt": updated_at.isoformat() + "Z",
        "markets": {
            "tossWinner": {"marketId": "demo-toss", "title": "Toss Winner", "homeOdds": None, "awayOdds": None,
                           "isSettled": False, "winningTeam": None, "status": "SUSPENDED",
                           "exchangeEnabled": False, "orderPlacementEnabled": False,
                           "availabilityReason": "ODDS_NOT_SUPPLIED", "exchangeQuotes": {"home": {}, "away": {}}},
            "matchWinner": {"marketId": "demo-match-winner", "title": "Match Winner", "homeOdds": csk_back, "awayOdds": mi_back,
                            "isSettled": completed, "winningTeam": state.get("result"), "status": "SETTLED" if completed else "OPEN",
                            "exchangeEnabled": True, "orderPlacementEnabled": not completed,
                            "availabilityReason": None,
                            "exchangeQuotes": {"home": {"back": csk_back, "lay": csk_lay}, "away": {"back": mi_back, "lay": mi_lay}}},
        },
    }


class CricketDemoService:
    @classmethod
    def _state(cls, session: Session) -> CricketDemoMatchState:
        row = session.execute(select(CricketDemoMatchState).where(CricketDemoMatchState.id == DEMO_MATCH_ID)
                              .with_for_update()).scalars().first()
        if row is not None:
            return row
        row = CricketDemoMatchState(id=DEMO_MATCH_ID, payload=json.dumps(_initial_state()), updated_at=datetime.utcnow())
        session.add(row)
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            row = session.get(CricketDemoMatchState, DEMO_MATCH_ID)
            if row is None:
                raise
        return row

    @classmethod
    def get_match(cls, session: Session) -> dict[str, Any]:
        row = cls._state(session)
        state = json.loads(row.payload)
        now = datetime.utcnow()
        if state.get("result") is None and (now - row.updated_at) >= timedelta(seconds=TICK_SECONDS):
            _advance(state)
            if state["runs"] >= TARGET:
                state["result"] = "MI"
            elif state["wickets"] >= 10 or state["legalBalls"] >= 120:
                state["result"] = "CSK"
            row.payload = json.dumps(state, separators=(",", ":"))
            row.updated_at = now
            session.commit()
        else:
            session.rollback()
        return _match_view(state, row.updated_at)

    @classmethod
    def place_bet(cls, session: Session, *, user_id: int, market_type: str, selected_team: str,
                  bet_type: str, stake: Any, odds: Any, idempotency_key: str) -> dict[str, Any]:
        if market_type != "MATCH_WINNER" or selected_team not in {"CSK", "MI"} or bet_type not in {"BACK", "LAY"}:
            raise BadRequestException("This demo supports Match Winner Back/Lay selections only.")
        try:
            amount, price = Decimal(str(stake)), Decimal(str(odds))
        except (InvalidOperation, ValueError) as exc:
            raise BadRequestException("Enter a valid demo stake and price.") from exc
        if not amount.is_finite() or amount < Decimal("50") or amount > Decimal("50000") or not price.is_finite():
            raise BadRequestException("Demo stake must be between ₹50 and ₹50,000.")
        row = cls._state(session)
        state = json.loads(row.payload)
        view = _match_view(state, row.updated_at)
        market = view["markets"]["matchWinner"]
        side = "home" if selected_team == "CSK" else "away"
        quote = market["exchangeQuotes"][side][bet_type.casefold()]
        if market["status"] != "OPEN" or price != Decimal(str(quote)):
            raise BadRequestException("Demo price changed. Refresh the simulated match and try again.")
        existing = next((bet for bet in state["bets"]
                         if bet["userId"] == user_id and bet["idempotencyKey"] == idempotency_key), None)
        if existing:
            session.rollback()
            return {**existing, "demo": True, "message": "Returning the original simulated bet."}
        bet = {"betId": f"demo_bet_{uuid4().hex}", "userId": user_id, "marketType": market_type,
               "selectedTeam": selected_team, "betType": bet_type, "stake": str(amount),
               "odds": str(price), "idempotencyKey": idempotency_key, "placedAt": datetime.utcnow().isoformat() + "Z"}
        state["bets"] = (state["bets"] + [bet])[-100:]
        row.payload = json.dumps(state, separators=(",", ":"))
        session.commit()
        return {**bet, "demo": True, "message": "Simulated bet accepted. No real funds were used."}
