"""Shared, restart-safe Aviator engine, wallet actions, REST API and sockets."""
import asyncio
import hashlib
import hmac
import json
import logging
import math
import os
import random
import secrets
import socket as socket_module
import threading
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, ROUND_DOWN, localcontext

from fastapi import APIRouter, Body, Depends, Query, WebSocket, WebSocketDisconnect, HTTPException
from jose import jwt
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.core.compliance_guard import compliance_guard
from app.core.dependencies import get_current_user
from app.core.exceptions import AppException
from app.core.security import decode_token
from app.core.websocket_manager import ws_manager
from app.database import SessionLocal
from app.models.aviator import AviatorAction, AviatorAutoBetSetting, AviatorBet, AviatorGameState, AviatorRound
from app.models.user import User
from app.models.wallet import Wallet, WalletEntryType, WalletLedger
from app.services.aviator_money import main_amount_to_minor, minor_to_main_amount
from app.services.wallet_ledger_service import WalletLedgerService, assert_lock_order
from app.schemas.aviator import AviatorAutoBetRequest
from app.schemas.aviator_schemas import AviatorSocketMessage
from app.schemas.common import success_response
from app.services.aviator_engine import run_aviator
from app.services import aviator_fair, aviator_persistence, aviator_redis, aviator_engine

router = APIRouter(prefix="/api/aviator", tags=["Aviator"])
ws_router = APIRouter(tags=["Aviator"])
logger = logging.getLogger("sat_gaming.aviator")


def _main_bet_unavailable_reason(engine_mode: str, leader_state: str | None = None) -> str | None:
    if engine_mode == "off":
        return "engine_mode_off"
    if leader_state == "redis_unreachable":
        return "redis_unreachable"
    if leader_state is not None and leader_state != "active":
        return "no_active_leader"
    return None


def _main_bet_registration_reason(redis_error: str) -> str:
    """Classify controlled Aviator Lua rejection messages for safe diagnostics."""
    error = str(redis_error or "").strip().lower()
    if error == "stale_epoch":
        return "stale_epoch"
    if "event history" in error:
        return "event_history_unavailable"
    if "projection is delayed" in error:
        return "projection_delayed"
    if "event history is full" in error:
        return "event_history_full"
    if "round changed" in error:
        return "round_changed"
    if "betting is not open" in error:
        return "round_not_open"
    if "slot has already been used" in error:
        return "slot_already_used"
    if "already refunded" in error:
        return "bet_already_refunded"
    return "redis_rejected"


@router.get("/ws-ticket")
def aviator_ws_ticket(user: User = Depends(get_current_user)):
    """Issue a brief-lived credential for browser WebSockets to the Render host."""
    now = datetime.now(timezone.utc)
    ticket = jwt.encode({
        "sub": str(user.id),
        "purpose": "aviator_ws",
        "family_id": user.auth_family_id,
        "iat": now,
        "exp": now + timedelta(seconds=60),
        "jti": secrets.token_urlsafe(18),
    }, settings.SECRET_KEY.get_secret_value(), algorithm=settings.ALGORITHM)
    return success_response({"ticket": ticket})

WAIT_MIN_SECONDS = float(os.getenv("AVIATOR_WAIT_MIN_SECONDS", "5"))
WAIT_MAX_SECONDS = float(os.getenv("AVIATOR_WAIT_MAX_SECONDS", "8"))
CRASH_DISPLAY_SECONDS = float(os.getenv("AVIATOR_CRASH_DISPLAY_SECONDS", "3"))
GROWTH = float(os.getenv("AVIATOR_GROWTH", "0.1"))
HOUSE_EDGE = Decimal(os.getenv("AVIATOR_HOUSE_EDGE", "0.03"))
CLIENT_SEED = os.getenv("AVIATOR_CLIENT_SEED", "7e-aviator-public-v1")
MIN_BET, MAX_BET = settings.AVIATOR_MIN_BET, settings.AVIATOR_MAX_BET
BETTING_SAFETY_MARGIN_MS = 100
CENT = Decimal("0.01")
TICK_SECONDS = 0.075
ROUND_CACHE_POINTER = "sat:aviator:round-state:current"
ROUND_CACHE_KEY_PREFIX = "sat:aviator:round-state"
ROUND_CACHE_TTL_SECONDS = 3
ROUND_CACHE_MAX_AGE_SECONDS = 0.25
if not (0 <= HOUSE_EDGE < 1) or GROWTH <= 0 or not (0 < WAIT_MIN_SECONDS <= WAIT_MAX_SECONDS):
    raise RuntimeError("Invalid Aviator growth, house edge, or waiting interval configuration")

_scheduler_task: asyncio.Task | None = None
_fanout_task: asyncio.Task | None = None
_connections: dict[WebSocket, int] = {}
_rate_lock = threading.Lock()
_rate_windows: dict[tuple[int, str], deque[float]] = defaultdict(deque)
_state = {
    "phase": "WAITING", "rid": 0, "crash": 1.0, "phase_started_at": 0.0,
    "phase_ends_at": 0.0, "flight_started_at": None, "history": [], "bots": [],
    "server_seed_hash": None, "server_seed": None, "client_seed": None, "nonce": None,
}
_BOT_NAMES = ("a***7", "b***2", "c***9", "d***3", "e***8", "f***1", "g***5", "h***4")
_BOT_AVATARS = ("#3b4a5a", "#2f6fa8", "#d9a21b", "#8a3b3b", "#3b8a5a", "#794ca3")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _naive(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value


def _epoch(value: datetime | None) -> float | None:
    value = _naive(value)
    return value.replace(tzinfo=timezone.utc).timestamp() if value else None


def _money(value) -> Decimal:
    try:
        amount = Decimal(str(value))
        if not amount.is_finite():
            raise InvalidOperation
        amount = amount.quantize(CENT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("Enter a valid amount.") from exc
    if amount < MIN_BET or amount > MAX_BET:
        raise ValueError("Bet amount must be between ₹1 and ₹5,000.")
    return amount


def _crash_from_uniform(value: Decimal | float, house_edge: Decimal = HOUSE_EDGE) -> Decimal:
    """Standard edge-adjusted crash formula, rounded down to 0.01x."""
    r = Decimal(str(value))
    if not r.is_finite() or r < 0 or r >= 1:
        raise ValueError("uniform value must be in [0, 1)")
    with localcontext() as ctx:
        ctx.prec = 60
        raw = Decimal(100) * (Decimal(1) - house_edge) / (Decimal(1) - r)
        result = (raw.to_integral_value(rounding=ROUND_DOWN) / Decimal(100)).quantize(CENT)
    return max(Decimal("1.00"), result)


def _seeded_crash_point(server_seed: str, client_seed: str, nonce: int,
                        house_edge: Decimal = HOUSE_EDGE) -> Decimal:
    digest = hmac.new(server_seed.encode(), f"{client_seed}:{nonce}".encode(), hashlib.sha256).digest()
    uniform = Decimal(int.from_bytes(digest[:8], "big")) / Decimal(2**64)
    return _crash_from_uniform(uniform, house_edge)


def _crash_point() -> float:
    """Random crash point helper retained for direct statistical verification."""
    return float(_crash_from_uniform(Decimal(secrets.randbits(64)) / Decimal(2**64)))


def _multiplier(elapsed: float) -> float:
    try:
        return math.exp(GROWTH * max(0.0, elapsed))
    except OverflowError:
        return math.inf


def _wait_seconds() -> float:
    ms = round(WAIT_MIN_SECONDS * 1000) + secrets.randbelow(round((WAIT_MAX_SECONDS - WAIT_MIN_SECONDS) * 1000) + 1)
    return ms / 1000


def _new_round(db, round_id: int, now: datetime) -> AviatorRound:
    server_seed = secrets.token_hex(32)
    seed_hash = hashlib.sha256(server_seed.encode()).hexdigest()
    nonce = int(round_id)
    record = AviatorRound(id=round_id, server_seed_hash=seed_hash, server_seed=server_seed,
        client_seed=CLIENT_SEED, nonce=nonce,
        crash_multiplier=_seeded_crash_point(server_seed, CLIENT_SEED, nonce),
        state="WAITING", started_at=None, crashed_at=None, created_at=now)
    db.add(record)
    db.flush()
    return record


def _new_bots() -> list[dict]:
    count = 150 + secrets.randbelow(121)
    presets = (100, 500, 1000, 2000)
    return [{
        "id": f"bot-{i}", "u": secrets.choice(_BOT_NAMES), "avatar": secrets.choice(_BOT_AVATARS),
        "a": float(secrets.choice(presets)), "auto": round(random.uniform(1.15, 12.0), 2),
        "m": None, "p": 0.0, "status": "placed", "simulated": True,
    } for i in range(count)]


def _check_rate_limit(user_id: int, action: str) -> None:
    now = time.monotonic()
    key = (user_id, action)
    with _rate_lock:
        window = _rate_windows[key]
        while window and now - window[0] > 10:
            window.popleft()
        if len(window) >= 20:
            raise ValueError("Too many Aviator actions. Please wait a few seconds.")
        window.append(now)
        if len(_rate_windows) > 5000:
            for old_key in [item for item, stamps in _rate_windows.items() if not stamps or now - stamps[-1] > 60]:
                _rate_windows.pop(old_key, None)


def _verify_user(db, user_id: int) -> None:
    user = db.get(User, user_id)
    if not user or user.is_guest or user.status != "ACTIVE" or not user.age_verified:
        raise ValueError("Your account is not eligible to wager.")
    compliance_guard.verify_jurisdiction(user.state)
    compliance_guard.check_self_exclusion(db, user_id)


def _wallet(db, user_id: int, *, lock: bool = False) -> Wallet | None:
    stmt = select(Wallet).where(Wallet.user_id == user_id)
    if lock:
        stmt = stmt.with_for_update()
    return db.execute(stmt).scalars().first()


def _post_wallet(db, wallet: Wallet, amount: Decimal, entry: str, bet: AviatorBet) -> None:
    transaction_id = f"aviator:{uuid.uuid4().hex}"
    delta = Decimal(amount).quantize(CENT)
    before = Decimal(wallet.cash_balance).quantize(CENT)
    after = (before + delta).quantize(CENT)
    if after < 0:
        raise ValueError("Insufficient cash balance.")
    wallet.cash_balance = after
    db.add(WalletLedger(user_id=wallet.user_id, wallet_id=wallet.id,
        transaction_id=transaction_id, field="cash_balance", entry_type=entry,
        amount=delta, balance_before=before, balance_after=after,
        reference_type="AVIATOR_BET", reference_id=str(bet.id),
        idempotency_key=transaction_id))
    db.flush()


def _auto_setting(db, user_id: int, panel: int, *, lock: bool = True) -> AviatorAutoBetSetting | None:
    stmt = select(AviatorAutoBetSetting).where(AviatorAutoBetSetting.user_id == user_id,
        AviatorAutoBetSetting.panel == panel)
    if lock:
        stmt = stmt.with_for_update()
    return db.execute(stmt).scalars().first()


def _update_auto_bet(user_id: int, data: dict) -> str | None:
    """Auto-bet placement is paused until it can use the Postgres money transaction."""
    return "Auto-bets are paused until they use the Main Balance transaction flow."


def _settle_auto_setting(db, user_id: int, panel: int, net: Decimal) -> None:
    setting = _auto_setting(db, user_id, panel)
    if setting is None:
        return
    setting.realized_net = (Decimal(setting.realized_net) + net).quantize(CENT)
    if ((setting.stop_on_win is not None and setting.stop_on_win > 0 and setting.realized_net >= setting.stop_on_win)
        or (setting.stop_on_loss is not None and setting.stop_on_loss > 0 and setting.realized_net <= -setting.stop_on_loss)
        or setting.rounds_remaining == 0):
        setting.enabled = False


def _queue_one_auto_bet(db, setting: AviatorAutoBetSetting, round_id: int, now: datetime) -> int | None:
    setting.enabled = False
    return None


def _queue_round_auto_bets(db, round_id: int, now: datetime) -> list[int]:
    settings_rows = db.execute(select(AviatorAutoBetSetting).where(AviatorAutoBetSetting.enabled.is_(True))
        .order_by(AviatorAutoBetSetting.user_id, AviatorAutoBetSetting.panel).with_for_update()).scalars().all()
    updated = []
    for setting in settings_rows:
        user_id = _queue_one_auto_bet(db, setting, round_id, now)
        if user_id is not None:
            updated.append(user_id)
    return updated


def _refresh_state(db, row: AviatorGameState) -> dict:
    record = db.get(AviatorRound, row.round_id)
    history = [float(value) for value in db.execute(select(AviatorRound.crash_multiplier)
        .where(AviatorRound.state == "CRASHED").order_by(AviatorRound.id.desc()).limit(50)).scalars()]
    _state.update(phase=row.phase, rid=row.round_id, crash=float(row.crash),
        phase_started_at=_epoch(row.phase_started_at) or 0,
        phase_ends_at=_epoch(row.phase_ends_at) or 0,
        flight_started_at=_epoch(row.flight_started_at), history=history,
        bots=list(row.bot_bets or []),
        server_seed_hash=record.server_seed_hash if record else None,
        server_seed=record.server_seed if record else None,
        client_seed=record.client_seed if record else None,
        nonce=record.nonce if record else None,
        round_state=record.state if record else None)
    return dict(_state)


def _event_name(phase: str) -> str:
    return {"WAITING": "round_waiting", "FLYING": "round_start", "CRASHED": "round_crash"}.get(phase, "round_waiting")


def _state_msg(now: float | None = None) -> dict:
    now = time.time() if now is None else now
    phase = _state["phase"]
    message = {"t": "state", "event": _event_name(phase), "phase": phase.lower(),
        "rid": _state["rid"], "growth": GROWTH, "house_edge": float(HOUSE_EDGE),
        "wait": WAIT_MAX_SECONDS, "countdown_total": max(0, _state["phase_ends_at"] - _state["phase_started_at"]),
        "ends_ts": int((_state.get("phase_ends_at") or 0) * 1000),
        "online": len(_connections), "wagering_enabled": True, "server_time": now,
        "ts": int((_state.get("flight_started_at") or 0) * 1000), "k": GROWTH,
        "history": _state["history"][:20], "server_seed_hash": _state["server_seed_hash"],
        "client_seed": _state["client_seed"], "nonce": _state["nonce"]}
    if phase in {"WAITING", "CRASHED"}:
        message["countdown"] = max(0, _state["phase_ends_at"] - now)
    if phase == "FLYING" and _state["flight_started_at"] is not None:
        message["elapsed"] = max(0, now - _state["flight_started_at"])
    if phase == "CRASHED":
        message["crash"] = _state["crash"]
        message["multiplier"] = _state["crash"]
        message["server_seed"] = _state["server_seed"]
    return message


def _public_crash_point(value, round_state: str | None):
    return float(value) if value is not None and round_state == "CRASHED" else None


def _public_round_reveal(state: str, snapshot: dict) -> dict:
    crashed = state == "CRASHED"
    return {"crash": snapshot.get("crash_point") if crashed else None,
        "server_seed": snapshot.get("server_seed") if crashed else None}


async def _cache_round_state(snapshot: dict) -> None:
    """Cache the shared round snapshot; PostgreSQL remains authoritative for bets."""
    redis = ws_manager._redis
    if not redis:
        return
    try:
        rid = int(snapshot["rid"])
        cached_snapshot = dict(snapshot)
        cached_snapshot["multiplier"] = (_multiplier(max(0.0, time.time() - float(snapshot.get("flight_started_at") or time.time())))
            if snapshot.get("phase") == "FLYING" else float(snapshot.get("crash", 1.0)))
        encoded = json.dumps({
            "saved_at": time.time(), "snapshot": cached_snapshot,
        }, separators=(",", ":"))
        async with redis.pipeline(transaction=False) as pipe:
            pipe.set(f"{ROUND_CACHE_KEY_PREFIX}:{rid}", encoded, ex=ROUND_CACHE_TTL_SECONDS)
            pipe.set(ROUND_CACHE_POINTER, encoded, ex=ROUND_CACHE_TTL_SECONDS)
            await pipe.execute()
    except Exception:
        logger.debug("Aviator round-state cache write failed", exc_info=True)


async def _read_cached_round_state() -> dict | None:
    redis = ws_manager._redis
    if not redis:
        return None
    try:
        raw = await redis.get(ROUND_CACHE_POINTER)
        if not raw:
            return None
        cached = json.loads(raw)
        if time.time() - float(cached.get("saved_at", 0)) > ROUND_CACHE_MAX_AGE_SECONDS:
            return None
        snapshot = cached.get("snapshot")
        return snapshot if isinstance(snapshot, dict) else None
    except Exception:
        logger.debug("Aviator round-state cache read failed", exc_info=True)
        return None


def _me_msg(user_id: int) -> dict:
    if user_id <= 0:
        return {"t": "me", "mine": [], "wagering_enabled": False}
    with SessionLocal() as db:
        state = db.execute(select(aviator_persistence.AviatorRedisRound.round_id)
            .order_by(aviator_persistence.AviatorRedisRound.round_id.desc()).limit(1)).scalar_one_or_none()
        wallet = _wallet(db, user_id)
        balance = float(wallet.cash_balance) if wallet else None
        rid = state if state is not None else _state["rid"]
        mine = db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id,
            AviatorBet.round_id.in_([rid, rid + 1])).order_by(AviatorBet.round_id, AviatorBet.panel)).scalars().all()
        return {"t": "me", "balance": balance, "mine": [
            {"id": bet.id, "panel": bet.panel, "round_id": bet.round_id, "amount": float(bet.amount),
             "auto_cashout": float(bet.auto_cashout) if bet.auto_cashout is not None else None,
             "cashout_multiplier": float(bet.cashout_multiplier) if bet.cashout_multiplier is not None else None,
             "payout": float(bet.payout), "status": bet.status, "auto_bet": bet.auto_bet} for bet in mine],
            "wagering_enabled": True}


