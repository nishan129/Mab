"""Dependency checks shared by the API and the WebSocket gateway."""
from __future__ import annotations

import asyncio
import logging
from typing import Callable

from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.workers.runtime import worker_heartbeat_key

logger = logging.getLogger(__name__)


def _unavailable(dependency: str, **details) -> JSONResponse:
    return JSONResponse(status_code=503, content={
        "status": "NOT_READY", "dependency": dependency, **details,
    })


async def readiness_response(redis, database_check: Callable[[], None]):
    """Probe dependencies with bounded waits and report only non-sensitive status."""
    try:
        await asyncio.wait_for(run_in_threadpool(database_check), timeout=8)
    except Exception as exc:
        logger.warning("readiness.postgres_failed error_type=%s", type(exc).__name__)
        return _unavailable("postgres")

    if redis is None:
        return _unavailable("redis")
    workers = list(dict.fromkeys(settings.READINESS_REQUIRED_WORKERS))
    if settings.MINI_ROULETTE_WAGERING_ENABLED and "mini_roulette" not in workers:
        workers.append("mini_roulette")

    async def check_redis():
        if not await redis.ping():
            raise ConnectionError("Redis ping failed")
        if not workers:
            return []
        return await redis.mget([worker_heartbeat_key(worker) for worker in workers])

    try:
        heartbeats = await asyncio.wait_for(check_redis(), timeout=2)
    except Exception as exc:
        logger.warning("readiness.redis_failed error_type=%s", type(exc).__name__)
        return _unavailable("redis")

    missing = [worker for index, worker in enumerate(workers)
               if index >= len(heartbeats) or heartbeats[index] not in (b"1", "1")]
    if missing:
        return _unavailable("workers", missing_workers=missing)
    return {"status": "READY", "checks": {
        "postgres": "ok", "alembic": "head", "redis": "ok",
        "workers": {worker: "ok" for worker in workers},
    }}
