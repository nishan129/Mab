"""CricketData sync against local Postgres with the provider HTTP boundary simulated."""
import logging
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import select, text

from app.config import settings
from app.models.cricket import CricketMatch
from app.services import cricket_live_mixin, cricket_service
from app.services.cricket_service import CricketService


def game(key, **fields):
    return {
        "id": key, "dateTimeGMT": "2026-12-15T09:00:00", "matchStarted": True,
        "matchEnded": False, "matchType": "t20", "teams": ["India", "Australia"],
        "teamInfo": [{"name": "India", "shortname": "IND"}, {"name": "Australia", "shortname": "AUS"}],
        "status": "India batting", **fields,
    }


def page(items, *, offset=0, total=None, used=1, limit=100000):
    return {"status": "success", "data": items, "info": {
        "offsetRows": offset, "totalRows": len(items) if total is None else total,
        "hitsToday": used, "hitsLimit": limit, "credits": 0,
    }}


@pytest.fixture
def feed(monkeypatch, db_session):
    class Clock(datetime):
        instant = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)

        @classmethod
        def now(cls, tz=None):
            return cls.instant.astimezone(tz) if tz else cls.instant.replace(tzinfo=None)

        @classmethod
        def utcnow(cls):
            return cls.now()

    class Feed:
        calls = []
        pages = {}
        details = {}
        scoreboard = []

        def get(self, url, params):
            endpoint = url.rsplit("/", 1)[-1]
            key = params.get("offset", params.get("id"))
            self.calls.append((endpoint, key))
            if endpoint == "cricScore":
                return page(self.scoreboard, used=len(self.calls), limit=100)
            if endpoint == "currentMatches":
                result = self.pages[key]
            else:
                assert endpoint == "match_info"
                result = self.details.get(key, {"status": "failure", "reason": "unavailable"})
            if isinstance(result, Exception):
                raise result
            return result

        def run(self, seconds=0):
            Clock.instant += timedelta(seconds=seconds)
            db_session.expire_all()
            return CricketService.sync_live_matches(db_session)

    fake = Feed()
    monkeypatch.setattr(settings, "CRICKET_LOW_QUOTA_MODE", False)
    monkeypatch.setattr(settings, "CRICKET_API_KEY", "local-fixture-only")
    monkeypatch.setattr(settings, "CRICKET_SYNC_INTERVAL_SECONDS", 1800)
    monkeypatch.setattr(settings, "CRICKET_LIVE_SYNC_INTERVAL_SECONDS", 15)
    monkeypatch.setattr(settings, "CRICKET_MAX_DETAIL_LOOKUPS", 5)
    monkeypatch.setattr(settings, "CRICKET_MAX_DISCOVERY_PAGES", 10)
    monkeypatch.setattr(settings, "CRICKET_QUOTA_RESERVE", 50)
    monkeypatch.setattr(cricket_service, "datetime", Clock)
    monkeypatch.setattr(cricket_live_mixin, "datetime", Clock)
    monkeypatch.setattr(CricketService, "_provider_get", staticmethod(fake.get))
    return fake


def test_all_pages_consumed_once_and_quota_logged(feed, db_session, caplog):
    caplog.set_level(logging.INFO, logger="cricket_service")
    feed.pages = {0: page([game(str(i)) for i in range(25)], total=26),
                  25: page([game("last")], offset=25, total=26, used=2)}
    result = feed.run()
    assert feed.calls == [("currentMatches", 0), ("currentMatches", 25)]
    assert result["feedComplete"] and result["syncedCount"] == 26
    assert db_session.get(CricketMatch, "cric_api_last").is_live
    assert result["providerInfo"]["hitsToday"] == 2
    assert all(field in caplog.text for field in ("hitsToday=2", "hitsLimit=100000", "credits=0"))
    assert "local-fixture-only" not in caplog.text


