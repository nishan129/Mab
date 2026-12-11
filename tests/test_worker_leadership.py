from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import create_engine

from app.models.leadership import LeadershipEpoch
from app.workers.leadership import LOTTERY_LOCK_ID, advisory_leadership


@pytest.fixture
def leadership_engine(monkeypatch):
    from app.workers import metrics

    monkeypatch.setattr(metrics, "increment_counter", lambda _name: 1.0)
    engine = create_engine("sqlite:///:memory:")
    LeadershipEpoch.__table__.create(engine)
    yield engine
    engine.dispose()


def test_only_one_scheduler_holds_leadership_and_restart_increments_epoch(leadership_engine):
    with advisory_leadership(leadership_engine, LOTTERY_LOCK_ID, role="lottery") as first:
        assert first is not None
        assert first.epoch == 1
        with advisory_leadership(leadership_engine, LOTTERY_LOCK_ID, role="lottery") as second:
            assert second is None

    with advisory_leadership(leadership_engine, LOTTERY_LOCK_ID, role="lottery") as replacement:
        assert replacement is not None
        assert replacement.epoch == first.epoch + 1
        assert replacement.holder_id != first.holder_id


def test_concurrent_leader_attempts_choose_exactly_one(leadership_engine):
    def attempt(_):
        with advisory_leadership(leadership_engine, LOTTERY_LOCK_ID, role="lottery") as lease:
            return lease is not None

    with advisory_leadership(leadership_engine, LOTTERY_LOCK_ID, role="lottery") as leader:
        with ThreadPoolExecutor(max_workers=4) as pool:
            assert not any(pool.map(attempt, range(4)))
        assert leader is not None
