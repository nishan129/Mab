"""Run `python -m app.workers.lottery_worker` as the dedicated lottery scheduler."""
from __future__ import annotations
import asyncio
import logging
import secrets
import time
from datetime import datetime

from sqlalchemy import func, select

from app.database import SessionLocal, engine, verify_database_ready
from app.models.lottery import LotteryBet, LotteryPeriod
from app.services.lottery_service import LotteryService
from app.services.lottery_service import LIVE_GAME_TYPES
from app.services.lottery_snapshot import SNAPSHOT_PREFIX, write_snapshot
from app.config import settings
from app.core.observability import initialize_sentry
from app.core.websocket_manager import ws_manager
from app.workers.leadership import (LOTTERY_LOCK_ID, LOTTERY_LEASE_RENEW_SECONDS,
    LeadershipLease, acquire_lottery_lease, advance_durable_epoch,
    advisory_leadership, release_lottery_lease, renew_lottery_lease)
from app.workers.metrics import publish
from app.workers.runtime import (bounded_backoff_seconds, heartbeat,
    install_shutdown_handlers, sleep_or_stop)
from app.workers.scheduler_ownership import lottery_owner_matches

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("lottery_worker")
initialize_sentry()


def _stats(session):
    oldest = session.execute(select(func.min(LotteryPeriod.end_time)).where(
        LotteryPeriod.status.in_(("OPEN", "SEALED")), LotteryPeriod.end_time <= datetime.utcnow()
    )).scalar()
    pending = session.execute(select(func.count(LotteryBet.id)).where(LotteryBet.status == "PENDING")).scalar_one()
    lag = max(0.0, (datetime.utcnow() - oldest).total_seconds()) if oldest else 0.0
    return lag, float(pending)


def _run_tick(leadership: LeadershipLease | None = None):
    with SessionLocal() as db:
        return LotteryService.tick(db, leadership=leadership)


def _read_stats():
    with SessionLocal() as db:
        return _stats(db)


async def _fanout(events):
    for event in events:
        if event.get("code") == "UPD_BALANCE":
            data = event["data"]
            await ws_manager.push_balance_update(data["userId"], data["cash"], data["deposit"], data["bonus"], data["wagerReq"], data["balance"])
        elif event.get("code") == "LOTTERY_BET_SETTLED":
            await ws_manager.send_personal_json(event["userId"], {"code": event["code"], "data": event["data"]})
        else:
            await ws_manager.broadcast_json(event)


async def run():
    stopping = install_shutdown_handlers()
    health_task = asyncio.create_task(heartbeat("lottery", stopping))
    if not lottery_owner_matches(settings.LOTTERY_TICK_OWNER, "worker"):
        logger.info("lottery scheduler is standby; LOTTERY_TICK_OWNER=%s", settings.LOTTERY_TICK_OWNER)
        try:
            await stopping.wait()
        finally:
            await asyncio.gather(health_task, return_exceptions=True)
        return
    redis = None
    if not settings.TESTING:
        if not settings.REDIS_URL:
            raise RuntimeError("REDIS_URL is required by the lottery worker")
        from redis.asyncio import Redis
        redis = Redis.from_url(settings.REDIS_URL.get_secret_value(), decode_responses=True,
            socket_connect_timeout=2, socket_timeout=2, health_check_interval=30)
        await redis.ping()
    await ws_manager.start()
    interval = max(0.1, settings_interval())
    try:
        while not stopping.is_set():
            if settings.TESTING:
                # Unit tests use the existing session lock as a deterministic local stand-in.
                with advisory_leadership(engine, LOTTERY_LOCK_ID, role="lottery") as leadership:
                    if leadership is None:
                        await sleep_or_stop(stopping, 1)
                    else:
                        await _run_leader(stopping, leadership, interval, lost=None, redis=None)
                continue

            token = secrets.token_urlsafe(32)
            try:
                if not await acquire_lottery_lease(redis, token):
                    await sleep_or_stop(stopping, 1)
                    continue
                leadership = await asyncio.to_thread(advance_durable_epoch, engine,
                    "lottery", token)
                if not await renew_lottery_lease(redis, token):
                    logger.warning("lottery Redis lease expired before leadership epoch was installed")
                    await release_lottery_lease(redis, token)
                    continue
                lost = asyncio.Event()
                renewer = asyncio.create_task(_renew_lease(redis, token, lost),
                    name="lottery-leader-lease")
                logger.info("lottery scheduler leadership acquired epoch=%d", leadership.epoch)
                try:
                    await _run_leader(stopping, leadership, interval, lost, redis)
                finally:
                    renewer.cancel()
                    await asyncio.gather(renewer, return_exceptions=True)
                    await release_lottery_lease(redis, token)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("lottery Redis-leased scheduler failed; retrying")
                await sleep_or_stop(stopping, 1)
    finally:
        stopping.set()
        await asyncio.gather(health_task, return_exceptions=True)
        await ws_manager.stop()
        if redis is not None:
            await redis.aclose()