def test_missing_team_info_uses_names_and_preserves_selection_codes(feed, db_session):
    feed.pages[0] = page([game("new", teamInfo=None), game("existing")])
    feed.run()
    match = db_session.get(CricketMatch, "cric_api_new")
    assert match and (match.home_name, match.away_name) == ("India", "Australia")
    codes = match.home_code, match.away_code
    feed.pages[0] = page([game("new"), game("existing", teamInfo=[], matchEnded=True, matchWinner="India")])
    feed.run(1801)
    db_session.refresh(match)
    assert (match.home_code, match.away_code) == codes
    existing = db_session.get(CricketMatch, "cric_api_existing")
    assert existing.home_code == existing.match_winner == "IND"


def test_only_repeated_complete_misses_mark_stale_and_reappearance_resets(feed, db_session):
    feed.pages[0] = page([game("live")])
    feed.run()
    feed.pages[0] = page([])
    feed.run(1801)
    row = db_session.get(CricketMatch, "cric_api_live")
    assert row.category == "LIVE" and row.status_text == "India batting"
    feed.pages[0] = page([game("live")])
    feed.run(1801)
    feed.pages[0] = page([])
    feed.run(1801)
    assert row.category == "LIVE"
    feed.run(1801)
    assert row.category == "STALE" and row.is_live and not row.is_completed
    assert row.match_winner is None and row.status_text == "India batting"
    assert CricketService.get_matches(db_session, "LIVE")[0]["id"] == row.id


@pytest.mark.parametrize("fault", ["timeout", "duplicate", "bad_offset", "no_total", "unusable_team"])
def test_partial_feed_never_counts_a_miss(feed, db_session, caplog, fault):
    feed.pages[0] = page([game("live")])
    feed.run()
    feed.pages = {0: page([game("first")], total=2), 1: {
        "timeout": httpx.ReadTimeout("redact local-fixture-only"),
        "duplicate": page([game("first")], offset=1, total=2),
        "bad_offset": page([game("other")], offset=0, total=2),
        "no_total": {"status": "success", "data": [game("other")]},
        "unusable_team": page([game("broken", teamInfo=None, teams=[])], offset=1, total=2),
    }[fault]}
    for _ in range(2):
        result = feed.run(1801)
        assert db_session.get(CricketMatch, "cric_api_live").category == "LIVE"
        assert result["feedComplete"] is False
        assert db_session.get(CricketMatch, "cric_api_first") is not None
    assert "local-fixture-only" not in caplog.text
    assert "incomplete" in caplog.text.lower()


def test_live_refresh_does_not_fetch_fixture_pages_or_miss_other_matches(feed, db_session):
    feed.pages[0] = page([game("live"), game("later", matchStarted=False, dateTimeGMT="2026-12-16T09:00:00")])
    feed.run()
    feed.details["live"] = {"status": "success", "data": game(
        "live", score=[{"inning": "India Inning 1", "r": 121, "w": 3, "o": 16}])}
    result = feed.run(16)
    assert feed.calls == [("currentMatches", 0), ("match_info", "live")]
    assert result["matches"][0]["home"]["score"] == "121/3 (16 ov)"
    assert db_session.get(CricketMatch, "cric_api_live").home_score == "121/3 (16 ov)"
    assert db_session.get(CricketMatch, "cric_api_later").category == "UPCOMING"


def test_exchange_live_batch_keeps_prices_fresh_until_quota_backoff(feed, db_session, monkeypatch):
    from decimal import Decimal
    from app.services import cricket_exchange_service as exchange

    monkeypatch.setattr(settings, "EXCHANGE_BETTING_ENABLED", True)
    monkeypatch.setattr(settings, "CRICKET_MATCH_ODDS", {
        team: (Decimal("1.90"), Decimal("2.00")) for team in ("IND", "AUS")
    })
    monkeypatch.setattr(exchange, "now", lambda: cricket_live_mixin.datetime.now(timezone.utc))
    fixtures = [game(str(i)) for i in range(15)]
    feed.pages[0] = page(fixtures, used=40, limit=100)
    assert feed.run()["nextSyncInSeconds"] == 15

    def status():
        return next(m["status"] for m in exchange.ensure_markets(db_session, "14")
                    if m["marketType"] == "MATCH_WINNER")

    for _ in range(5):
        tick = feed.run(15)
        assert tick["nextSyncInSeconds"] == 15 and tick["pagesFetched"] == 1
        assert tick["feedComplete"] is None
        assert status() == "OPEN"
    assert feed.calls == [("currentMatches", 0)] * 6
    feed.pages[0] = page(fixtures, used=50, limit=100)
    assert feed.run(15)["nextSyncInSeconds"] > 60
    assert feed.run(61)["fromCache"]
    assert status() == "SUSPENDED"