def _bets_msg() -> dict:
    with SessionLocal() as db:
        rows = db.execute(select(AviatorBet, User.nickname).join(User, User.id == AviatorBet.user_id)
            .where(AviatorBet.round_id == _state["rid"], AviatorBet.status != "cancelled")
            .order_by(AviatorBet.created_at, AviatorBet.id)).all()
        real = [{"id": bet.id, "u": nickname or "Player", "a": float(bet.amount),
            "m": float(bet.cashout_multiplier) if bet.cashout_multiplier is not None else None,
            "p": float(bet.payout), "status": bet.status, "panel": bet.panel, "simulated": False}
            for bet, nickname in rows]
        bots = list(_state["bots"])
        feed = (bots + real)[-50:]
        total_win = sum(Decimal(str(row["p"])) for row in bots + real)
        return {"t": "bets", "event": "bets", "count": len(bots) + len(real),
            "target": len(bots), "total": float(total_win), "list": feed,
            "bots_label": "Simulated players"}


def _personal_state(user_id: int) -> dict:
    return {**_state_msg(), **{key: value for key, value in _me_msg(user_id).items() if key != "t"}}


async def _send(ws: WebSocket, message: dict):
    try:
        await asyncio.wait_for(ws.send_json(message), timeout=0.35)
    except Exception as exc:
        user_id = _connections.pop(ws, None)
        if user_id is not None:
            ws_manager.disconnect(user_id, ws)
        try:
            await ws.close(code=1013, reason="slow_client")
        except Exception:
            pass
        logger.info("Aviator socket send failed; stale connection removed (%s)", type(exc).__name__)


async def _broadcast(message: dict):
    await asyncio.gather(*(_send(ws, message) for ws in list(_connections)))


async def _redis_personal_state(redis, user_id: int) -> dict:
    # Redis wallet balances are legacy state and are never part of a player snapshot.
    snapshot = await aviator_redis.round_snapshot(redis, user_id)
    now_ms = await aviator_engine.redis_now_ms(redis)
    state = str(snapshot.get("state", "BOOTING")).upper()
    phase = {"BETTING": "waiting", "RUNNING": "flying", "CRASHED": "crashed"}.get(state, "waiting")
    start_ms = int(snapshot.get("start_ts", 0))
    ends_ms = int(snapshot.get("ends_ts", 0)) if state == "BETTING" else 0
    remaining = max(0.0, (ends_ms - now_ms) / 1000) if state == "BETTING" else 0.0
    if state == "CRASHED":
        crashed_ms = int(snapshot.get("crashed_ts", now_ms))
        remaining = max(0.0, (crashed_ms + int(CRASH_DISPLAY_SECONDS * 1000) - now_ms) / 1000)
        ends_ms = crashed_ms + int(CRASH_DISPLAY_SECONDS * 1000)
    mine = [{"id": bet.get("bet_id"), "panel": int(bet["panel"]),
        "round_id": int(bet["round_id"]), "amount": int(bet.get("amount_minor", 0)) / 100,
        "auto_cashout": (int(bet["auto_cashout_minor"]) / 100
            if bet.get("auto_cashout_minor") is not None else None),
        "cashout_multiplier": bet.get("cashout_multiplier"),
        "payout": int(bet.get("payout_minor", 0)) / 100, "status": bet.get("status")}
        for bet in snapshot.get("bets", [])]
    full = {"t": "state", "event": {"waiting": "round_waiting", "flying": "round_start",
        "crashed": "round_crash"}.get(phase, "round_waiting"), "phase": phase,
        "rid": int(snapshot.get("round_id", 0)), "growth": aviator_fair.AVIATOR_GROWTH_RATE,
        "k": aviator_fair.AVIATOR_GROWTH_RATE, "wait": settings.AVIATOR_BETTING_SECONDS,
        "countdown": remaining,
        "countdown_total": (settings.AVIATOR_BETTING_SECONDS if state == "BETTING"
            else CRASH_DISPLAY_SECONDS), "ends_ts": ends_ms,
        "elapsed": max(0.0, (now_ms - start_ms) / 1000) if state == "RUNNING" else 0,
        "server_time": now_ms / 1000, "ts": start_ms, "online": len(_connections),
        "wagering_enabled": True, "history": snapshot.get("history", []),
        "server_seed_hash": snapshot.get("server_seed_hash"), "client_seed": snapshot.get("client_seed"),
        "nonce": snapshot.get("nonce"),
        **_public_round_reveal(state, snapshot),
        "mine": mine, "auto_bets": [],
        "balance": None, "list": [], "count": 0,
        "target": 0, "total": 0, "bots": [], "bot_count": 0, "bots_label": "Simulated players"}
    return full


async def _personal_state_for_user(redis, user_id: int) -> dict:
    snapshot = await _redis_personal_state(redis, user_id)
    if user_id > 0:
        # Redis is the live display transport; Postgres round phase and main
        # wallet state decide what this user may do and what their bet is doing.
        main_state = await asyncio.to_thread(_postgres_personal_state, user_id)
        for field in ("phase", "rid", "ts", "ends_ts", "countdown", "countdown_total",
                "server_time", "mine", "balance", "wagering_enabled", "wallet_mode", "crash",
                "server_seed", "server_seed_hash", "client_seed", "nonce"):
            if field in main_state:
                snapshot[field] = main_state[field]
    else:
        snapshot.pop("balance", None)
        snapshot["mine"] = []
        snapshot["wagering_enabled"] = False
    return snapshot


def _postgres_personal_state(user_id: int) -> dict:
    """Build a display snapshot from the durable Aviator round projection."""
    now_ms = int(time.time() * 1000)
    with SessionLocal() as db:
        round_row = db.execute(select(aviator_persistence.AviatorRedisRound)
            .order_by(aviator_persistence.AviatorRedisRound.round_id.desc()).limit(1)).scalars().first()
        if round_row is None:
            logger.warning("aviator.state_rejected user_id=%s reason=round_not_projected", user_id)
            raise ValueError("Aviator round is not available yet.")
        state = str(round_row.state).upper()
        started_ms = int(round_row.started_at_ms or 0)
        ends_ms = int(round_row.betting_ends_at_ms or 0) if state == "BETTING" else 0
        history_rows = db.execute(select(aviator_persistence.AviatorRedisRound.crash_point)
            .where(aviator_persistence.AviatorRedisRound.state == "CRASHED")
            .order_by(aviator_persistence.AviatorRedisRound.round_id.desc()).limit(20)).scalars().all()
        history = [float(value) for value in history_rows if value is not None]
        mine = []
        balance = None
        if user_id > 0:
            wallet = _wallet(db, user_id)
            if wallet is None:
                raise ValueError("A Main Balance wallet is required to use Aviator.")
            balance = float(wallet.cash_balance)
            bets = db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id,
                AviatorBet.round_id.in_((round_row.round_id, round_row.round_id + 1)))
                .order_by(AviatorBet.round_id, AviatorBet.panel)).scalars().all()
            mine = [{"id": bet.id, "panel": bet.panel, "round_id": bet.round_id,
                "amount": float(bet.amount), "auto_cashout": float(bet.auto_cashout) if bet.auto_cashout is not None else None,
                "cashout_multiplier": float(bet.cashout_multiplier) if bet.cashout_multiplier is not None else None,
                "payout": float(bet.payout), "status": bet.status, "auto_bet": bet.auto_bet} for bet in bets]
        phase = {"BETTING": "waiting", "RUNNING": "flying", "CRASHED": "crashed"}.get(state, "waiting")
        countdown = max(0.0, (ends_ms - now_ms) / 1000) if state == "BETTING" else 0.0
        if state == "CRASHED" and round_row.crashed_at_ms:
            ends_ms = int(round_row.crashed_at_ms) + int(CRASH_DISPLAY_SECONDS * 1000)
            countdown = max(0.0, (ends_ms - now_ms) / 1000)
        reveal = _public_round_reveal(state, {"crash_point": round_row.crash_point,
            "server_seed": round_row.server_seed})
        return {"t": "state", "event": {"waiting": "round_waiting", "flying": "round_start",
                "crashed": "round_crash"}[phase], "phase": phase, "rid": int(round_row.round_id),
            "growth": aviator_fair.AVIATOR_GROWTH_RATE, "k": aviator_fair.AVIATOR_GROWTH_RATE,
            "wait": settings.AVIATOR_BETTING_SECONDS, "countdown": countdown,
            "countdown_total": (settings.AVIATOR_BETTING_SECONDS if state == "BETTING"
                else CRASH_DISPLAY_SECONDS), "ends_ts": ends_ms,
            "elapsed": max(0.0, (now_ms - started_ms) / 1000) if state == "RUNNING" else 0.0,
            "server_time": now_ms / 1000, "ts": started_ms, "online": len(_connections),
            "wagering_enabled": user_id > 0, "history": history,
            "server_seed_hash": round_row.server_seed_hash, "client_seed": round_row.client_seed,
            "nonce": round_row.nonce, **reveal, "mine": mine, "auto_bets": [],
            "balance": balance, "list": [], "count": 0, "target": 0, "total": 0,
            "bots": [], "bot_count": 0, "bots_label": "Simulated players",
            **({"wallet_mode": "main"} if user_id > 0 else {})}


async def _push_wallet_updates(user_ids, *, main_mode: bool = False):
    async def push(user_id: int):
        try:
            def read_wallet():
                with SessionLocal() as db:
                    wallet = _wallet(db, user_id)
                    if not wallet:
                        return None
                    cash = float(wallet.cash_balance)
                    result = {"cash": cash, "deposit": 0.0, "bonus": 0.0,
                        "wager": 0.0, "balance": cash}
                    result["version"] = int(db.execute(select(func.coalesce(func.max(WalletLedger.id), 0))
                        .where(WalletLedger.wallet_id == wallet.id,
                            WalletLedger.field == "cash_balance")).scalar_one())
                    return result
            wallet = await asyncio.to_thread(read_wallet)
            if wallet:
                await ws_manager.push_balance_update(user_id, wallet["cash"], wallet["deposit"],
                    wallet["bonus"], wallet["wager"], wallet["balance"],
                    version=wallet.get("version"))
                mine = await asyncio.to_thread(_me_msg, user_id)
                await ws_manager.send_personal_json(user_id, {"code": "AVIATOR_ME", "data": mine})
        except Exception:
            logger.exception("Aviator wallet/bet update push failed for user %s", user_id)
    await asyncio.gather(*(push(uid) for uid in set(user_ids)))


async def _push_all():
    async def send_state(ws, user_id):
        try:
            await _send(ws, await asyncio.to_thread(_personal_state, user_id))
        except Exception:
            logger.exception("Could not build Aviator state for user %s", user_id)
    await asyncio.gather(*(send_state(ws, uid) for ws, uid in list(_connections.items())))
    bets = await asyncio.to_thread(_bets_msg)
    await ws_manager.broadcast_json({"code": "AVIATOR_BETS", "data": bets})
    async def send_me(ws, user_id):
        try:
            message = await asyncio.to_thread(_me_msg, user_id)
            await _send(ws, message)
        except Exception:
            logger.exception("Could not build Aviator player state for user %s", user_id)

    await asyncio.gather(*(send_me(ws, uid) for ws, uid in list(_connections.items())))


def _mark_active_bets_lost(db, round_id: int) -> list[int]:
    bets = db.execute(select(AviatorBet).where(AviatorBet.round_id == round_id,
        AviatorBet.status == "active").order_by(AviatorBet.user_id, AviatorBet.panel).with_for_update()).scalars().all()
    users = []
    for bet in bets:
        bet.status = "lost"
        _settle_auto_setting(db, bet.user_id, bet.panel, -Decimal(bet.amount))
        users.append(bet.user_id)
    return users


def _record_cashout(db, bet: AviatorBet, wallet: Wallet, multiplier: Decimal) -> Decimal:
    multiplier = multiplier.quantize(CENT, rounding=ROUND_HALF_UP)
    payout = (Decimal(bet.amount) * multiplier).quantize(CENT, rounding=ROUND_HALF_UP)
    bet.cashout_multiplier, bet.payout, bet.status = multiplier, payout, "won"
    _post_wallet(db, wallet, payout, WalletEntryType.BET_PAYOUT.value, bet)
    _settle_auto_setting(db, bet.user_id, bet.panel, payout - Decimal(bet.amount))
    return payout


def _action_fingerprint(action: str, slot: int, data: dict) -> str:
    payload = {"action": action, "slot": slot}
    if action == "bet":
        def canonical_money(value):
            if value is None:
                return None
            try:
                return str(_money(value))
            except ValueError:
                return str(value)
        payload.update(amount=canonical_money(data.get("amount")),
            auto_cashout=canonical_money(data.get("auto_cashout")))
    elif action == "cashout":
        payload["round_id"] = data.get("rid")
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _action_result(action: str, bet: AviatorBet, wallet: Wallet, **extra) -> dict:
    return {"ok": True, "action": action, "wallet_mode": "main",
        "round_id": bet.round_id, "slot": bet.panel,
        "bet": {"id": bet.id, "round_id": bet.round_id, "panel": bet.panel,
            "amount": float(bet.amount), "auto_cashout": float(bet.auto_cashout) if bet.auto_cashout is not None else None,
            "cashout_multiplier": float(bet.cashout_multiplier) if bet.cashout_multiplier is not None else None,
            "payout": float(bet.payout), "status": bet.status, "auto_bet": bet.auto_bet},
        "balance": float(wallet.cash_balance), **extra}


def _main_wallet_snapshot(db, wallet: Wallet) -> dict:
    version = db.execute(select(func.coalesce(func.max(WalletLedger.id), 0)).where(
        WalletLedger.wallet_id == wallet.id, WalletLedger.field == "cash_balance")).scalar_one()
    cash = float(wallet.cash_balance)
    return {"cash": cash, "balance": cash, "version": int(version)}


def _save_action(db, user_id: int, key: str, fingerprint: str, action: str,
                 round_id: int, slot: int, result: dict) -> None:
    db.add(AviatorAction(user_id=user_id, idempotency_key=key,
        request_hash=fingerprint, action=action, round_id=round_id,
        panel=slot, result=result, created_at=_utcnow()))


