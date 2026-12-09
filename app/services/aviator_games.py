"""Server-authoritative Aviator rounds. Cash wagering is disabled for this deployment."""
import asyncio
import logging
import math
import random
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.core.compliance_guard import compliance_guard
from app.core.dependencies import get_current_user
from app.core.security import decode_token
from app.database import SessionLocal
from app.models.aviator import AviatorGameState, AviatorRound
from app.models.user import User
from app.models.wallet import Wallet

router = APIRouter(prefix="/api/v1/aviator", tags=["Aviator"])
logger = logging.getLogger("sat_gaming.aviator")
WAIT_SECONDS, WAITING_SECONDS, CRASH_DISPLAY_SECONDS, GROWTH = 6.0, 0.5, 3.5, 0.1
_scheduler_task: asyncio.Task | None = None
_connections: dict[WebSocket, int] = {}
_state = {"phase": "WAITING", "rid": 0, "crash": 1.0, "phase_started_at": 0.0,
          "phase_ends_at": 0.0, "flight_started_at": None, "history": [], "top": []}


def _multiplier(elapsed: float) -> float:
    return math.exp(GROWTH * max(0, elapsed))


def _crash_point() -> float:
    return min(1000.0, max(1.0, math.floor(97 / (1 - random.random())) / 100))


def _cache_state(row: AviatorGameState, history: list[float]) -> None:
    _state.update(phase=row.phase, rid=row.round_id, crash=float(row.crash),
                  phase_started_at=_epoch(row.phase_started_at) or 0,
                  phase_ends_at=_epoch(row.phase_ends_at) or 0,
                  flight_started_at=_epoch(row.flight_started_at), history=history)


def _state_msg(now: float | None = None):
    now = now or time.time()
    phase = _state["phase"]
    msg = {"t": "state", "phase": phase.lower(), "rid": _state["rid"], "growth": GROWTH,
           "wait": WAIT_SECONDS, "countdown_total": max(0, _state["phase_ends_at"] - _state["phase_started_at"]),
           "history": _state["history"][:20], "crash": _state["crash"] if phase == "CRASHED" else None,
           "online": len(_connections), "wagering_enabled": False, "server_time": now}
    if phase in {"WAITING", "BETTING", "CRASHED"}:
        msg["countdown"] = max(0, _state["phase_ends_at"] - now)
    if phase == "RUNNING" and _state["flight_started_at"] is not None:
        msg["elapsed"] = max(0, now - _state["flight_started_at"])
    return msg


def _bets_msg():
    # This jurisdiction/deployment does not accept money wagers.
    return {"t": "bets", "count": 0, "total": 0, "list": []}


def _me_msg(user_id: int):
    with SessionLocal() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().first()
        balance = float(wallet.total_balance) if wallet else 0.0
        return {"t": "me", "balance": balance, "mine": [], "wagering_enabled": False}


async def _send(ws: WebSocket, message: dict):
    try:
        await ws.send_json(message)
    except Exception as exc:
        logger.info("Aviator WebSocket send failed; removing stale connection (%s)", type(exc).__name__)
        _connections.pop(ws, None)


async def _broadcast(message: dict):
    await asyncio.gather(*(_send(ws, message) for ws in list(_connections)))


async def _push_me():
    async def send_balance(ws: WebSocket, user_id: int):
        try:
            await _send(ws, await asyncio.to_thread(_me_msg, user_id))
        except Exception:
            logger.exception("Could not read Aviator account balance for user %s", user_id)
            await _send(ws, {"t": "err", "msg": "Wallet balance could not be loaded. Reconnecting may help."})
    await asyncio.gather(*(send_balance(ws, uid) for ws, uid in list(_connections.items())))


async def _push_all():
    await _broadcast(_state_msg())
    await _broadcast(_bets_msg())
    await _push_me()


def _act(_user_id: int, data: dict):
    # The supplied crash game is an online money game. Indian deployment blocks
    # bets, cancellation and cashouts; never debit or credit the user wallet here.
    if data.get("t") in {"bet", "cancel", "cashout"}:
        return "Real-money Aviator wagering is unavailable in this deployment."
    return "unknown action"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _naive(value: datetime | None) -> datetime | None:
    """Normalize DB datetimes (aware or naive) to naive UTC."""
    if value is None:
        return None
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def _epoch(value: datetime | None) -> float | None:
    value = _naive(value)
    return value.replace(tzinfo=timezone.utc).timestamp() if value else None


