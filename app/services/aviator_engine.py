"""Redis-leased single-authority Aviator round state machine."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import secrets
import subprocess
import time
from pathlib import Path
from collections.abc import Awaitable, Callable
from typing import Any

from app.services import aviator_fair, aviator_redis
from app.services import aviator_persistence
from app.services.aviator_rounds import round_fields
from app.services.aviator_persistence import (consume_stream, persist_engine_epoch,
    recover_stuck_bets)
from app.config import settings

logger = logging.getLogger("sat_gaming.aviator.engine")
BETTING_SECONDS = float(settings.AVIATOR_BETTING_SECONDS)
CRASH_PAUSE_SECONDS = 3.0
LEADER_TTL_SECONDS = 8
LEADER_RENEW_SECONDS = 2.0
CLIENT_SEED = os.getenv("AVIATOR_CLIENT_SEED", "aviator-client-v1")
EventHandler = Callable[[dict], Awaitable[None]]

_RENEW_SCRIPT = "if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('EXPIRE', KEYS[1], ARGV[2]) else return 0 end"
_RELEASE_SCRIPT = "if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) else return 0 end"
_worker_leader_state = "not_monitored"


def engine_mode() -> str:
    return settings.AVIATOR_ENGINE_MODE


def git_commit_hash() -> str:
    """Return the build commit without requiring Git in deployed containers."""
    for name in ("RENDER_GIT_COMMIT", "GIT_COMMIT", "SOURCE_VERSION"):
        value = os.getenv(name, "").strip()
        if value:
            return value[:12]
    repository = Path(__file__).resolve().parents[2]
    try:
        return subprocess.check_output(["git", "rev-parse", "--short=12", "HEAD"],
            cwd=repository, stderr=subprocess.DEVNULL, text=True, timeout=2).strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def engine_status() -> dict[str, str]:
    mode = engine_mode()
    leader = _worker_leader_state if mode == "worker" else "not_applicable"
    return {"engine_mode": mode, "wallet_mode": settings.AVIATOR_WALLET_MODE,
        "worker_leader": leader}


def worker_leader_gauges(state: str) -> dict[str, float]:
    return {
        "aviator_engine_worker_leader_active": 1.0 if state == "active" else 0.0,
        "aviator_engine_redis_reachable": 0.0 if state == "redis_unreachable" else 1.0,
    }


async def read_worker_leader_state(redis) -> str:
    """Return a secret-free worker lease status suitable for health and metrics."""
    if redis is None:
        return "redis_unreachable"
    try:
        return "active" if await redis.get(aviator_redis.LEADER_KEY) else "missing"
    except Exception:
        return "redis_unreachable"


async def check_worker_leader(redis_provider, prior: str | None = None) -> str:
    """Refresh the safe leader gauge and emit a log only when its state changes."""
    global _worker_leader_state
    state = await read_worker_leader_state(redis_provider())
    _worker_leader_state = state
    try:
        from app.workers.metrics import publish
        await asyncio.to_thread(publish, "aviator_engine", worker_leader_gauges(state))
    except Exception:
        logger.exception("Could not publish Aviator worker leader status")
    if state != prior:
        if state == "active":
            logger.info("Aviator worker leader status=active")
        else:
            logger.warning("Aviator worker leader status=%s; no scheduler authority is confirmed", state)
    return state


async def monitor_worker_leader(redis_provider, interval_seconds: float = 5.0) -> None:
    """Warn and publish a gauge while API fan-out is configured for worker mode."""
    prior = None
    while True:
        prior = await check_worker_leader(redis_provider, prior)
        await asyncio.sleep(interval_seconds)


def _bytes(value: Any) -> str:
    return value.decode() if isinstance(value, bytes) else str(value)


async def redis_now_ms(redis: Any) -> int:
    seconds, microseconds = await redis.time()
    return int(seconds) * 1000 + int(microseconds) // 1000


async def _subscribe(redis: Any, handler: EventHandler,
                     on_connected: EventHandler | None = None) -> None:
    while True:
        pubsub = redis.pubsub()
        try:
            await pubsub.subscribe(aviator_redis.EVENTS_CHANNEL)
            if on_connected is not None:
                await on_connected({"t": "subscriber_ready"})
            async for message in pubsub.listen():
                if message.get("type") != "message":
                    continue
                try:
                    event = json.loads(message["data"])
                    await handler(event)
                except Exception:
                    logger.exception("Aviator event fanout failed")
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Aviator event subscription interrupted")
            await asyncio.sleep(1)
        finally:
            try:
                await pubsub.aclose()
            except Exception:
                pass


async def _new_betting_round(redis: Any, previous: dict[str, Any],
                             lease_token: str, epoch: int) -> dict:
    previous_id = int(previous.get("round_id") or 0)
    previous_state = _bytes(previous.get("state", "")) if previous else ""
    fields = await asyncio.to_thread(aviator_persistence.prepare_round, previous_id, epoch,
        int(BETTING_SECONDS * 1000), CLIENT_SEED)
    rid = fields["round_id"]
    public = round_fields(rid, fields["state"])
    if fields["state"] == "RUNNING":
        # A lost Redis hash must not reopen a flight that Postgres already started.
        fields["crash_ts"] = fields["start_ts"] + int(
            aviator_fair.time_to_crash(float(fields["crash_point"])) * 1000)
        public.update(t="start", ts=fields["start_ts"], k=aviator_fair.AVIATOR_GROWTH_RATE)
        stream = {"op": "round_start", "rid": rid, "started_at_ms": fields["start_ts"]}
    else:
        public.update(t="betting", ends=fields["ends_ts"], hash=fields["server_seed_hash"])
        stream = {"op": "round_open", "rid": rid, "betting_ends_at_ms": fields["ends_ts"],
            **{key: fields[key] for key in ("server_seed", "server_seed_hash", "client_seed",
                "nonce", "crash_point")}}
    result = await aviator_redis.open_round(redis, fields,
        stream_event=json.dumps(stream, separators=(",", ":")), event=public, expected_round_id=previous_id,
        expected_state=previous_state, lease_token=lease_token, epoch=epoch)
    if not result.get("ok"):
        raise RuntimeError(f"Aviator new-round transition rejected: {result.get('error', 'unknown')}")
    return fields


async def _start_flight(redis: Any, current: dict[str, Any], now_ms: int,
                        lease_token: str, epoch: int) -> dict:
    round_id = int(current["round_id"])
    start = await asyncio.to_thread(aviator_persistence.start_round_if_due, round_id, epoch)
    if not start.get("ok"):
        logger.warning("aviator.round.takeoff_wait round_id=%s reason=%s",
            round_id, start.get("reason"))
        if start.get("reason") == "round_not_projected":
            # A previous leader may have left Redis ahead of its durable row.
            # Close that orphan by replacing it with a fresh committed round.
            return await _new_betting_round(redis, current, lease_token, epoch)
        return current
    started_at_ms = int(start["started_at_ms"])
    crash_at = started_at_ms + int(aviator_fair.time_to_crash(float(current["crash_point"])) * 1000)
    result = await aviator_redis.promote_bets(redis, round_id, started_at_ms, crash_at,
        aviator_fair.AVIATOR_GROWTH_RATE, lease_token=lease_token, epoch=epoch)
    if not result.get("ok"):
        return current
    current.update(state="RUNNING", start_ts=started_at_ms)
    current["crash_ts"] = crash_at
    current["epoch"] = epoch
    return current


async def _process_phase(redis: Any, *, lease_token: str, epoch: int) -> float:
    """Advance at a phase boundary, returning seconds until the next boundary."""
    current = await redis.hgetall(aviator_redis.ROUND_KEY)
    current = {_bytes(key): value for key, value in current.items()}
    state = _bytes(current.get("state", ""))
    now_ms = await redis_now_ms(redis)
    rid = int(current.get("round_id", 0))
    if state == "BETTING":
        ends = int(current["ends_ts"])
        if now_ms < ends:
            return (ends - now_ms) / 1000
        updated = await _start_flight(redis, current, now_ms, lease_token, epoch)
        if updated.get("state") == "BETTING":
            return max(0.0, (int(updated["ends_ts"]) - await redis_now_ms(redis)) / 1000)
        if updated.get("state") != "RUNNING":
            return 0.05
        crash_at = int(updated["crash_ts"])
        return max(0.0, (crash_at - await redis_now_ms(redis)) / 1000)

    if state == "RUNNING":
        start = int(current["start_ts"])
        crash_point = float(current["crash_point"])
        crash_at = int(current.get("crash_ts") or
            (start + int(aviator_fair.time_to_crash(crash_point) * 1000)))
        if now_ms < crash_at:
            return (crash_at - now_ms) / 1000
        if not await asyncio.to_thread(aviator_persistence.crash_round_in_postgres,
                rid, crash_at, epoch):
            if not await asyncio.to_thread(aviator_persistence.engine_round_exists, rid, epoch):
                opened = await _new_betting_round(redis, current, lease_token, epoch)
                return max(0.0, (int(opened["ends_ts"]) - await redis_now_ms(redis)) / 1000)
            return 0.05
        result = await aviator_redis.crash_round(redis, rid, crash_at,
            lease_token=lease_token, epoch=epoch)
        if not result.get("ok"):
            return 0.05
        return CRASH_PAUSE_SECONDS

    if state == "CRASHED":
        crashed = int(current.get("crashed_ts") or now_ms)
        resume_at = crashed + int(CRASH_PAUSE_SECONDS * 1000)
        if now_ms < resume_at:
            return (resume_at - now_ms) / 1000
    elif current:
        logger.error("Unexpected Aviator round state=%s; restarting betting state", state)
    opened = await _new_betting_round(redis, current, lease_token, epoch)
    boundary = opened.get("crash_ts", opened["ends_ts"])
    return max(0.0, (boundary - await redis_now_ms(redis)) / 1000)


async def _renew_leader(redis: Any, token: str, lost: asyncio.Event) -> None:
    try:
        while True:
            await asyncio.sleep(LEADER_RENEW_SECONDS)
            if not await redis.eval(_RENEW_SCRIPT, 1, aviator_redis.LEADER_KEY,
                                    token, LEADER_TTL_SECONDS):
                lost.set()
                return
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("Aviator leader lease renewal failed")
        lost.set()


async def _lead_until_lost(redis: Any, token: str, epoch: int, lost: asyncio.Event) -> None:
    renewer = asyncio.create_task(_renew_leader(redis, token, lost), name="aviator-leader-lease")
    writer = asyncio.create_task(consume_stream(redis, f"writer-{token[:12]}", epoch),
        name="aviator-history-writer")
    logger.info("startup.aviator_runtime commit=%s engine_mode=worker wallet_mode=%s projector_started=true engine_leader=true leader_epoch=%s",
        git_commit_hash(), settings.AVIATOR_WALLET_MODE, epoch)
    try:
        await asyncio.to_thread(recover_stuck_bets, epoch)
    except Exception:
        logger.exception("Aviator startup stuck-bet recovery pass failed")
    try:
        current = await redis.hgetall(aviator_redis.ROUND_KEY)
        current = {_bytes(key): value for key, value in current.items()}
        if current and _bytes(current.get("state", "")) in {"BETTING", "RUNNING"}:
            round_id = int(current.get("round_id", 0))
            if round_id and not await asyncio.to_thread(
                    aviator_persistence.engine_round_exists, round_id, epoch):
                logger.warning("aviator.round_abandoned closing Redis-only round_id=%s", round_id)
                await _new_betting_round(redis, current, token, epoch)
    except Exception:
        logger.exception("Aviator Redis snapshot recovery failed; relinquishing round authority")
        lost.set()
    last_recovery = time.monotonic()
    try:
        while not lost.is_set():
            if writer.done():
                try:
                    writer.result()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.exception("Aviator projection worker stopped; relinquishing round authority")
                    await _mark_projector_down(redis, exc)
                else:
                    logger.error("Aviator projection worker exited unexpectedly; relinquishing round authority")
                    await _mark_projector_down(redis, RuntimeError("projector exited unexpectedly"))
                lost.set()
                break
            if time.monotonic() - last_recovery >= 5.0:
                try:
                    await asyncio.to_thread(recover_stuck_bets, epoch)
                except Exception:
                    logger.exception("Aviator stuck-bet recovery pass failed")
                last_recovery = time.monotonic()
            delay = max(0.01, await _process_phase(redis, lease_token=token, epoch=epoch))
            try:
                await asyncio.wait_for(lost.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass
    finally:
        renewer.cancel()
        writer.cancel()
        try:
            await renewer
        except asyncio.CancelledError:
            pass
        try:
            await writer
        except asyncio.CancelledError:
            pass
        logger.info("aviator.projector.stopped commit=%s leader_epoch=%s",
            git_commit_hash(), epoch)
        await _mark_projector_down(redis, RuntimeError("projector stopped with worker leadership"))
        await redis.eval(_RELEASE_SCRIPT, 1, aviator_redis.LEADER_KEY, token)


async def _mark_projector_down(redis: Any, error: Exception) -> None:
    """Fail closed immediately when the projection task exits."""
    try:
        await redis.hset(aviator_redis.PROJECTION_METRICS_KEY, mapping={
            "projection_status": "down",
            "projection_error": type(error).__name__,
        })
        await redis.set(aviator_redis.PROJECTION_HEALTH_KEY, "down",
            ex=aviator_persistence.PROJECTION_HEARTBEAT_TTL_SECONDS)
        await redis.set(aviator_redis.PROJECTION_LAG_KEY,
            aviator_redis.PROJECTION_MAX_LAG_MS + 1,
            ex=aviator_persistence.PROJECTION_HEARTBEAT_TTL_SECONDS)
    except Exception:
        logger.exception("Could not publish Aviator projector-down health state")


async def run_aviator(redis: Any, handler: EventHandler) -> None:
    """Run one local subscriber and one Redis-leased state-machine contender."""
    await run_aviator_with_mode(redis, handler, scheduler_enabled=True)


async def run_aviator_with_mode(redis: Any, handler: EventHandler, *, scheduler_enabled: bool,
                                on_connected: EventHandler | None = None) -> None:
    """Keep API event fan-out alive without starting a second scheduler."""
    await aviator_redis.preload_scripts(redis)
    subscriber = asyncio.create_task(_subscribe(redis, handler, on_connected),
        name="aviator-event-subscriber")
    try:
        if not scheduler_enabled:
            await asyncio.Future()
        while True:
            token = secrets.token_urlsafe(24)
            try:
                epoch = await aviator_redis.acquire_leader(redis, token, LEADER_TTL_SECONDS)
                if epoch:
                    provisional_lease = f"{token}:{int(epoch)}"
                    try:
                        durable_epoch = await asyncio.to_thread(persist_engine_epoch, int(epoch))
                        if not await aviator_redis.reconcile_leader_epoch(redis,
                                provisional_lease, token, durable_epoch, LEADER_TTL_SECONDS):
                            raise RuntimeError("Aviator lease expired before its durable epoch was installed")
                        lease_token = f"{token}:{durable_epoch}"
                        logger.info("Aviator round authority acquired durable epoch=%s", durable_epoch)
                        await _lead_until_lost(redis, lease_token, durable_epoch, asyncio.Event())
                    except Exception:
                        try:
                            await redis.eval(_RELEASE_SCRIPT, 1, aviator_redis.LEADER_KEY, provisional_lease)
                        except Exception:
                            logger.exception("Could not release provisional Aviator lease")
                        raise
                else:
                    await asyncio.sleep(1)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Aviator Redis round loop failed; retrying")
                await asyncio.sleep(1)
    finally:
        subscriber.cancel()
        try:
            await subscriber
        except asyncio.CancelledError:
            pass
