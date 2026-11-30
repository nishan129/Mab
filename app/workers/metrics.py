"""Minimal shared worker gauges, exported in Prometheus text format."""
from __future__ import annotations
import logging
import threading
import uuid
from app.config import settings

logger = logging.getLogger(__name__)
_instance = uuid.uuid4().hex
_local: dict[str, dict[str, float]] = {}
_redis = None
_lock = threading.Lock()


def _client():
    global _redis
    if _redis is False:
        return None
    if _redis is None and settings.REDIS_URL:
        try:
            from redis import Redis
            _redis = Redis.from_url(settings.REDIS_URL.get_secret_value(), decode_responses=True,
                                    socket_connect_timeout=0.3, socket_timeout=0.3)
            _redis.ping()
        except Exception:
            logger.exception("Redis metrics backend unavailable")
            _redis = False
    return _redis if _redis is not False else None


def publish(worker: str, values: dict[str, float]) -> None:
    with _lock:
        _local[worker] = values
    client = _client()
    if client:
        try:
            import json
            client.set(f"sat:metrics:{worker}:{_instance}", json.dumps({"worker": worker, "instance": _instance, "values": values}), ex=90)
        except Exception:
            logger.exception("Could not publish worker metrics")


def prometheus_text() -> str:
    import json
    rows: list[tuple[str, str, dict[str, float]]] = []
    client = _client()
    if client:
        try:
            for key in client.scan_iter(match="sat:metrics:*", count=200):
                value = client.get(key)
                if value:
                    item = json.loads(value)
                    rows.append((item["worker"], item.get("instance", "unknown"), item["values"]))
        except Exception:
            logger.exception("Could not read worker metrics")
    if not rows:
        with _lock:
            rows = [(worker, _instance, values) for worker, values in _local.items()]
    lines = []
    for worker, instance, values in rows:
        for name, value in values.items():
            lines.append(f"sat_{name}{{worker=\"{worker}\",instance=\"{instance}\"}} {value}")
    return "\n".join(lines) + "\n"