def _to_waiting(row: AviatorGameState, now: datetime, *, new_round: bool) -> None:
    if new_round:
        row.round_id += 1
    row.crash = _crash_point()
    row.phase = "WAITING"
    row.phase_started_at = now
    row.phase_ends_at = now + timedelta(seconds=WAITING_SECONDS)
    row.flight_started_at = None


def _to_betting(row: AviatorGameState, now: datetime) -> None:
    row.phase = "BETTING"
    row.phase_started_at = now
    row.phase_ends_at = now + timedelta(seconds=WAIT_SECONDS)


def _to_running(row: AviatorGameState, now: datetime) -> None:
    crash = max(1.0, float(row.crash))
    row.phase = "RUNNING"
    row.phase_started_at = now
    row.flight_started_at = now
    row.phase_ends_at = now + timedelta(seconds=math.log(crash) / GROWTH)


def _to_crashed(db, row: AviatorGameState, now: datetime) -> None:
    if db.get(AviatorRound, row.round_id) is None:
        db.add(AviatorRound(id=row.round_id, crash=row.crash, created_at=now))
    row.phase = "CRASHED"
    row.phase_started_at = now
    row.phase_ends_at = now + timedelta(seconds=CRASH_DISPLAY_SECONDS)


def _advance_round(now: datetime | None = None) -> tuple[dict, bool]:
    """Atomically advance the persisted singleton round state by one phase."""
    now = _naive(now) if now else _utcnow()
    changed = False
    initializing = False

    with SessionLocal() as db:
        row = db.execute(
            select(AviatorGameState).where(AviatorGameState.id == 1).with_for_update()
        ).scalars().first()

        if row is None:
            initializing = True
            last_round = db.execute(select(func.coalesce(func.max(AviatorRound.id), 0))).scalar_one()
            row = AviatorGameState(id=1, round_id=int(last_round) + 1, updated_at=now)
            _to_waiting(row, now, new_round=False)
            db.add(row)
            changed = True
        else:
            phase = row.phase
            ends_at = _naive(row.phase_ends_at) or now
            flight_started = _naive(row.flight_started_at) or _naive(row.phase_started_at) or now

            if phase == "WAITING":
                if now >= ends_at:
                    _to_betting(row, now)
                    changed = True
            elif phase == "BETTING":
                if now >= ends_at:
                    _to_running(row, now)
                    changed = True
            elif phase == "RUNNING":
                if _multiplier((now - flight_started).total_seconds()) >= float(row.crash):
                    _to_crashed(db, row, now)
                    changed = True
            elif phase == "CRASHED":
                if now >= ends_at:
                    _to_waiting(row, now, new_round=True)
                    changed = True
            else:
                logger.error("Aviator scheduler found invalid phase %r; resetting to WAITING", phase)
                _to_waiting(row, now, new_round=True)
                changed = True

            if changed:
                row.updated_at = now

        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            # Another worker may have created the singleton row at startup.
            # Any other integrity failure is a real scheduler error.
            if not initializing:
                raise
            row = db.get(AviatorGameState, 1)
            if row is None:
                raise
            changed = False

        history = [
            float(value)
            for value in db.execute(
                select(AviatorRound.crash).order_by(AviatorRound.id.desc()).limit(20)
            ).scalars()
        ]
        _cache_state(row, history)
        snapshot = dict(_state)

    return snapshot, changed

async def game_loop():
    logger.info("Aviator round scheduler started")
    last_key = None
    while True:
        try:
            snapshot, changed = await asyncio.to_thread(_advance_round)
            _state.update(snapshot)
            key = (snapshot["rid"], snapshot["phase"])
            if changed or key != last_key:
                await _push_all()
                logger.info("Aviator round=%s phase=%s", snapshot["rid"], snapshot["phase"])
            elif snapshot["phase"] in {"WAITING", "BETTING", "CRASHED"}:
                await _broadcast(_state_msg())
            elif snapshot["phase"] == "RUNNING":
                await _broadcast({"t": "tick", "e": max(0, time.time() - (snapshot["flight_started_at"] or time.time()))})
            last_key = key
        except asyncio.CancelledError:
            logger.info("Aviator round scheduler stopped")
            raise
        except Exception:
            logger.exception("Aviator scheduler iteration failed; retrying without losing the persisted round")
            await _broadcast({"t": "err", "msg": "Aviator is reconnecting to the round server."})
            await asyncio.sleep(1)
            continue
        await asyncio.sleep(0.08 if _state["phase"] == "RUNNING" else 0.25)


def start_game_loop() -> asyncio.Task:
    """Return the process's single scheduler task; lifespan reloads cannot duplicate it."""
    global _scheduler_task
    if _scheduler_task is None or _scheduler_task.done():
        _scheduler_task = asyncio.create_task(game_loop(), name="aviator-round-scheduler")
    return _scheduler_task