async def _renew_lease(redis, token: str, lost: asyncio.Event) -> None:
    try:
        while True:
            await asyncio.sleep(LOTTERY_LEASE_RENEW_SECONDS)
            if not await renew_lottery_lease(redis, token):
                logger.error("lottery scheduler lease lost; stopping this leader")
                lost.set()
                return
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("lottery scheduler lease renewal failed; stopping this leader")
        lost.set()


async def _run_leader(stopping, leadership: LeadershipLease, interval: float,
                      lost: asyncio.Event | None, redis) -> None:
    failure_count = 0
    while not stopping.is_set() and not (lost and lost.is_set()):
        started = time.perf_counter()
        try:
            if leadership.connection is not None:
                leadership.connection.execute(select(1))
                leadership.connection.commit()
            events = await asyncio.to_thread(_run_tick, leadership)
            # Do not publish a stale leader's results after its renewal failed.
            if lost and lost.is_set():
                return
            await _sync_current_snapshots(redis, events)
            await _fanout(events)
            lag, pending = await asyncio.to_thread(_read_stats)
            duration = time.perf_counter() - started
            publish("lottery", {"lottery_tick_duration_seconds": duration,
                "lottery_settlement_lag_seconds": lag, "lottery_pending_bets": pending,
                "lottery_leadership_epoch": float(leadership.epoch)})
            logger.info("lottery tick duration=%.3fs settlement_lag=%.3fs pending_bets=%.0f events=%d",
                duration, lag, pending, len(events))
            failure_count = 0
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("lottery scheduler tick failed")
            failure_count += 1
            await sleep_or_stop(stopping, bounded_backoff_seconds(failure_count))
            continue
        await sleep_or_stop(stopping, max(0.0, interval - (time.perf_counter() - started)))


def _load_snapshot_payloads(game_types: set[str]) -> dict[str, tuple[dict, int]]:
    snapshots = {}
    with SessionLocal() as db:
        for game_type in game_types:
            response = LotteryService.get_period_response(db, game_type)
            if response is not None:
                snapshots[game_type] = (response.model_dump(mode="json"),
                    LotteryService.get_duration(game_type) + 300)
    return snapshots


async def _sync_current_snapshots(redis, events) -> None:
    if redis is None:
        return
    game_types = set(LIVE_GAME_TYPES)
    keys = [f"{SNAPSHOT_PREFIX}{game_type}" for game_type in LIVE_GAME_TYPES]
    existing = await redis.mget(keys)
    missing = {game_type for game_type, value in zip(LIVE_GAME_TYPES, existing) if not value}
    changed = {event.get("data", {}).get("gameType") for event in events
        if event.get("code") in {"LOTTERY_PERIOD", "LOTTERY_RESULT"}}
    refresh = (missing | (changed & game_types)) & game_types
    if not refresh:
        return
    snapshots = await asyncio.to_thread(_load_snapshot_payloads, refresh)
    for game_type, (snapshot, ttl) in snapshots.items():
        await write_snapshot(redis, game_type, snapshot, ttl)


def settings_interval():
    from app.config import settings
    return settings.LOTTERY_WORKER_INTERVAL_SECONDS


if __name__ == "__main__":
    verify_database_ready()
    asyncio.run(run())
