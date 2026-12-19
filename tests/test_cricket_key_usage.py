"""Test numbered keys with synthetic credentials and a temporary Postgres table."""
from datetime import datetime, timezone

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.config import Settings, settings
from app.core.exceptions import AppException
from app.database import engine
from app.services.cricket_feed import CricketFeed
from app.services.cricket_key_usage import KeyBudget


@pytest.fixture
def connection():
    url = make_url(settings.DATABASE_URL.get_secret_value())
    assert url.host in ("localhost", "127.0.0.1") and url.database == "sat_test" and not url.query
    with engine.connect() as conn, conn.begin():
        conn.execute(text("""
            CREATE TEMP TABLE cricket_key_usage (
                day date, fingerprint varchar(64), hits int, ceiling int,
                PRIMARY KEY (day, fingerprint)
            ) ON COMMIT DROP
        """))
        yield conn


def new_feed(conn, keys, get):
    return CricketFeed(get, datetime.now(timezone.utc).replace(tzinfo=None), None, None,
                       budget=KeyBudget(conn, keys))


def test_numbered_keys_require_authorization_and_deduplicate():
    config = Settings(_env_file=None, SECRET_KEY="test-local", DATABASE_URL=settings.DATABASE_URL,
                      CRICKET_API_KEY="",
                      **{f"CRICKET_API_KEY{i}": "" for i in range(1, 11)})
    from pydantic import SecretStr
    config.CRICKET_API_KEY1 = SecretStr("alpha")
    config.CRICKET_API_KEY3 = SecretStr("alpha")
    config.CRICKET_API_KEY10 = SecretStr("last")
    assert config.cricket_worker_keys() == ("alpha",)
    config.CRICKET_API_KEY = "existing"
    assert config.cricket_worker_keys() == ()
    config.CRICKET_KEY_POOL_AUTHORIZED = True
    assert config.cricket_worker_keys() == ("alpha", "last")
    assert "alpha" not in repr(config)


def test_all_ten_keys_stop_at_1000_across_worker_restarts(connection):
    keys = [f"mock-secret-{i}" for i in range(10)]
    calls = []

    def provider(url, params):
        calls.append(params["apikey"])
        return {"status": "success", "data": []}

    for i in range(1000):
        if i % 33 == 0:
            feed = new_feed(connection, keys, provider)
        feed.scoreboard()
    assert calls == [k for k in keys for _ in range(100)]
    assert feed.blocked
    with pytest.raises(AppException):
        new_feed(connection, keys, provider).scoreboard()
    assert len(calls) == 1000
    rows = connection.execute(text("SELECT fingerprint,hits FROM cricket_key_usage")).all()
    assert len(rows) == 10 and all(n == 100 and f not in keys for f, n in rows)


def test_daily_limit_retries_exact_page_and_respects_provider_counts(connection):
    calls = []

    def provider(url, params):
        calls.append((params["apikey"], params["offset"]))
        if len(calls) == 1:
            return {"status": "failure", "reason": "Daily hits limit reached"}
        return {"status": "success", "info": {"hitsToday": 99, "hitsLimit": 100}}

    feed = new_feed(connection, ["first", "second", "third"], provider)
    feed._request("mock", offset=25)
    feed._request("mock", offset=50)
    feed._request("mock", offset=75)
    assert calls == [("first", 25), ("second", 25), ("second", 50), ("third", 75)]


def test_crash_before_response_and_429_do_not_reuse_or_fail_over(connection):
    keys = ["first", "second"]
    KeyBudget(connection, keys).reserve()
    calls = []

    def provider(url, params):
        calls.append(params["apikey"])
        raise httpx.HTTPStatusError("rate limit", request=httpx.Request("GET", "http://localhost"),
                                    response=httpx.Response(429, headers={"Retry-After": "90"}))

    feed = new_feed(connection, keys, provider)
    with pytest.raises(AppException):
        feed.scoreboard()
    assert calls == ["first"] and feed.blocked and feed.used == 2
    assert (feed.retry_at - feed.now).total_seconds() == 90
    assert connection.scalar(text("SELECT sum(hits) FROM cricket_key_usage")) == 2


def test_worker_sync_uses_numbered_keys_across_pages_and_handles_reset(connection, monkeypatch):
    from pydantic import SecretStr
    from sqlalchemy.orm import Session
    from app.services.cricket_service import CricketService

    for table in ("cricket_provider_sync_state", "cricket_matches"):
        connection.execute(text(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING ALL) ON COMMIT DROP"))
    monkeypatch.setattr(settings, "CRICKET_API_KEY", "")
    monkeypatch.setattr(settings, "CRICKET_KEY_POOL_AUTHORIZED", True)
    monkeypatch.setattr(settings, "CRICKET_LOW_QUOTA_MODE", True)
    monkeypatch.setattr(settings, "CRICKET_API_KEY1", SecretStr("test-first"))
    monkeypatch.setattr(settings, "CRICKET_API_KEY2", SecretStr("test-second"))
    calls = []

    def provider(url, params):
        calls.append((params["apikey"], params["offset"]))
        return dict(status="success", data=[dict(id=str(len(calls)), teams=["A", "B"],
                    matchStarted=False, matchEnded=False)], info=dict(
                    totalRows=2, offsetRows=params["offset"], hitsToday=100, hitsLimit=100))

    monkeypatch.setattr(CricketService, "_provider_get", staticmethod(provider))
    with Session(connection, join_transaction_mode="create_savepoint") as db:
        result = CricketService.sync_live_matches(db)
        assert result["pagesFetched"] == 2
    assert calls == [("test-first", 0), ("test-second", 1)]
    connection.execute(text("UPDATE cricket_key_usage SET day=day-1"))
    budget = KeyBudget(connection, settings.cricket_worker_keys())
    assert budget.reserve()[2] == "test-first" and budget.used == 1