def _bet_round_target(phase: str, round_id: int, phase_ends_at: datetime, now: datetime) -> tuple[int, str]:
    if phase in {"WAITING", "FLYING", "CRASHED"}:
        return round_id + 1, "queued"
    raise ValueError("Aviator is changing rounds. Please try again.")


def _promote_round_bets(db, round_id: int) -> int:
    result = db.execute(update(AviatorBet).where(AviatorBet.round_id == round_id,
        AviatorBet.wallet_mode == "legacy", AviatorBet.status == "queued").values(status="active")
        .execution_options(synchronize_session=False))
    return int(result.rowcount or 0)


# Aviator money actions lock in this order: projected round, bet, then wallet.
def _main_bet_cancel_transaction(user_id: int, data: dict) -> dict:
    action = str(data.get("t", ""))
    slot = int(data.get("slot", data.get("panel", 0)))
    key = str(data.get("idempotency_key") or data.get("request_id") or "")
    if user_id <= 0:
        return {"ok": False, "error": "Sign in to place Aviator bets."}
    if action not in {"bet", "cancel"} or slot not in (1, 2) or not 16 <= len(key) <= 80:
        return {"ok": False, "error": "Invalid Aviator action."}
    fingerprint = _action_fingerprint(action, slot, data)
    try:
        with SessionLocal() as db:
            # The projected Postgres round and its deadline are the sole bet gate.
            assert_lock_order(db, "round")
            state = db.execute(select(aviator_persistence.AviatorRedisRound)
                .order_by(aviator_persistence.AviatorRedisRound.round_id.desc())
                .limit(1).with_for_update()).scalars().first()
            if state is None:
                logger.warning("aviator.action_rejected user_id=%s action=%s reason=round_not_projected",
                    user_id, action)
                return {"ok": False, "reason_code": "GAME_TEMPORARILY_UNAVAILABLE",
                    "error": "Aviator game temporarily unavailable. No bet was placed. Please retry shortly."}
            current_round_id = int(state.round_id)
            betting_ends_ms = int(state.betting_ends_at_ms or 0)
            if betting_ends_ms <= 0:
                logger.warning("aviator.action_rejected user_id=%s action=%s round_id=%s reason=deadline_missing",
                    user_id, action, current_round_id)
                return {"ok": False, "reason_code": "GAME_TEMPORARILY_UNAVAILABLE",
                    "error": "Aviator game temporarily unavailable. No bet was placed. Please retry shortly."}
            server_now_ms = aviator_persistence.postgres_now_ms(db)
            betting_open = (state.state == "BETTING"
                and server_now_ms < betting_ends_ms - BETTING_SAFETY_MARGIN_MS)
            prior = db.execute(select(AviatorAction).where(AviatorAction.user_id == user_id,
                AviatorAction.idempotency_key == key).with_for_update()).scalars().first()
            if prior:
                if prior.request_hash != fingerprint:
                    return {"ok": False, "error": "This idempotency key was already used for a different action."}
                return dict(prior.result)
            _verify_user(db, user_id)
            now = _utcnow()
            if not betting_open:
                logger.info("aviator.action_rejected user_id=%s action=%s round_id=%s reason=BETTING_CLOSED server_now_ms=%s deadline_ms=%s",
                    user_id, action, current_round_id, server_now_ms, betting_ends_ms)
                return {"ok": False, "reason_code": "BETTING_CLOSED",
                    "error": "Betting is closed. Place your bet in the next betting window."}
            if action == "bet":
                try:
                    amount = _money(data.get("amount"))
                except ValueError as exc:
                    return {"ok": False, "reason_code": "AMOUNT_LIMITS", "error": str(exc)}
                auto_value = data.get("auto_cashout")
                auto_cashout = _money(auto_value) if auto_value is not None else None
                if auto_cashout is not None and not Decimal("1.01") <= auto_cashout <= Decimal("5000"):
                    return {"ok": False, "reason_code": "AMOUNT_LIMITS",
                        "error": "Auto cash out must be between 1.01x and 5,000x."}
                assert_lock_order(db, "bet")
                existing = db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id,
                    AviatorBet.round_id == current_round_id, AviatorBet.panel == slot,
                    AviatorBet.wallet_mode == "main",
                    AviatorBet.status.in_(("pending", "queued", "active")))
                    .with_for_update()).scalars().first()
                if existing:
                    return {"ok": False, "error": "A bet already exists in this slot for that round."}
                wallet_id = db.execute(select(Wallet.id).where(Wallet.user_id == user_id)).scalar_one_or_none()
                if wallet_id is None:
                    return {"ok": False, "error": "Main wallet not found."}
                bet = AviatorBet(user_id=user_id, round_id=current_round_id, panel=slot,
                    amount=amount, auto_cashout=auto_cashout, payout=Decimal("0.00"),
                    auto_bet=False, status="active", wallet_mode="main",
                    redis_registration_state="registered", created_at=now)
                db.add(bet)
                db.flush()
                assert_lock_order(db, "wallet")
                try:
                    WalletLedgerService.debit(db, wallet_id, "cash_balance", amount,
                        WalletEntryType.AVIATOR_BET_DEBIT.value, key,
                        reference_type="AVIATOR_BET", reference_id=str(bet.id))
                except AppException as exc:
                    return {"ok": False, "reason_code": "INSUFFICIENT_BALANCE",
                        "error": "Insufficient main wallet balance."}
                wallet = db.get(Wallet, wallet_id)
                wallet.lifetime_bet = Decimal(wallet.lifetime_bet or 0) + amount
                result = _action_result(action, bet, wallet)
                result["wallet_snapshot"] = _main_wallet_snapshot(db, wallet)
            else:
                assert_lock_order(db, "bet")
                bet = db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id,
                    AviatorBet.panel == slot, AviatorBet.round_id == current_round_id,
                    AviatorBet.wallet_mode == "main", AviatorBet.status == "active")
                    .with_for_update()).scalars().first()
                if bet is None:
                    return {"ok": False, "error": "No active bet can be cancelled in this betting window."}
                wallet_id = db.execute(select(Wallet.id).where(Wallet.user_id == user_id)).scalar_one_or_none()
                if wallet_id is None:
                    return {"ok": False, "error": "Main wallet not found."}
                bet.status = "cancelled"
                assert_lock_order(db, "wallet")
                WalletLedgerService.refund(db, wallet_id, "cash_balance", Decimal(bet.amount),
                    WalletEntryType.AVIATOR_BET_REFUND.value, f"aviator-bet:{bet.id}:cancel",
                    reference_type="AVIATOR_BET", reference_id=str(bet.id))
                wallet = db.get(Wallet, wallet_id)
                result = _action_result(action, bet, wallet, refunded=float(bet.amount))
                result["wallet_snapshot"] = _main_wallet_snapshot(db, wallet)
            _save_action(db, user_id, key, fingerprint, action, bet.round_id, slot, result)
            db.commit()
            return result
    except IntegrityError:
        with SessionLocal() as db:
            prior = db.execute(select(AviatorAction).where(AviatorAction.user_id == user_id,
                AviatorAction.idempotency_key == key)).scalars().first()
            if prior and prior.request_hash == fingerprint:
                return prior.result
        return {"ok": False, "error": "Aviator action conflicted. Please retry with a new key."}
    except ValueError as exc:
        return {"ok": False, "reason_code": "INVALID_ACTION", "error": str(exc)}
    except AppException as exc:
        return {"ok": False, "error": exc.message}


def _cashout_locked(db, state: AviatorGameState, bet: AviatorBet, wallet: Wallet,
        now: datetime, requested_multiplier: Decimal | None = None) -> dict:
    if bet.status == "won":
        return _action_result("cashout", bet, wallet, payout=float(bet.payout),
            cashout_multiplier=float(bet.cashout_multiplier), already_cashed_out=True)
    if bet.status != "active" or state.phase != "FLYING" or state.flight_started_at is None:
        return {"ok": False, "error": "The round has crashed or this bet is not active."}
    elapsed = max(0.0, (now - (_naive(state.flight_started_at) or now)).total_seconds())
    current = Decimal(str(_multiplier(elapsed)))
    crash_point = Decimal(state.crash)
    if current >= crash_point:
        return {"ok": False, "error": "Too late — the round has already crashed."}
    multiplier = min(current, requested_multiplier) if requested_multiplier is not None else current
    multiplier = multiplier.quantize(CENT, rounding=ROUND_HALF_UP)
    if multiplier >= crash_point:
        return {"ok": False, "error": "Too late — the round has already crashed."}
    payout = (Decimal(bet.amount) * multiplier).quantize(CENT, rounding=ROUND_HALF_UP)
    bet.status, bet.cashout_multiplier, bet.payout = "won", multiplier, payout
    ledger_key = f"aviator-bet:{bet.id}:payout"
    WalletLedgerService.post(db, wallet.id, "cash_balance", payout,
        WalletEntryType.AVIATOR_BET_PAYOUT.value, transaction_id=ledger_key,
        reference_type="AVIATOR_BET", reference_id=str(bet.id), idempotency_key=ledger_key)
    wallet.lifetime_win = Decimal(wallet.lifetime_win or 0) + payout
    return _action_result("cashout", bet, wallet, payout=float(payout),
        cashout_multiplier=float(multiplier))


def _main_cashout_transaction(user_id: int, data: dict) -> dict:
    if user_id <= 0:
        return {"ok": False, "error": "Sign in to cash out."}
    try:
        slot = int(data.get("slot", data.get("panel", 0)))
        round_id = int(data.get("rid"))
    except (TypeError, ValueError):
        return {"ok": False, "error": "A valid round and bet slot are required."}
    key = str(data.get("idempotency_key") or data.get("request_id") or "")
    if slot not in (1, 2) or not 16 <= len(key) <= 80:
        return {"ok": False, "error": "Invalid cashout request."}
    fingerprint = _action_fingerprint("cashout", slot, {"rid": round_id})
    try:
        with SessionLocal() as db:
            assert_lock_order(db, "round")
            state = db.execute(select(aviator_persistence.AviatorRedisRound)
                .where(aviator_persistence.AviatorRedisRound.round_id == round_id)
                .with_for_update()).scalars().first()
            if state is not None:
                state_name = str(state.state).upper()
                started_ms = int(state.started_at_ms or 0)
                crash_value = state.crash_point
            else:
                legacy_state = db.execute(select(AviatorGameState).where(
                    AviatorGameState.id == 1, AviatorGameState.round_id == round_id)
                    .with_for_update()).scalars().first()
                state_name = str(legacy_state.phase).upper() if legacy_state else ""
                started_ms = int((_epoch(legacy_state.flight_started_at) or 0) * 1000) if legacy_state else 0
                crash_value = legacy_state.crash if legacy_state else None
            if state is None:
                if legacy_state is None:
                    logger.warning("aviator.cashout_rejected user_id=%s round_id=%s reason=round_not_projected",
                        user_id, round_id)
                    return {"ok": False, "reason_code": "GAME_TEMPORARILY_UNAVAILABLE",
                        "error": "Aviator game temporarily unavailable. Please retry shortly."}
            server_now_ms = aviator_persistence.postgres_now_ms(db)
            prior = db.execute(select(AviatorAction).where(AviatorAction.user_id == user_id,
                AviatorAction.idempotency_key == key).with_for_update()).scalars().first()
            if prior:
                if prior.request_hash != fingerprint:
                    return {"ok": False, "error": "This idempotency key was used for another action."}
                result = dict(prior.result)
                wallet = _wallet(db, user_id)
                if wallet is None:
                    result.pop("balance", None)
                else:
                    result["balance"] = float(wallet.cash_balance)
                result["wallet_mode"] = "main"
                return result
            assert_lock_order(db, "bet")
            bet = db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id,
                AviatorBet.round_id == round_id, AviatorBet.panel == slot,
                AviatorBet.status.in_(("active", "won")))
                .with_for_update()).scalars().first()
            if bet is None:
                return {"ok": False, "error": "No active bet was found for this round."}
            if bet.wallet_mode != "main":
                return {"ok": False, "error": "This wager is not backed by the Main Balance."}
            if bet.status == "won":
                return {"ok": False, "reason_code": "ALREADY_CASHED_OUT",
                    "error": "This bet has already been cashed out."}
            if bet.status != "active":
                return {"ok": False, "error": "This bet is not active."}
            if state_name not in {"RUNNING", "FLYING"} or not started_ms:
                return {"ok": False, "reason_code": "ROUND_CRASHED",
                    "error": "The round has crashed or has not started."}
            crash_point = Decimal(str(crash_value))
            crash_after = aviator_fair.time_to_crash(float(crash_point))
            elapsed = max(0.0, (server_now_ms - started_ms) / 1000)
            if elapsed >= crash_after:
                return {"ok": False, "reason_code": "ROUND_CRASHED",
                    "error": "Too late — the round has already crashed."}
            multiplier = Decimal(str(_multiplier(elapsed))).quantize(CENT, rounding=ROUND_HALF_UP)
            if multiplier >= crash_point:
                return {"ok": False, "reason_code": "ROUND_CRASHED",
                    "error": "Too late — the round has already crashed."}
            payout = (Decimal(bet.amount) * multiplier).quantize(CENT, rounding=ROUND_HALF_UP)
            wallet_id = db.execute(select(Wallet.id).where(Wallet.user_id == user_id)).scalar_one_or_none()
            if wallet_id is None:
                return {"ok": False, "error": "Main wallet not found."}
            bet.status, bet.cashout_multiplier, bet.payout = "won", multiplier, payout
            assert_lock_order(db, "wallet")
            WalletLedgerService.credit(db, wallet_id, "cash_balance", payout,
                WalletEntryType.AVIATOR_BET_PAYOUT.value, key,
                reference_type="AVIATOR_BET", reference_id=str(bet.id))
            wallet = db.get(Wallet, wallet_id)
            wallet.lifetime_win = Decimal(wallet.lifetime_win or 0) + payout
            result = _action_result("cashout", bet, wallet, payout=float(payout),
                cashout_multiplier=float(multiplier))
            result["wallet_snapshot"] = _main_wallet_snapshot(db, wallet)
            _save_action(db, user_id, key, fingerprint, "cashout", round_id, slot, result)
            db.commit()
            return result
    except IntegrityError:
        with SessionLocal() as db:
            prior = db.execute(select(AviatorAction).where(AviatorAction.user_id == user_id,
                AviatorAction.idempotency_key == key)).scalars().first()
            if prior and prior.request_hash == fingerprint:
                return prior.result
        return {"ok": False, "error": "Cashout conflicted. Please retry."}
    except AppException as exc:
        return {"ok": False, "error": exc.message}


