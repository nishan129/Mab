"""Postgres session-level advisory locks shared by cron and worker processes."""
from contextlib import contextmanager
import threading
from sqlalchemy import text
from sqlalchemy.engine import Engine

LOTTERY_LOCK_ID = 7_317_001
CRICKET_LOCK_ID = 7_317_002
_local_locks: dict[int, threading.Lock] = {}
_local_guard = threading.Lock()


@contextmanager
def advisory_leadership(engine: Engine, lock_id: int):
    if engine.dialect.name != "postgresql":
        with _local_guard:
            lock = _local_locks.setdefault(lock_id, threading.Lock())
        acquired = lock.acquire(blocking=False)
        connection = engine.connect() if acquired else None
        try:
            yield connection
        finally:
            if connection is not None:
                connection.close()
                lock.release()
        return
    connection = engine.connect()
    acquired = False
    try:
        acquired = bool(connection.execute(
            text("SELECT pg_try_advisory_lock(:lock_id)"), {"lock_id": lock_id}
        ).scalar())
        connection.commit()
        yield connection if acquired else None
    finally:
        if acquired:
            try:
                connection.execute(text("SELECT pg_advisory_unlock(:lock_id)"), {"lock_id": lock_id})
                connection.commit()
            except Exception:
                connection.invalidate()
        connection.close()
