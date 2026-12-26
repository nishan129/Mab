"""Shared Redis snapshots for the current public lottery periods."""
from __future__ import annotations

import json
import logging
import time


SNAPSHOT_PREFIX = "sat:lottery:snapshot:"
logger = logging.getLogger(__name__)


def snapshot_key(game_type: str) -> str:
    return f"{SNAPSHOT_PREFIX}{game_type.strip().lower()}"


async def read_snapshot(redis, game_type: str) -> dict | None:
    if redis is None:
        return None
    try:
        raw = await redis.get(snapshot_key(game_type))
    except Exception:
        logger.warning("Lottery Redis snapshot read failed; using PostgreSQL fallback", exc_info=True)
        return None
    if not raw:
        return None
    try:
        snapshot = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(snapshot, dict):
        return None
    now_ms = int(time.time() * 1000)
    period_end = int(snapshot.get("periodEnd") or now_ms)
    snapshot["serverTime"] = now_ms
    snapshot["remainingSeconds"] = max(0, int((period_end - now_ms) / 1000))
    if snapshot.get("status") in {"OPEN", "SEALED"} and period_end <= now_ms:
        snapshot["status"] = "SETTLING"
    return snapshot


async def write_snapshot(redis, game_type: str, snapshot: dict, ttl_seconds: int) -> None:
    await redis.set(snapshot_key(game_type), json.dumps(snapshot, separators=(",", ":")),
        ex=max(60, int(ttl_seconds)))
