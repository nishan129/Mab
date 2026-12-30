"""Dedicated Redis-leased Aviator round scheduler: `python -m app.workers.aviator_worker`."""
import asyncio
import logging

from redis.asyncio import Redis

from app.config import settings
from app.core.observability import initialize_sentry
from app.database import verify_database_ready
from app.services.aviator_engine import engine_mode, git_commit_hash, run_aviator
from app.workers.runtime import heartbeat, install_shutdown_handlers

logger = logging.getLogger("sat_gaming.aviator.worker")


async def _ignore_event(_event: dict) -> None:
    # API processes subscribe to Redis and fan events out to their local sockets.
    return None


async def main() -> None:
    initialize_sentry()
    stopping = install_shutdown_handlers()
    health_task = asyncio.create_task(heartbeat("aviator", stopping))
    mode = engine_mode()
    logger.info("startup.aviator_runtime commit=%s engine_mode=%s wallet_mode=%s projector_started=false",
        git_commit_hash(), mode, settings.AVIATOR_WALLET_MODE)
    if mode != "worker":
        logger.info("Aviator worker is standby because AVIATOR_ENGINE_MODE=%s", mode)
        await stopping.wait()
        health_task.cancel()
        await asyncio.gather(health_task, return_exceptions=True)
        return
    if not settings.REDIS_URL:
        raise RuntimeError("REDIS_URL is required by the Aviator engine worker")
    redis = Redis.from_url(settings.REDIS_URL.get_secret_value(), decode_responses=True)
    engine_task = asyncio.create_task(run_aviator(redis, _ignore_event), name="aviator-engine")
    stop_task = asyncio.create_task(stopping.wait(), name="aviator-shutdown")
    try:
        done, _ = await asyncio.wait((engine_task, stop_task), return_when=asyncio.FIRST_COMPLETED)
        if stop_task in done:
            engine_task.cancel()
            await asyncio.gather(engine_task, return_exceptions=True)
        else:
            await engine_task
    finally:
        health_task.cancel()
        await asyncio.gather(health_task, return_exceptions=True)
        stop_task.cancel()
        await asyncio.gather(stop_task, return_exceptions=True)
        await redis.aclose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    verify_database_ready()
    asyncio.run(main())