def _act_transaction(user_id: int, data: dict, state_hint: dict | None = None) -> dict:
    """Apply one player action in a short transaction with durable idempotency."""
    action = str(data.get("t", ""))
    try:
        slot = int(data.get("slot", data.get("panel")))
    except (TypeError, ValueError):
        return {"ok": False, "error": "Choose a valid bet slot."}
    key = str(data.get("idempotency_key") or data.get("request_id") or "")
    if action not in {"bet", "cancel", "cashout"} or slot not in (1, 2):
        return {"ok": False, "error": "Invalid Aviator action."}
    if not 16 <= len(key) <= 80:
        return {"ok": False, "error": "A valid action idempotency key is required."}
    fingerprint = _action_fingerprint(action, slot, data)
    hint_phase = str((state_hint or {}).get("phase", "")).upper()
    now = _utcnow()
    try:
        with SessionLocal() as db:
            prior = db.execute(select(AviatorAction).where(
                AviatorAction.user_id == user_id,
                AviatorAction.idempotency_key == key,
            )).scalars().first()
            if prior:
                if prior.request_hash != fingerprint:
                    return {"ok": False, "error": "This idempotency key was already used for another action."}
                return prior.result

            # The Redis snapshot is the fast hint; this row lock resolves races with
            # round start/crash before any wallet movement is committed.
            state = db.execute(select(AviatorGameState).where(AviatorGameState.id == 1)
                .with_for_update()).scalars().first()
            if state is None:
                return {"ok": False, "error": "Aviator is starting a new round. Please try again."}
            # Another concurrent request using the same idempotency key may have
            # completed while this request waited for the round row.
            prior = db.execute(select(AviatorAction).where(
                AviatorAction.user_id == user_id,
                AviatorAction.idempotency_key == key,
            )).scalars().first()
            if prior:
                if prior.request_hash != fingerprint:
                    return {"ok": False, "error": "This idempotency key was already used for another action."}
                return prior.result

            try:
                _check_rate_limit(user_id, action)
                _verify_user(db, user_id)
            except ValueError as exc:
                return {"ok": False, "error": str(exc)}

            now = _utcnow()
            if action == "bet":
                try:
                    target_round_id, status = _bet_round_target(state.phase, state.round_id, state.phase_ends_at, now)
                except ValueError as exc:
                    return {"ok": False, "error": str(exc)}
                if hint_phase and hint_phase not in {"WAITING", "FLYING", "CRASHED"}:
                    logger.debug("Ignoring invalid cached Aviator phase %s", hint_phase)
                amount = _money(data.get("amount"))
                auto_value = data.get("auto_cashout")
                auto_cashout = _money(auto_value) if auto_value is not None else None
                if auto_cashout is not None and auto_cashout < Decimal("1.01"):
                    return {"ok": False, "error": "Auto cash out must be at least 1.01x."}
                existing = db.execute(select(AviatorBet).where(
                    AviatorBet.user_id == user_id,
                    AviatorBet.round_id == target_round_id,
                    AviatorBet.panel == slot,
                    AviatorBet.wallet_mode == "main",
                ).with_for_update()).scalars().first()
                if existing and existing.status != "cancelled":
                    return {"ok": False, "error": "A bet already exists in this slot for that round."}
                wallet = _wallet(db, user_id, lock=True)
                if wallet is None:
                    return {"ok": False, "error": "Wallet not found."}
                if Decimal(wallet.cash_balance) < amount:
                    return {"ok": False, "error": "Insufficient cash balance."}
                bet = existing or AviatorBet(user_id=user_id, round_id=target_round_id, panel=slot,
                    amount=amount, auto_cashout=auto_cashout, cashout_multiplier=None,
                    payout=Decimal("0.00"), auto_bet=False, status=status,
                    wallet_mode="main", created_at=now)
                bet.amount, bet.auto_cashout = amount, auto_cashout
                bet.cashout_multiplier, bet.payout = None, Decimal("0.00")
                bet.auto_bet, bet.status, bet.wallet_mode, bet.created_at = False, status, "main", now
                if existing is None:
                    db.add(bet)
                db.flush()
                _post_wallet(db, wallet, -amount, WalletEntryType.BET_DEBIT.value, bet)
                wallet.lifetime_bet = Decimal(wallet.lifetime_bet or 0) + amount
                result = _action_result(action, bet, wallet)
                _save_action(db, user_id, key, fingerprint, action, target_round_id, slot, result)
                db.commit()
                return result

            candidate = db.execute(select(AviatorBet).where(
                AviatorBet.user_id == user_id,
                AviatorBet.panel == slot,
                AviatorBet.round_id.in_([state.round_id, state.round_id + 1]),
                AviatorBet.wallet_mode == "main",
                AviatorBet.status.in_(["queued", "pending"] if action == "cancel" else ["active"]),
            ).order_by(AviatorBet.round_id.desc()).with_for_update()).scalars().first()
            if candidate is None:
                if action == "cashout" and state.phase == "CRASHED":
                    return {"ok": False, "error": "Too late — the round has already crashed."}
                if action == "cancel" and state.phase == "FLYING":
                    return {"ok": False, "error": "Too late — the next round has already started."}
                return {"ok": False, "error": "No cancellable bet." if action == "cancel" else "No active bet in this slot."}

            if action == "cancel":
                if candidate.status == "queued" and candidate.round_id <= state.round_id and state.phase != "WAITING":
                    return {"ok": False, "error": "Too late — the next round has already started."}
                if candidate.status == "pending" and (state.phase != "WAITING" or now >= (_naive(state.phase_ends_at) or now)):
                    return {"ok": False, "error": "Too late — the round has already started."}
                claim = db.execute(update(AviatorBet).where(
                    AviatorBet.id == candidate.id,
                    AviatorBet.status == candidate.status,
                ).values(status="cancelled").execution_options(synchronize_session=False))
                if claim.rowcount != 1:
                    return {"ok": False, "error": "Too late — the bet has already started."}
                wallet = _wallet(db, user_id, lock=True)
                if wallet is None:
                    return {"ok": False, "error": "Wallet not found."}
                candidate.status = "cancelled"
                _post_wallet(db, wallet, Decimal(candidate.amount), WalletEntryType.BET_REFUND.value, candidate)
                result = _action_result(action, candidate, wallet, refunded=float(candidate.amount))
                _save_action(db, user_id, key, fingerprint, action, candidate.round_id, slot, result)
                db.commit()
                return result

            if state.phase != "FLYING" or state.flight_started_at is None:
                return {"ok": False, "error": "Too late — the round has already crashed."}
            multiplier = _multiplier((now - _naive(state.flight_started_at)).total_seconds())
            if multiplier >= float(state.crash):
                return {"ok": False, "error": "Too late — the round has already crashed."}
            wallet = _wallet(db, user_id, lock=True)
            if wallet is None:
                return {"ok": False, "error": "Wallet not found."}
            _record_cashout(db, candidate, wallet, Decimal(str(multiplier)))
            result = _action_result(action, candidate, wallet,
                cashout_multiplier=float(candidate.cashout_multiplier), payout=float(candidate.payout))
            _save_action(db, user_id, key, fingerprint, action, candidate.round_id, slot, result)
            db.commit()
            return result
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    except IntegrityError as exc:
        constraint = getattr(getattr(getattr(exc, "orig", None), "diag", None), "constraint_name", None)
        with SessionLocal() as db:
            prior = db.execute(select(AviatorAction).where(
                AviatorAction.user_id == user_id, AviatorAction.idempotency_key == key,
            )).scalars().first()
            if prior:
                if prior.request_hash == fingerprint:
                    return prior.result
                return {"ok": False, "error": "This idempotency key was already used for another action."}
        if constraint == "uq_aviator_bet_round_user_panel":
            return {"ok": False, "error": "A bet already exists in this slot for that round."}
        logger.warning("Aviator transaction conflicted user=%s slot=%s action=%s", user_id, slot, action,
            exc_info=True)
        return {"ok": False, "error": "Aviator action conflicted with a round update. Please try again."}


def _act(user_id: int, data: dict, state_hint: dict | None = None) -> dict:
    started = time.perf_counter()
    result = _act_transaction(user_id, data, state_hint)
    elapsed_ms = (time.perf_counter() - started) * 1000
    if elapsed_ms > 30:
        logger.warning("Aviator action=%s exceeded 30ms round=%s duration_ms=%.1f",
            data.get("t"), result.get("round_id") or (state_hint or {}).get("rid"), elapsed_ms)
    return result


def _update_bots(bots: list[dict], multiplier: float, crash: float) -> bool:
    changed = False
    for bot in bots:
        if bot["status"] != "placed":
            continue
        if bot["auto"] <= multiplier and bot["auto"] < crash:
            bot["status"] = "won"
            bot["m"] = bot["auto"]
            bot["p"] = round(bot["a"] * bot["auto"], 2)
            changed = True
        elif multiplier >= crash:
            bot["status"] = "lost"
            changed = True
    return changed


def _crash_locked(db, row: AviatorGameState, record: AviatorRound, now: datetime) -> list[int]:
    if row.phase != "FLYING" or row.round_id != record.id:
        return []
    if db.get(AviatorRound, row.round_id) is None:
        db.add(record)
    record.state, record.crashed_at = "CRASHED", now
    record.server_seed = record.server_seed or ""
    row.phase, row.phase_started_at = "CRASHED", now
    row.phase_ends_at, row.updated_at = now + timedelta(seconds=CRASH_DISPLAY_SECONDS), now
    row.bot_bets = list(row.bot_bets or [])
    _update_bots(row.bot_bets, float(row.crash), float(row.crash))
    return _mark_active_bets_lost(db, row.round_id)


def _to_waiting(db, row: AviatorGameState, now: datetime, *, new_round: bool) -> list[int]:
    if new_round:
        row.round_id += 1
    record = db.get(AviatorRound, row.round_id)
    if record is None:
        record = _new_round(db, row.round_id, now)
    row.crash = record.crash_multiplier
    row.phase = "WAITING"
    row.phase_started_at = now
    row.phase_ends_at = now + timedelta(seconds=_wait_seconds())
    row.flight_started_at = None
    row.bot_bets = _new_bots()
    return _queue_round_auto_bets(db, row.round_id, now)


def _legacy_void(db, row: AviatorGameState, now: datetime) -> list[int]:
    """Refund unfinished pre-commitment rounds when adopting the fair engine."""
    record = db.get(AviatorRound, row.round_id)
    if record is None:
        record = AviatorRound(id=row.round_id, crash_multiplier=row.crash,
            state="VOID", started_at=_naive(row.flight_started_at), crashed_at=now, created_at=now)
        db.add(record)
    else:
        record.state, record.server_seed = "VOID", None
        record.crashed_at = now
    bets = db.execute(select(AviatorBet).where(AviatorBet.round_id == row.round_id,
        AviatorBet.wallet_mode == "legacy", AviatorBet.status.in_(["pending", "active"]))
        .order_by(AviatorBet.user_id, AviatorBet.panel)
        .with_for_update()).scalars().all()
    users = []
    for bet in bets:
        wallet = _wallet(db, bet.user_id, lock=True)
        if wallet:
            _post_wallet(db, wallet, Decimal(bet.amount), WalletEntryType.BET_REFUND.value, bet)
        bet.status = "cancelled"
        users.append(bet.user_id)
    row.phase = "CRASHED"
    row.phase_started_at = now
    row.phase_ends_at = now
    row.updated_at = now
    return users


def _start_flight(db, row: AviatorGameState, now: datetime) -> None:
    record = db.get(AviatorRound, row.round_id)
    if record is None:
        record = _new_round(db, row.round_id, now)
        row.crash = record.crash_multiplier
    record.state, record.started_at = "FLYING", now
    row.phase, row.phase_started_at, row.flight_started_at = "FLYING", now, now
    crash = max(1.0, float(row.crash))
    row.phase_ends_at = now + timedelta(seconds=math.log(crash) / GROWTH)
    _promote_round_bets(db, row.round_id)


def _advance_round(now: datetime | None = None) -> tuple[dict, bool, list[int]]:
    now = now or _utcnow()
    changed = False
    balance_updates: set[int] = set()
    with SessionLocal() as db:
        row = db.execute(select(AviatorGameState).where(AviatorGameState.id == 1)
            .with_for_update()).scalars().first()
        if row is None:
            last_round = db.execute(select(func.coalesce(func.max(AviatorRound.id), 0))).scalar_one()
            rid = int(last_round) + 1
            record = _new_round(db, rid, now)
            row = AviatorGameState(id=1, round_id=rid, phase="WAITING", crash=record.crash_multiplier,
                phase_started_at=now, phase_ends_at=now + timedelta(seconds=_wait_seconds()),
                flight_started_at=None, bot_bets=_new_bots(), updated_at=now)
            db.add(row)
            balance_updates.update(_queue_round_auto_bets(db, rid, now))
            changed = True
        else:
            current_round = db.get(AviatorRound, row.round_id)
            if current_round is None and row.phase == "FLYING":
                balance_updates.update(_legacy_void(db, row, now))
                balance_updates.update(_to_waiting(db, row, now, new_round=True))
                current_round = db.get(AviatorRound, row.round_id)
                changed = True
            elif current_round is None:
                current_round = _new_round(db, row.round_id, now)
                row.crash = current_round.crash_multiplier
                row.bot_bets = _new_bots()
                row.phase = "WAITING"
                row.phase_started_at = now
                row.phase_ends_at = now + timedelta(seconds=_wait_seconds())
                balance_updates.update(_queue_round_auto_bets(db, row.round_id, now))
                changed = True

            end_time = _naive(row.phase_ends_at) or now
            if row.phase == "WAITING" and now >= end_time:
                _start_flight(db, row, now)
                changed = True
            elif row.phase == "FLYING":
                started = _naive(row.flight_started_at) or now
                multiplier = _multiplier((now - started).total_seconds())
                crash = float(row.crash)
                bots = list(row.bot_bets or [])
                if _update_bots(bots, multiplier, crash):
                    row.bot_bets = bots
                    changed = True
                auto_bets = db.execute(select(AviatorBet).where(AviatorBet.round_id == row.round_id,
                    AviatorBet.wallet_mode == "legacy", AviatorBet.status == "active",
                    AviatorBet.auto_cashout.is_not(None))
                    .order_by(AviatorBet.user_id, AviatorBet.panel).with_for_update()).scalars().all()
                eligible = [bet for bet in auto_bets if float(bet.auto_cashout) <= multiplier
                    and float(bet.auto_cashout) < crash]
                if eligible:
                    wallets = db.execute(select(Wallet).where(Wallet.user_id.in_({bet.user_id for bet in eligible}))
                        .order_by(Wallet.user_id).with_for_update()).scalars().all()
                    by_user = {wallet.user_id: wallet for wallet in wallets}
                    for bet in eligible:
                        wallet = by_user.get(bet.user_id)
                        if wallet is None:
                            raise RuntimeError("Aviator auto-cashout wallet missing for user %s" % bet.user_id)
                        _record_cashout(db, bet, wallet, Decimal(bet.auto_cashout))
                        balance_updates.add(bet.user_id)
                    changed = True
                main_auto_bets = db.execute(select(AviatorBet).where(AviatorBet.round_id == row.round_id,
                    AviatorBet.wallet_mode == "main", AviatorBet.status == "active",
                    AviatorBet.auto_cashout.is_not(None), AviatorBet.auto_cashout <= Decimal(str(multiplier)),
                    AviatorBet.auto_cashout < Decimal(str(crash)))
                    .order_by(AviatorBet.user_id, AviatorBet.panel).with_for_update()).scalars().all()
                for bet in main_auto_bets:
                    wallet = db.execute(select(Wallet).where(Wallet.user_id == bet.user_id)
                        .with_for_update()).scalars().first()
                    if wallet is None:
                        raise RuntimeError("Aviator auto-cashout main wallet missing for user %s" % bet.user_id)
                    result = _cashout_locked(db, row, bet, wallet, now, Decimal(bet.auto_cashout))
                    if result.get("ok"):
                        balance_updates.add(bet.user_id)
                        changed = True
                if multiplier >= crash:
                    record = db.get(AviatorRound, row.round_id)
                    if record is None:
                        raise RuntimeError("Current Aviator round result record is missing")
                    balance_updates.update(_crash_locked(db, row, record, now))
                    changed = True
            elif row.phase == "CRASHED" and now >= end_time:
                balance_updates.update(_to_waiting(db, row, now, new_round=True))
                changed = True
            elif row.phase not in {"WAITING", "FLYING", "CRASHED"}:
                logger.error("Invalid persisted Aviator phase %r; starting a fresh round", row.phase)
                balance_updates.update(_to_waiting(db, row, now, new_round=True))
                changed = True

            if changed:
                row.updated_at = now
        try:
            if changed:
                db.commit()
            else:
                db.rollback()
                row = db.get(AviatorGameState, 1)
            if row is None:
                raise RuntimeError("Aviator state row disappeared")
            snapshot = _refresh_state(db, row)
        except IntegrityError:
            db.rollback()
            logger.exception("Aviator scheduler transaction conflicted; will retry next tick")
            raise
    return snapshot, changed, sorted(balance_updates)


async def _push_action_event(event: dict):
    await ws_manager.broadcast_json({"code": "AVIATOR_EVENT", "data": event})


async def _push_bets_event():
    await ws_manager.broadcast_json({"code": "AVIATOR_BETS", "data": await asyncio.to_thread(_bets_msg)})


