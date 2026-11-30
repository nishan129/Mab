"""Run `python -m app.workers.cricket_worker` for provider sync and settlement."""
from __future__ import annotations
import asyncio
import logging
import time
from datetime import datetime
from sqlalchemy import func, select
from app.config import settings
from app.database import SessionLocal, engine
from app.models.cricket import CricketBet
from app.services.cricket_service import CricketService
from app.core.websocket_manager import ws_manager
from app.workers.leadership import CRICKET_LOCK_ID, advisory_leadership
from app.workers.metrics import publish

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("cricket_worker")


def _sync_once():
    with SessionLocal() as db:
        result = CricketService.sync_live_matches(db)
        pending = db.execute(select(func.count(CricketBet.id)).where(CricketBet.status == "PENDING")).scalar_one()
        oldest = db.execute(select(func.min(CricketBet.placed_at)).where(CricketBet.status == "PENDING")).scalar()
        return result, pending, oldest


async def run():
    await ws_manager.start()
    interval = max(30, settings.CRICKET_WORKER_INTERVAL_SECONDS)
    settlements_total = 0
    try:
        while True:
            with advisory_leadership(engine, CRICKET_LOCK_ID) as lock_connection:
                if lock_connection is None:
                    await asyncio.sleep(1)
                    continue
                logger.info("cricket sync leadership acquired")
                while True:
                    started = time.perf_counter()
                    wait_for = interval
                    try:
                        lock_connection.execute(text("SELECT 1"))
                        lock_connection.commit()
                        result, pending, oldest = await asyncio.to_thread(_sync_once)
                        settlements_total += len(result.get("settlements", []))
                        duration = time.perf_counter() - started
                        publish("cricket", {"cricket_sync_duration_seconds": duration,
                            "cricket_settlements_total": float(settlements_total),
                            "cricket_pending_bets": float(pending),
                            "cricket_oldest_pending_age_seconds": max(0.0, (datetime.utcnow() - oldest).total_seconds()) if oldest else 0.0})
                        wait_for = int(result.get("nextSyncInSeconds", interval))
                        logger.info("cricket sync duration=%.3fs updated=%d settlements=%d", duration,
                                    result.get("updatedCount", 0), len(result.get("settlements", [])))
                        for match in result.get("matches", []):
                            await ws_manager.broadcast_json({"code": "CRICKET_MATCH_UPDATED", "data": {"match": match}})
                        for event in result.get("settlements", []):
                            await ws_manager.push_balance_update(event["userId"], event["cash"], event["deposit"], event["bonus"], event["wagerReq"], event["balance"])
                    except Exception:
                        logger.exception("cricket provider sync failed")
                    await asyncio.sleep(max(1, wait_for - (time.perf_counter() - started)))
    finally:
        await ws_manager.stop()


if __name__ == "__main__":
    asyncio.run(run())