async def stop_game_loop(task: asyncio.Task | None = None) -> None:
    global _scheduler_task
    target = task or _scheduler_task
    if target and not target.done():
        target.cancel()
        try:
            await target
        except asyncio.CancelledError:
            pass
    if _scheduler_task is target:
        _scheduler_task = None


def _authorize_websocket(token: str) -> tuple[int | None, str | None]:
    """Validate the existing session cookie using the shared PostgreSQL session."""
    with SessionLocal() as db:
        payload = decode_token(token, db)
        try:
            user_id = int(payload.get("sub")) if payload else 0
        except (TypeError, ValueError):
            user_id = 0
        user = db.get(User, user_id) if user_id else None
        if not user or user.status != "ACTIVE" or not user.age_verified:
            return None, "inactive_or_unverified_user"
        try:
            compliance_guard.verify_jurisdiction(user.state)
            compliance_guard.check_self_exclusion(db, user_id)
        except Exception as exc:
            return None, f"compliance_rejected:{type(exc).__name__}"
        return user_id, None


@router.websocket("/ws")
async def aviator_ws(ws: WebSocket):
    # Accept first so the browser receives meaningful close codes instead of a
    # generic failed-upgrade (1006) that causes endless reconnect attempts.
    await ws.accept()
    origin = ws.headers.get("origin")
    allowed_origins = {str(value).rstrip("/") for value in settings.BACKEND_CORS_ORIGINS}
    if origin and origin.rstrip("/") not in allowed_origins:
        logger.warning("Aviator WebSocket rejected: origin not allowed (%s)", origin)
        await ws.send_json({"t": "err", "code": "origin_rejected", "msg": "This origin is not allowed to connect."})
        await ws.close(code=4403, reason="origin_rejected")
        return
    token = ws.cookies.get(settings.AUTH_COOKIE_NAME)
    if not token:
        logger.warning("Aviator WebSocket rejected: authentication cookie missing")
        await ws.send_json({"t": "err", "code": "authentication_required", "msg": "Sign in to connect to the Aviator round server."})
        await ws.close(code=4401, reason="authentication_required")
        return
    try:
        user_id, rejection = await asyncio.to_thread(_authorize_websocket, token)
    except Exception:
        logger.exception("Aviator WebSocket authentication lookup failed")
        await ws.send_json({"t": "err", "code": "database_unavailable", "msg": "Round server could not verify your session. Reconnecting…"})
        await ws.close(code=1013)
        return
    if rejection:
        logger.warning("Aviator WebSocket rejected: %s", rejection)
        code = 4403 if rejection.startswith("compliance_rejected") else 4401
        await ws.send_json({"t": "err", "code": "access_rejected", "msg": "Your account is not eligible to connect to Aviator."})
        await ws.close(code=code, reason=rejection[:120])
        return
    try:
        snapshot, _ = await asyncio.to_thread(_advance_round)
        _state.update(snapshot)
    except Exception:
        logger.exception("Could not load persisted Aviator round state for WebSocket connection")
        await ws.send_json({"t": "err", "code": "round_state_unavailable", "msg": "Round state could not be loaded. Reconnecting…"})
        await ws.close(code=1013)
        return
    _connections[ws] = user_id
    logger.info("Aviator WebSocket connected; online=%d", len(_connections))
    try:
        me = await asyncio.to_thread(_me_msg, user_id)
    except Exception:
        logger.exception("Could not load initial Aviator account state for user %s", user_id)
        me = {"t": "err", "msg": "Wallet balance could not be loaded."}
    for message in (_state_msg(), _bets_msg(), me, {"t": "top", "top": []}):
        await _send(ws, message)
    try:
        while True:
            data = await ws.receive_json()
            if isinstance(data, dict):
                error = _act(user_id, data)
                if error: await _send(ws, {"t": "err", "msg": error})
    except (WebSocketDisconnect, ValueError):
        pass
    finally:
        _connections.pop(ws, None)
        logger.info("Aviator WebSocket disconnected; online=%d", len(_connections))


@router.get("/history")
def aviator_history(_current_user: User = Depends(get_current_user)):
    with SessionLocal() as db:
        rounds = db.execute(select(AviatorRound).order_by(AviatorRound.id.desc()).limit(50)).scalars().all()
        return {"rounds": [{"round_id": row.id, "crash": float(row.crash), "created_at": row.created_at.isoformat()} for row in rounds],
                "bets": [], "transactions": []}


