from datetime import datetime, timedelta, timezone

from app.config import settings
from app.models.cricket import CricketFantasySnapshot, CricketMatch, CricketProviderSyncState
from app.services.cricket_service import CricketService


def test_worker_prefetches_fantasy_and_reads_preserve_result_on_failure(client, db_session, monkeypatch):
    match = CricketMatch(**CricketService._map_provider_match({
        "id": "fantasy", "dateTimeGMT": datetime.now(timezone.utc).isoformat(),
        "teams": ["India", "Australia"], "matchStarted": True, "fantasyEnabled": True,
    }))
    db_session.add_all([match, CricketProviderSyncState(
        id=1, last_sync_at=datetime.utcnow(), hits_today=7,
    )])
    db_session.commit()

    calls = []

    def provider(url, params):
        calls.append((url.rsplit("/", 1)[-1], params["id"]))
        return {"status": "success", "data": [{"teamName": "India"}]}

    monkeypatch.setattr(settings, "CRICKET_API_KEY", "fixture-key")
    monkeypatch.setattr(CricketService, "_provider_get", staticmethod(provider))
    path = f"/api/cricket/match/{match.id}/fantasy"
    assert client.get(path).json()["data"]["squad"] is None
    assert calls == []
    CricketService.sync_live_matches(db_session)
    assert client.get(path).json()["data"]["squad"] == [{"teamName": "India"}]
    assert calls == [("match_squad", "fantasy")]

    state = db_session.get(CricketProviderSyncState, 1)
    state.next_sync_at = datetime.utcnow() - timedelta(seconds=1)
    state.hits_today = 15
    snapshot = db_session.get(CricketFantasySnapshot, match.id)
    snapshot.squad_synced_at = datetime.utcnow() - timedelta(days=1)
    db_session.commit()

    monkeypatch.setattr(CricketService, "_provider_get", staticmethod(
        lambda *_: {"status": "failure", "reason": "quota exhausted"}))
    CricketService.sync_live_matches(db_session)
    cached = client.get(path).json()["data"]
    assert cached["squad"] == [{"teamName": "India"}]
    assert "quota" in cached["errors"]["squad"].lower()