async def _aviator_fanout_event(event: dict):
    event_type = event.get("t")
    if event_type == "betting":
        now = time.time()
        ends = int(event.get("ends", 0)) / 1000
        _state.update(phase="WAITING", rid=int(event.get("rid", 0)), crash=1.0,
            phase_started_at=now, phase_ends_at=ends, flight_started_at=None,
            server_seed_hash=event.get("hash"), server_seed=None)
        await _broadcast(_state_msg())
    elif event_type == "start":
        started = int(event.get("ts", 0)) / 1000
        _state.update(phase="FLYING", rid=int(event.get("rid", 0)),
            phase_started_at=started, flight_started_at=started,
            phase_ends_at=started, crash=1.0)
        await _broadcast(_state_msg())
    elif event_type == "crash":
        now = time.time()
        _state.update(phase="CRASHED", rid=int(event.get("rid", 0)),
            crash=float(event.get("m", 1.0)), phase_started_at=now,
            phase_ends_at=now + CRASH_DISPLAY_SECONDS, flight_started_at=None,
            server_seed=event.get("seed"), server_seed_hash=event.get("hash"),
            client_seed=event.get("client_seed"), nonce=event.get("nonce"))
        await _broadcast(_state_msg())
    if event_type in {"bet", "cash", "cancel", "promote", "settle", "wallet_repair"} and event.get("u") is not None:
        actor_id = int(event["u"])
        if event_type == "wallet_repair":
            await _push_wallet_updates([actor_id], main_mode=True)
        redis = ws_manager._redis
        if redis is not None:
            try:
                personal = await _personal_state_for_user(redis, actor_id)
                await asyncio.gather(*(_send(ws, personal) for ws, uid in list(_connections.items())
                    if uid == actor_id))
            except Exception:
                logger.exception("Could not synchronize Aviator bet state user=%s", actor_id)
    await _broadcast(event)


async def event_fanout_loop():
    """API-side WebSocket subscriber used when the scheduler lives in a worker."""
    while True:
        try:
            redis = ws_manager._redis
            if redis is None:
                raise RuntimeError("Aviator requires the configured Redis connection")
            await aviator_engine.run_aviator_with_mode(redis, _aviator_fanout_event,
                scheduler_enabled=False)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Aviator event subscriber failed; reconnecting")
            await asyncio.sleep(1)


def start_event_fanout() -> asyncio.Task:
    global _fanout_task
    if _fanout_task is None or _fanout_task.done():
        _fanout_task = asyncio.create_task(event_fanout_loop(), name="aviator-event-fanout")
    return _fanout_task


async def stop_event_fanout(task: asyncio.Task | None = None) -> None:
    global _fanout_task
    target = task or _fanout_task
    if target and not target.done():
        target.cancel()
        try:
            await target
        except asyncio.CancelledError:
            pass
    if _fanout_task is target:
        _fanout_task = None


async def game_loop():
    logger.info("Aviator Redis-authoritative round scheduler started")

    while True:
        try:
            redis = ws_manager._redis
            if redis is None:
                raise RuntimeError("Aviator requires the configured Redis connection")
            await run_aviator(redis, _aviator_fanout_event)
        except asyncio.CancelledError:
            logger.info("Aviator round scheduler stopped")
            raise
        except Exception:
            logger.exception("Aviator scheduler failed; Redis state will be retried")
            await _broadcast({"t": "err", "event": "error", "msg": "Aviator is reconnecting to the round server."})
            await asyncio.sleep(1)


def start_game_loop() -> asyncio.Task:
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


async def _run_player_action(user_id: int, data: dict):
    started = time.perf_counter()
    result = {}
    action = str(data.get("t", ""))
    try:
        if action in {"bet", "cancel", "cashout"}:
            result = await _route_player_money_action(user_id, data)
            if result.get("ok") and result.get("wallet_mode") == "main":
                await _push_wallet_updates([user_id], main_mode=True)
                await _push_all()
                try:
                    if ws_manager._redis is not None:
                        await ws_manager._redis.publish(aviator_redis.EVENTS_CHANNEL, json.dumps({
                            "t": action, "u": user_id, "p": int(data.get("slot", 0)),
                            "rid": int(result.get("round_id", 0)),
                            "status": result.get("bet", {}).get("status"),
                            "payout": result.get("payout"), "display_only": True,
                        }, separators=(",", ":")))
                except Exception:
                    logger.exception("Aviator display-only action publish failed")
        else:
            result = await _redis_player_action(user_id, data)
        if not result.get("ok"):
            code = "ERR_AVIATOR_" + str(data.get("t", "ACTION")).upper()
            raise AppException(status=409, message=result.get("error", "Aviator action failed."),
                message_code=code, data=result)
        return success_response(result)
    finally:
        elapsed_ms = (time.perf_counter() - started) * 1000
        try:
            from app.workers.metrics import observe_aviator_action_stage
            observe_aviator_action_stage(action, "action_ack",
                str(result.get("wallet_mode") or "main"), elapsed_ms)
        except Exception:
            logger.exception("Could not record Aviator acknowledgement timing action=%s", action)
        if elapsed_ms > 5:
            logger.warning("Aviator request action=%s exceeded 5ms round=%s duration_ms=%.1f",
                data.get("t"), (result or {}).get("round_id"), elapsed_ms)


def _normalize_redis_action(result: dict, action: str, slot: int) -> dict:
    result = {key: value for key, value in result.items()
        if key not in {"balance", "bal", "balance_minor"}}
    if not result.get("ok"):
        return result
    raw_bet = result.get("bet")
    if raw_bet:
        bet = {**raw_bet, "id": raw_bet.get("bet_id"), "round_id": int(raw_bet.get("round_id", result.get("round_id", 0))),
            "panel": int(raw_bet.get("panel", slot)), "amount": int(raw_bet.get("amount_minor", 0)) / 100,
            "auto_cashout": (int(raw_bet["auto_cashout_minor"]) / 100
                if raw_bet.get("auto_cashout_minor") is not None else None),
            "payout": int(raw_bet.get("payout_minor", 0)) / 100,
            "cashout_multiplier": raw_bet.get("cashout_multiplier"),
            "status": raw_bet.get("status"), "auto_bet": False}
    else:
        bet = {"id": result.get("bet_id"), "round_id": int(result.get("round_id", 0)),
            "panel": slot, "amount": int(result.get("amount_minor", 0)) / 100,
            "payout": int(result.get("w", 0)) / 100, "cashout_multiplier": result.get("m"),
            "status": "won", "auto_bet": False}
    return {**result, "action": action, "slot": slot, "bet": bet,
        "payout": int(result.get("w", result.get("bet", {}).get("payout_minor", 0))) / 100,
        "cashout_multiplier": result.get("m", result.get("bet", {}).get("cashout_multiplier"))}


def _main_wallet_balance(user_id: int) -> Decimal | None:
    with SessionLocal() as db:
        wallet = _wallet(db, user_id)
        return Decimal(wallet.cash_balance).quantize(CENT) if wallet else None


def _has_main_bet_in_current_round(user_id: int) -> bool:
    with SessionLocal() as db:
        state = db.get(AviatorGameState, 1)
        if state is None:
            return False
        return db.execute(select(AviatorBet.id).where(AviatorBet.user_id == user_id,
            AviatorBet.wallet_mode == "main",
            AviatorBet.round_id.in_((int(state.round_id), int(state.round_id) + 1)))
            .limit(1)).scalar_one_or_none() is not None


def _current_main_bet(user_id: int, panel: int, round_id: int | None = None) -> AviatorBet | None:
    with SessionLocal() as db:
        if round_id is None:
            current = db.execute(select(aviator_persistence.AviatorRedisRound.round_id)
                .order_by(aviator_persistence.AviatorRedisRound.round_id.desc()).limit(1)).scalar_one_or_none()
            if current is None:
                legacy_state = db.get(AviatorGameState, 1)
                current = legacy_state.round_id if legacy_state else None
            round_ids = [int(current), int(current) + 1] if current is not None else []
        else:
            round_ids = [int(round_id)]
        if not round_ids:
            return None
        return db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id,
            AviatorBet.panel == panel, AviatorBet.round_id.in_(round_ids),
            AviatorBet.wallet_mode == "main",
            AviatorBet.status.in_(("pending", "queued", "active")))
            .order_by(AviatorBet.round_id.desc()).limit(1)).scalars().first()


def _main_action_record(user_id: int, key: str) -> AviatorAction | None:
    if not key:
        return None
    with SessionLocal() as db:
        return db.execute(select(AviatorAction).where(AviatorAction.user_id == user_id,
            AviatorAction.idempotency_key == key)).scalars().first()


def _public_main_result(result: dict) -> dict:
    public = {key: value for key, value in result.items() if not key.startswith("_")}
    if result.get("_main_state") or result.get("wallet_mode") == "main":
        public["wallet_mode"] = "main"
    return public


def _prepare_main_bet(user_id: int, data: dict, slot: int, key: str) -> dict:
    if user_id <= 0:
        return {"ok": False, "error": "Sign in to bet with Main Balance."}
    if not 16 <= len(key) <= 80:
        return {"ok": False, "error": "A valid action idempotency key is required."}
    fingerprint = _action_fingerprint("bet", slot, data)
    amount_minor = main_amount_to_minor(data.get("amount"))
    amount = minor_to_main_amount(amount_minor)
    if amount < MIN_BET or amount > MAX_BET:
        raise ValueError("Bet amount must be between ₹1 and ₹5,000.")
    auto_value = data.get("auto_cashout")
    auto_minor = main_amount_to_minor(_money(auto_value)) if auto_value is not None else None
    auto_cashout = minor_to_main_amount(auto_minor) if auto_minor is not None else None
    if auto_cashout is not None and auto_cashout < Decimal("1.01"):
        return {"ok": False, "error": "Auto cash out must be at least 1.01x."}

    with SessionLocal() as db:
        prior = db.execute(select(AviatorAction).where(AviatorAction.user_id == user_id,
            AviatorAction.idempotency_key == key)).scalars().first()
        if prior:
            if prior.action != "bet" or prior.request_hash != fingerprint:
                return {"ok": False, "error": "This idempotency key was already used for another action."}
            if not prior.result.get("_main_state"):
                return {"ok": False, "error": "This idempotency key belongs to a legacy Aviator bet."}
            return dict(prior.result)
        try:
            _check_rate_limit(user_id, "bet")
            _verify_user(db, user_id)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}

        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id).with_for_update()).scalars().first()
        if wallet is None:
            return {"ok": False, "error": "A Main Balance wallet is required to bet."}
        # Recheck after acquiring the per-user wallet lock so concurrent replays
        # cannot both create a debit.
        prior = db.execute(select(AviatorAction).where(AviatorAction.user_id == user_id,
            AviatorAction.idempotency_key == key)).scalars().first()
        if prior:
            if prior.action != "bet" or prior.request_hash != fingerprint:
                return {"ok": False, "error": "This idempotency key was already used for another action."}
            if not prior.result.get("_main_state"):
                return {"ok": False, "error": "This idempotency key belongs to a legacy Aviator bet."}
            return dict(prior.result)
        if Decimal(wallet.cash_balance) < amount:
            return {"ok": False, "error": "Insufficient Main Balance."}
        redis = ws_manager._redis
        if redis is None:
            return {"ok": False, "error": "Aviator is reconnecting to Redis. Please retry."}
        live = {str(k): str(v) for k, v in redis.hgetall(aviator_redis.ROUND_KEY).items()}
        live_state = live.get("state", "")
        try:
            live_round = int(live["round_id"])
            live_epoch = int(live["epoch"])
        except (KeyError, TypeError, ValueError):
            return {"ok": False, "error": "Aviator round state is unavailable; bet was not placed."}
        if live_state not in {"BETTING", "WAITING", "RUNNING", "CRASHED"}:
            return {"ok": False, "error": "Aviator round state is unavailable; bet was not placed."}
        target_round = live_round if live_state == "BETTING" else live_round + 1
        authority = db.execute(select(aviator_persistence.AviatorEngineEpoch)
            .where(aviator_persistence.AviatorEngineEpoch.id == 1)).scalars().first()
        if authority is None:
            logger.error("Aviator main bet unavailable user_id=%s reason=durable_epoch_row_missing",
                user_id)
            return {"ok": False, "error": "Aviator is temporarily unavailable. Please retry."}
        if not authority.wallet_stream_anchor:
            logger.error("Aviator main bet unavailable user_id=%s reason=wallet_stream_anchor_missing epoch=%s",
                user_id, int(authority.epoch))
            return {"ok": False, "error": "Aviator is temporarily unavailable. Please retry."}
        existing_rows = db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id,
            AviatorBet.round_id == target_round, AviatorBet.panel == slot,
            AviatorBet.status.in_(("pending", "queued", "active")))
            .with_for_update()).scalars().all()
        for existing in existing_rows:
            if (existing.wallet_mode == "main"
                    and existing.redis_registration_state in {"pending", "unknown"}):
                return {"ok": False,
                    "error": "A previous Aviator bet is still being verified. Please retry shortly."}
            if existing.redis_registration_state == "rejected":
                refunded = db.execute(select(WalletLedger.id).where(
                    WalletLedger.reference_type == "AVIATOR_BET",
                    WalletLedger.reference_id == str(existing.id),
                    WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_REFUND.value)
                    .limit(1)).scalar_one_or_none()
                if refunded:
                    existing.status = "cancelled"
                    db.flush()
                    continue
                logger.error("Aviator rejected bet has no refund user_id=%s bet_id=%s",
                    user_id, existing.id)
                return {"ok": False, "error": "A previous Aviator bet is being repaired. Please retry shortly."}
            return {"ok": False, "error": "A bet already exists in this slot for that round."}

        bet_id = -(secrets.randbelow((1 << 62) - 1) + 1)
        now = _utcnow()
        bet = AviatorBet(id=bet_id, user_id=user_id, round_id=target_round, panel=slot,
            amount=amount, auto_cashout=auto_cashout, payout=Decimal("0.00"),
            auto_bet=False, status="pending", wallet_mode="main",
            redis_registration_state="pending", created_at=now)
        db.add(bet)
        db.flush()
        ledger_key = f"aviator-bet:{bet_id}:debit"
        WalletLedgerService.post(db, wallet.id, "cash_balance", -amount,
            WalletEntryType.AVIATOR_BET_DEBIT.value, transaction_id=ledger_key,
            reference_type="AVIATOR_BET", reference_id=str(bet_id), idempotency_key=ledger_key)
        wallet.lifetime_bet = Decimal(wallet.lifetime_bet or 0) + amount
        balance = Decimal(wallet.cash_balance).quantize(CENT)
        result = {"ok": True, "action": "bet", "round_id": target_round, "slot": slot,
            "bet": {"id": bet_id, "round_id": target_round, "panel": slot,
                "amount": float(amount), "auto_cashout": float(auto_cashout) if auto_cashout is not None else None,
                "cashout_multiplier": None, "payout": 0.0, "status": "pending", "auto_bet": False},
            "balance": float(balance), "_main_state": "registration_pending",
            "_amount_minor": amount_minor, "_auto_cashout_minor": auto_minor,
            "_balance_minor": main_amount_to_minor(balance),
            "_balance_before_minor": main_amount_to_minor(balance + amount),
            "_target_round": target_round, "_expected_epoch": live_epoch,
            "_wallet_stream_anchor": authority.wallet_stream_anchor}
        _save_action(db, user_id, key, fingerprint, "bet", target_round, slot, result)
        db.commit()
        return result


def _complete_main_bet(user_id: int, key: str, result: dict, redis_result: dict) -> dict:
    with SessionLocal() as db:
        action_row = db.execute(select(AviatorAction).where(AviatorAction.user_id == user_id,
            AviatorAction.idempotency_key == key).with_for_update()).scalars().first()
        bet = db.get(AviatorBet, int(result["bet"]["id"]))
        if not action_row or not bet or bet.wallet_mode != "main":
            raise RuntimeError("Main-mode Aviator bet record is missing")
        redis_bet = redis_result.get("bet") or {}
        bet.status = str(redis_bet.get("status") or bet.status)
        bet.redis_registration_state = "registered"
        result = {**result, "_main_state": "registered",
            "bet": {**result["bet"], "status": bet.status}}
        action_row.result = result
        db.commit()
        return result


