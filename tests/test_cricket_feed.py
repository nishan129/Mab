"""Cricket fetch schedule, quota, and persistence regressions."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.models.cricket import CricketMatch, CricketProviderSyncState
from app.services import cricket_exchange_service, cricket_listings, cricket_live_mixin, cricket_service
from app.services.cricket_feed import CRICAPI_CURRENT_MATCHES, CRICAPI_SCORE
from app.services.cricket_service import CricketService


@pytest.fixture
def feed_clock(monkeypatch):
    class Clock(datetime):
        instant = datetime(2026, 12, 27, 8, tzinfo=timezone.utc)

        @classmethod
        def now(cls, tz=None):
            return cls.instant.astimezone(tz) if tz else cls.instant.replace(tzinfo=None)

        @classmethod
        def utcnow(cls):
            return cls.instant.replace(tzinfo=None)

    monkeypatch.setattr(cricket_live_mixin, "datetime", Clock)
    monkeypatch.setattr(cricket_service, "datetime", Clock)
    monkeypatch.setattr(settings, "CRICKET_API_KEY", "fixture-key")
    monkeypatch.setattr(settings, "CRICKET_DAILY_HIT_LIMIT", 100)
    return Clock


def fixture(status="Scheduled"):
    return {
        "id": "fixture", "dateTimeGMT": "2026-12-27T10:00:00Z", "status": status,
        "teams": ["India", "Australia"], "matchStarted": status != "Scheduled",
        "matchEnded": False,
    }


def test_persisted_interval_and_pagination_update_same_match(db_session, monkeypatch, feed_clock):
    calls = []
    db_session.add(CricketProviderSyncState(id=1, last_sync_at=feed_clock.utcnow(), hits_today=1))
    db_session.commit()

    def get(url, params):
        assert url == CRICAPI_CURRENT_MATCHES
        offset = params["offset"]
        calls.append(offset)
        return {
            "status": "success", "info": {"offsetRows": offset, "totalRows": 2},
            "data": [fixture("Live" if offset else "Scheduled")],
        }

    monkeypatch.setattr(CricketService, "_provider_get", staticmethod(get))
    assert settings.cricket_fetch_interval_seconds == 864
    assert CricketService.sync_live_matches(db_session)["updatedCount"] == 1
    feed_clock.instant += timedelta(seconds=863)
    with Session(db_session.bind) as another_worker:
        assert CricketService.sync_live_matches(another_worker)["fromCache"]
    assert calls == [0]

    feed_clock.instant += timedelta(seconds=1)
    # Resume the next detailed fixture slot after the intervening scoreboard and archive calls.
    state = db_session.get(CricketProviderSyncState, 1)
    state.hits_today = 5
    db_session.commit()
    assert CricketService.sync_live_matches(db_session)["updatedCount"] == 1
    assert calls == [0, 1]
    assert db_session.scalar(select(func.count(CricketMatch.id))) == 1
    assert db_session.get(CricketMatch, "cric_api_fixture").status_text == "Live"
    state = db_session.get(CricketProviderSyncState, 1)
    assert state.current_offset == 0 and state.hits_today == 6


def test_scoreboard_populates_missing_live_and_ist_date_tabs(db_session, monkeypatch, feed_clock):
    monkeypatch.setattr(cricket_listings, "now_utc", lambda: feed_clock.instant)
    monkeypatch.setattr(cricket_exchange_service, "now", lambda: feed_clock.instant)
    monkeypatch.setattr(settings, "CRICKET_MATCH_ODDS", {
        code: (Decimal("1.90"), Decimal("2.00")) for code in ("IND", "AUS")
    })
    calls = []

    def get(url, _params):
        calls.append(url)
        return {"status": "success", "data": [
            {"id": item_id, "ms": lifecycle, "dateTimeGMT": start, "t1": "India [IND]",
             "t2": "Australia [AUS]", "t1s": score, "status": "Preview" if lifecycle == "fixture" else "Live"}
            for item_id, lifecycle, start, score in (
                ("live", "live", "2026-12-27T07:30:00", "50/2 (8)"),
                ("today", "fixture", "2026-12-27T18:29:59", ""),
                ("tomorrow", "fixture", "2026-12-27T18:30:00", ""),
            )
        ]}

    monkeypatch.setattr(CricketService, "_provider_get", staticmethod(get))
    assert CricketService.sync_live_matches(db_session)["scoreboardUpdated"]
    live = cricket_listings.stored_listings(db_session, "live")["matches"]
    assert [row["id"] for row in live] == ["live"]
    assert live[0]["home"]["score"] == "50/2 (8 ov)"
    assert not live[0].get("fixtureOnly")
    assert {row["id"] for row in cricket_listings.stored_listings(db_session, "today")["matches"]} == {"live", "today"}
    assert [row["id"] for row in cricket_listings.stored_listings(db_session, "tomorrow")["matches"]] == ["tomorrow"]
    assert calls == [CRICAPI_SCORE]
    assert db_session.get(CricketProviderSyncState, 1).hits_today == 1
    markets = cricket_exchange_service.ensure_markets(db_session, "today")
    assert {m["marketType"] for m in markets if m["status"] == "OPEN"} == {"TOSS"}
    markets = cricket_exchange_service.ensure_markets(db_session, "live")
    assert {m["marketType"] for m in markets if m["status"] == "OPEN"} == {"MATCH_WINNER"}
    assert all(m["selections"] for m in markets if m["status"] == "OPEN")
    feed_clock.instant += timedelta(hours=1)
    markets = cricket_exchange_service.ensure_markets(db_session, "live")
    assert not any(m["status"] == "OPEN" for m in markets)


def test_workers_share_one_atomic_fetch_reservation(db_session, feed_clock):
    bind = db_session.bind

    def claim():
        with Session(bind) as db:
            slot, _ = CricketService._claim_sync_slot(db)
            return slot is not None

    with ThreadPoolExecutor(max_workers=4) as workers:
        assert sum(workers.map(lambda _: claim(), range(4))) == 1
    assert db_session.get(CricketProviderSyncState, 1).hits_today == 1


def test_daily_cap_and_utc_reset(db_session, monkeypatch, feed_clock):
    monkeypatch.setattr(settings, "CRICKET_DAILY_HIT_LIMIT", 2000)
    assert settings.cricket_fetch_interval_seconds == pytest.approx(43.2)
    db_session.add(CricketProviderSyncState(id=1, last_sync_at=feed_clock.utcnow(),
                                           hits_today=2000, hits_limit=2000))
    db_session.commit()
    assert CricketService._claim_sync_slot(db_session) == (None, 16 * 3600)
    feed_clock.instant += timedelta(hours=16)
    assert CricketService._claim_sync_slot(db_session)[0] is not None
    assert db_session.get(CricketProviderSyncState, 1).hits_today == 1


def test_quota_cooldown_survives_restart_and_keeps_saved_fixture(db_session, monkeypatch, feed_clock):
    def get(url, params):
        request = httpx.Request("GET", url, params=params)
        response = httpx.Response(429, request=request, headers={"Retry-After": "1200"})
        response.raise_for_status()

    existing = CricketMatch(**CricketService._map_provider_match(fixture()))
    db_session.add(existing)
    db_session.commit()
    monkeypatch.setattr(CricketService, "_provider_get", staticmethod(get))
    outcome = CricketService.sync_live_matches(db_session)
    assert outcome["nextSyncInSeconds"] == 1200
    assert db_session.get(CricketMatch, existing.id).status_text == "Scheduled"
    feed_clock.instant += timedelta(seconds=1000)
    with Session(db_session.bind) as another_worker:
        assert CricketService.sync_live_matches(another_worker)["nextSyncInSeconds"] == 200
    assert db_session.get(CricketProviderSyncState, 1).hits_today == 1


def test_feed_migration_roundtrip_preserves_existing_rows(db_session):
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(Config("alembic.ini"))
    migration = script.get_revision("d943b2a801fc").module
    connection = db_session.connection()
    # Exercise the real Alembic operations on isolated, session-local tables only.
    connection.execute(text("SET LOCAL search_path TO pg_temp"))
    connection.execute(text("CREATE TEMP TABLE cricket_matches (id text PRIMARY KEY, category text) ON COMMIT DROP"))
    connection.execute(text("CREATE TEMP TABLE cricket_provider_sync_state (id int PRIMARY KEY, last_sync_at timestamp) ON COMMIT DROP"))
    connection.execute(text("INSERT INTO cricket_matches VALUES ('live','LIVE')"))
    connection.execute(text("INSERT INTO cricket_provider_sync_state VALUES (1, '2026-12-15')"))
    with Operations.context(MigrationContext.configure(connection)):
        migration.upgrade()
        assert connection.execute(text("SELECT * FROM cricket_matches")).one() == ("live", "LIVE", 0)
        assert connection.execute(text("SELECT * FROM cricket_provider_sync_state")).one() == (
            1, datetime(2026, 12, 15), None, None, None, None)
        worker_schedule = script.get_revision("ea71ec9a5d40").module
        worker_schedule.upgrade()
        assert connection.execute(text(
            "SELECT current_offset, archive_offset, last_error FROM cricket_provider_sync_state"
        )).one() == (0, 0, None)
        worker_schedule.downgrade()
        migration.downgrade()
        assert connection.execute(text("SELECT * FROM cricket_matches")).one() == ("live", "LIVE")
        assert connection.execute(text("SELECT * FROM cricket_provider_sync_state")).one() == (1, datetime(2026, 12, 15))
