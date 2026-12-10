"""Redis-only authoritative hot-path state for Aviator."""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger("sat_gaming.aviator.redis")
PREFIX = "aviator:"
ROUND_KEY = f"{PREFIX}round:current"
ROUND_STATE_TTL_SECONDS = 3600
EVENTS_CHANNEL = f"{PREFIX}events"
LEADER_KEY = f"{PREFIX}leader"
ACTION_SCRIPTS = ("place_bet", "cashout", "cancel_bet", "promote_bets", "crash_round")
SCRIPT_DIR = Path(__file__).resolve().parents[1] / "redis_scripts"
_SHAS: dict[str, str] = {}


def wallet_key(user_id: int) -> str:
    return f"{PREFIX}wallet:{int(user_id)}"


def bets_key(round_id: int) -> str:
    return f"{PREFIX}bets:{int(round_id)}"


def idempotency_key(user_id: int, key: str) -> str:
    return f"{PREFIX}action:{int(user_id)}:{key}"


async def preload_scripts(redis: Any) -> dict[str, str]:
    """Load scripts for EVALSHA use after the shared Redis client starts."""
    loaded = {}
    for name in ACTION_SCRIPTS:
        source = (SCRIPT_DIR / f"aviator_{name}.lua").read_text(encoding="utf-8")
        loaded[name] = await redis.script_load(source)
    _SHAS.update(loaded)
    return dict(_SHAS)


def script_sha(name: str) -> str:
    try:
        return _SHAS[name]
    except KeyError as exc:
        raise RuntimeError("Aviator Lua scripts have not been preloaded") from exc


async def _evalsha(redis: Any, name: str, numkeys: int, *args) -> Any:
    try:
        return await redis.evalsha(script_sha(name), numkeys, *args)
    except Exception as exc:
        if "NOSCRIPT" not in str(exc).upper():
            raise
        source = (SCRIPT_DIR / f"aviator_{name}.lua").read_text(encoding="utf-8")
        sha = await redis.script_load(source)
        _SHAS[name] = sha
        return await redis.evalsha(sha, numkeys, *args)


async def place_bet(redis: Any, *, user_id: int, panel: int, amount_minor: int,
                    request_key: str, auto_cashout_minor: int | None = None) -> dict:
    result = await _evalsha(redis, "place_bet", 5,
        ROUND_KEY, wallet_key(user_id), idempotency_key(user_id, request_key),
        EVENTS_CHANNEL, f"{PREFIX}stream:events",
        int(user_id), int(panel), int(amount_minor), str(request_key), f"{PREFIX}bets:",
        int(auto_cashout_minor or 0))
    return _decode_result(result)


async def cancel_bet(redis: Any, *, user_id: int, panel: int, request_key: str) -> dict:
    result = await _evalsha(redis, "cancel_bet", 5,
        ROUND_KEY, wallet_key(user_id), idempotency_key(user_id, request_key),
        EVENTS_CHANNEL, f"{PREFIX}stream:events",
        int(user_id), int(panel), f"{PREFIX}bets:", str(request_key))
    return _decode_result(result)


async def cashout(redis: Any, *, user_id: int, panel: int, round_id: int,
                  request_key: str, growth_rate: float) -> dict:
    result = await _evalsha(redis, "cashout", 4,
        ROUND_KEY, wallet_key(user_id), idempotency_key(user_id, request_key), EVENTS_CHANNEL,
        int(round_id), int(user_id), int(panel), float(growth_rate), f"{PREFIX}bets:",
        str(request_key), f"{PREFIX}stream:events")
    return _decode_result(result)


async def promote_bets(redis: Any, round_id: int, start_ts_ms: int, crash_ts_ms: int,
                       growth_rate: float) -> dict:
    result = await _evalsha(redis, "promote_bets", 4,
        ROUND_KEY, bets_key(round_id), f"{PREFIX}stream:events", EVENTS_CHANNEL,
        int(round_id), int(start_ts_ms), int(crash_ts_ms), float(growth_rate))
    return _decode_result(result)


async def crash_round(redis: Any, round_id: int, crash_ts_ms: int) -> dict:
    result = await _evalsha(redis, "crash_round", 3,
        ROUND_KEY, bets_key(round_id), f"{PREFIX}stream:events", int(round_id), int(crash_ts_ms), EVENTS_CHANNEL)
    return _decode_result(result)


def _decode_result(result: Any) -> dict:
    if isinstance(result, bytes):
        result = result.decode("utf-8")
    if isinstance(result, str):
        return json.loads(result)
    if isinstance(result, dict):
        return result
    raise RuntimeError("Unexpected Aviator Redis script response")


async def set_wallet_balance(redis: Any, user_id: int, balance_minor: int) -> None:
    """Initialize the per-user Aviator virtual wallet from durable storage."""
    await redis.set(wallet_key(user_id), int(balance_minor), nx=True)


async def get_wallet_balance(redis: Any, user_id: int) -> int | None:
    value = await redis.get(wallet_key(user_id))
    return int(value) if value is not None else None


async def publish_event(redis: Any, event: dict) -> None:
    payload = json.dumps(event, separators=(",", ":"))
    await redis.publish(EVENTS_CHANNEL, payload)
    await redis.xadd(f"{PREFIX}stream:events", {"event": payload})


async def write_round(redis: Any, *, round_id: int, state: str, start_ts_ms: int,
                      crash_point: float) -> None:
    """Store secret round outcome in Redis; never include it in client events."""
    await redis.hset(ROUND_KEY, mapping={
        "round_id": int(round_id), "state": state, "start_ts": int(start_ts_ms),
        "crash_point": f"{float(crash_point):.2f}",
    })
    await redis.expire(ROUND_KEY, 24 * 60 * 60)


async def round_snapshot(redis: Any, user_id: int) -> dict:
    current = await redis.hgetall(ROUND_KEY)
    if not current:
        return {"round_id": 0, "state": "BOOTING", "start_ts": 0, "bets": [],
            "ends_ts": 0, "balance_minor": await get_wallet_balance(redis, user_id) or 0,
            "history": []}
    current = {key.decode() if isinstance(key, bytes) else key:
        value.decode() if isinstance(value, bytes) else value for key, value in current.items()}
    rid = int(current["round_id"])
    field_prefix = f"{int(user_id)}:"
    pipeline = redis.pipeline(transaction=False)
    for round_id in (rid, rid + 1):
        for panel in (1, 2):
            pipeline.hget(bets_key(round_id), f"{field_prefix}{panel}")
    raw_bets = await pipeline.execute()
    mine = []
    for value in raw_bets:
        if value is not None:
            mine.append(json.loads(value))
    snapshot = {"round_id": rid, "state": current["state"],
        "start_ts": int(current.get("start_ts", 0)), "ends_ts": int(current.get("ends_ts", 0)),
        "crashed_ts": int(current.get("crashed_ts", 0)),
        "crash_ts": int(current.get("crash_ts", 0)),
        "server_seed_hash": current.get("server_seed_hash"), "bets": mine,
        "balance_minor": await get_wallet_balance(redis, user_id) or 0,
        "history": [float(value) for value in await redis.lrange(f"{PREFIX}rounds:recent", 0, 19)]}
    if current["state"] == "CRASHED":
        snapshot.update(crash_point=float(current.get("crash_point", 1)),
            server_seed=current.get("server_seed"), client_seed=current.get("client_seed"),
            nonce=int(current.get("nonce", 0)))
    return snapshot
