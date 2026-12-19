"""Public match lists use only provider fixtures, with a shared, quota-aware cache."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.config import settings
from app.services.cricket_service import CricketService


def fixture(key, time, **fields):
    return dict(id=key, name="India Women vs Nepal", teams=["India Women", "Nepal"],
                dateTimeGMT=time, matchStarted=False, matchEnded=False, matchType="t10",
                venue="Mumbai", status="Scheduled") | fields


@pytest.fixture
def provider(monkeypatch):
    class Provider:
        now = datetime(2026, 12, 31, 18, 29, 59, tzinfo=timezone.utc)
        calls = []
        pages = {
            "matches": [fixture("late", "2027-01-01T18:29:59Z"),
                        fixture("today", "2026-12-30T18:30:00"),
                        fixture("midnight", "2026-12-31T18:30:00"),
                        fixture("live", "2026-12-31T04:00:00"),
                        fixture("outside", "2027-01-01T18:30:00Z")],
            "currentMatches": [fixture("old", "2026-12-28T05:00:00", matchStarted=True),
                               fixture("live", "2026-12-31T04:00:00", matchStarted=True,
                                       score=[dict(inning="India Women Inning 1", r=105, w=1)],
                                       status="Batting"),
                               fixture("done", "2026-12-31T06:00:00", matchStarted=True, matchEnded=True)],
        }
        failures = []
        limit = 10000

        def get(self, url, params):
            assert params["apikey"] == "fixture-key"
            name = url.split("/")[-1]
            offset = params["offset"]
            self.calls.append((name, offset))
            if self.failures:
                raise self.failures.pop(0)
            rows = self.pages[name]
            return {"status": "success", "data": rows[offset:offset+2],
                    "info": {"totalRows": len(rows), "offsetRows": offset,
                             "hitsToday": len(self.calls), "hitsLimit": self.limit}}

    source = Provider()
    monkeypatch.setattr(settings, "CRICKET_LOW_QUOTA_MODE", False)
    monkeypatch.setattr(settings, "CRICKET_API_KEY", "fixture-key")
    monkeypatch.setattr(CricketService, "_provider_get", staticmethod(source.get))
    from app.services import cricket_listings
    monkeypatch.setattr(cricket_listings, "listings", cricket_listings.MatchListings())
    monkeypatch.setattr(cricket_listings, "now_utc", lambda: source.now)
    return source


def read(client, tab):
    result = client.get("/api/cricket/matches/" + tab)
    assert result.status_code == 200 and result.json()["status"] == 200
    data = result.json()["data"]
    assert data["total"] == len(data["matches"])
    return data


def ids(data):
    return [match["id"] for match in data["matches"]]


def test_routes_exist(client):
    paths = client.get("/openapi.json").json()["paths"]
    for tab in ("live", "today", "tomorrow"):
        assert "/api/cricket/matches/" + tab in paths


def test_overlap_ist_boundaries_full_paging_and_shared_cache(client, provider):
    today = read(client, "today")
    assert ids(today) == ["today", "live", "done"]
    assert not today["stale"]
    assert ids(read(client, "live")) == ["old", "live"]
    assert ids(read(client, "tomorrow")) == ["midnight", "late"]
    assert provider.calls == [("currentMatches", 0), ("currentMatches", 2),
                              ("matches", 0), ("matches", 2), ("matches", 4)]
    row = today["matches"][1]
    assert row["status"] == "Batting" and row["matchType"] == "t10"
    assert row["teamInfo"][0]["name"] == "India Women" and row["score"][0]["r"] == 105
    assert row["dateTimeIST"] == "2026-12-31T09:30:00+05:30"
    assert row["matchStarted"] and not row["matchEnded"]
    provider.now = provider.now.replace(minute=30)
    assert ids(read(client, "today")) == ["midnight", "late"]
    assert len(provider.calls) == 7  # only live data refreshed


def test_transient_retry_then_cached_failure_and_quota_backoff(client, provider, caplog):
    provider.failures = [httpx.ReadTimeout("fixture-key")]
    original = read(client, "live")
    assert not original["stale"] and len(provider.calls) == 6
    provider.now = provider.now.replace(minute=31)
    provider.failures = [httpx.HTTPStatusError("fixture-key", request=httpx.Request("GET", "https://example.invalid"),
                                              response=httpx.Response(429, headers={"Retry-After": "90"}))]
    stale = read(client, "live")
    assert stale["stale"] and ids(stale) == ids(original)
    provider.now = provider.now.replace(minute=32)
    assert read(client, "live")["stale"] and len(provider.calls) == 7
    assert "fixture-key" not in caplog.text


def test_quota_cannot_fit_archive_preserves_live_and_reports_partial(client, provider):
    provider.pages["matches"] *= 4000
    provider.limit = 100
    result = read(client, "today")
    assert result["stale"] and "live" in ids(result)
    assert ids(read(client, "live")) == ["old", "live"]
    assert len(provider.calls) < 10


def test_no_key_is_an_error_not_an_empty_schedule(client, provider, monkeypatch):
    monkeypatch.setattr(settings, "CRICKET_API_KEY", "")
    data = read(client, "tomorrow")
    assert data["stale"] and data["error"] and not provider.calls


def test_overlapping_requests_and_failure_on_a_later_page(provider):
    from app.services.cricket_listings import MatchListings

    def fetch(url, params):
        if len(provider.calls) >= 6 and params["offset"] == 2:
            raise httpx.ReadTimeout("unavailable")
        return provider.get(url, params)

    source = MatchListings(fetch)
    with ThreadPoolExecutor(max_workers=3) as pool:
        responses = list(pool.map(source.get, ["today", "live", "tomorrow"]))
    assert len(provider.calls) == 5
    provider.now += timedelta(seconds=61)
    provider.pages["currentMatches"][0]["id"] = "partial"
    live = source.get("live")
    assert live["stale"] and ids(live) == ids(responses[1]) == ["old", "live"]


def test_unknown_total_until_empty_and_last_successful_hit(provider):
    from app.services.cricket_listings import MatchListings

    def fetch(url, params):
        page = provider.get(url, params)
        page["info"].pop("totalRows")
        return page

    provider.limit = settings.CRICKET_QUOTA_RESERVE + 7
    source = MatchListings(fetch)
    assert ids(source.get("today")) == ["today", "live", "done"]
    assert provider.calls[-1] == ("matches", 5)
    provider.now += timedelta(seconds=61)
    response = source.get("live")
    assert response["stale"] and ids(response) == ["old", "live"]
    assert len(provider.calls) == 7


def test_full_archive_beyond_worker_page_cap_and_genuine_empty(provider):
    from app.services.cricket_listings import MatchListings

    provider.pages["matches"] = [fixture(str(i), "2026-12-31T03:00:00") for i in range(31)]
    provider.pages["currentMatches"] = []
    source = MatchListings(provider.get)
    assert source.get("today")["total"] == 31
    assert ("matches", 30) in provider.calls
    assert source.get("live") == {"matches": [], "total": 0, "stale": False, "error": None}
