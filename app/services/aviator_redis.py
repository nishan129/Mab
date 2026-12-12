"""Redis-only authoritative hot-path state for Aviator."""
from __future__ import annotations

import json
import hashlib
import logging
import os
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger("sat_gaming.aviator.redis")
PREFIX = "aviator:"
ROUND_KEY = f"{PREFIX}round:current"
ROUND_STATE_TTL_SECONDS = 3600
EVENTS_CHANNEL = f"{PREFIX}events"
LEADER_KEY = f"{PREFIX}leader"
LEADER_EPOCH_KEY = f"{PREFIX}leader:epoch"
EVENT_COUNTER_KEY = f"{PREFIX}event:counter"
PROJECTION_LAG_KEY = f"{PREFIX}projection:lag_ms"
PROJECTION_METRICS_KEY = f"{PREFIX}projection:metrics"
WALLET_STREAM_ANCHOR_KEY = f"{PREFIX}wallet:stream:anchor"
WALLET_PENDING_EVENTS_KEY = f"{PREFIX}wallet:pending_events"
WALLET_BET_REGISTRATIONS_KEY = f"{PREFIX}wallet:bet_registrations"
WALLET_REFUNDED_BETS_KEY = f"{PREFIX}wallet:refunded_bets"
WALLET_REPAIR_GROUP = f"{PREFIX}wallet-repair"
STREAM_MAX_ENTRIES = 500_000
PROJECTION_MAX_LAG_MS = 60_000
ACTION_IDEMPOTENCY_TTL_SECONDS = 7 * 24 * 60 * 60
ACTION_SCRIPTS = ("place_bet", "cashout", "cancel_bet", "claim_missing_registration", "promote_bets", "crash_round",
                  "acquire_leader", "open_round", "reconcile_leader_epoch")
SCRIPT_DIR = Path(__file__).resolve().parents[1] / "redis_scripts"
_SHAS: dict[str, str] = {}


def wallet_key(user_id: int) -> str:
    return f"{PREFIX}wallet:{int(user_id)}"


def bets_key(round_id: int) -> str:
    return f"{PREFIX}bets:{int(round_id)}"


def idempotency_key(user_id: int, key: str) -> str:
    return f"{PREFIX}action:{int(user_id)}:{key}"


def scoped_idempotency_key(user_id: int, action: str, key: str, enabled: bool) -> str:
    if enabled:
        return f"{PREFIX}action:{int(user_id)}:{action}:{key}"
    return idempotency_key(user_id, key)


def action_fingerprint(action: str, values: dict) -> str:
    payload = {"action": action, **values}
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(body.encode()).hexdigest()


