"""Provider scheduling tests. No database or external provider needed."""
from datetime import datetime, timedelta

from app.config import settings
from app.services.cricket_feed import CricketFeed


def test_live_tick_beats_daily_pacing_but_never_spends_reserve_or_ignores_backoff(monkeypatch):
    monkeypatch.setattr(settings, "CRICKET_QUOTA_RESERVE", 50)
    now = datetime(2026, 12, 19, 13, 25)
    feed = CricketFeed(None, now, 46, 100)
    feed.calls = 6
    tick = now + timedelta(seconds=15)
    assert feed.next_allowed(tick) > now + timedelta(hours=6)
    assert feed.next_allowed(tick, live=True) == tick
    feed.retry_at = now + timedelta(minutes=10)
    assert feed.next_allowed(tick, live=True) == feed.retry_at
    feed.used = 50
    assert feed.next_allowed(tick, live=True) == feed.reset


def test_bulk_live_refresh_stops_after_requested_matches_and_keeps_discovery_separate(monkeypatch):
    monkeypatch.setattr(settings, "CRICKET_QUOTA_RESERVE", 50)
    calls = []

    def fetch(url, params):
        offset = params["offset"]
        calls.append(offset)
        return {"status": "success", "data": [
            {"id": str(i), "matchStarted": True, "matchEnded": False}
            for i in range(offset, offset + 25)
        ], "info": {"offsetRows": offset, "totalRows": 100}}

    feed = CricketFeed(fetch, datetime(2026, 12, 19), 0, 100)
    parse = lambda payload: payload["data"]
    wanted = {"1", "2", "3", "4", "5", "26"}
    assert set(feed.live_scores(wanted, parse)) == wanted
    assert calls == [0, 25]
    assert feed.pages == 0
    calls.clear()
    feed = CricketFeed(fetch, datetime(2026, 12, 19), 49, 100)
    assert set(feed.live_scores(wanted, parse)) == wanted - {"26"}
    assert calls == [0] and feed.blocked


def test_small_plan_protects_last_five_hits_even_without_metadata(monkeypatch):
    monkeypatch.setattr(settings, "CRICKET_LOW_QUOTA_MODE", True)
    monkeypatch.setattr(settings, "CRICKET_QUOTA_RESERVE", 5)
    monkeypatch.setattr(settings, "CRICKET_DAILY_HIT_LIMIT", 100)
    calls = []

    def fetch(url, params):
        calls.append(url)
        return {"status": "success", "data": []}

    feed = CricketFeed(fetch, datetime(2026, 12, 19), 94, None)
    feed.scoreboard()
    feed.scoreboard()
    assert feed.used == 95 and feed.blocked and len(calls) == 1


def test_single_paid_key_uses_1000_hit_allowance(monkeypatch):
    monkeypatch.setattr(settings, "CRICKET_API_KEY", "synthetic-paid-key")
    monkeypatch.setattr(settings, "CRICKET_LOW_QUOTA_MODE", True)
    monkeypatch.setattr(settings, "CRICKET_DAILY_HIT_LIMIT", 1000)
    monkeypatch.setattr(settings, "CRICKET_QUOTA_RESERVE", 5)
    calls = []

    def fetch(url, params):
        calls.append(params["apikey"])
        return {"status": "success", "data": []}

    feed = CricketFeed(fetch, datetime(2026, 12, 19), 993, None)
    feed.scoreboard()
    feed.scoreboard()
    feed.scoreboard()
    assert feed.used == 995 and feed.blocked
    assert calls == ["synthetic-paid-key", "synthetic-paid-key"]


def test_bad_compact_scores_cannot_renew_freshness():
    from types import SimpleNamespace
    match = SimpleNamespace(home_name="India", away_name="Australia")
    row = dict(t1="India", t2="Australia", ms="live", t1s="55/1 (6.2)", status="India batting")
    for change in ({"t1": "India A"}, {"t1s": ""}, {"t1s": "55/1 (..)"}, {"status": ""}):
        assert CricketFeed.score_detail(row | change, match) is None
