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
from app.workers.leadership import CRICKET_LOCK_ID, LeadershipLease, advisory_leadership
from app.workers.metrics import publish
from app.workers.runtime import (bounded_backoff_seconds, heartbeat,
    install_shutdown_handlers, sleep_or_stop)
from app.repositories.outbox import producer_enabled

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("cricket_worker")
initialize_sentry()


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


async def run():
    stopping = install_shutdown_handlers()
    health_task = asyncio.create_task(heartbeat("cricket", stopping))
    await ws_manager.start()
    await start_exchange_redis_fanout()
    deadlines = asyncio.create_task(_exchange_deadlines(stopping)) if settings.EXCHANGE_BETTING_ENABLED else None
    interval = max(30, settings.CRICKET_WORKER_INTERVAL_SECONDS)
    settlements_total = 0
    failure_count = 0
    try:
        while not stopping.is_set():
            with advisory_leadership(engine, CRICKET_LOCK_ID, role="cricket") as leadership:
                if leadership is None:
                    await sleep_or_stop(stopping, 1)
                    continue
                lock_connection = leadership.connection
                logger.info("cricket sync leadership acquired epoch=%d holder=%s",
                            leadership.epoch, leadership.holder_id)
                while not stopping.is_set():
                    started = time.perf_counter()
                    wait_for = interval
                    try:
                        lock_connection.execute(text("SELECT 1"))
                        lock_connection.commit()
                        result, pending, oldest = await asyncio.to_thread(_sync_once, leadership)
                        failure_count = 0
                        settlements_total += len(result.get("settlements", []))
                        duration = time.perf_counter() - started
                        publish("cricket", {"cricket_sync_duration_seconds": duration,
                            "cricket_settlements_total": float(settlements_total),
                            "cricket_pending_bets": float(pending),
                            "cricket_leadership_epoch": float(leadership.epoch),
                            "cricket_oldest_pending_age_seconds": max(0.0, (datetime.utcnow() - oldest).total_seconds()) if oldest else 0.0})
                        wait_for = int(result.get("nextSyncInSeconds", interval))
                        logger.info("cricket sync duration=%.3fs updated=%d settlements=%d next_sync_seconds=%d result=%s",
                                    duration, result.get("updatedCount", 0),
                                    len(result.get("settlements", [])), wait_for, result.get("message"))
                        for match in result.get("matches", []):
                            await ws_manager.broadcast_json({"code": "CRICKET_MATCH_UPDATED", "data": {"match": match}})
                        for event in result.get("settlements", []):
                            if not producer_enabled("CRICKET_SETTLEMENT"):
                                await ws_manager.push_balance_update(event["userId"], event["cash"], event["deposit"], event["bonus"], event["wagerReq"], event["balance"])
                    except Exception:
                        logger.exception("cricket provider sync failed")
                        failure_count += 1
                        wait_for = bounded_backoff_seconds(failure_count)
                    await sleep_or_stop(stopping, max(1, wait_for - (time.perf_counter() - started)))
    finally:
        if deadlines is not None:
            stopping.set()
            await deadlines
        await stop_exchange_redis_fanout()
        await asyncio.gather(health_task, return_exceptions=True)
        await ws_manager.stop()


if __name__ == "__main__":
    verify_database_ready()
    asyncio.run(run())
