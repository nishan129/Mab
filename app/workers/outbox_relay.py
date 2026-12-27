"""At-least-once outbox publisher for the existing WebSocket Redis channel."""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from datetime import datetime, timedelta
from typing import Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.observability import initialize_sentry
from app.database import SessionLocal, engine, verify_database_ready
from app.models.outbox import OutboxEvent
from app.workers.metrics import publish as publish_metrics
from app.workers.runtime import (bounded_backoff_seconds, heartbeat,
    install_shutdown_handlers, sleep_or_stop)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("outbox_relay")
initialize_sentry()

REDIS_CHANNEL = "sat:websocket:events"
MAX_ATTEMPTS = 8
BASE_BACKOFF_SECONDS = 1
MAX_BACKOFF_SECONDS = 60
POLL_SECONDS = 0.25
METRICS_INTERVAL_SECONDS = 10
MINI_ROULETTE_RECOVERY_INTERVAL_SECONDS = 1.0
MINI_ROULETTE_RECOVERY_BATCH_SIZE = 32
_origin = f"outbox-relay:{uuid.uuid4().hex}"


def backoff_seconds(attempt: int) -> int:
    return min(MAX_BACKOFF_SECONDS, BASE_BACKOFF_SECONDS * (2 ** max(0, attempt - 1)))


def publish_one(session_factory: Callable[[], Session], redis_client, *, now: datetime | None = None) -> str:
    """Publish one due row while holding its row lock; commit only after publish."""
    now = now or datetime.utcnow()
    with session_factory() as session:
        row = session.execute(
            select(OutboxEvent)
            .where(OutboxEvent.status == "pending", OutboxEvent.available_at <= now)
            .order_by(OutboxEvent.available_at, OutboxEvent.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        ).scalars().first()
        if row is None:
            return "idle"

        try:
            payload = row.payload
            if not isinstance(payload, dict):
                raise ValueError("outbox payload must be a JSON object")
            message = payload.get("message", payload)
            lottery_timing = None
            if isinstance(message, dict):
                message = {**message, "eventId": row.event_id}
                if message.get("code") == "LOTTERY_RESULT":
                    data = message.get("data") or {}
                    lottery_timing = (data.get("gameType", "unknown"),
                        data.get("issueNumber", "unknown"))
            user_id = payload.get("userId")
            envelope = {
                "origin": _origin,
                "userId": int(user_id) if user_id is not None else None,
                "published_at_ms": time.time() * 1000,
                "message": message,
            }
            redis_client.publish(REDIS_CHANNEL, json.dumps(envelope, separators=(",", ":")))
            if lottery_timing:
                logger.info("lottery.timing step=publish game_type=%s issue_number=%s at_ms=%d",
                    lottery_timing[0], lottery_timing[1], int(time.time() * 1000))
        except Exception as exc:
            row.attempts += 1
            row.last_error = type(exc).__name__
            if row.attempts >= MAX_ATTEMPTS:
                row.status = "failed"
                logger.error("outbox poison event event_id=%s type=%s", row.event_id, row.event_type)
                outcome = "failed"
            else:
                row.available_at = now + timedelta(seconds=backoff_seconds(row.attempts))
                logger.warning("outbox publish failed event_id=%s attempt=%d error_type=%s",
                               row.event_id, row.attempts, type(exc).__name__)
                outcome = "retry"
            session.commit()
            return outcome

        row.attempts += 1
        row.status = "sent"
        row.last_error = None
        session.commit()
        return "sent"


def read_metrics(session_factory: Callable[[], Session], *, now: datetime | None = None) -> dict[str, float]:
    now = now or datetime.utcnow()
    with session_factory() as session:
        pending = session.execute(select(func.count()).select_from(OutboxEvent).where(
            OutboxEvent.status == "pending"
        )).scalar_one()
        oldest = session.execute(select(func.min(OutboxEvent.created_at)).where(
            OutboxEvent.status == "pending"
        )).scalar_one()
        failed = session.execute(select(func.count()).select_from(OutboxEvent).where(
            OutboxEvent.status == "failed"
        )).scalar_one()
    age = max(0.0, (now - oldest).total_seconds()) if oldest else 0.0
    return {
        "outbox_backlog_size": float(pending),
        "outbox_oldest_pending_age_seconds": age,
        "outbox_failed_count": float(failed),
    }


def recover_mini_roulette_rounds(
    session_factory: Callable[[], Session], *, limit: int = MINI_ROULETTE_RECOVERY_BATCH_SIZE
) -> int:
    """Retry accepted spins through the existing outbox worker and database pool."""
    from app.models.mini_roulette import MiniRouletteRound
    from app.services.mini_roulette_service import settle_accepted_round

    with session_factory() as session:
        identifiers = session.scalars(select(MiniRouletteRound.id).where(
            MiniRouletteRound.status == "ACCEPTED").order_by(
                MiniRouletteRound.accepted_at, MiniRouletteRound.id).limit(limit)).all()

    settled_count = 0
    for round_id in identifiers:
        try:
            with session_factory() as session:
                result = settle_accepted_round(round_id, session)
                settled_count += int(bool(result and result.status == "SETTLED"))
        except Exception as exc:
            logger.exception("mini_roulette.recovery_failed round_id=%s error_type=%s",
                             round_id, type(exc).__name__)
    return settled_count


async def run() -> None:
    stopping = install_shutdown_handlers()
    health_task = asyncio.create_task(heartbeat("outbox", stopping))
    if not settings.REDIS_URL:
        raise RuntimeError("REDIS_URL is required for the outbox relay")
    from redis import Redis

    redis_client = Redis.from_url(
        settings.REDIS_URL.get_secret_value(), decode_responses=True,
        socket_connect_timeout=2, socket_timeout=2, health_check_interval=30,
    )
    await asyncio.to_thread(redis_client.ping)
    logger.info("outbox relay started channel=%s", REDIS_CHANNEL)
    last_metrics = 0.0
    last_mini_roulette_recovery = 0.0
    failure_count = 0
    try:
        while not stopping.is_set():
            try:
                outcome = await asyncio.to_thread(publish_one, SessionLocal, redis_client)
                failure_count = 0
                now = time.monotonic()
                if now - last_mini_roulette_recovery >= MINI_ROULETTE_RECOVERY_INTERVAL_SECONDS:
                    settled = await asyncio.to_thread(recover_mini_roulette_rounds, SessionLocal)
                    if settled:
                        logger.info("mini_roulette.recovered_rounds count=%d", settled)
                    last_mini_roulette_recovery = now
                if outcome == "idle":
                    await sleep_or_stop(stopping, POLL_SECONDS)
                if time.monotonic() - last_metrics >= METRICS_INTERVAL_SECONDS:
                    metrics = await asyncio.to_thread(read_metrics, SessionLocal)
                    publish_metrics("outbox", metrics)
                    logger.info("outbox metrics backlog=%.0f oldest_pending_age_seconds=%.1f failed=%.0f",
                                metrics["outbox_backlog_size"], metrics["outbox_oldest_pending_age_seconds"],
                                metrics["outbox_failed_count"])
                    last_metrics = time.monotonic()
            except asyncio.CancelledError:
                raise
            except Exception:
                failure_count += 1
                delay = bounded_backoff_seconds(failure_count)
                logger.exception("outbox relay iteration failed; retrying in %.1fs", delay)
                await sleep_or_stop(stopping, delay)
    finally:
        health_task.cancel()
        await asyncio.gather(health_task, return_exceptions=True)
        redis_client.close()
        engine.dispose()


if __name__ == "__main__":
    verify_database_ready()
    asyncio.run(run())