def test_small_plan_shared_scores_demand_expiry_and_idle(feed, db_session, monkeypatch):
    from decimal import Decimal
    from app.services import cricket_exchange_service as exchange, cricket_listings

    monkeypatch.setattr(settings, "CRICKET_LOW_QUOTA_MODE", True)
    monkeypatch.setattr(settings, "CRICKET_QUOTA_RESERVE", 5)
    monkeypatch.setattr(settings, "CRICKET_SCORE_POLL_SECONDS", 45)
    monkeypatch.setattr(settings, "EXCHANGE_BETTING_ENABLED", True)
    monkeypatch.setattr(settings, "CRICKET_MATCH_ODDS", {
        team: (Decimal("1.90"), Decimal("2.00")) for team in ("IND", "AUS")
    })
    clock = lambda: cricket_live_mixin.datetime.now(timezone.utc)
    monkeypatch.setattr(exchange, "now", clock)
    monkeypatch.setattr(cricket_listings, "now_utc", clock)
    feed.pages[0] = page([game("a"), game("b")], used=50, limit=100)
    feed.run()
    feed.run(600)
    assert len(feed.calls) == 1

    def status(key):
        return next(m["status"] for m in exchange.ensure_markets(db_session, key)
                    if m["marketType"] == "MATCH_WINNER")

    assert status("a") == "SUSPENDED"
    db_session.commit()
    feed.scoreboard = [dict(id=k, ms="live", status="India batting", t1="Australia [AUS]",
                            t2="India [IND]", t1s="", t2s="98/3 (12.1)") for k in ("a", "b")]
    assert feed.run(10)["nextSyncInSeconds"] == 45
    assert status("a") == status("b") == "OPEN"
    db_session.commit()
    assert feed.calls == [("currentMatches", 0), ("cricScore", None)]
    for tab in ("today", "live", "all"):
        rows = cricket_listings.stored_listings(db_session, tab)
        assert rows["total"] == 2 and not rows["stale"]
        assert rows["matches"][0]["home"]["score"].startswith("98/3")
        assert rows["matches"][0]["score"][0]["r"] == 98
    assert len(feed.calls) == 2
    feed.scoreboard[0]["ms"] = "unknown"
    feed.run(45)
    feed.run(16)
    assert status("a") == "SUSPENDED" and status("b") == "OPEN"
    assert cricket_listings.stored_listings(db_session, "live")["stale"]


def test_refresh_wakes_for_a_fixture_before_the_next_discovery(feed, db_session):
    feed.pages[0] = page([game("soon", dateTimeGMT="2026-12-15T09:20:00", matchStarted=False)])
    result = feed.run()
    # Enter the existing 15-minute live refresh window before the 30-minute discovery tick.
    assert result["nextSyncInSeconds"] == 300
    feed.details["soon"] = {"status": "success", "data": game("soon")}
    feed.run(300)
    assert feed.calls[-1] == ("match_info", "soon")
    assert db_session.get(CricketMatch, "cric_api_soon").is_live


def test_partial_discovery_does_not_label_yesterdays_unconfirmed_fixture_stale(feed, db_session):
    feed.pages[0] = {"status": "success", "data": [
        game("unconfirmed", dateTimeGMT="2026-12-14T16:00:00", matchStarted=False, status="Scheduled")]}
    result = feed.run()
    assert not result["feedComplete"]
    assert result["matches"][0]["category"] != "STALE"
    assert CricketService.get_matches(db_session)[0]["category"] != "STALE"


