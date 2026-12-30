"""Run `python -m app.workers.cricket_worker` for provider sync and settlement."""
from __future__ import annotations
import asyncio
import logging
import time
from datetime import datetime
from sqlalchemy import func, select, text
from app.config import settings
from app.core.observability import initialize_sentry
from app.database import SessionLocal, engine, verify_database_ready
from app.models.cricket import CricketBet
from app.services.cricket_service import CricketService
from app.services.cricket_live_stream import start_exchange_redis_fanout, stop_exchange_redis_fanout
from app.core.websocket_manager import ws_manager
from app.workers.leadership import (
    CRICKET_LOCK_ID, LeadershipLease, StaleLeadershipEpochError, advisory_leadership,
)
from app.workers.metrics import publish
from app.workers.runtime import (bounded_backoff_seconds, heartbeat,
    install_shutdown_handlers, sleep_or_stop)
from app.repositories.outbox import producer_enabled

logger = logging.getLogger("cricket_worker")


def _sync_once(leadership: LeadershipLease | None = None):
    with SessionLocal() as db:
        result = CricketService.sync_live_matches(db, leadership=leadership)
        pending = db.execute(select(func.count(CricketBet.id)).where(CricketBet.status == "PENDING")).scalar_one()
        oldest = db.execute(select(func.min(CricketBet.placed_at)).where(CricketBet.status == "PENDING")).scalar()
        return result, pending, oldest


async def _exchange_deadlines(stopping):
    from app.services.cricket_exchange_service import suspend_closed_markets

    def sweep():
        with SessionLocal.begin() as db:
            suspend_closed_markets(db)

    while not stopping.is_set():
        try:
            await asyncio.to_thread(sweep)
        except Exception:
            logger.exception("Cricket market deadline sweep failed")
        await sleep_or_stop(stopping, 1)


async def run_cricket_worker(stopping: asyncio.Event) -> None:
    """Run polling and settlement with the caller's WebSocket lifecycle."""
    health_task = asyncio.create_task(heartbeat("cricket", stopping))
    deadlines = asyncio.create_task(_exchange_deadlines(stopping)) if settings.EXCHANGE_BETTING_ENABLED else None
    interval = settings.cricket_fetch_interval_seconds
    settlements_total = 0
    failure_count = 0
    try:
        while not stopping.is_set():
            try:
                with advisory_leadership(engine, CRICKET_LOCK_ID, role="cricket") as leadership:
                    if leadership is None:
                        await sleep_or_stop(stopping, 1)
                        continue
                    lock_connection = leadership.connection
                    logger.info("cricket sync leadership acquired epoch=%d holder=%s",
                                leadership.epoch, leadership.holder_id)
                    while not stopping.is_set():
                        started = time.perf_counter()
                        lock_connection.execute(text("SELECT 1"))
                        lock_connection.commit()
                        try:
                            result, pending, oldest = await asyncio.to_thread(_sync_once, leadership)
                            failure_count = 0
                        except StaleLeadershipEpochError:
                            raise
                        except Exception:
                            logger.exception("cricket provider sync failed")
                            failure_count += 1
                            await sleep_or_stop(stopping, bounded_backoff_seconds(failure_count))
                            continue

                        settlements_total += len(result.get("settlements", []))
                        duration = time.perf_counter() - started
                        publish("cricket", {"cricket_sync_duration_seconds": duration,
                            "cricket_settlements_total": float(settlements_total),
                            "cricket_pending_bets": float(pending),
                            "cricket_leadership_epoch": float(leadership.epoch),
                            "cricket_oldest_pending_age_seconds": max(0.0, (datetime.utcnow() - oldest).total_seconds()) if oldest else 0.0})
                        wait_for = result.get("nextSyncInSeconds", interval)
                        logger.info("cricket sync duration=%.3fs updated=%d settlements=%d next_sync_seconds=%.1f result=%s",
                                    duration, result.get("updatedCount", 0),
                                    len(result.get("settlements", [])), wait_for, result.get("message"))
                        for match in result.get("matches", []):
                            await ws_manager.broadcast_json({"code": "CRICKET_MATCH_UPDATED", "data": {"match": match}})
                        if result.get("scoreboardUpdated"):
                            await ws_manager.broadcast_json({"code": "CRICKET_FIXTURES_UPDATED"})
                        for event in result.get("settlements", []):
                            if not producer_enabled("CRICKET_SETTLEMENT"):
                                await ws_manager.push_balance_update(event["userId"], event["cash"], event["deposit"], event["bonus"], event["wagerReq"], event["balance"])
                        await sleep_or_stop(stopping, max(0.1, wait_for))
            except Exception:
                logger.exception("Cricket worker loop failed. Reacquiring leadership after backoff.")
                failure_count += 1
                await sleep_or_stop(stopping, bounded_backoff_seconds(failure_count))
    finally:
        stopping.set()
        if deadlines is not None:
            await deadlines
        await asyncio.gather(health_task, return_exceptions=True)


async def run():
    stopping = install_shutdown_handlers()
    await ws_manager.start()
    try:
        await start_exchange_redis_fanout()
        await run_cricket_worker(stopping)
    finally:
        await stop_exchange_redis_fanout()
        await ws_manager.stop()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    initialize_sentry()
    verify_database_ready()
    asyncio.run(run())
