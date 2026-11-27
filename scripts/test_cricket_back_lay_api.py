"""Read-only smoke test of prediction and BACK/LAY calculation APIs.

Uses a locally stored India vs Sri Lanka provider match; it never places a wager.
Run with: .venv/Scripts/python.exe scripts/test_cricket_back_lay_api.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from sqlalchemy import or_, select

from app.database import SessionLocal, get_db
from app.main import app
from app.models.cricket import CricketMatch


def _db_override():
    with SessionLocal() as session:
        yield session


def main() -> None:
    with SessionLocal() as session:
        matches = session.execute(
            select(CricketMatch).where(
                or_(
                    CricketMatch.home_name.ilike("%India%"),
                    CricketMatch.away_name.ilike("%India%"),
                ),
                or_(
                    CricketMatch.home_name.ilike("%Sri Lanka%"),
                    CricketMatch.away_name.ilike("%Sri Lanka%"),
                ),
            )
        ).scalars().all()
        if not matches:
            raise SystemExit("No locally stored India vs Sri Lanka match found")
        matches.sort(key=lambda match: not match.is_completed)
        match = matches[0]

    app.dependency_overrides[get_db] = _db_override
    try:
        client = TestClient(app)
        prediction_response = client.get(f"/api/cricket/match/{match.id}/prediction")
        prediction_response.raise_for_status()
        prediction = prediction_response.json()["data"]

        calculations = []
        for team in (match.home_code.upper(), match.away_code.upper()):
            for bet_type in ("BACK", "LAY"):
                odds = prediction["prices"][team]["back" if bet_type == "BACK" else "lay"]
                response = client.post(
                    "/api/cricket/bet/calculate",
                    json={"betType": bet_type, "stake": 1000, "odds": odds},
                )
                response.raise_for_status()
                calculations.append({"team": team, **response.json()["data"]})

        print(json.dumps({
            "match": {"id": match.id, "home": match.home_name, "away": match.away_name,
                      "format": match.match_type, "status": match.category,
                      "verifiedWinner": match.match_winner},
            "prediction": prediction,
            "calculations": calculations,
            "wagerPlaced": False,
            "result": "PASS",
        }, indent=2))
    finally:
        app.dependency_overrides.pop(get_db, None)


if __name__ == "__main__":
    main()
