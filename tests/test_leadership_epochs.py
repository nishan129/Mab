from __future__ import annotations

import importlib.util
import os
import sys
import threading
from types import SimpleNamespace
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, event, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.models.leadership import LeadershipEpoch
from app.models.lottery import LotteryBet, LotteryPeriod
from app.models.user import User
from app.models.cricket import CricketMatch, CricketProviderSyncState
from app.services.lottery_service import LotteryService
from app.services.cricket_service import CricketService
from app.workers.leadership import (
    CRICKET_LOCK_ID,
    LOTTERY_LOCK_ID,
    LeadershipLease,
    StaleLeadershipEpochError,
    advisory_leadership,
)


def make_engine_and_session():
    engine = create_engine("sqlite:///:memory:")
    LeadershipEpoch.__table__.create(engine)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)


def leader_pair(engine, lock_id, role):
    with advisory_leadership(engine, lock_id, role=role) as first:
        assert first is not None
    with advisory_leadership(engine, lock_id, role=role) as successor:
        assert successor is not None
    return first, successor


def quiet_observers(monkeypatch):
    from app.workers import metrics

    monkeypatch.setattr(metrics, "increment_counter", lambda _name: 1.0)
    monkeypatch.setitem(sys.modules, "sentry_sdk", SimpleNamespace(capture_exception=lambda _error: None))


def test_epoch_increments_on_reacquisition_and_worker_restart(monkeypatch):
    quiet_observers(monkeypatch)
    engine, factory = make_engine_and_session()
    first, restarted = leader_pair(engine, LOTTERY_LOCK_ID, "lottery")
    assert restarted.epoch == first.epoch + 1
    assert restarted.holder_id != first.holder_id
    with factory() as session:
        row = session.get(LeadershipEpoch, "lottery")
        assert row.epoch == restarted.epoch
        assert row.holder_id == restarted.holder_id
    engine.dispose()


def test_leadership_change_counter_is_exposed_in_prometheus_metrics(monkeypatch):
    from app.workers import metrics

    monkeypatch.setattr(metrics, "_redis", False)
    metric_name = "leadership_epoch_changes_test_total"
    metrics.increment_counter(metric_name)
    metrics.increment_counter(metric_name)
    assert f"sat_{metric_name} 2.0" in metrics.prometheus_text()


def test_stale_worker_cannot_commit_lottery_settlement(monkeypatch):
    from app.config import settings

    quiet_observers(monkeypatch)
    monkeypatch.setattr(settings, "EPOCH_ENFORCEMENT_ENABLED", True)
    engine, factory = make_engine_and_session()
    User.__table__.create(engine)
    LotteryPeriod.__table__.create(engine)
    LotteryBet.__table__.create(engine)
    now = datetime.utcnow()
    with factory() as session:
        period = LotteryPeriod(
            game_type="wingo_30s", issue_number="stale-fence", status="OPEN",
            start_time=now - timedelta(seconds=60), end_time=now - timedelta(seconds=1),
            server_seed="1" * 64, seed_commitment="test-commitment",
        )
        session.add(period)
        session.commit()
        period_id = period.id
    stale, _current = leader_pair(engine, LOTTERY_LOCK_ID, "lottery")
    with factory() as session:
        period = session.get(LotteryPeriod, period_id)
        with pytest.raises(StaleLeadershipEpochError, match="Stale lottery leadership epoch"):
            LotteryService._settle_period(session, period, leadership=stale)
        assert session.get(LotteryPeriod, period_id).status == "OPEN"
    engine.dispose()


def test_flag_off_preserves_stale_lease_write_behavior(monkeypatch):
    from app.config import settings

    quiet_observers(monkeypatch)
    monkeypatch.setattr(settings, "EPOCH_ENFORCEMENT_ENABLED", False)
    monkeypatch.setattr(settings, "OUTBOX_ENABLED", False)
    engine, factory = make_engine_and_session()
    User.__table__.create(engine)
    LotteryPeriod.__table__.create(engine)
    LotteryBet.__table__.create(engine)
    now = datetime.utcnow()
    with factory() as session:
        period = LotteryPeriod(
            game_type="wingo_30s", issue_number="flag-off", status="OPEN",
            start_time=now - timedelta(seconds=60), end_time=now - timedelta(seconds=1),
            server_seed="2" * 64, seed_commitment="test-commitment",
        )
        session.add(period)
        session.commit()
        period_id = period.id
    stale, _current = leader_pair(engine, LOTTERY_LOCK_ID, "lottery")
    with factory() as session:
        result = LotteryService._settle_period(session, session.get(LotteryPeriod, period_id), leadership=stale)
        assert result is not None
        assert session.get(LotteryPeriod, period_id).status == "SETTLED"
    engine.dispose()


