from concurrent.futures import ThreadPoolExecutor

from conftest import test_engine
from app.workers.leadership import LOTTERY_LOCK_ID, advisory_leadership


def test_only_one_scheduler_holds_leadership_and_lock_releases_on_exit():
    with advisory_leadership(test_engine, LOTTERY_LOCK_ID) as first:
        assert first is not None
        with advisory_leadership(test_engine, LOTTERY_LOCK_ID) as second:
            assert second is None

    # Closing the leader connection simulates process loss; another worker takes over.
    with advisory_leadership(test_engine, LOTTERY_LOCK_ID) as replacement:
        assert replacement is not None


def test_concurrent_leader_attempts_choose_exactly_one():
    def attempt(_):
        with advisory_leadership(test_engine, LOTTERY_LOCK_ID) as connection:
            return connection is not None

    # Keep the winner in the critical section while the other contenders try.
    with advisory_leadership(test_engine, LOTTERY_LOCK_ID) as leader:
        with ThreadPoolExecutor(max_workers=4) as pool:
            assert not any(pool.map(attempt, range(4)))
        assert leader is not None
