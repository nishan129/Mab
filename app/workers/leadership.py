"""Postgres advisory leadership with durable epochs and transactional fencing."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
import logging
import threading
import uuid

from sqlalchemy import insert, select, text, update
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session

from app.config import settings
from app.models.leadership import LeadershipEpoch

logger = logging.getLogger(__name__)

LOTTERY_LOCK_ID = 7_317_001
CRICKET_LOCK_ID = 7_317_002
LOTTERY_LEASE_KEY = "sat:leader:lottery"
LOTTERY_LEASE_TTL_SECONDS = 12
LOTTERY_LEASE_RENEW_SECONDS = 3
_ROLE_BY_LOCK = {LOTTERY_LOCK_ID: "lottery", CRICKET_LOCK_ID: "cricket"}
_local_locks: dict[int, threading.Lock] = {}
_local_guard = threading.Lock()


@dataclass(frozen=True)
class LeadershipLease:
    role: str
    holder_id: str
    epoch: int
    connection: Connection | None = None


class StaleLeadershipEpochError(RuntimeError):
    """Raised after a worker's epoch has been superseded by a new leader."""


def _advance_epoch(connection: Connection, role: str, holder_id: str) -> int:
    table = LeadershipEpoch.__table__
    current = connection.execute(
        select(table.c.epoch).where(table.c.role == role).with_for_update()
    ).scalar_one_or_none()
    now = datetime.utcnow()
    if current is None:
        epoch = 1
        connection.execute(insert(table).values(
            role=role, epoch=epoch, holder_id=holder_id, updated_at=now,
        ))
    else:
        epoch = int(current) + 1
        connection.execute(update(table).where(table.c.role == role).values(
            epoch=epoch, holder_id=holder_id, updated_at=now,
        ))
    connection.commit()
    return epoch


def advance_durable_epoch(engine: Engine, role: str, holder_id: str) -> LeadershipLease:
    """Advance a PostgreSQL fencing epoch after a Redis lease is acquired."""
    if role not in {"lottery", "cricket"}:
        raise ValueError("Leadership role must be lottery or cricket")
    with engine.connect() as connection:
        epoch = _advance_epoch(connection, role, holder_id)
    return LeadershipLease(role=role, holder_id=holder_id, epoch=epoch)


async def acquire_lottery_lease(redis, token: str) -> bool:
    return bool(await redis.set(LOTTERY_LEASE_KEY, token, nx=True,
        ex=LOTTERY_LEASE_TTL_SECONDS))


async def renew_lottery_lease(redis, token: str) -> bool:
    script = "if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('EXPIRE', KEYS[1], ARGV[2]) else return 0 end"
    return bool(await redis.eval(script, 1, LOTTERY_LEASE_KEY, token,
        LOTTERY_LEASE_TTL_SECONDS))


async def release_lottery_lease(redis, token: str) -> bool:
    script = "if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) else return 0 end"
    return bool(await redis.eval(script, 1, LOTTERY_LEASE_KEY, token))


@contextmanager
def advisory_leadership(engine: Engine, lock_id: int, role: str | None = None):
    """Acquire the role lock, persist the next epoch, and yield an immutable lease."""
    expected_role = _ROLE_BY_LOCK.get(lock_id)
    role = role or expected_role
    if role not in {"lottery", "cricket"}:
        raise ValueError("Leadership role must be lottery or cricket")
    if expected_role is not None and role != expected_role:
        raise ValueError("Leadership role does not match the advisory lock")
    connection = engine.connect()
    acquired = False
    local_lock = None
    try:
        if engine.dialect.name != "postgresql":
            with _local_guard:
                local_lock = _local_locks.setdefault(lock_id, threading.Lock())
            acquired = local_lock.acquire(blocking=False)
        else:
            acquired = bool(connection.execute(
                text("SELECT pg_try_advisory_lock(:lock_id)"), {"lock_id": lock_id}
            ).scalar())
            connection.commit()

        if not acquired:
            yield None
            return

        holder_id = uuid.uuid4().hex
        epoch = _advance_epoch(connection, role, holder_id)
        try:
            from app.workers.metrics import increment_counter
            increment_counter(f"leadership_epoch_changes_{role}_total")
        except Exception:
            logger.exception("Could not record leadership change metric role=%s", role)

        yield LeadershipLease(role=role, holder_id=holder_id, epoch=epoch, connection=connection)
    finally:
        if acquired and engine.dialect.name == "postgresql":
            try:
                connection.execute(text("SELECT pg_advisory_unlock(:lock_id)"), {"lock_id": lock_id})
                connection.commit()
            except Exception:
                connection.invalidate()
        if connection is not None:
            connection.close()
        if acquired and local_lock is not None:
            local_lock.release()


def verify_leadership_epoch(session: Session, lease: LeadershipLease | None) -> None:
    """Fence a worker write inside its caller's transaction.

    Non-worker callers pass no lease and continue using their existing row-lock
    serialization. The SELECT FOR UPDATE is held until the caller commits, so a
    successor cannot publish a newer epoch between this check and the write.
    """
    if not settings.EPOCH_ENFORCEMENT_ENABLED or lease is None:
        return
    current = session.execute(
        select(LeadershipEpoch)
        .where(LeadershipEpoch.role == lease.role)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalars().first()
    if current and current.epoch == lease.epoch and current.holder_id == lease.holder_id:
        return

    current_epoch = current.epoch if current else None
    error = StaleLeadershipEpochError(
        f"Stale {lease.role} leadership epoch: lease={lease.epoch}, current={current_epoch}"
    )
    session.rollback()
    logger.error("leadership_epoch.stale_write_aborted role=%s lease_epoch=%s current_epoch=%s",
                 lease.role, lease.epoch, current_epoch)
    try:
        from app.workers.metrics import increment_counter
        increment_counter(f"leadership_epoch_stale_abort_{lease.role}_total")
    except Exception:
        logger.exception("Could not record stale leadership metric role=%s", lease.role)
    try:
        import sentry_sdk
        sentry_sdk.capture_exception(error)
    except Exception:
        logger.exception("Could not report stale leadership event to Sentry")
    raise error
