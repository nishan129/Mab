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
from app.core.websocket_manager import ws_manager
from app.workers.leadership import LOTTERY_LOCK_ID, advisory_leadership
from app.workers.metrics import publish

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("lottery_worker")


def _stats(session):
    oldest = session.execute(select(func.min(LotteryPeriod.end_time)).where(
        LotteryPeriod.status.in_(("OPEN", "SEALED")), LotteryPeriod.end_time <= datetime.utcnow()
    )).scalar()
    pending = session.execute(select(func.count(LotteryBet.id)).where(LotteryBet.status == "PENDING")).scalar_one()
    lag = max(0.0, (datetime.utcnow() - oldest).total_seconds()) if oldest else 0.0
    return lag, float(pending)


def _run_tick():
    with SessionLocal() as db:
        return LotteryService.tick(db)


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
    await ws_manager.start()
    interval = max(0.1, settings_interval())
    try:
        while True:
            with advisory_leadership(engine, LOTTERY_LOCK_ID) as lock_connection:
                if lock_connection is None:
                    await asyncio.sleep(1)
                    continue
                logger.info("lottery scheduler leadership acquired")
                while True:
                    started = time.perf_counter()
                    try:
                        lock_connection.execute(select(1))
                        lock_connection.commit()
                        events = await asyncio.to_thread(_run_tick)
                        duration = time.perf_counter() - started
                        await _fanout(events)
                        lag, pending = await asyncio.to_thread(_read_stats)
                        publish("lottery", {"lottery_tick_duration_seconds": duration,
                            "lottery_settlement_lag_seconds": lag, "lottery_pending_bets": pending})
                        logger.info("lottery tick duration=%.3fs settlement_lag=%.3fs pending_bets=%.0f events=%d", duration, lag, pending, len(events))
                    except Exception:
                        logger.exception("lottery scheduler tick failed")
                        await asyncio.sleep(max(1.0, interval))
                        continue
                    await asyncio.sleep(max(0.0, interval - (time.perf_counter() - started)))
    finally:
        await ws_manager.stop()


def settings_interval():
    from app.config import settings
    return settings.LOTTERY_WORKER_INTERVAL_SECONDS


if __name__ == "__main__":
    asyncio.run(run())
