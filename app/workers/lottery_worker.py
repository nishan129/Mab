"""Run `python -m app.workers.lottery_worker` as the dedicated lottery scheduler."""
from __future__ import annotations
import asyncio
import logging
import time
from datetime import datetime

from sqlalchemy import func, select

from app.database import SessionLocal, engine
from app.models.lottery import LotteryBet, LotteryPeriod
from app.services.lottery_service import LotteryService
from app.config import settings
from app.core.observability import initialize_sentry
from app.core.websocket_manager import ws_manager
from app.workers.leadership import LOTTERY_LOCK_ID, LeadershipLease, advisory_leadership
from app.workers.metrics import publish
from app.workers.runtime import (bounded_backoff_seconds, heartbeat,
    install_shutdown_handlers, sleep_or_stop)
from app.workers.scheduler_ownership import lottery_owner_matches

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("lottery_worker")
initialize_sentry()


def _stats(session):
    oldest = session.execute(select(func.min(LotteryPeriod.end_time)).where(
        LotteryPeriod.status.in_(("OPEN", "SEALED")), LotteryPeriod.end_time <= datetime.utcnow()
    )).scalar()
    pending = session.execute(select(func.count(LotteryBet.id)).where(LotteryBet.status == "PENDING")).scalar_one()
    lag = max(0.0, (datetime.utcnow() - oldest).total_seconds()) if oldest else 0.0
    return lag, float(pending)


def _run_tick(leadership: LeadershipLease | None = None):
    with SessionLocal() as db:
        return LotteryService.tick(db, leadership=leadership)


def _read_stats():
    with SessionLocal() as db:
        return _stats(db)


async def _fanout(events):
    for event in events:
        if event.get("code") == "UPD_BALANCE":
            data = event["data"]
            await ws_manager.push_balance_update(data["userId"], data["cash"], data["deposit"], data["bonus"], data["wagerReq"], data["balance"])
        elif event.get("code") == "LOTTERY_BET_SETTLED":
            await ws_manager.send_personal_json(event["userId"], {"code": event["code"], "data": event["data"]})
        else:
            await ws_manager.broadcast_json(event)


async def run():
    stopping = install_shutdown_handlers()
    health_task = asyncio.create_task(heartbeat("lottery", stopping))
    if not lottery_owner_matches(settings.LOTTERY_TICK_OWNER, "worker"):
        logger.info("lottery scheduler is standby; LOTTERY_TICK_OWNER=%s", settings.LOTTERY_TICK_OWNER)
        try:
            await stopping.wait()
        finally:
            await asyncio.gather(health_task, return_exceptions=True)
        return
    await ws_manager.start()
    interval = max(0.1, settings_interval())
    failure_count = 0
    try:
        while not stopping.is_set():
            with advisory_leadership(engine, LOTTERY_LOCK_ID, role="lottery") as leadership:
                if leadership is None:
                    await sleep_or_stop(stopping, 1)
                    continue
                lock_connection = leadership.connection
                logger.info("lottery scheduler leadership acquired epoch=%d holder=%s",
                            leadership.epoch, leadership.holder_id)
                while not stopping.is_set():
                    started = time.perf_counter()
                    try:
                        lock_connection.execute(select(1))
                        lock_connection.commit()
                        events = await asyncio.to_thread(_run_tick, leadership)
                        duration = time.perf_counter() - started
                        await _fanout(events)
                        lag, pending = await asyncio.to_thread(_read_stats)
                        publish("lottery", {"lottery_tick_duration_seconds": duration,
                            "lottery_settlement_lag_seconds": lag, "lottery_pending_bets": pending,
                            "lottery_leadership_epoch": float(leadership.epoch)})
                        logger.info("lottery tick duration=%.3fs settlement_lag=%.3fs pending_bets=%.0f events=%d", duration, lag, pending, len(events))
                        failure_count = 0
                    except Exception:
                        logger.exception("lottery scheduler tick failed")
                        failure_count += 1
                        await sleep_or_stop(stopping, bounded_backoff_seconds(failure_count))
                        continue
                    await sleep_or_stop(stopping, max(0.0, interval - (time.perf_counter() - started)))
    finally:
        stopping.set()
        await asyncio.gather(health_task, return_exceptions=True)
        await ws_manager.stop()


def settings_interval():
    from app.config import settings
    return settings.LOTTERY_WORKER_INTERVAL_SECONDS


if __name__ == "__main__":
    asyncio.run(run())
