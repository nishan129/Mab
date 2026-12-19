"""Recovers accepted spins after API or RNG timeouts."""
from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal, engine
from app.models.mini_roulette import MiniRouletteRound
from app.services.mini_roulette_service import settle_accepted_round
from app.workers.metrics import database_pool_values, publish
from app.workers.runtime import heartbeat, install_shutdown_handlers, sleep_or_stop

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("mini_roulette_worker")


async def run() -> None:
    if not settings.REDIS_URL and settings.ENVIRONMENT.lower() == "production":
        raise RuntimeError("REDIS_URL is required for production Mini Roulette worker monitoring")
    stopping = install_shutdown_handlers()
    heartbeat_task = asyncio.create_task(heartbeat("mini_roulette", stopping))
    try:
        while not stopping.is_set():
            try:
                def process_batch():
                    processed = 0
                    with SessionLocal() as session:
                        identifiers = session.scalars(select(MiniRouletteRound.id).where(
                            MiniRouletteRound.status == "ACCEPTED").order_by(
                                MiniRouletteRound.accepted_at).limit(32)).all()
                    for round_id in identifiers:
                        with SessionLocal() as session:
                            settled = settle_accepted_round(round_id, session)
                            processed += int(bool(settled and settled.status == "SETTLED"))
                    publish("mini_roulette", {"worker_up": 1.0, "rounds_settled": float(processed),
                            **database_pool_values(engine)})
                    return processed
                count = await asyncio.to_thread(process_batch)
                await sleep_or_stop(stopping, .25 if count else 1.0)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.exception("mini_roulette.worker_iteration_failed error_type=%s", type(exc).__name__)
                await sleep_or_stop(stopping, 2.0)
    finally:
        heartbeat_task.cancel()
        await asyncio.gather(heartbeat_task, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(run())
