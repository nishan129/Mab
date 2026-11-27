"""Read-only WinGo API check (does not place a wager)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from app.database import SessionLocal, get_db
from app.main import app


def _db_override():
    with SessionLocal() as session:
        yield session


def main() -> None:
    app.dependency_overrides[get_db] = _db_override
    try:
        client = TestClient(app)
        current = client.get("/api/v1/lottery/current-period?gameType=wingo_1min")
        current.raise_for_status()
        history = client.get("/api/v1/lottery/history?gameType=wingo_1min&limit=5")
        history.raise_for_status()
        current_data = current.json()["data"]
        history_data = history.json()["data"]
        print(json.dumps({
            "currentPeriodHttp": current.status_code,
            "historyHttp": history.status_code,
            "gameType": current_data["gameType"],
            "status": current_data["status"],
            "remainingSeconds": current_data["remainingSeconds"],
            "issueNumber": current_data["issueNumber"],
            "historyRows": len(history_data),
            "result": "PASS" if current_data["status"] in {"OPEN", "SEALED"} and history_data else "CHECK",
        }, indent=2))
    finally:
        app.dependency_overrides.pop(get_db, None)


if __name__ == "__main__":
    main()
