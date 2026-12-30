"""C1: provider ingestion and HTTP tabs across the IST day boundary."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.config import settings
from app.models.cricket import CricketMatch, CricketProviderSyncState
from app.services import cricket_live_mixin, cricket_service
from app.services.cricket_service import CricketService


@pytest.fixture
def clock(monkeypatch):
    class Clock(datetime):
        instant = datetime(2026, 12, 31, 18, 29, 59, tzinfo=timezone.utc)

        @classmethod
        def now(cls, tz=None):
            return cls.instant.astimezone(tz) if tz else cls.instant.replace(tzinfo=None)

        @classmethod
        def utcnow(cls):
            return cls.instant.replace(tzinfo=None)

    monkeypatch.setattr(cricket_service, "datetime", Clock)
    monkeypatch.setattr(cricket_live_mixin, "datetime", Clock)
    return Clock


def fixture(match_id, start, **state):
    return {
        "id": match_id, "dateTimeGMT": start, "matchType": "t20",
        "teamInfo": [{"name": "India", "shortname": "IND"}, {"name": "Australia", "shortname": "AUS"}],
        "matchStarted": False, "matchEnded": False, **state,
    }


def matches(client, category):
    response = client.get("/api/cricket/matches", params={"category": category})
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["total"] == len(data["matches"])
    return {item["id"]: item for item in data["matches"]}


def test_tomorrow_tab_excludes_fixtures_at_the_following_midnight(db_session, client, clock, monkeypatch):
    # Tomorrow in India is Jan 1. Timestamps in the provider's GMT field are UTC.
    items = [
        fixture("midnight", "2026-12-31T18:30:00"),
        fixture("noon", "2027-01-01T06:30:00Z"),
        fixture("late", "2027-01-01T18:29:00+00:00"),
        fixture("outside", "2027-01-01T18:30:00Z"),
        fixture("yesterday", "2026-12-29T18:30:00Z"),
        fixture("too-old", "2026-12-29T18:29:59Z"),
        fixture("long-live", "2026-12-26T00:00:00Z", matchStarted=True),
    ]
    monkeypatch.setattr(settings, "CRICKET_API_KEY", "local-fixture")
    monkeypatch.setattr(CricketService, "_provider_get", staticmethod(
        lambda url, params: {"status": "success", "data": items}))
    db_session.add(CricketProviderSyncState(id=1, last_sync_at=clock.utcnow(), hits_today=1))
    db_session.commit()
    result = CricketService.sync_live_matches(db_session)
    assert result["updatedCount"] == len(items)
    rows = {m.external_id: m for m in db_session.scalars(select(CricketMatch))}
    assert set(rows) == {item["id"] for item in items}
    assert [rows[name].scheduled_at for name in ("midnight", "noon", "late")] == [
        datetime(2026, 12, 31, 18, 30), datetime(2027, 1, 1, 6, 30), datetime(2027, 1, 1, 18, 29)]
    assert rows["midnight"].category == "UPCOMING"
    tomorrow = matches(client, "TOMORROW")
    assert set(tomorrow) == {"cric_api_midnight", "cric_api_noon", "cric_api_late"}
    # The worker broadcasts the changed match payloads returned by sync_live_matches.
    assert {m["id"] for m in result["matches"] if m["category"] == "TOMORROW"} == set(tomorrow)
    assert all(m["category"] == "TOMORROW" for m in tomorrow.values())
    assert tomorrow["cric_api_midnight"]["scheduledAt"] == "2026-12-31T18:30:00Z"
    assert tomorrow["cric_api_noon"]["startTime"] == "01 Jan 2027, 12:00 IST"
    assert not matches(client, "TODAY")
    assert set(matches(client, "LIVE")) == {"cric_api_long-live"}


def test_fixture_changes_tab_at_ist_midnight_without_sync(db_session, client, clock):
    mapped = CricketService._map_provider_match(fixture("rollover", "2027-01-01T12:00:00+05:30"))
    mapped["category"] = "TOMORROW"  # A row persisted by the previous sync implementation.
    match = CricketMatch(**mapped)
    db_session.add(match)
    db_session.commit()
    assert client.get(f"/api/cricket/match/{match.id}").json()["data"]["category"] == "TOMORROW"
    assert set(matches(client, "TOMORROW")) == {match.id}
    assert not matches(client, "TODAY")
    clock.instant += timedelta(seconds=1)
    detail = client.get(f"/api/cricket/match/{match.id}").json()["data"]
    assert detail["category"] == "TODAY"
    assert set(matches(client, "TODAY")) == {match.id}
    assert not matches(client, "TOMORROW")
    assert matches(client, "ALL")[match.id]["category"] == "TODAY"
    db_session.refresh(match)
    assert match.category == "TOMORROW" and match.scheduled_at == datetime(2027, 1, 1, 6, 30)


def test_live_and_completed_override_persisted_day_labels(db_session, client, clock):
    live = CricketMatch(**CricketService._map_provider_match(fixture("live", None, matchStarted=True)))
    live.category = "STALE"
    live.updated_at = datetime(2026, 1, 1)
    done = CricketMatch(**CricketService._map_provider_match(
        fixture("done", "2026-12-30T18:30:00Z", matchEnded=True)))
    done.category = "TODAY"
    db_session.add_all([live, done])
    db_session.commit()
    assert set(matches(client, "LIVE")) == {live.id}
    assert set(matches(client, "COMPLETED")) == {done.id}
    assert not matches(client, "TODAY")
    all_matches = matches(client, "ALL")
    assert all_matches[live.id]["category"] == "LIVE"
    assert "delayed" in all_matches[live.id]["statusText"]
    assert all_matches[done.id]["category"] == "COMPLETED"
