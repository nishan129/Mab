from __future__ import annotations

import importlib.util
import os
import threading
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Column, Integer, MetaData, String, create_engine, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.models.outbox import OutboxEvent
from app.models.lottery import LotteryBet, LotteryPeriod
from app.models.user import User
from app.repositories.outbox import add_outbox_event
from app.services.lottery_service import LotteryService
from app.workers import outbox_relay


def make_db():
    engine = create_engine("sqlite:///:memory:")
    OutboxEvent.__table__.create(engine)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)


class FakeRedis:
    def __init__(self, *, fail=False, block=None):
        self.calls = []
        self.fail = fail
        self.block = block

    def publish(self, channel, message):
        if self.block:
            self.block[0].set()
            self.block[1].wait(timeout=5)
        if self.fail:
            raise ConnectionError("redis unavailable")
        self.calls.append((channel, message))
        return 1


def add_event(factory, key="test-event", *, created_at=None):
    with factory() as session:
        row = add_outbox_event(session, aggregate_type="test", aggregate_id="1",
            event_type="TEST", payload={"code": "TEST_EVENT", "data": {"id": 1}},
            dedup_key=key, available_at=created_at)
        if created_at is not None:
            row.created_at = created_at
        session.commit()
        return row.event_id


def test_repository_event_rolls_back_with_caller_transaction():
    engine, factory = make_db()
    domain = MetaData()
    from sqlalchemy import Table
    domain_table = Table("domain_rows", domain, Column("id", Integer, primary_key=True),
                         Column("value", String, nullable=False))
    domain.create_all(engine)
    with factory() as session:
        session.execute(domain_table.insert().values(id=1, value="domain"))
        add_outbox_event(session, aggregate_type="test", aggregate_id="1", event_type="TEST",
                         payload={"code": "TEST"}, dedup_key="same-transaction")
        session.rollback()
    with factory() as session:
        assert session.execute(select(domain_table)).all() == []
        assert session.execute(select(OutboxEvent)).scalars().all() == []
    engine.dispose()


def test_dedup_key_rejects_duplicate_producer_rows():
    engine, factory = make_db()
    add_event(factory, "same-dedup-key")
    with factory() as session:
        add_outbox_event(session, aggregate_type="test", aggregate_id="1", event_type="TEST",
                         payload={"code": "TEST"}, dedup_key="same-dedup-key")
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
    engine.dispose()


