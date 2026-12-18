"""Small shutdown helpers shared by managed worker entry points."""
from __future__ import annotations

import asyncio
import logging
import signal

logger = logging.getLogger(__name__)
WORKER_HEARTBEAT_TTL_SECONDS = 90


def worker_heartbeat_key(worker: str) -> str:
    from app.config import settings
    return f"sat:{settings.ENVIRONMENT}:worker:heartbeat:{worker}"


def bounded_backoff_seconds(failure_count: int, base: float = 1.0, maximum: float = 60.0) -> float:
    """Capped exponential worker retry delay; callers reset the count after success."""
    if failure_count < 1 or base <= 0 or maximum <= 0:
        raise ValueError("failure_count, base, and maximum must be positive")
    return min(float(maximum), float(base) * (2 ** min(int(failure_count) - 1, 30)))


def install_shutdown_handlers() -> asyncio.Event:
    """Return an event set by SIGTERM/SIGINT so workers can leave leases cleanly."""
    loop = asyncio.get_running_loop()
    stopping = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stopping.set)
        except (NotImplementedError, RuntimeError):
            # Windows and embedded event loops may not expose add_signal_handler.
            signal.signal(sig, lambda *_args: loop.call_soon_threadsafe(stopping.set))
    return stopping


async def sleep_or_stop(stopping: asyncio.Event, seconds: float) -> bool:
    """Wait up to seconds; return True when shutdown was requested."""
    try:
        await asyncio.wait_for(stopping.wait(), timeout=max(0.0, seconds))
        return True
    except asyncio.TimeoutError:
        return stopping.is_set()


async def heartbeat(worker: str, stopping: asyncio.Event, interval: float = 30.0) -> None:
    """Publish process liveness independently of gauges overwritten by worker ticks."""
    from redis.asyncio import Redis
    from app.config import settings
    from app.database import engine
    from app.workers.metrics import database_pool_values, publish

    redis = Redis.from_url(settings.REDIS_URL.get_secret_value(), socket_connect_timeout=2,
                           socket_timeout=2) if settings.REDIS_URL else None
    try:
        while not stopping.is_set():
            if redis is not None:
                try:
                    await redis.set(worker_heartbeat_key(worker), "1", ex=WORKER_HEARTBEAT_TTL_SECONDS)
                except Exception:
                    logger.warning("worker.heartbeat_unavailable role=%s", worker, exc_info=True)
            values = {"worker_up": 1.0, **database_pool_values(engine)}
            await asyncio.to_thread(publish, worker, values)
            await sleep_or_stop(stopping, interval)
    finally:
        if redis is not None:
            await redis.aclose()