def idempotency_enabled() -> bool:
    return os.getenv("AVIATOR_IDEMPOTENCY_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}


async def preload_scripts(redis: Any) -> dict[str, str]:
    """Load scripts for EVALSHA use after the shared Redis client starts."""
    loaded = {}
    for name in ACTION_SCRIPTS:
        source = (SCRIPT_DIR / f"aviator_{name}.lua").read_text(encoding="utf-8")
        loaded[name] = await redis.script_load(source)
    _SHAS.update(loaded)
    return dict(_SHAS)


async def acquire_leader(redis: Any, token: str, ttl_seconds: int) -> int | None:
    """Atomically take the lease and allocate the next fencing epoch."""
    result = await _evalsha(redis, "acquire_leader", 3,
        LEADER_KEY, LEADER_EPOCH_KEY, ROUND_KEY, token, int(ttl_seconds))
    value = int(result or 0)
    return value or None


async def reconcile_leader_epoch(redis: Any, provisional_lease: str, token: str,
                                 epoch: int, ttl_seconds: int) -> bool:
    result = await _evalsha(redis, "reconcile_leader_epoch", 3,
        LEADER_KEY, LEADER_EPOCH_KEY, ROUND_KEY,
        provisional_lease, token, int(epoch), int(ttl_seconds))
    return bool(result)


async def open_round(redis: Any, fields: dict, *, stream_event: str, event: dict,
                     expected_round_id: int, expected_state: str,
                     lease_token: str, epoch: int) -> dict:
    result = await _evalsha(redis, "open_round", 5,
        ROUND_KEY, f"{PREFIX}stream:events", EVENTS_CHANNEL, LEADER_KEY, LEADER_EPOCH_KEY,
        json.dumps(fields, separators=(",", ":")), stream_event,
        json.dumps(event, separators=(",", ":")), int(expected_round_id), expected_state,
        str(lease_token), int(epoch), ROUND_STATE_TTL_SECONDS)
    return _decode_result(result)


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


async def _timed_action(redis: Any, action: str, name: str, numkeys: int, *args,
        wallet_mode: str = "legacy") -> dict:
    """Measure the Redis action boundary plus response decode using local memory only."""
    started = time.perf_counter_ns()
    try:
        return _decode_result(await _evalsha(redis, name, numkeys, *args))
    finally:
        elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
        try:
            from app.workers.metrics import observe_aviator_action_duration
            observe_aviator_action_duration(action, elapsed_ms)
            from app.workers.metrics import observe_aviator_action_stage
            observe_aviator_action_stage(action, "redis_lua", wallet_mode, elapsed_ms)
        except Exception:
            logger.exception("Could not record Aviator action timing action=%s", action)


async def place_bet(redis: Any, *, user_id: int, panel: int, amount_minor: int,
                    request_key: str, auto_cashout_minor: int | None = None,
                    idempotency_enabled: bool = False, wallet_mode: str = "legacy",
                    bet_id: int | None = None, target_round: int | None = None,
                    expected_epoch: int | None = None, balance_minor: int | None = None,
                    balance_before_minor: int | None = None,
                    stream_anchor: str | None = None) -> dict:
    key = scoped_idempotency_key(user_id, "bet", request_key, idempotency_enabled) if request_key else f"{PREFIX}action:none"
    fingerprint = action_fingerprint("bet", {"user_id": int(user_id), "panel": int(panel),
        "amount_minor": int(amount_minor), "auto_cashout_minor": int(auto_cashout_minor or 0)})
    keys = [ROUND_KEY, wallet_key(user_id), key,
        EVENTS_CHANNEL, f"{PREFIX}stream:events", PROJECTION_LAG_KEY,
    ]
    if wallet_mode == "main":
        if None in (bet_id, target_round, expected_epoch, balance_minor, balance_before_minor, stream_anchor):
            raise ValueError("Main-wallet bet registration requires its committed bet and wallet state")
        keys.extend((LEADER_EPOCH_KEY, WALLET_STREAM_ANCHOR_KEY))
    args = (int(user_id), int(panel), int(amount_minor), str(request_key), f"{PREFIX}bets:",
        int(auto_cashout_minor or 0), int(idempotency_enabled), fingerprint,
        ACTION_IDEMPOTENCY_TTL_SECONDS, STREAM_MAX_ENTRIES, PROJECTION_MAX_LAG_MS)
    if wallet_mode == "main":
        args += (wallet_mode, str(bet_id), int(target_round), int(expected_epoch),
            int(balance_minor), int(balance_before_minor), str(stream_anchor))
    return await _timed_action(redis, "bet", "place_bet", len(keys), *keys, *args,
        wallet_mode=wallet_mode)


async def cancel_bet(redis: Any, *, user_id: int, panel: int, request_key: str,
                     idempotency_enabled: bool = False, expected_epoch: int = 0,
                     main_mode: bool = False, stream_anchor: str | None = None) -> dict:
    key = scoped_idempotency_key(user_id, "cancel", request_key, idempotency_enabled) if request_key else f"{PREFIX}action:none"
    fingerprint = action_fingerprint("cancel", {"user_id": int(user_id), "panel": int(panel)})
    keys = [ROUND_KEY, wallet_key(user_id), key,
        EVENTS_CHANNEL, f"{PREFIX}stream:events", PROJECTION_LAG_KEY]
    args = (int(user_id), int(panel), f"{PREFIX}bets:", str(request_key),
        int(idempotency_enabled), fingerprint, ACTION_IDEMPOTENCY_TTL_SECONDS,
        STREAM_MAX_ENTRIES, PROJECTION_MAX_LAG_MS)
    if main_mode:
        if stream_anchor is None:
            raise ValueError("Main-wallet cancel requires the verified Aviator stream anchor")
        keys.extend((LEADER_EPOCH_KEY, WALLET_STREAM_ANCHOR_KEY))
        args += (int(expected_epoch), 1, str(stream_anchor))
    return await _timed_action(redis, "cancel", "cancel_bet", len(keys), *keys, *args,
        wallet_mode="main" if main_mode else "legacy")


async def cashout(redis: Any, *, user_id: int, panel: int, round_id: int,
                  request_key: str, growth_rate: float,
                  idempotency_enabled: bool = False, main_mode: bool = False,
                  expected_epoch: int | None = None,
                  stream_anchor: str | None = None) -> dict:
    key = scoped_idempotency_key(user_id, "cashout", request_key, idempotency_enabled) if request_key else f"{PREFIX}action:none"
    fingerprint = action_fingerprint("cashout", {"user_id": int(user_id), "panel": int(panel),
        "round_id": int(round_id)})
    keys = [ROUND_KEY, wallet_key(user_id), key, EVENTS_CHANNEL,
        f"{PREFIX}stream:events", PROJECTION_LAG_KEY]
    args = (int(round_id), int(user_id), int(panel), float(growth_rate), f"{PREFIX}bets:",
        str(request_key), f"{PREFIX}stream:events", int(idempotency_enabled), fingerprint,
        ACTION_IDEMPOTENCY_TTL_SECONDS, STREAM_MAX_ENTRIES, PROJECTION_MAX_LAG_MS)
    if main_mode:
        if expected_epoch is None or stream_anchor is None:
            raise ValueError("Main-wallet cashout requires the verified epoch and stream anchor")
        keys.extend((LEADER_EPOCH_KEY, WALLET_STREAM_ANCHOR_KEY))
        args += ("main", int(expected_epoch), str(stream_anchor))
    return await _timed_action(redis, "cashout", "cashout", len(keys), *keys, *args,
        wallet_mode="main" if main_mode else "legacy")


async def claim_missing_registration(redis: Any, *, bet_id: int, user_id: int, panel: int,
        round_id: int, stream_anchor: str) -> dict:
    """Atomically fence a delayed registration before a repair refund is posted."""
    result = await _evalsha(redis, "claim_missing_registration", 5,
        bets_key(round_id), WALLET_BET_REGISTRATIONS_KEY, WALLET_REFUNDED_BETS_KEY,
        f"{PREFIX}stream:events", WALLET_STREAM_ANCHOR_KEY,
        str(bet_id), int(user_id), int(panel), int(round_id), str(stream_anchor))
    return _decode_result(result)


async def promote_bets(redis: Any, round_id: int, start_ts_ms: int, crash_ts_ms: int,
                       growth_rate: float, *, lease_token: str, epoch: int) -> dict:
    result = await _evalsha(redis, "promote_bets", 6,
        ROUND_KEY, bets_key(round_id), f"{PREFIX}stream:events", EVENTS_CHANNEL,
        LEADER_KEY, LEADER_EPOCH_KEY,
        int(round_id), int(start_ts_ms), int(crash_ts_ms), float(growth_rate),
        str(lease_token), int(epoch))
    return _decode_result(result)


async def crash_round(redis: Any, round_id: int, crash_ts_ms: int, *,
                      lease_token: str, epoch: int) -> dict:
    result = await _evalsha(redis, "crash_round", 5,
        ROUND_KEY, bets_key(round_id), f"{PREFIX}stream:events", LEADER_KEY, LEADER_EPOCH_KEY,
        int(round_id), int(crash_ts_ms), EVENTS_CHANNEL, str(lease_token), int(epoch))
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


async def round_snapshot(redis: Any, user_id: int, *, include_wallet_balance: bool = True) -> dict:
    current = await redis.hgetall(ROUND_KEY)
    if not current:
        return {"round_id": 0, "state": "BOOTING", "start_ts": 0, "bets": [],
            "ends_ts": 0, "balance_minor": (await get_wallet_balance(redis, user_id) or 0)
                if include_wallet_balance else 0,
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
        "balance_minor": (await get_wallet_balance(redis, user_id) or 0)
            if include_wallet_balance else 0,
        "history": [float(value) for value in await redis.lrange(f"{PREFIX}rounds:recent", 0, 19)]}
    if current["state"] == "CRASHED":
        snapshot.update(crash_point=float(current.get("crash_point", 1)),
            server_seed=current.get("server_seed"), client_seed=current.get("client_seed"),
            nonce=int(current.get("nonce", 0)))
    return snapshot