def test_migration_upgrade_and_downgrade_are_additive():
    migration_path = Path(__file__).parents[1] / "alembic" / "versions" / "2a_outbox_events.py"
    spec = importlib.util.spec_from_file_location("outbox_migration", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE existing_domain (id INTEGER PRIMARY KEY)"))
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
        assert "outbox_events" in inspect(connection).get_table_names()
        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        assert "outbox_events" not in inspect(connection).get_table_names()
        assert "existing_domain" in inspect(connection).get_table_names()
    engine.dispose()


def test_successful_publish_is_marked_sent_and_duplicate_poll_does_not_resend():
    engine, factory = make_db()
    add_event(factory)
    redis = FakeRedis()
    assert outbox_relay.publish_one(factory, redis) == "sent"
    assert outbox_relay.publish_one(factory, redis) == "idle"
    assert len(redis.calls) == 1
    envelope = __import__("json").loads(redis.calls[0][1])
    assert envelope["message"]["eventId"]
    with factory() as session:
        row = session.execute(select(OutboxEvent)).scalar_one()
        assert row.status == "sent"
        assert row.attempts == 1
    engine.dispose()


def test_outbox_event_switches_are_independent(monkeypatch):
    from app.config import settings
    from app.repositories.outbox import producer_enabled

    monkeypatch.setattr(settings, "OUTBOX_ENABLED", True)
    monkeypatch.setattr(settings, "OUTBOX_LOTTERY_SETTLEMENT_ENABLED", None)
    monkeypatch.setattr(settings, "OUTBOX_CRICKET_SETTLEMENT_ENABLED", False)
    monkeypatch.setattr(settings, "OUTBOX_WALLET_STATUS_ENABLED", False)
    assert producer_enabled("LOTTERY_RESULT") is True
    assert producer_enabled("CRICKET_SETTLEMENT") is False
    assert producer_enabled("WALLET_STATUS") is False
    monkeypatch.setattr(settings, "OUTBOX_LOTTERY_SETTLEMENT_ENABLED", False)
    monkeypatch.setattr(settings, "OUTBOX_CRICKET_SETTLEMENT_ENABLED", True)
    assert producer_enabled("LOTTERY_RESULT") is False
    assert producer_enabled("CRICKET_SETTLEMENT") is True


def test_lottery_settlement_is_single_flagged_outbox_producer(monkeypatch):
    from app.config import settings

    engine = create_engine("sqlite:///:memory:")
    User.__table__.create(engine)
    LotteryPeriod.__table__.create(engine)
    LotteryBet.__table__.create(engine)
    OutboxEvent.__table__.create(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    now = datetime.utcnow()
    with factory() as session:
        period = LotteryPeriod(
            game_type="wingo_30s", issue_number="phase2a-test", status="OPEN",
            start_time=now - timedelta(seconds=60), end_time=now - timedelta(seconds=1),
            server_seed="1" * 64, seed_commitment="test-commitment",
        )
        session.add(period)
        session.commit()
        monkeypatch.setattr(settings, "OUTBOX_ENABLED", True)
        result = LotteryService._settle_period(session, period)
        rows = session.execute(select(OutboxEvent)).scalars().all()
        assert result["_result_via_outbox"] is True
        assert len(rows) == 1
        assert rows[0].event_type == "LOTTERY_RESULT"
        assert rows[0].payload["code"] == "LOTTERY_RESULT"
        assert rows[0].payload["data"]["issueNumber"] == "phase2a-test"
        assert session.get(LotteryPeriod, period.id).status == "SETTLED"
    engine.dispose()


def test_crash_after_publish_before_commit_retries_at_least_once():
    engine, factory = make_db()
    add_event(factory)

    class FailOnceSession(Session):
        fail_next_commit = False

        def commit(self):
            if self.fail_next_commit:
                self.fail_next_commit = False
                raise RuntimeError("simulated process crash before commit")
            return super().commit()

    crashing_factory = sessionmaker(bind=engine, class_=FailOnceSession, expire_on_commit=False)
    redis = FakeRedis()
    FailOnceSession.fail_next_commit = True
    with pytest.raises(RuntimeError, match="simulated process crash"):
        outbox_relay.publish_one(crashing_factory, redis)
    with factory() as session:
        assert session.execute(select(OutboxEvent.status)).scalar_one() == "pending"
    assert outbox_relay.publish_one(factory, redis) == "sent"
    assert len(redis.calls) == 2  # expected at-least-once duplicate after uncertain commit
    engine.dispose()


def test_poison_event_is_quarantined_and_does_not_block_later_rows():
    engine, factory = make_db()
    start = datetime.utcnow()
    poison_id = add_event(factory, "poison", created_at=start)
    good_available = start + timedelta(days=1)
    good_id = add_event(factory, "good", created_at=good_available)
    redis = FakeRedis(fail=True)
    now = start
    for _ in range(outbox_relay.MAX_ATTEMPTS):
        outcome = outbox_relay.publish_one(factory, redis, now=now)
        with factory() as session:
            poison = session.get(OutboxEvent, poison_id)
            now = poison.available_at
        assert outcome == ("failed" if _ == outbox_relay.MAX_ATTEMPTS - 1 else "retry")
    with factory() as session:
        assert session.get(OutboxEvent, poison_id).status == "failed"
        assert session.get(OutboxEvent, good_id).status == "pending"
    good_redis = FakeRedis()
    assert outbox_relay.publish_one(factory, good_redis, now=good_available) == "sent"
    engine.dispose()


def test_backlog_age_and_failed_metrics():
    engine, factory = make_db()
    now = datetime.utcnow()
    add_event(factory, "pending-metric", created_at=now - timedelta(seconds=20))
    failed_id = add_event(factory, "failed-metric", created_at=now - timedelta(seconds=5))
    with factory() as session:
        session.get(OutboxEvent, failed_id).status = "failed"
        session.commit()
    metrics = outbox_relay.read_metrics(factory, now=now)
    assert metrics == {
        "outbox_backlog_size": 1.0,
        "outbox_oldest_pending_age_seconds": pytest.approx(20.0, abs=1.0),
        "outbox_failed_count": 1.0,
    }
    engine.dispose()


@pytest.mark.skipif(not __import__("os").getenv("OUTBOX_TEST_DATABASE_URL"),
                    reason="requires a dedicated disposable PostgreSQL database")
def test_two_postgres_relays_skip_locked_row():
    """Optional real-Postgres concurrency check; never point at shared/staging data."""
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url

    database_url = os.environ["OUTBOX_TEST_DATABASE_URL"]
    if not (make_url(database_url).database or "").lower().endswith("outbox_test"):
        pytest.fail("OUTBOX_TEST_DATABASE_URL database name must end with 'outbox_test' before destructive isolation")
    db_engine = create_engine(database_url)
    OutboxEvent.__table__.drop(db_engine, checkfirst=True)
    OutboxEvent.__table__.create(db_engine)
    pg_factory = sessionmaker(bind=db_engine, expire_on_commit=False)
    add_event(pg_factory, "concurrent")
    entered, release = threading.Event(), threading.Event()
    redis = FakeRedis(block=(entered, release))
    results = []
    first = threading.Thread(target=lambda: results.append(outbox_relay.publish_one(pg_factory, redis)))
    second = threading.Thread(target=lambda: results.append(outbox_relay.publish_one(pg_factory, redis)))
    first.start()
    assert entered.wait(timeout=5)
    second.start()
    second.join(timeout=5)
    release.set()
    first.join(timeout=5)
    assert sorted(results) == ["idle", "sent"]
    assert len(redis.calls) == 1
    OutboxEvent.__table__.drop(db_engine)
    db_engine.dispose()