@pytest.mark.asyncio
async def test_development_cricket_clock_honors_sync_delay(monkeypatch, feed):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from app import main

    # Isolate the optional in-process cricket clock from unrelated startup tasks.
    monkeypatch.setattr(settings, "ENABLE_BACKGROUND_CLOCK", True)
    monkeypatch.setattr(settings, "TESTING", False)
    monkeypatch.setattr(settings, "LOTTERY_TICK_OWNER", "off")
    monkeypatch.setattr(main, "aviator_engine_mode", lambda: "off")
    monkeypatch.setattr(main, "verify_database_ready", lambda: None)
    monkeypatch.setattr(main.GameService, "ensure_internal_game_catalog", lambda session: None)
    monkeypatch.setattr(main, "ws_manager", AsyncMock())
    monkeypatch.setattr(main, "start_exchange_redis_fanout", AsyncMock())
    monkeypatch.setattr(main, "stop_exchange_redis_fanout", AsyncMock())
    feed.pages[0] = page([game("live")])
    delay = asyncio.get_running_loop().create_future()

    async def sleep(seconds):
        delay.set_result(seconds)
        await asyncio.Event().wait()

    monkeypatch.setattr(main, "asyncio", SimpleNamespace(
        sleep=sleep, to_thread=asyncio.to_thread, create_task=asyncio.create_task,
        CancelledError=asyncio.CancelledError))
    async with main.lifespan(main.app):
        assert await asyncio.wait_for(delay, timeout=10) == 15


def test_quota_stops_pages_and_result_calls_and_backs_off_across_sessions(feed, db_session):
    feed.pages[0] = page([game("unknown", matchEnded=True)], total=2, used=100, limit=100)
    result = feed.run()
    assert feed.calls == [("currentMatches", 0)]
    assert result["feedComplete"] is False and result["nextSyncInSeconds"] == 15 * 3600
    db_session.close()
    assert feed.run(3600)["fromCache"]
    assert len(feed.calls) == 1
    feed.pages[0] = page([game("tomorrow")])
    assert feed.run(14 * 3600)["feedComplete"]
    assert len(feed.calls) == 2


@pytest.mark.parametrize("status", ["quota", "429"])
def test_provider_quota_error_uses_cache_and_observes_backoff(feed, db_session, caplog, status):
    feed.pages[0] = page([game("live")])
    feed.run()
    feed.pages[0] = {"status": "failure", "reason": "Daily hits limit reached local-fixture-only"}
    if status == "429":
        feed.pages[0] = httpx.HTTPStatusError("local-fixture-only", request=httpx.Request("GET", "http://localhost"),
                                            response=httpx.Response(429, headers={"Retry-After": "600"}))
    result = feed.run(1801)
    assert result["fromCache"] and not result["feedComplete"]
    assert result["nextSyncInSeconds"] == (600 if status == "429" else 15 * 3600 - 1801)
    assert feed.run(300)["fromCache"] and len(feed.calls) == 2
    assert db_session.scalar(select(CricketMatch)).category == "LIVE"
    assert "quota" in caplog.text.lower() and "local-fixture-only" not in caplog.text


def test_http_request_log_never_exposes_provider_key(monkeypatch, db_session, caplog):
    caplog.set_level(logging.INFO)
    monkeypatch.setattr(settings, "CRICKET_API_KEY", "local-fixture-only")
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=page([])))
    with httpx.Client(transport=transport, trust_env=False) as local_client:
        monkeypatch.setattr(cricket_live_mixin, "_HTTP", local_client)
        CricketService.sync_live_matches(db_session)
    assert "hitsToday=1" in caplog.text
    assert "local-fixture-only" not in caplog.text


def test_quota_reserve_stops_followup_even_when_page_reports_cached_usage(feed, monkeypatch):
    monkeypatch.setattr(settings, "CRICKET_QUOTA_RESERVE", 10)
    feed.pages = {i: page([game(str(i))], offset=i, total=3, used=89, limit=100) for i in range(3)}
    result = feed.run()
    assert feed.calls == [("currentMatches", 0), ("currentMatches", 1)]
    assert not result["feedComplete"] and result["nextSyncInSeconds"] == 15 * 3600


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
        migration.downgrade()
        assert connection.execute(text("SELECT * FROM cricket_matches")).one() == ("live", "LIVE")
        assert connection.execute(text("SELECT * FROM cricket_provider_sync_state")).one() == (1, datetime(2026, 12, 15))
