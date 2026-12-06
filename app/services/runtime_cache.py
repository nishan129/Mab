"""Small TTL cache shared by API and worker processes when Redis is configured."""
from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any
import inspect

from app.config import settings

logger = logging.getLogger(__name__)
_lock = threading.RLock()
_memory: dict[str, tuple[float, str]] = {}
_redis = None
_redis_checked = False


def _client():
    global _redis, _redis_checked
    if _redis_checked:
        return _redis
    _redis_checked = True
    if not settings.REDIS_URL:
        return None
    try:
        from redis import Redis
        _redis = Redis.from_url(settings.REDIS_URL.get_secret_value(), decode_responses=True,
                                socket_connect_timeout=0.3, socket_timeout=0.3)
        _redis.ping()
    except Exception:
        logger.warning("Redis cache unavailable; using process-local TTL cache", exc_info=True)
        _redis = None
    return _redis


def get_json(key: str) -> Any | None:
    client = _client()
    try:
        raw = client.get(key) if client else None
    except Exception:
        client = None
        raw = None
    if raw is None and client is None:
        with _lock:
            item = _memory.get(key)
            if not item:
                return None
            expires, raw = item
            if expires <= time.monotonic():
                _memory.pop(key, None)
                return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return None


def set_json(key: str, value: Any, ttl_seconds: int) -> None:
    raw = json.dumps(value, separators=(",", ":"))
    client = _client()
    if client:
        try:
            client.set(key, raw, ex=ttl_seconds)
            return
        except Exception:
            logger.warning("Redis cache write failed; using process-local cache", exc_info=True)
    with _lock:
        _memory[key] = (time.monotonic() + ttl_seconds, raw)


def delete_prefix(prefix: str) -> None:
    client = _client()
    if client:
        try:
            keys = list(client.scan_iter(match=f"{prefix}*", count=200))
            if keys:
                client.delete(*keys)
        except Exception:
            logger.warning("Redis cache invalidation failed", exc_info=True)
    with _lock:
        for key in [key for key in _memory if key.startswith(prefix)]:
            _memory.pop(key, None)


async def cache_json(key, ttl_seconds, loader):
    cached = get_json(key)
    if cached is not None:
        return cached
    value = loader()
    if inspect.isawaitable(value):
        value = await value
    set_json(key, value, ttl_seconds)
    return value