def test_stale_cricket_worker_cannot_commit_sync_or_settlement_writes(monkeypatch):
    from app.config import settings

    quiet_observers(monkeypatch)
    monkeypatch.setattr(settings, "EPOCH_ENFORCEMENT_ENABLED", True)
    monkeypatch.setattr(settings, "OUTBOX_ENABLED", False)
    engine, factory = make_engine_and_session()
    CricketMatch.__table__.create(engine)
    CricketProviderSyncState.__table__.create(engine)
    stale, _current = leader_pair(engine, CRICKET_LOCK_ID, "cricket")

    with factory() as session:
        with pytest.raises(StaleLeadershipEpochError, match="Stale cricket leadership epoch"):
            CricketService._claim_sync_slot(session, leadership=stale)
    with factory() as session:
        assert session.get(CricketProviderSyncState, 1) is None

    mapped = {
        "id": "cric_api_stale_test", "external_id": "external-stale-test", "category": "COMPLETED",
        "tournament": "Test", "match_type": "ODI", "stadium": "Test ground", "start_time": "test",
        "scheduled_at": datetime.utcnow(), "status_text": "Match completed", "live_summary": None,
        "home_code": "AAA", "home_name": "Alpha", "home_logo": "", "home_flag": "🏏",
        "home_score": "1/1", "away_code": "BBB", "away_name": "Beta", "away_logo": "",
        "away_flag": "🏏", "away_score": "0/0", "toss_winner": None, "match_winner": "AAA",
        "is_live": False, "is_completed": True, "fantasy_enabled": False,
    }
    with factory() as session:
        with pytest.raises(StaleLeadershipEpochError, match="Stale cricket leadership epoch"):
            CricketService._apply_mapped(session, mapped, datetime.utcnow(), {}, leadership=stale)
    with factory() as session:
        assert session.get(CricketMatch, mapped["id"]) is None
    engine.dispose()


def test_leadership_epoch_migration_is_additive_on_disposable_sqlite():
    path = Path(__file__).parents[1] / "alembic" / "versions" / "2b_leadership_epochs.py"
    spec = importlib.util.spec_from_file_location("leadership_epoch_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE existing_domain (id INTEGER PRIMARY KEY)"))
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
        assert "leadership_epochs" in inspect(connection).get_table_names()
        seeded = connection.execute(text("SELECT role, epoch, holder_id FROM leadership_epochs ORDER BY role")).all()
        assert seeded == [("cricket", 0, None), ("lottery", 0, None)]
        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        assert "leadership_epochs" not in inspect(connection).get_table_names()
        assert "existing_domain" in inspect(connection).get_table_names()
    engine.dispose()


@pytest.mark.skipif(not os.getenv("OUTBOX_TEST_DATABASE_URL"),
                    reason="requires a dedicated disposable PostgreSQL database")
def test_api_and_worker_lottery_settlement_serialize_without_double_settlement(monkeypatch):
    """Postgres row-lock integration check using a temporary schema in a disposable DB."""
    from app.config import settings

    quiet_observers(monkeypatch)
    monkeypatch.setattr(settings, "EPOCH_ENFORCEMENT_ENABLED", True)
    monkeypatch.setattr(settings, "OUTBOX_ENABLED", False)
    database_url = os.environ["OUTBOX_TEST_DATABASE_URL"]
    if not (make_url(database_url).database or "").lower().endswith("outbox_test"):
        pytest.fail("OUTBOX_TEST_DATABASE_URL database name must end with 'outbox_test'")
    engine = create_engine(database_url, pool_size=6)
    schema = "phase2b_" + uuid.uuid4().hex
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))

    @event.listens_for(engine, "connect")
    def _set_search_path(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute(f'SET search_path TO "{schema}"')
        cursor.close()

    engine.dispose()
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        User.__table__.create(engine)
        LotteryPeriod.__table__.create(engine)
        LotteryBet.__table__.create(engine)
        LeadershipEpoch.__table__.create(engine)
        now = datetime.utcnow()
        with session_factory() as session:
            period = LotteryPeriod(
                game_type="wingo_30s", issue_number="parallel-api-worker", status="OPEN",
                start_time=now - timedelta(seconds=60), end_time=now - timedelta(seconds=1),
                server_seed="3" * 64, seed_commitment="test-commitment",
            )
            session.add(period)
            session.commit()
            period_id = period.id

        barrier = threading.Barrier(2)
        outcomes = []
        with advisory_leadership(engine, LOTTERY_LOCK_ID, role="lottery") as lease:
            def settle(leadership):
                with session_factory() as session:
                    period = session.get(LotteryPeriod, period_id)
                    barrier.wait(timeout=5)
                    outcomes.append(LotteryService._settle_period(session, period, leadership=leadership))

            worker = threading.Thread(target=settle, args=(lease,))
            api = threading.Thread(target=settle, args=(None,))
            worker.start()
            api.start()
            worker.join(timeout=10)
            api.join(timeout=10)
            assert not worker.is_alive() and not api.is_alive()
        assert sum(result is not None for result in outcomes) == 1
        with session_factory() as session:
            assert session.get(LotteryPeriod, period_id).status == "SETTLED"
    finally:
        engine.dispose()
        cleanup = create_engine(database_url)
        with cleanup.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        cleanup.dispose()
