"""Minimal shared worker gauges, exported in Prometheus text format."""
from __future__ import annotations
import logging
import threading
import uuid
import re
from collections import deque
from app.config import settings

logger = logging.getLogger(__name__)
_instance = uuid.uuid4().hex
_local: dict[str, dict[str, float]] = {}
_local_counters: dict[str, float] = {}
_process_counters: dict[str, float] = {}
_aviator_action_samples = {action: deque(maxlen=20_000) for action in ("bet", "cancel", "cashout")}
_aviator_action_totals = {action: 0 for action in _aviator_action_samples}
_aviator_action_stage_samples = {
    (boundary, action, mode): deque(maxlen=20_000)
    for boundary in ("redis_lua", "action_ack")
    for action in ("bet", "cancel", "cashout")
    for mode in ("legacy", "main")
}
_websocket_fanout_samples = deque(maxlen=20_000)
_websocket_fanout_total = 0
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


def increment_counter(name: str) -> float:
    """Increment a low-cardinality process-shared counter in Redis when available."""
    if not re.fullmatch(r"[a-zA-Z_:][a-zA-Z0-9_:]*", name):
        raise ValueError("Invalid Prometheus counter name")
    with _lock:
        _local_counters[name] = _local_counters.get(name, 0.0) + 1.0
        local_value = _local_counters[name]
    client = _client()
    if client:
        try:
            return float(client.incr(f"sat:counter:{name}"))
        except Exception:
            logger.exception("Could not increment worker metric counter %s", name)
    return local_value


def observe_aviator_action_duration(action: str, duration_ms: float) -> None:
    """Store a process-local rolling sample without adding a hot-path Redis call."""
    if action not in _aviator_action_samples:
        raise ValueError("Unknown Aviator action")
    with _lock:
        _aviator_action_samples[action].append(max(0.0, float(duration_ms)))
        _aviator_action_totals[action] += 1


def observe_aviator_action_stage(action: str, boundary: str, mode: str, duration_ms: float) -> None:
    """Store a bounded process-local Aviator latency sample without Redis I/O."""
    key = (boundary, action, mode)
    if key not in _aviator_action_stage_samples:
        raise ValueError("Unknown Aviator action timing dimensions")
    with _lock:
        _aviator_action_stage_samples[key].append(max(0.0, float(duration_ms)))


def increment_process_counter(name: str) -> None:
    if not re.fullmatch(r"[a-zA-Z_:][a-zA-Z0-9_:]*", name):
        raise ValueError("Invalid Prometheus counter name")
    with _lock:
        _process_counters[name] = _process_counters.get(name, 0.0) + 1.0


def observe_websocket_fanout_lag(duration_ms: float) -> None:
    global _websocket_fanout_total
    with _lock:
        _websocket_fanout_samples.append(max(0.0, float(duration_ms)))
        _websocket_fanout_total += 1


def database_pool_values(engine) -> dict[str, float]:
    pool = engine.pool
    size = float(pool.size()) if hasattr(pool, "size") else 0.0
    checked_out = float(pool.checkedout()) if hasattr(pool, "checkedout") else 0.0
    overflow = float(pool.overflow()) if hasattr(pool, "overflow") else 0.0
    capacity = size + max(0.0, float(settings.DB_MAX_OVERFLOW))
    return {
        "db_pool_size": size,
        "db_pool_checked_out": checked_out,
        "db_pool_overflow": overflow,
        "db_pool_capacity": capacity,
        "db_pool_saturation_ratio": checked_out / capacity if capacity else 0.0,
    }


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
    counters: dict[str, float] = {}
    if client:
        try:
            for key in client.scan_iter(match="sat:counter:*", count=200):
                value = client.get(key)
                if value is not None:
                    counters[key.rsplit(":", 1)[-1]] = float(value)
        except Exception:
            logger.exception("Could not read worker metric counters")
    if not counters:
        with _lock:
            counters = dict(_local_counters)
    for name, value in counters.items():
        lines.append(f"sat_{name} {value}")
    with _lock:
        process_counters = dict(_process_counters)
    for name, value in process_counters.items():
        lines.append(f'sat_{name}{{instance="{_instance}"}} {value}')
    if client:
        try:
            projection = client.hgetall("aviator:projection:metrics")
            for key, value in projection.items():
                key_text = key.decode() if isinstance(key, bytes) else str(key)
                value_text = value.decode() if isinstance(value, bytes) else str(value)
                if key_text in {"projection_lag_ms", "projection_pending_entries",
                                "projection_unread_entries", "projection_oldest_pending_age_ms"}:
                    lines.append(f"sat_{key_text} {float(value_text)}")
        except Exception:
            logger.exception("Could not read Aviator projection gauges")
    with _lock:
        action_samples = {action: list(samples) for action, samples in _aviator_action_samples.items()}
        action_totals = dict(_aviator_action_totals)
        action_stage_samples = {key: list(samples) for key, samples in _aviator_action_stage_samples.items()}
        fanout_samples = list(_websocket_fanout_samples)
        fanout_total = _websocket_fanout_total
    for action, samples in action_samples.items():
        if not samples:
            continue
        ordered = sorted(samples)
        lines.append(f'sat_aviator_action_samples{{action="{action}",instance="{_instance}"}} {len(ordered)}')
        lines.append(f'sat_aviator_action_observations_total{{action="{action}",instance="{_instance}"}} {action_totals[action]}')
        for percentile in (50, 95, 99):
            index = min(len(ordered) - 1, max(0, int((len(ordered) - 1) * percentile / 100)))
            lines.append(f'sat_aviator_action_duration_ms_p{percentile}{{action="{action}",instance="{_instance}"}} {ordered[index]:.3f}')
    for (boundary, action, mode), samples in action_stage_samples.items():
        if not samples:
            continue
        ordered = sorted(samples)
        labels = f'action="{action}",boundary="{boundary}",mode="{mode}",instance="{_instance}"'
        lines.append(f"sat_aviator_action_stage_samples{{{labels}}} {len(ordered)}")
        for percentile in (50, 95, 99):
            index = min(len(ordered) - 1, max(0, int((len(ordered) - 1) * percentile / 100)))
            lines.append(f"sat_aviator_action_stage_duration_ms_p{percentile}{{{labels}}} {ordered[index]:.3f}")
    if fanout_samples:
        ordered_fanout = sorted(fanout_samples)
        lines.append(f'sat_websocket_fanout_samples{{instance="{_instance}"}} {len(ordered_fanout)}')
        lines.append(f'sat_websocket_fanout_observations_total{{instance="{_instance}"}} {fanout_total}')
        for percentile in (50, 95, 99):
            index = min(len(ordered_fanout) - 1, max(0, int((len(ordered_fanout) - 1) * percentile / 100)))
            lines.append(f'sat_websocket_fanout_lag_ms_p{percentile}{{instance="{_instance}"}} {ordered_fanout[index]:.3f}')
    return "\n".join(lines) + "\n"