def _refund_main_bet(user_id: int, key: str, result: dict, error: str,
        registration_state: str = "rejected") -> dict:
    bet_id = int(result["bet"]["id"])
    with SessionLocal() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id).with_for_update()).scalars().first()
        bet = db.get(AviatorBet, bet_id)
        action_row = db.execute(select(AviatorAction).where(AviatorAction.user_id == user_id,
            AviatorAction.idempotency_key == key).with_for_update()).scalars().first()
        if not wallet or not bet or not action_row:
            raise RuntimeError("Main-mode Aviator refund records are missing")
        prior_refund = db.execute(select(WalletLedger).where(WalletLedger.reference_type == "AVIATOR_BET",
            WalletLedger.reference_id == str(bet_id),
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_REFUND.value)).scalars().first()
        if prior_refund is None:
            refund_key = f"aviator-bet:{bet_id}:refund"
            WalletLedgerService.post(db, wallet.id, "cash_balance", minor_to_main_amount(result["_amount_minor"]),
                WalletEntryType.AVIATOR_BET_REFUND.value, transaction_id=refund_key,
                reference_type="AVIATOR_BET", reference_id=str(bet_id), idempotency_key=refund_key)
        bet.status = "cancelled"
        bet.redis_registration_state = registration_state
        current = Decimal(wallet.cash_balance).quantize(CENT)
        failure = {"ok": False, "error": error, "action": "bet", "round_id": bet.round_id,
            "slot": bet.panel, "bet": {**result["bet"], "status": "cancelled"},
            "balance": float(current), "_main_state": "registration_failed"}
        action_row.result = failure
        db.commit()
        return failure


def _mark_main_bet_registration_unknown(user_id: int, key: str, result: dict,
        error: str) -> dict:
    """Keep a debited bet pending until repair resolves an ambiguous Redis timeout."""
    bet_id = int(result["bet"]["id"])
    with SessionLocal() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)
            .with_for_update()).scalars().first()
        bet = db.execute(select(AviatorBet).where(AviatorBet.id == bet_id)
            .with_for_update()).scalars().first()
        action_row = db.execute(select(AviatorAction).where(AviatorAction.user_id == user_id,
            AviatorAction.idempotency_key == key).with_for_update()).scalars().first()
        if not wallet or not bet or not action_row or bet.wallet_mode != "main":
            raise RuntimeError("Main-mode pending registration records are missing")
        debit = db.execute(select(WalletLedger.id).where(WalletLedger.reference_type == "AVIATOR_BET",
            WalletLedger.reference_id == str(bet_id),
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_DEBIT.value).limit(1)).scalar_one_or_none()
        if not debit:
            raise RuntimeError("Main-mode pending registration has no wallet debit")
        bet.redis_registration_state = "unknown"
        pending = {**result, "ok": True, "state": "registration_pending",
            "error": error, "balance": float(Decimal(wallet.cash_balance).quantize(CENT)),
            "_main_state": "registration_pending"}
        action_row.result = pending
        db.commit()
        return pending


async def _timed_aviator_lua(awaitable, action: str, mode: str):
    started = time.perf_counter()
    try:
        return await awaitable
    finally:
        try:
            from app.workers.metrics import observe_aviator_action_stage
            observe_aviator_action_stage(action, "redis_lua", mode,
                (time.perf_counter() - started) * 1000)
        except Exception:
            logger.exception("Could not record Aviator Redis Lua timing action=%s", action)


async def _main_mode_bet(user_id: int, data: dict, slot: int, request_key: str,
        *, allow_replay: bool = False) -> dict:
    if user_id <= 0:
        return {"ok": False, "error": "Sign in to bet with Main Balance."}
    redis = ws_manager._redis
    if not allow_replay:
        leader_state = (await aviator_engine.read_worker_leader_state(redis)
            if redis is not None else "redis_unreachable")
        reason = _main_bet_unavailable_reason(settings.AVIATOR_ENGINE_MODE, leader_state)
        if reason:
            logger.warning("Aviator main bet rejected user_id=%s engine_mode=%s reason=%s",
                user_id, settings.AVIATOR_ENGINE_MODE, reason)
            message = ("Aviator is reconnecting to Redis. Bet rejected; no Main Balance debit was made."
                if reason == "redis_unreachable" else "Aviator is temporarily unavailable. Please retry.")
            return {"ok": False, "error": message}
        try:
            from app.workers.aviator_wallet_repair import repair_stale_registration_for_slot
            await repair_stale_registration_for_slot(redis, user_id, slot)
        except Exception:
            logger.exception("Aviator stale registration cleanup failed user_id=%s slot=%s",
                user_id, slot)
    elif redis is None:
        # An idempotent replay needs no Redis action; return its durable result.
        redis = None
    try:
        prepared = await asyncio.to_thread(_prepare_main_bet, user_id, data, slot, request_key)
    except (ValueError, ArithmeticError) as exc:
        return {"ok": False, "error": str(exc)}
    except Exception:
        logger.exception("Main-mode Aviator bet transaction failed user=%s", user_id)
        return {"ok": False, "error": "Main Balance is temporarily unavailable; bet registration was not attempted."}
    if not prepared.get("ok"):
        return _public_main_result(prepared)
    if prepared.get("_main_state") == "registered":
        balance = await asyncio.to_thread(_main_wallet_balance, user_id)
        await _push_wallet_updates([user_id], main_mode=True)
        return _public_main_result({**prepared, "balance": float(balance or 0)})
    if prepared.get("_main_state") == "registration_failed":
        balance = await asyncio.to_thread(_main_wallet_balance, user_id)
        return _public_main_result({**prepared, "balance": float(balance or 0)})
    registration_unknown = False
    try:
        if len(aviator_redis._SHAS) != len(aviator_redis.ACTION_SCRIPTS):
            await aviator_redis.preload_scripts(redis)
        redis_result = await _timed_aviator_lua(aviator_redis.place_bet(redis, user_id=user_id, panel=slot,
            amount_minor=int(prepared["_amount_minor"]), request_key=request_key,
            auto_cashout_minor=prepared.get("_auto_cashout_minor"),
            idempotency_enabled=aviator_redis.idempotency_enabled(), wallet_mode="main",
            bet_id=int(prepared["bet"]["id"]), target_round=int(prepared["_target_round"]),
            expected_epoch=int(prepared["_expected_epoch"]), balance_minor=int(prepared["_balance_minor"]),
            balance_before_minor=int(prepared["_balance_before_minor"]),
            stream_anchor=prepared["_wallet_stream_anchor"]), "bet", "main")
    except Exception as exc:
        logger.warning("Main-mode Aviator Redis registration failed user_id=%s reason=redis_error error_type=%s",
            user_id, type(exc).__name__)
        registration_unknown = True
        redis_result = {"ok": False, "error": "Aviator registration failed or timed out."}
    if not redis_result.get("ok"):
        if registration_unknown:
            try:
                pending = await asyncio.to_thread(_mark_main_bet_registration_unknown, user_id,
                    request_key, prepared,
                    "Bet registration is being verified. Your stake is reserved until confirmation.")
                await _push_wallet_updates([user_id], main_mode=True)
                return _public_main_result(pending)
            except Exception:
                logger.exception("Could not persist pending Aviator registration user_id=%s", user_id)
                return {"ok": False,
                    "error": "Bet registration is being verified. Check your main balance before retrying."}
        redis_error = str(redis_result.get("error", ""))
        reason = redis_error or "registration_rejected"
        logger.log(logging.ERROR if reason == "event_history_unavailable" else logging.WARNING,
            "Aviator main bet registration rejected user_id=%s reason=%s target_round=%s epoch=%s phase=%s slot=%s amount_minor=%s",
            user_id, reason, prepared.get("_target_round"), prepared.get("_expected_epoch"),
            live_state if "live_state" in locals() else None, slot, prepared.get("_amount_minor"))
        message = "Aviator bet was not accepted; the stake was refunded. Please retry."
        registration_state = "unknown" if "timed out" in str(redis_result.get("error", "")).lower() else "rejected"
        try:
            failed = await asyncio.to_thread(_refund_main_bet, user_id, request_key, prepared, message,
                registration_state)
        except Exception:
            logger.exception("Main-mode Aviator bet refund is pending user=%s", user_id)
            return {"ok": False, "error": "Aviator registration failed; wallet refund is pending. Retry this action."}
        balance = await asyncio.to_thread(_main_wallet_balance, user_id)
        return _public_main_result({**failed, "balance": float(balance or 0), "reason_code": reason})
    try:
        result = await asyncio.to_thread(_complete_main_bet, user_id, request_key, prepared, redis_result)
    except Exception:
        logger.exception("Main-mode Aviator registration completion is pending user=%s", user_id)
        result = {**prepared, "state": "registration_pending",
            "error": "Bet registration is being verified. Your stake is reserved until confirmation.",
            "_main_state": "registration_pending"}
    balance = await asyncio.to_thread(_main_wallet_balance, user_id)
    result = {**result, "balance": float(balance or 0)}
    await _push_wallet_updates([user_id], main_mode=True)
    return _public_main_result(result)


def _refund_main_cancel(user_id: int, key: str, fingerprint: str, redis_bet: dict, slot: int,
        event_id: str | None = None) -> dict:
    bet_id = int(redis_bet.get("id", redis_bet.get("bet_id")))
    with SessionLocal() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id).with_for_update()).scalars().first()
        bet = db.get(AviatorBet, bet_id)
        if not wallet or not bet or bet.wallet_mode != "main" or bet.user_id != user_id:
            raise RuntimeError("Main-mode Aviator cancellation record is missing")
        if (int(redis_bet.get("user_id", user_id)) != user_id
                or int(redis_bet.get("panel", slot)) != slot
                or int(redis_bet.get("round_id", bet.round_id)) != bet.round_id
                or int(redis_bet.get("amount_minor", -1)) != main_amount_to_minor(bet.amount)):
            raise RuntimeError("Redis cancellation does not match the Main Balance bet")
        prior = db.execute(select(AviatorAction).where(AviatorAction.user_id == user_id,
            AviatorAction.idempotency_key == key).with_for_update()).scalars().first()
        if prior:
            if prior.action != "cancel" or prior.request_hash != fingerprint:
                return {"ok": False, "error": "This idempotency key was already used for another action."}
            return dict(prior.result)
        prior_refund = db.execute(select(WalletLedger).where(WalletLedger.reference_type == "AVIATOR_BET",
            WalletLedger.reference_id == str(bet_id),
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_REFUND.value)).scalars().first()
        if prior_refund is None:
            refund_key = f"aviator-bet:{bet_id}:refund"
            WalletLedgerService.post(db, wallet.id, "cash_balance", minor_to_main_amount(
                int(redis_bet.get("amount_minor", 0))), WalletEntryType.AVIATOR_BET_REFUND.value,
                transaction_id=refund_key, reference_type="AVIATOR_BET",
                reference_id=str(bet_id), idempotency_key=refund_key)
        bet.status = "cancelled"
        result = {"ok": True, "action": "cancel", "round_id": bet.round_id, "slot": slot,
            "bet": {"id": bet.id, "round_id": bet.round_id, "panel": bet.panel,
                "amount": float(bet.amount), "auto_cashout": float(bet.auto_cashout) if bet.auto_cashout is not None else None,
                "cashout_multiplier": None, "payout": 0.0, "status": "cancelled", "auto_bet": False},
            "balance": float(Decimal(wallet.cash_balance).quantize(CENT)), "refunded": float(bet.amount),
            "event_id": event_id, "_main_state": "cancelled"}
        _save_action(db, user_id, key, fingerprint, "cancel", bet.round_id, slot, result)
        db.commit()
        return result


async def _main_mode_cancel(user_id: int, data: dict, slot: int, request_key: str) -> dict:
    if user_id <= 0:
        return {"ok": False, "error": "Sign in to cancel Main Balance wagers."}
    if not 16 <= len(request_key) <= 80:
        return {"ok": False, "error": "A valid action idempotency key is required."}
    fingerprint = _action_fingerprint("cancel", slot, data)
    try:
        prior = await asyncio.to_thread(_main_action_record, user_id, request_key)
    except Exception:
        logger.exception("Main-mode Aviator cancel lookup failed user=%s", user_id)
        return {"ok": False, "error": "Main Balance is temporarily unavailable. Please retry."}
    if prior:
        if prior.action != "cancel" or prior.request_hash != fingerprint:
            return {"ok": False, "error": "This idempotency key was already used for another action."}
        if not prior.result.get("_main_state"):
            return {"ok": False, "error": "This idempotency key belongs to a legacy Aviator action."}
        balance = await asyncio.to_thread(_main_wallet_balance, user_id)
        await _push_wallet_updates([user_id], main_mode=True)
        return _public_main_result({**dict(prior.result), "balance": float(balance or 0)})
    redis = ws_manager._redis
    if redis is None:
        return {"ok": False, "error": "Aviator is reconnecting to Redis. Please retry."}
    try:
        if len(aviator_redis._SHAS) != len(aviator_redis.ACTION_SCRIPTS):
            await aviator_redis.preload_scripts(redis)
        epoch, stream_anchor = await asyncio.to_thread(_current_aviator_authority)
        redis_result = await _timed_aviator_lua(aviator_redis.cancel_bet(redis, user_id=user_id, panel=slot,
            request_key=request_key, idempotency_enabled=aviator_redis.idempotency_enabled(),
            expected_epoch=epoch, main_mode=True, stream_anchor=stream_anchor), "cancel", "main")
    except Exception:
        logger.exception("Main-mode Aviator cancel failed user=%s", user_id)
        return {"ok": False, "error": "Aviator cancel could not be confirmed. Please retry."}
    if not redis_result.get("ok"):
        return redis_result
    redis_bet = redis_result.get("bet") or {}
    try:
        result = await asyncio.to_thread(_refund_main_cancel, user_id, request_key,
            fingerprint, redis_bet, slot, redis_result.get("event_id"))
    except Exception:
        logger.exception("Main-mode Aviator cancel refund is pending user=%s", user_id)
        return {"ok": False, "error": "Cancel was accepted; Main Balance refund is pending. Retry this action."}
    balance = await asyncio.to_thread(_main_wallet_balance, user_id)
    result = {**result, "balance": float(balance or 0)}
    if redis_result.get("event_id"):
        try:
            await redis.srem(aviator_redis.WALLET_PENDING_EVENTS_KEY, str(redis_result["event_id"]))
        except Exception:
            logger.exception("Could not clear repaired Aviator cancel marker event=%s", redis_result["event_id"])
    await _push_wallet_updates([user_id], main_mode=True)
    return _public_main_result(result)


def _main_bet_for_cashout(user_id: int, panel: int, round_id: int) -> AviatorBet | None:
    with SessionLocal() as db:
        return db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id,
            AviatorBet.panel == panel, AviatorBet.round_id == round_id,
            AviatorBet.wallet_mode == "main", AviatorBet.status.in_(("active", "won")))
            .order_by(AviatorBet.id.desc())).scalars().first()


def _main_bet_uses_redis_money(bet_id: int) -> bool:
    """Identify pre-cutover main bets whose money decision still lives in Redis."""
    with SessionLocal() as db:
        bet = db.get(AviatorBet, bet_id)
        if bet is None:
            return False
        actions = db.execute(select(AviatorAction).where(AviatorAction.user_id == bet.user_id,
            AviatorAction.action == "bet", AviatorAction.round_id == bet.round_id,
            AviatorAction.panel == bet.panel,
            AviatorAction.created_at >= bet.created_at)).scalars().all()
        return any(isinstance(row.result, dict) and row.result.get("_main_state")
            for row in actions)


