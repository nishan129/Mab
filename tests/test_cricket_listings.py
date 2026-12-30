"""Public Cricket reads share the database and never spend provider quota."""
from datetime import datetime, timedelta, timezone

from app.models.cricket import CricketMatch, CricketProviderSyncState
from app.services.cricket_service import CricketService


def test_readers_see_worker_updates_across_tabs_without_provider_calls(client, db_session, monkeypatch):
    def unexpected_request(*_):
        raise AssertionError("Website route called CricketData")

    monkeypatch.setattr(CricketService, "_provider_get", staticmethod(unexpected_request))
    match = CricketMatch(**CricketService._map_provider_match({
        "id": "db-only", "dateTimeGMT": datetime.now(timezone.utc).isoformat(),
        "teams": ["India", "Australia"], "status": "Waiting", "matchStarted": True,
    }))
    db_session.add(match)
    db_session.commit()

    for _ in range(2):
        for tab in ("live", "all", "today"):
            result = client.get(f"/api/cricket/matches/{tab}").json()["data"]
            row = next(item for item in result["matches"] if item["id"] == "db-only")
            assert row["localId"] == match.id
            assert row["matchStarted"] and not row["matchEnded"]
            assert row["status"] == "Waiting"
        for path in ("/api/cricket/matches/tomorrow", "/api/cricket/matches/completed",
                     "/api/cricket/matches", f"/api/cricket/match/{match.id}"):
            assert client.get(path).status_code == 200

    match.status_text = "India batting"
    db_session.commit()
    assert client.get("/api/cricket/matches/live").json()["data"]["matches"][0]["status"] == "India batting"


def test_listing_returns_stored_rows_and_warns_after_provider_failure(client, db_session):
    match = CricketMatch(**CricketService._map_provider_match({
        "id": "stale-db", "dateTimeGMT": (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(),
        "teams": ["India", "Australia"], "matchStarted": True,
    }))
    db_session.add_all([match, CricketProviderSyncState(id=1, last_error="Provider unavailable")])
    db_session.commit()
    result = client.get("/api/cricket/matches/live").json()["data"]
    assert result["stale"] and result["matches"][0]["id"] == "stale-db"
