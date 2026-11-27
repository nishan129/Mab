from datetime import datetime, timedelta

from sqlalchemy import select

from app.config import settings
from app.core.exceptions import AppException
from app.models.cricket import CricketFantasySnapshot, CricketMatch
from app.services.cricket_service import CricketService


def test_fantasy_data_uses_cached_verified_provider_snapshot(db_session, monkeypatch):
    match = CricketMatch(
        id="cric_api_fantasy_cache_test",
        external_id="provider-match-test",
        category="LIVE",
        tournament="Test Series",
        stadium="Test Ground",
        start_time="Today",
        status_text="Live",
        home_code="HOM",
        home_name="Home",
        home_logo="",
        away_code="AWY",
        away_name="Away",
        away_logo="",
        fantasy_enabled=True,
        is_live=True,
        is_completed=False,
    )
    db_session.add(match)
    db_session.commit()
    monkeypatch.setattr(settings, "CRICKET_API_KEY", "test-key")
    calls = []

    def fetch(endpoint, api_key, external_id):
        calls.append((endpoint, api_key, external_id))
        if endpoint == "squad":
            return [{"teamName": "Home", "players": [{"id": "p1", "name": "Player One"}]}]
        if endpoint == "scorecard":
            return {"scorecard": [{"inning": "Home Inning 1", "totals": {"R": 25, "W": 1, "O": 3}}]}
        return {"innings": [], "totals": [{"id": "p1", "name": "Player One", "points": 12}]}

    monkeypatch.setattr(CricketService, "_fetch_fantasy_payload", staticmethod(fetch))
    try:
        first = CricketService.get_fantasy_data(db_session, match.id)
        second = CricketService.get_fantasy_data(db_session, match.id)
        assert first["points"]["totals"][0]["points"] == 12
        assert second["squad"][0]["players"][0]["id"] == "p1"
        assert len(calls) == 3

        snapshot = db_session.execute(select(CricketFantasySnapshot).where(
            CricketFantasySnapshot.match_id == match.id)).scalars().one()
        snapshot.updated_at = datetime.utcnow() - timedelta(hours=2)
        snapshot.squad_synced_at = datetime.utcnow() - timedelta(hours=2)
        snapshot.scorecard_synced_at = datetime.utcnow() - timedelta(hours=2)
        snapshot.points_synced_at = datetime.utcnow() - timedelta(hours=2)
        db_session.commit()

        def fail_points(endpoint, api_key, external_id):
            if endpoint == "points":
                raise AppException(status=503, message="quota unavailable", message_code="ERR_CRICKET_PROVIDER_QUOTA")
            return fetch(endpoint, api_key, external_id)

        monkeypatch.setattr(CricketService, "_fetch_fantasy_payload", staticmethod(fail_points))
        refreshed = CricketService.get_fantasy_data(db_session, match.id)
        assert refreshed["points"]["totals"][0]["points"] == 12
        assert refreshed["errors"]["points"] == "quota unavailable"
        cached_after_failure = CricketService.get_fantasy_data(db_session, match.id)
        assert cached_after_failure["errors"]["points"] == "quota unavailable"
    finally:
        snapshot = db_session.get(CricketFantasySnapshot, match.id)
        if snapshot:
            db_session.delete(snapshot)
        db_session.delete(match)
        db_session.commit()