def _legacy_bet_for_cancel(user_id: int, panel: int) -> AviatorBet | None:
    with SessionLocal() as db:
        current = db.execute(select(aviator_persistence.AviatorRedisRound.round_id)
            .order_by(aviator_persistence.AviatorRedisRound.round_id.desc()).limit(1)).scalar_one_or_none()
        if current is None:
            state = db.get(AviatorGameState, 1)
            current = state.round_id if state else None
        if current is None:
            return None
        return db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id,
            AviatorBet.panel == panel, AviatorBet.round_id.in_((current, current + 1)),
            AviatorBet.wallet_mode == "legacy",
            AviatorBet.status.in_(('queued', 'pending', 'active')))
            .order_by(AviatorBet.round_id.desc()).limit(1)).scalars().first()


def _legacy_bet_for_cashout(user_id: int, panel: int, round_id: int) -> AviatorBet | None:
    with SessionLocal() as db:
        return db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id,
            AviatorBet.panel == panel, AviatorBet.round_id == round_id,
            AviatorBet.wallet_mode == "legacy", AviatorBet.status == "active")
            .limit(1)).scalars().first()


async def _legacy_redis_settlement(user_id: int, data: dict, action: str, panel: int,
        request_key: str) -> dict:
    redis = ws_manager._redis
    if redis is None:
        return {"ok": False, "error": "Aviator is reconnecting to Redis. Please retry."}
    try:
        # This helper is reached only after matching an old legacy bet. It may
        # restore that existing legacy balance for the settlement operation.
        await aviator_persistence.ensure_redis_wallet(redis, user_id)
        if len(aviator_redis._SHAS) != len(aviator_redis.ACTION_SCRIPTS):
            await aviator_redis.preload_scripts(redis)
        if action == "cancel":
            result = await _timed_aviator_lua(aviator_redis.cancel_bet(redis, user_id=user_id,
                panel=panel, request_key=request_key,
                idempotency_enabled=aviator_redis.idempotency_enabled()), "cancel", "legacy")
        else:
            try:
                round_id = int(data.get("rid"))
            except (TypeError, ValueError):
                return {"ok": False, "error": "The current round id is required for cash out."}
            result = await _timed_aviator_lua(aviator_redis.cashout(redis, user_id=user_id,
                panel=panel, round_id=round_id, request_key=request_key,
                growth_rate=aviator_fair.AVIATOR_GROWTH_RATE,
                idempotency_enabled=aviator_redis.idempotency_enabled()), "cashout", "legacy")
        normalized = _normalize_redis_action(result, action, panel)
        if normalized.get("ok") and user_id > 0:
            balance = await asyncio.to_thread(_main_wallet_balance, user_id)
            if balance is None:
                normalized.pop("balance", None)
            else:
                normalized["balance"] = float(balance)
            await _push_wallet_updates([user_id])
        else:
            normalized.pop("balance", None)
        return normalized
    except Exception:
        logger.exception("Aviator legacy settlement failed action=%s user=%s", action, user_id)
        return {"ok": False, "error": "Aviator action is temporarily unavailable. Please retry."}


async def _route_player_money_action(user_id: int, data: dict) -> dict:
    """New wagers use Postgres; Redis settles only wagers recorded by the old flow."""
    action = str(data.get("t", ""))
    try:
        panel = int(data.get("slot", data.get("panel", 0)))
    except (TypeError, ValueError):
        return {"ok": False, "error": "Choose a valid bet slot."}
    if action == "bet":
        # New bets use only the locked Postgres round/deadline and wallet transaction.
        # Redis is a display channel and cannot authorize, reject, or refund a bet.
        return await asyncio.to_thread(_main_bet_cancel_transaction, user_id, data)
    if action == "cancel":
        key = str(data.get("idempotency_key") or data.get("request_id") or "")
        prior = await asyncio.to_thread(_main_action_record, user_id, key) if user_id > 0 else None
        if prior and isinstance(prior.result, dict) and prior.result.get("_main_state"):
            return await _main_mode_cancel(user_id, data, panel, key)
        main_bet = await asyncio.to_thread(_current_main_bet, user_id, panel) if user_id > 0 else None
        if main_bet:
            return await asyncio.to_thread(_main_bet_cancel_transaction, user_id, data)
        legacy_bet = await asyncio.to_thread(_legacy_bet_for_cancel, user_id, panel) if user_id > 0 else None
        if legacy_bet:
            return await _legacy_redis_settlement(user_id, data, action, panel, key)
        return {"ok": False, "error": "No cancellable Main Balance or legacy bet was found."}
    if action == "cashout":
        try:
            round_id = int(data.get("rid"))
        except (TypeError, ValueError):
            return {"ok": False, "error": "The current round id is required for cash out."}
        key = str(data.get("idempotency_key") or data.get("request_id") or "")
        prior = await asyncio.to_thread(_main_action_record, user_id, key) if user_id > 0 else None
        if prior and isinstance(prior.result, dict) and prior.result.get("_main_state"):
            return await _main_mode_cashout(user_id, data, panel, key)
        main_bet = await asyncio.to_thread(_main_bet_for_cashout, user_id, panel, round_id) if user_id > 0 else None
        if main_bet:
            if (main_bet.redis_registration_state in {"pending", "unknown"}
                    or await asyncio.to_thread(_main_bet_uses_redis_money, int(main_bet.id))):
                return await _main_mode_cashout(user_id, data, panel, key, main_bet)
            # New Postgres wagers use the projected round and server clock for cashout.
            return await asyncio.to_thread(_main_cashout_transaction, user_id, data)
        legacy_bet = await asyncio.to_thread(_legacy_bet_for_cashout, user_id, panel, round_id) if user_id > 0 else None
        if legacy_bet:
            return await _legacy_redis_settlement(user_id, data, action, panel, key)
        return {"ok": False, "error": "No active Main Balance or legacy bet was found for cash out."}
    return {"ok": False, "error": "Invalid Aviator action."}


async def _main_projection_ready_for_bet() -> tuple[bool, str]:
    """Require a projected round before debit; use Postgres if Redis is offline.

    When Redis responds, its current round and projector health are authoritative
    for readiness. If Redis cannot be reached at all, a previously projected
    Postgres round remains sufficient to accept a wager; the engine will resume
    transitions when Redis returns. This preserves the no-Redis-money-path rule.
    """
    redis = ws_manager._redis
    if redis is None:
        projected_round_id = await asyncio.to_thread(aviator_persistence.latest_projected_round_id)
        if projected_round_id is None:
            return False, "round_not_projected_redis_unavailable"
        logger.warning("aviator.bet_projection.redis_unavailable_using_postgres_round round_id=%s",
            projected_round_id)
        return True, "postgres_round_fallback"
    try:
        health = redis.get(aviator_redis.PROJECTION_HEALTH_KEY)
        if hasattr(health, "__await__"):
            health = await health
        raw_round = redis.hgetall(aviator_redis.ROUND_KEY)
        if hasattr(raw_round, "__await__"):
            raw_round = await raw_round
        live_round = {
            (key.decode() if isinstance(key, bytes) else str(key)):
                (value.decode() if isinstance(value, bytes) else value)
            for key, value in raw_round.items()
        }
        live_round_id = int(live_round.get("round_id") or 0)
    except Exception:
        logger.exception("Aviator projection readiness check failed")
        projected_round_id = await asyncio.to_thread(aviator_persistence.latest_projected_round_id)
        if projected_round_id is None:
            return False, "round_not_projected_redis_unavailable"
        logger.warning("aviator.bet_projection.redis_unavailable_using_postgres_round round_id=%s",
            projected_round_id)
        return True, "postgres_round_fallback"
    if health not in ("up", b"up") or live_round_id <= 0:
        return False, "projector_down_or_missing_round"
    projected_round_id = await asyncio.to_thread(aviator_persistence.latest_projected_round_id)
    if projected_round_id is None:
        return False, "round_not_projected"
    if int(projected_round_id) < live_round_id:
        return False, "projected_round_behind"
    return True, "ready"


def _main_cashout_fingerprint(slot: int, round_id: int) -> str:
    payload = {"action": "cashout", "slot": int(slot), "round_id": int(round_id)}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _main_bet_has_refund(bet_id: int) -> bool:
    with SessionLocal() as db:
        return db.execute(select(WalletLedger.id).where(WalletLedger.reference_type == "AVIATOR_BET",
            WalletLedger.reference_id == str(bet_id),
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_REFUND.value)
            .limit(1)).scalar_one_or_none() is not None


def _credit_main_cashout(user_id: int, key: str, fingerprint: str, redis_result: dict) -> dict:
    bet_id = int(redis_result["bet_id"])
    payout_minor = int(redis_result["w"])
    payout = minor_to_main_amount(payout_minor)
    with SessionLocal() as db:
        bet = db.execute(select(AviatorBet).where(AviatorBet.id == bet_id)
            .with_for_update()).scalars().first()
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)
            .with_for_update()).scalars().first()
        if (not bet or not wallet or bet.user_id != user_id or bet.wallet_mode != "main"
                or int(redis_result.get("round_id", -1)) != bet.round_id
                or int(redis_result.get("panel", -1)) != bet.panel
                or str(redis_result.get("wallet_mode")) != "main"
                or not redis_result.get("event_id") or int(redis_result.get("epoch", 0)) <= 0):
            raise RuntimeError("Redis Main Balance cashout decision does not match its bet")
        if payout_minor < 0:
            raise RuntimeError("Redis Main Balance cashout payout is invalid")
        prior_refund = db.execute(select(WalletLedger).where(WalletLedger.reference_type == "AVIATOR_BET",
            WalletLedger.reference_id == str(bet_id),
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_REFUND.value)).scalars().first()
        if prior_refund:
            raise RuntimeError("Cashout decision conflicts with an existing refund")
        debit = db.execute(select(WalletLedger).where(WalletLedger.reference_type == "AVIATOR_BET",
            WalletLedger.reference_id == str(bet_id),
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_DEBIT.value)).scalars().first()
        if not debit:
            raise RuntimeError("Main Balance cashout bet has no durable debit")
        prior_payout = db.execute(select(WalletLedger).where(WalletLedger.reference_type == "AVIATOR_BET",
            WalletLedger.reference_id == str(bet_id),
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_PAYOUT.value)).scalars().first()
        if prior_payout is None:
            payout_key = f"aviator-bet:{bet_id}:payout"
            WalletLedgerService.post(db, wallet.id, "cash_balance", payout,
                WalletEntryType.AVIATOR_BET_PAYOUT.value, transaction_id=payout_key,
                reference_type="AVIATOR_BET", reference_id=str(bet_id), idempotency_key=payout_key)
        elif Decimal(prior_payout.amount).quantize(CENT) != payout:
            raise RuntimeError("Main Balance cashout payout conflicts with the existing ledger entry")

        bet.status = "won"
        bet.payout = payout
        bet.cashout_multiplier = Decimal(str(redis_result.get("m"))).quantize(CENT, rounding=ROUND_HALF_UP)
        result = {"ok": True, "action": "cashout", "round_id": bet.round_id, "slot": bet.panel,
            "bet": {"id": bet.id, "round_id": bet.round_id, "panel": bet.panel,
                "amount": float(bet.amount), "auto_cashout": float(bet.auto_cashout) if bet.auto_cashout is not None else None,
                "cashout_multiplier": float(bet.cashout_multiplier), "payout": float(payout),
                "status": "won", "auto_bet": bet.auto_bet},
            "payout": float(payout), "cashout_multiplier": float(bet.cashout_multiplier),
            "event_id": str(redis_result["event_id"]), "_main_state": "cashout_credited"}
        action_row = db.execute(select(AviatorAction).where(AviatorAction.user_id == user_id,
            AviatorAction.idempotency_key == key).with_for_update()).scalars().first()
        if action_row:
            if action_row.action != "cashout" or action_row.request_hash != fingerprint:
                raise RuntimeError("Cashout idempotency key conflicts with another Aviator action")
            result = dict(action_row.result)
            result.update({"ok": True, "_main_state": "cashout_credited"})
            action_row.result = result
        else:
            _save_action(db, user_id, key, fingerprint, "cashout", bet.round_id, bet.panel, result)
        db.commit()
        result["balance"] = float(Decimal(wallet.cash_balance).quantize(CENT))
        return result


async def _main_mode_cashout(user_id: int, data: dict, slot: int, request_key: str,
        bet: AviatorBet | None = None) -> dict:
    if user_id <= 0:
        return {"ok": False, "error": "Sign in to cash out from Main Balance."}
    try:
        round_id = int(data.get("rid"))
    except (TypeError, ValueError):
        return {"ok": False, "error": "The current round id is required for cash out."}
    if not 16 <= len(request_key) <= 80:
        return {"ok": False, "error": "A valid action idempotency key is required."}
    fingerprint = _main_cashout_fingerprint(slot, round_id)
    try:
        prior = await asyncio.to_thread(_main_action_record, user_id, request_key)
        if prior:
            if prior.action != "cashout" or prior.request_hash != fingerprint:
                return {"ok": False, "error": "This idempotency key was already used for another action."}
            if prior.result.get("_main_state") == "cashout_credited":
                balance = await asyncio.to_thread(_main_wallet_balance, user_id)
                await _push_wallet_updates([user_id], main_mode=True)
                return _public_main_result({**dict(prior.result), "balance": float(balance or 0)})
        bet = bet or await asyncio.to_thread(_main_bet_for_cashout, user_id, slot, round_id)
        if bet is None or bet.wallet_mode != "main":
            return {"ok": False, "error": "Main Balance bet was not found for this round."}
        if await asyncio.to_thread(_main_bet_has_refund, int(bet.id)):
            return {"ok": False, "error": "This Main Balance bet was refunded and cannot be cashed out."}
        redis = ws_manager._redis
        if redis is None:
            return {"ok": False, "error": "Aviator is reconnecting to Redis. No cashout was decided."}
        epoch, stream_anchor = await asyncio.to_thread(_current_aviator_authority)
        if len(aviator_redis._SHAS) != len(aviator_redis.ACTION_SCRIPTS):
            await aviator_redis.preload_scripts(redis)
        decision = await _timed_aviator_lua(aviator_redis.cashout(redis, user_id=user_id, panel=slot,
            round_id=round_id, request_key=request_key,
            growth_rate=aviator_fair.AVIATOR_GROWTH_RATE,
            idempotency_enabled=aviator_redis.idempotency_enabled(), main_mode=True,
            expected_epoch=epoch, stream_anchor=stream_anchor), "cashout", "main")
    except Exception:
        logger.exception("Main-mode Aviator cashout could not be confirmed user=%s", user_id)
        return {"ok": False, "error": "Aviator cashout could not be confirmed. No success was recorded."}
    if not decision.get("ok"):
        return decision
    try:
        result = await asyncio.to_thread(_credit_main_cashout, user_id, request_key,
            fingerprint, decision)
    except Exception:
        logger.exception("Main-mode Aviator cashout credit is pending user=%s bet=%s",
            user_id, decision.get("bet_id"))
        return {"ok": False, "state": "credit_pending",
            "error": "Cashout decided; Main Balance credit is pending.",
            "action": "cashout", "round_id": round_id, "slot": slot,
            "bet_id": decision.get("bet_id"), "payout": minor_to_main_amount(int(decision.get("w", 0))),
            "event_id": decision.get("event_id"), "wallet_mode": "main"}
    try:
        await redis.srem(aviator_redis.WALLET_PENDING_EVENTS_KEY, str(decision["event_id"]))
    except Exception:
        logger.exception("Could not clear confirmed Aviator cashout marker event=%s", decision["event_id"])
    balance = await asyncio.to_thread(_main_wallet_balance, user_id)
    result["balance"] = float(balance or 0)
    await _push_wallet_updates([user_id], main_mode=True)
    return _public_main_result(result)


def _current_aviator_authority() -> tuple[int, str]:
    with SessionLocal() as db:
        authority = db.execute(select(aviator_persistence.AviatorEngineEpoch)
            .where(aviator_persistence.AviatorEngineEpoch.id == 1)).scalars().first()
        if authority is None or not authority.wallet_stream_anchor:
            raise RuntimeError("Aviator wallet decision history is unavailable")
        return int(authority.epoch), str(authority.wallet_stream_anchor)


