"""Small TTL cache shared by API and worker processes when Redis is configured."""
from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any

from app.config import settings

logger = logging.getLogger(__name__)
_lock = threading.RLock()
_client_lock = threading.RLock()
_memory: dict[str, tuple[float, str]] = {}
_redis = None
_redis_retry_after = 0.0
_redis_failure_logged = False
_REDIS_RETRY_SECONDS = 5.0


def _redis_unavailable(client, exc: Exception, operation: str) -> None:
    """Fall back locally and allow a later request to retry Redis."""
    global _redis, _redis_retry_after, _redis_failure_logged
    with _client_lock:
        if client is None or _redis is client:
            _redis = None
        _redis_retry_after = time.monotonic() + _REDIS_RETRY_SECONDS
        if not _redis_failure_logged:
            logger.warning("Redis runtime cache %s failed; using process-local TTL cache error_type=%s",
                operation, type(exc).__name__)
            _redis_failure_logged = True
def _redis_recovered() -> None:
    global _redis_failure_logged
    with _client_lock:
        _redis_failure_logged = False


def _client():
    global _redis, _redis_retry_after, _redis_failure_logged
    if not settings.REDIS_URL:
        return None
    if _redis is not None:
        return _redis
    if time.monotonic() < _redis_retry_after:
        return None
    with _client_lock:
        if _redis is not None:
            return _redis
        if time.monotonic() < _redis_retry_after:
            return None
        client = None
        try:
            from redis import Redis
            client = Redis.from_url(settings.REDIS_URL.get_secret_value(), decode_responses=True,
                socket_connect_timeout=0.3, socket_timeout=0.3)
            client.ping()
            _redis = client
            _redis_retry_after = 0.0
            _redis_recovered()
            return _redis
        except Exception as exc:
            _redis = None
            _redis_retry_after = time.monotonic() + _REDIS_RETRY_SECONDS
            if not _redis_failure_logged:
                logger.warning("Redis runtime cache ping failed; using process-local TTL cache error_type=%s",
                    type(exc).__name__)
                _redis_failure_logged = True
            if client is not None:
                try:
                    client.close()
                except Exception:
                    pass
            return None


def get_json(key: str) -> Any | None:
    client = _client()
    try:
        raw = client.get(key) if client else None
        if client:
            _redis_recovered()
    except Exception as exc:
        _redis_unavailable(client, exc, "read")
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
            _redis_recovered()
            return
        except Exception as exc:
            _redis_unavailable(client, exc, "write")
    with _lock:
        _memory[key] = (time.monotonic() + ttl_seconds, raw)


def delete_prefix(prefix: str) -> None:
    client = _client()
    if client:
        try:
            keys = list(client.scan_iter(match=f"{prefix}*", count=200))
            if keys:
                client.delete(*keys)
            _redis_recovered()
        except Exception as exc:
            _redis_unavailable(client, exc, "invalidation")
    with _lock:
        for key in [key for key in _memory if key.startswith(prefix)]:
            _memory.pop(key, None)


def cache_json(key: str, ttl_seconds: int, compute):
    cached = get_json(key)
    if cached is not None:
        return cached
    value = compute()
    set_json(key, value, ttl_seconds)
    return value