async def _redis_player_action(user_id: int, data: dict) -> dict:
    return await _route_player_money_action(user_id, data)
@router.post("/bet")
async def place_bet(payload: dict = Body(...), user: User = Depends(get_current_user)):
    return await _run_player_action(user.id, {"t": "bet", "slot": payload.get("slot"),
        "amount": str(payload.get("amount")), "auto_cashout": payload.get("auto_cashout"),
        "idempotency_key": payload.get("idempotency_key")})


@router.post("/cancel")
async def cancel_bet(payload: dict = Body(...), user: User = Depends(get_current_user)):
    return await _run_player_action(user.id, {"t": "cancel", "slot": payload.get("slot"),
        "idempotency_key": payload.get("idempotency_key")})


@router.post("/cashout")
async def cashout(payload: dict = Body(...), user: User = Depends(get_current_user)):
    return await _run_player_action(user.id, {"t": "cashout", "slot": payload.get("slot"),
        "rid": payload.get("rid"), "idempotency_key": payload.get("idempotency_key")})


@router.post("/auto-bet")
async def set_auto_bet(payload: AviatorAutoBetRequest, user: User = Depends(get_current_user)):
    error = await asyncio.to_thread(_update_auto_bet, user.id, payload.model_dump())
    if error:
        raise AppException(status=409, message=error, message_code="ERR_AVIATOR_AUTO_BET")
    await _push_wallet_updates([user.id])
    await _push_all()
    await _push_action_event({"event": "auto_bet_updated", "user_id": user.id, "slot": payload.slot})
    return {"settings": await asyncio.to_thread(_auto_settings_msg, user.id)}


def _auto_settings_msg(user_id: int) -> list[dict]:
    with SessionLocal() as db:
        rows = db.execute(select(AviatorAutoBetSetting).where(AviatorAutoBetSetting.user_id == user_id)
            .order_by(AviatorAutoBetSetting.panel)).scalars().all()
        return [{"slot": r.panel, "enabled": r.enabled, "amount": float(r.amount),
            "auto_cashout": float(r.auto_cashout) if r.auto_cashout is not None else None,
            "stop_on_win": float(r.stop_on_win) if r.stop_on_win is not None else None,
            "stop_on_loss": float(r.stop_on_loss) if r.stop_on_loss is not None else None,
            "rounds_remaining": r.rounds_remaining, "realized_net": float(r.realized_net)} for r in rows]


async def aviator_state(user: User = Depends(get_current_user)):
    redis = ws_manager._redis
    try:
        if getattr(user, "is_guest", False):
            snapshot = (await _personal_state_for_user(redis, -user.id) if redis is not None
                else await asyncio.to_thread(_postgres_personal_state, -user.id))
            snapshot["balance"], snapshot["mine"], snapshot["wagering_enabled"] = None, [], False
            snapshot.pop("wallet_mode", None)
        elif redis is None:
            snapshot = await asyncio.to_thread(_postgres_personal_state, user.id)
        else:
            try:
                snapshot = await _personal_state_for_user(redis, user.id)
            except Exception:
                logger.exception("Aviator Redis display snapshot failed; using the Postgres projection")
                snapshot = await asyncio.to_thread(_postgres_personal_state, user.id)
    except ValueError as exc:
        raise AppException(status=409, message=str(exc), message_code="ERR_AVIATOR_MAIN_WALLET") from exc
    snapshot["auto_bets"] = await asyncio.to_thread(_auto_settings_msg, user.id)
    return snapshot


@router.get("/state")
async def get_state(user: User = Depends(get_current_user)):
    return await aviator_state(user)


@router.get("/me")
async def aviator_me(user: User = Depends(get_current_user)):
    """Return the authenticated user's Redis-backed Aviator snapshot."""
    return await aviator_state(user)


@router.get("/history")
def aviator_history(_user: User = Depends(get_current_user)):
    with SessionLocal() as db:
        rounds = db.execute(select(aviator_persistence.AviatorRedisRound)
            .where(aviator_persistence.AviatorRedisRound.state == "CRASHED")
            .order_by(aviator_persistence.AviatorRedisRound.round_id.desc()).limit(50)).scalars().all()
        return {"rounds": [{"round_id": r.round_id, "crash": float(r.crash_point),
            "created_at": (datetime.fromtimestamp(r.crashed_at_ms / 1000, timezone.utc).isoformat()
                if r.crashed_at_ms else None)} for r in rounds]}


@router.get("/projection/metrics")
async def aviator_projection_metrics(user: User = Depends(get_current_user)):
    if str(user.role).upper() != "ADMIN":
        raise HTTPException(status_code=403, detail="Administrator access is required")
    redis = ws_manager._redis
    if redis is None:
        raise HTTPException(status_code=503, detail="Aviator metrics are temporarily unavailable")
    raw = await redis.hgetall(aviator_redis.PROJECTION_METRICS_KEY)
    metrics = {(key.decode() if isinstance(key, bytes) else str(key)):
        int(value.decode() if isinstance(value, bytes) else value) for key, value in raw.items()}
    return success_response(data=metrics)


@router.get("/rounds/recent")
def aviator_recent_rounds(_user: User = Depends(get_current_user)):
    return aviator_history(_user)


@router.get("/my-bets")
def my_bets(user: User = Depends(get_current_user)):
    with SessionLocal() as db:
        wallet = _wallet(db, user.id)
        if wallet is None:
            raise AppException(status=409, message="A Main Balance wallet is required to use Aviator.",
                message_code="ERR_AVIATOR_MAIN_WALLET")
        Bet = aviator_persistence.AviatorRedisBet
        Round = aviator_persistence.AviatorRedisRound
        rows = db.execute(select(Bet, Round.crash_point, Round.state).outerjoin(Round,
            Round.round_id == Bet.round_id).where(Bet.user_id == user.id)
            .order_by(Bet.created_at_ms.desc(), Bet.bet_id.desc()).limit(50)).all()
        return {"balance": float(wallet.cash_balance), "wallet_mode": "main",
            "bets": [{"id": b.bet_id, "round_id": b.round_id, "slot": b.panel,
            "amount": b.amount_minor / 100,
            "auto_cashout": b.auto_cashout_minor / 100 if b.auto_cashout_minor is not None else None,
            "cashout_multiplier": float(b.cashout_multiplier) if b.cashout_multiplier is not None else None,
            "payout": b.payout_minor / 100, "status": b.status,
            "crash_multiplier": _public_crash_point(crash, round_state),
            "created_at": datetime.fromtimestamp(b.created_at_ms / 1000, timezone.utc).isoformat()}
            for b, crash, round_state in rows]}


@router.get("/top")
def top_wins(period: str = Query("day", pattern="^(day|month)$"), user: User = Depends(get_current_user)):
    now = _utcnow()
    start = datetime(now.year, now.month, now.day) if period == "day" else datetime(now.year, now.month, 1)
    with SessionLocal() as db:
        rows = db.execute(select(AviatorBet, User.nickname).join(User, User.id == AviatorBet.user_id)
            .where(AviatorBet.status == "won", AviatorBet.created_at >= start)
            .order_by(AviatorBet.payout.desc()).limit(50)).all()
        return {"period": period, "top": [{"u": name or "Player", "amount": float(b.amount),
            "m": float(b.cashout_multiplier or 0), "p": float(b.payout), "round_id": b.round_id}
            for b, name in rows]}


@router.get("/round/{round_id}/verify")
def verify_round(round_id: int, _user: User = Depends(get_current_user)):
    with SessionLocal() as db:
        round_row = db.get(AviatorRound, round_id)
        if not round_row:
            raise AppException(status=404, message="Round not found", message_code="ERR_AVIATOR_ROUND_NOT_FOUND")
        if round_row.state not in {"CRASHED", "VOID"}:
            return {"verifiable": False, "state": round_row.state,
                "server_seed_hash": round_row.server_seed_hash, "client_seed": round_row.client_seed,
                "nonce": round_row.nonce}
        if not round_row.server_seed or not round_row.client_seed or round_row.nonce is None:
            return {"verifiable": False, "state": round_row.state, "reason": "Legacy round predates seed commitments."}
        actual_hash = hashlib.sha256(round_row.server_seed.encode()).hexdigest()
        calculated = _seeded_crash_point(round_row.server_seed, round_row.client_seed, round_row.nonce)
        return {"verifiable": True, "round_id": round_row.id, "state": round_row.state,
            "server_seed": round_row.server_seed, "server_seed_hash": round_row.server_seed_hash,
            "hash_valid": hmac.compare_digest(actual_hash, round_row.server_seed_hash),
            "client_seed": round_row.client_seed, "nonce": round_row.nonce,
            "crash_multiplier": float(round_row.crash_multiplier),
            "calculated_crash_multiplier": float(calculated),
            "result_valid": calculated == round_row.crash_multiplier}


def _authorize_websocket(token: str) -> tuple[int | None, str | None]:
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


def _user_is_guest(user_id: int) -> bool:
    with SessionLocal() as db:
        user = db.get(User, user_id)
        return bool(user and user.is_guest)


async def aviator_ws(ws: WebSocket, ticket: str | None = None):
    await ws.accept()
    origin = ws.headers.get("origin")
    allowed = {str(value).rstrip("/") for value in settings.BACKEND_CORS_ORIGINS}
    if origin and origin.rstrip("/") not in allowed:
        await ws.send_json({"t": "err", "event": "error", "msg": "This origin is not allowed."})
        await ws.close(code=4403)
        return
    token = ticket or ws.cookies.get(settings.AUTH_COOKIE_NAME)
    guest = not bool(token)
    if ticket:
        ticket_payload = decode_token(ticket)
        if not ticket_payload or ticket_payload.get("purpose") != "aviator_ws":
            await ws.close(code=4401, reason="invalid_ticket")
            return
    try:
        if guest:
            user_id = -secrets.randbelow(2**62) - 1
        else:
            user_id, rejection = await asyncio.to_thread(_authorize_websocket, token)
            if rejection:
                await ws.send_json({"t": "err", "event": "error", "msg": "Your account is not eligible to connect."})
                await ws.close(code=4403 if rejection.startswith("compliance") else 4401, reason=rejection[:120])
                return
            if await asyncio.to_thread(_user_is_guest, user_id):
                guest = True
                user_id = -abs(int(user_id))
        redis = ws_manager._redis
        if not guest and await asyncio.to_thread(_main_wallet_balance, user_id) is None:
            await ws.close(code=4403, reason="main_wallet_required")
            return
        if redis is None:
            full_state = await asyncio.to_thread(_postgres_personal_state, user_id)
        else:
            try:
                full_state = await _personal_state_for_user(redis, user_id)
            except Exception:
                logger.exception("Aviator socket Redis snapshot failed; using the Postgres projection")
                full_state = await asyncio.to_thread(_postgres_personal_state, user_id)
        current_state = str(full_state["phase"]).upper()
        _state.update(phase={"WAITING": "WAITING", "FLYING": "FLYING", "CRASHED": "CRASHED"}.get(current_state, "WAITING"),
            rid=full_state["rid"], crash=full_state["crash"] or 1.0,
            phase_started_at=full_state["ts"] / 1000, phase_ends_at=full_state["server_time"] + full_state["countdown"],
            flight_started_at=full_state["ts"] / 1000 if current_state == "FLYING" else None,
            server_seed_hash=full_state["server_seed_hash"], server_seed=full_state["server_seed"])
    except Exception:
        logger.exception("Aviator state unavailable on socket connect")
        await ws.close(code=1013, reason="state_unavailable")
        return
    try:
        transport = ws.scope.get("transport")
        sock = transport.get_extra_info("socket") if transport else None
        if sock:
            sock.setsockopt(socket_module.IPPROTO_TCP, socket_module.TCP_NODELAY, 1)
    except Exception:
        pass
    _connections[ws] = user_id
    ws_manager.active_connections.setdefault(user_id, []).append(ws)
    await ws_manager.broadcast_json({"code": "AVIATOR_EVENT", "data": {"event": "online_count", "count": len(_connections)}})
    try:
        await _send(ws, full_state)
        await _send(ws, {"t": "top", "event": "top", "top": []})
        message_times = deque()
        while True:
            raw_data = await ws.receive_json()
            if not isinstance(raw_data, dict):
                continue
            now = time.monotonic()
            while message_times and now - message_times[0] > 1:
                message_times.popleft()
            if len(message_times) >= 20:
                await _send(ws, {"t": "err", "event": "rate_limited", "msg": "Aviator message rate exceeded."})
                continue
            message_times.append(now)
            try:
                data = AviatorSocketMessage.model_validate(raw_data).model_dump(exclude_none=True)
            except Exception as exc:
                await _send(ws, {"t": "err", "event": "error", "msg": "Invalid Aviator message.",
                    "request_id": raw_data.get("request_id"), "detail": str(exc)[:120]})
                continue
            if data.get("t") == "ping":
                server_time_ms = (await aviator_engine.redis_now_ms(redis) if redis is not None
                    else int(time.time() * 1000))
                await _send(ws, {"t": "pong", "c": data.get("c"), "s": server_time_ms})
                continue
            if data.get("t") == "auto_bet":
                if guest:
                    await _send(ws, {"t": "err", "event": "error", "msg": "Sign in to change auto-bet settings."})
                    continue
                error = await asyncio.to_thread(_update_auto_bet, user_id, data)
                action, slot = "auto", data.get("slot")
                if error:
                    await _send(ws, {"t": "err", "event": "error", "msg": error, "slot": slot})
                    continue
                await _send(ws, {"t": "ack", "event": "ack", "action": action, "slot": slot})
                await _push_wallet_updates([user_id])
                await _push_all()
                await _push_action_event({"event": "auto_bet_updated", "user_id": user_id, "slot": slot})
                continue
            else:
                action, slot = data.get("t"), data.get("slot", data.get("panel"))
                ack_started = time.perf_counter()
                if action in {"bet", "cancel", "cashout"}:
                    result = await _route_player_money_action(user_id, data)
                    if result.get("ok") and result.get("wallet_mode") == "main":
                        await _push_wallet_updates([user_id], main_mode=True)
                        await _push_all()
                        try:
                            await redis.publish(aviator_redis.EVENTS_CHANNEL, json.dumps({
                                "t": action, "u": user_id, "p": int(slot),
                                "rid": int(result.get("round_id", 0)),
                                "status": result.get("bet", {}).get("status"),
                                "payout": result.get("payout"), "display_only": True,
                            }, separators=(",", ":")))
                        except Exception:
                            logger.exception("Aviator display-only action publish failed")
                else:
                    result = await _redis_player_action(user_id, data)
            if not result.get("ok"):
                await _send(ws, {"t": "err", "event": "error", "msg": result.get("error", "Aviator action failed."),
                    "slot": slot, "request_id": data.get("request_id"), "data": result})
                continue
            await _send(ws, {"t": "ack", "event": "ack", "action": action, "slot": slot,
                "request_id": data.get("request_id"), "data": result})
            if action in {"bet", "cancel", "cashout"}:
                from app.workers.metrics import observe_aviator_action_stage
                observe_aviator_action_stage(action, "action_ack",
                    str(result.get("wallet_mode") or "main"),
                    (time.perf_counter() - ack_started) * 1000)
    except (WebSocketDisconnect, ValueError):
        pass
    except Exception:
        logger.exception("Aviator WebSocket loop failed for user %s", user_id)
    finally:
        _connections.pop(ws, None)
        ws_manager.disconnect(user_id, ws)
        await ws_manager.broadcast_json({"code": "AVIATOR_EVENT", "data": {"event": "online_count", "count": len(_connections)}})


@router.websocket("/ws")
async def aviator_ws_api(ws: WebSocket, ticket: str | None = None):
    await aviator_ws(ws, ticket)


@ws_router.websocket("/ws/aviator")
async def aviator_ws_root(ws: WebSocket, ticket: str | None = None):
    await aviator_ws(ws, ticket)
