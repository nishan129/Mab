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
import threading
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, ROUND_DOWN, localcontext

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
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
from app.schemas.aviator import AviatorAutoBetRequest, AviatorBetRequest, AviatorSlotRequest
from app.schemas.common import success_response

router = APIRouter(prefix="/api/v1/aviator", tags=["Aviator"])
ws_router = APIRouter(tags=["Aviator"])
logger = logging.getLogger("sat_gaming.aviator")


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
MIN_BET, MAX_BET = Decimal("1.00"), Decimal("5000.00")
CENT = Decimal("0.01")
TICK_SECONDS = 0.075
ROUND_CACHE_POINTER = "sat:aviator:round-state:current"
ROUND_CACHE_KEY_PREFIX = "sat:aviator:round-state"
ROUND_CACHE_TTL_SECONDS = 3
ROUND_CACHE_MAX_AGE_SECONDS = 0.25
if not (0 <= HOUSE_EDGE < 1) or GROWTH <= 0 or not (0 < WAIT_MIN_SECONDS <= WAIT_MAX_SECONDS):
    raise RuntimeError("Invalid Aviator growth, house edge, or waiting interval configuration")

_scheduler_task: asyncio.Task | None = None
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
    if not user or user.status != "ACTIVE" or not user.age_verified:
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
    if not setting.enabled or setting.rounds_remaining == 0:
        setting.enabled = False
        return None
    try:
        _verify_user(db, setting.user_id)
    except Exception:
        setting.enabled = False
        logger.info("Aviator auto-bet paused for ineligible user=%s", setting.user_id)
        return None
    exists = db.execute(select(AviatorBet.id).where(AviatorBet.user_id == setting.user_id,
        AviatorBet.round_id == round_id, AviatorBet.panel == setting.panel)).first()
    if exists:
        return None
    wallet = _wallet(db, setting.user_id, lock=True)
    amount = Decimal(setting.amount).quantize(CENT)
    if not wallet or Decimal(wallet.cash_balance) < amount:
        setting.enabled = False
        logger.info("Aviator auto-bet paused for insufficient cash user=%s slot=%s", setting.user_id, setting.panel)
        return None
    bet = AviatorBet(user_id=setting.user_id, round_id=round_id, panel=setting.panel,
        amount=amount, auto_cashout=setting.auto_cashout, cashout_multiplier=None,
        payout=Decimal("0.00"), auto_bet=True, status="pending", created_at=now)
    db.add(bet)
    db.flush()
    _post_wallet(db, wallet, -amount, WalletEntryType.BET_DEBIT.value, bet)
    if setting.rounds_remaining is not None:
        setting.rounds_remaining = max(0, setting.rounds_remaining - 1)
        if setting.rounds_remaining == 0:
            setting.enabled = False
    return setting.user_id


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
        "online": len(_connections), "wagering_enabled": True, "server_time": now,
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
    with SessionLocal() as db:
        state = db.get(AviatorGameState, 1)
        balance = float(_wallet(db, user_id).cash_balance) if _wallet(db, user_id) else 0.0
        rid = state.round_id if state else _state["rid"]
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
        await ws.send_json(message)
    except Exception as exc:
        user_id = _connections.pop(ws, None)
        if user_id is not None:
            ws_manager.disconnect(user_id, ws)
        logger.info("Aviator socket send failed; stale connection removed (%s)", type(exc).__name__)


async def _broadcast(message: dict):
    await asyncio.gather(*(_send(ws, message) for ws in list(_connections)))


async def _push_wallet_updates(user_ids):
    async def push(user_id: int):
        try:
            def read_wallet():
                with SessionLocal() as db:
                    wallet = _wallet(db, user_id)
                    if not wallet:
                        return None
                    return {"cash": float(wallet.cash_balance), "deposit": float(wallet.deposit_balance),
                        "bonus": float(wallet.bonus_balance), "wager": float(wallet.wager_requirement),
                        "balance": float(wallet.cash_balance + wallet.bonus_balance)}
            wallet = await asyncio.to_thread(read_wallet)
            if wallet:
                await ws_manager.push_balance_update(user_id, wallet["cash"], wallet["deposit"],
                    wallet["bonus"], wallet["wager"], wallet["balance"])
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
        payload.update(amount=str(data.get("amount")), auto_cashout=str(data.get("auto_cashout")))
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _action_result(action: str, bet: AviatorBet, wallet: Wallet, **extra) -> dict:
    return {"ok": True, "action": action, "round_id": bet.round_id, "slot": bet.panel,
        "bet": {"id": bet.id, "round_id": bet.round_id, "panel": bet.panel,
            "amount": float(bet.amount), "auto_cashout": float(bet.auto_cashout) if bet.auto_cashout is not None else None,
            "cashout_multiplier": float(bet.cashout_multiplier) if bet.cashout_multiplier is not None else None,
            "payout": float(bet.payout), "status": bet.status, "auto_bet": bet.auto_bet},
        "balance": float(wallet.cash_balance), **extra}


def _save_action(db, user_id: int, key: str, fingerprint: str, action: str,
                 round_id: int, slot: int, result: dict) -> None:
    db.add(AviatorAction(user_id=user_id, idempotency_key=key,
        request_hash=fingerprint, action=action, round_id=round_id,
        panel=slot, result=result, created_at=_utcnow()))


def _bet_round_target(phase: str, round_id: int, phase_ends_at: datetime, now: datetime) -> tuple[int, str]:
    phase_end = _naive(phase_ends_at) or now
    if phase == "WAITING" and now < phase_end:
        return round_id, "pending"
    if phase in {"FLYING", "CRASHED"} or (phase == "WAITING" and now >= phase_end):
        return round_id + 1, "queued"
    raise ValueError("Aviator is changing rounds. Please try again.")


def _promote_round_bets(db, round_id: int) -> int:
    result = db.execute(update(AviatorBet).where(AviatorBet.round_id == round_id,
        AviatorBet.status.in_(["pending", "queued"])).values(status="active")
        .execution_options(synchronize_session=False))
    return int(result.rowcount or 0)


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
                    payout=Decimal("0.00"), auto_bet=False, status=status, created_at=now)
                bet.amount, bet.auto_cashout = amount, auto_cashout
                bet.cashout_multiplier, bet.payout = None, Decimal("0.00")
                bet.auto_bet, bet.status, bet.created_at = False, status, now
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
        AviatorBet.status.in_(["pending", "active"])).order_by(AviatorBet.user_id, AviatorBet.panel)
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
                    AviatorBet.status == "active", AviatorBet.auto_cashout.is_not(None))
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


def _wallet_snapshot(user_id: int) -> dict | None:
    with SessionLocal() as db:
        wallet = _wallet(db, user_id)
        if not wallet:
            return None
        return {"cash": float(wallet.cash_balance), "deposit": float(wallet.deposit_balance),
            "bonus": float(wallet.bonus_balance), "wager": float(wallet.wager_requirement),
            "balance": float(wallet.cash_balance + wallet.bonus_balance)}


async def _push_action_event(event: dict):
    await ws_manager.broadcast_json({"code": "AVIATOR_EVENT", "data": event})


async def _push_bets_event():
    await ws_manager.broadcast_json({"code": "AVIATOR_BETS", "data": await asyncio.to_thread(_bets_msg)})


async def game_loop():
    logger.info("Aviator shared round scheduler started tick=%.0fms", TICK_SECONDS * 1000)
    last_key = None
    while True:
        try:
            snapshot, changed, balance_updates = await asyncio.to_thread(_advance_round)
            _state.update(snapshot)
            await _cache_round_state(snapshot)
            key = (snapshot["rid"], snapshot["phase"])
            if changed or key != last_key:
                await _push_all()
                logger.info("Aviator round=%s phase=%s", snapshot["rid"], snapshot["phase"])
            if snapshot["phase"] == "WAITING":
                await _broadcast(_state_msg())
            elif snapshot["phase"] == "FLYING":
                elapsed = max(0.0, time.time() - (snapshot["flight_started_at"] or time.time()))
                await _broadcast({"t": "tick", "event": "tick", "t_seconds": elapsed,
                    "multiplier": _multiplier(elapsed), "server_time": time.time()})
            elif snapshot["phase"] == "CRASHED":
                await _broadcast(_state_msg())
            if balance_updates:
                await _push_wallet_updates(balance_updates)
            last_key = key
        except asyncio.CancelledError:
            logger.info("Aviator round scheduler stopped")
            raise
        except Exception:
            logger.exception("Aviator scheduler iteration failed; persisted state will be retried")
            await _broadcast({"t": "err", "event": "error", "msg": "Aviator is reconnecting to the round server."})
            await asyncio.sleep(1)
            continue
        await asyncio.sleep(TICK_SECONDS)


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


async def _finish_action(user_id: int, action: str, slot: int, result: dict):
    try:
        await _push_wallet_updates([user_id])
        await _push_all()
        await _push_action_event({"event": {"bet": "bet_placed", "cancel": "bet_cancelled", "cashout": "cashout"}.get(action),
            "user_id": user_id, "slot": slot, "round_id": result.get("round_id"),
            "status": result.get("bet", {}).get("status")})
    except Exception:
        logger.exception("Aviator post-commit broadcast failed user=%s action=%s", user_id, action)


async def _run_player_action(user_id: int, data: dict):
    started = time.perf_counter()
    result = None
    try:
        state_hint = await _read_cached_round_state()
        result = await asyncio.to_thread(_act, user_id, data, state_hint)
        if not result.get("ok"):
            code = "ERR_AVIATOR_" + str(data.get("t", "ACTION")).upper()
            raise AppException(status=409, message=result.get("error", "Aviator action failed."),
                message_code=code, data=result)
        asyncio.create_task(_finish_action(user_id, str(data["t"]), int(data["slot"]), result))
        return success_response(result)
    finally:
        elapsed_ms = (time.perf_counter() - started) * 1000
        if elapsed_ms > 30:
            logger.warning("Aviator request action=%s exceeded 30ms round=%s duration_ms=%.1f",
                data.get("t"), (result or {}).get("round_id") or (state_hint or {}).get("rid"), elapsed_ms)


@router.post("/bet")
async def place_bet(payload: AviatorBetRequest, user: User = Depends(get_current_user)):
    return await _run_player_action(user.id, {"t": "bet", "slot": payload.slot,
        "amount": str(payload.amount), "auto_cashout": str(payload.auto_cashout) if payload.auto_cashout is not None else None,
        "idempotency_key": payload.idempotency_key})


@router.post("/cancel")
async def cancel_bet(payload: AviatorSlotRequest, user: User = Depends(get_current_user)):
    return await _run_player_action(user.id, {"t": "cancel", "slot": payload.slot,
        "idempotency_key": payload.idempotency_key})


@router.post("/cashout")
async def cashout(payload: AviatorSlotRequest, user: User = Depends(get_current_user)):
    return await _run_player_action(user.id, {"t": "cashout", "slot": payload.slot,
        "idempotency_key": payload.idempotency_key})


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
    snapshot = await _read_cached_round_state()
    if snapshot is None:
        snapshot, _, balance_updates = await asyncio.to_thread(_advance_round)
        _state.update(snapshot)
        await _cache_round_state(snapshot)
        if balance_updates:
            await _push_wallet_updates(balance_updates)
    else:
        _state.update(snapshot)
    me = await asyncio.to_thread(_me_msg, user.id)
    return {**_state_msg(), "balance": me["balance"], "mine": me["mine"],
        "auto_bets": await asyncio.to_thread(_auto_settings_msg, user.id),
        "bots": _state["bots"][:50], "bot_count": len(_state["bots"]), "bots_label": "Simulated players"}


@router.get("/state")
async def get_state(user: User = Depends(get_current_user)):
    return await aviator_state(user)


@router.get("/history")
def aviator_history(_user: User = Depends(get_current_user)):
    with SessionLocal() as db:
        rounds = db.execute(select(AviatorRound).where(AviatorRound.state == "CRASHED")
            .order_by(AviatorRound.id.desc()).limit(50)).scalars().all()
        return {"rounds": [{"round_id": r.id, "crash": float(r.crash_multiplier),
            "created_at": (r.crashed_at or r.created_at).isoformat()} for r in rounds]}


@router.get("/my-bets")
def my_bets(user: User = Depends(get_current_user)):
    with SessionLocal() as db:
        rows = db.execute(select(AviatorBet, AviatorRound.crash_multiplier).outerjoin(AviatorRound,
            AviatorRound.id == AviatorBet.round_id).where(AviatorBet.user_id == user.id)
            .order_by(AviatorBet.created_at.desc(), AviatorBet.id.desc()).limit(50)).all()
        return {"bets": [{"id": b.id, "round_id": b.round_id, "slot": b.panel,
            "amount": float(b.amount), "auto_cashout": float(b.auto_cashout) if b.auto_cashout is not None else None,
            "cashout_multiplier": float(b.cashout_multiplier) if b.cashout_multiplier is not None else None,
            "payout": float(b.payout), "status": b.status, "crash_multiplier": float(crash) if crash is not None else None,
            "created_at": b.created_at.isoformat()} for b, crash in rows]}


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


async def aviator_ws(ws: WebSocket, ticket: str | None = None):
    await ws.accept()
    origin = ws.headers.get("origin")
    allowed = {str(value).rstrip("/") for value in settings.BACKEND_CORS_ORIGINS}
    if origin and origin.rstrip("/") not in allowed:
        await ws.send_json({"t": "err", "event": "error", "msg": "This origin is not allowed."})
        await ws.close(code=4403)
        return
    token = ticket or ws.cookies.get(settings.AUTH_COOKIE_NAME)
    if not token:
        await ws.send_json({"t": "err", "event": "error", "msg": "Sign in to connect to Aviator."})
        await ws.close(code=4401)
        return
    if ticket:
        ticket_payload = decode_token(ticket)
        if not ticket_payload or ticket_payload.get("purpose") != "aviator_ws":
            await ws.close(code=4401, reason="invalid_ticket")
            return
    try:
        user_id, rejection = await asyncio.to_thread(_authorize_websocket, token)
    except Exception:
        logger.exception("Aviator WebSocket session lookup failed")
        await ws.close(code=1013, reason="session_lookup_failed")
        return
    if rejection:
        await ws.send_json({"t": "err", "event": "error", "msg": "Your account is not eligible to connect."})
        await ws.close(code=4403 if rejection.startswith("compliance") else 4401, reason=rejection[:120])
        return
    try:
        snapshot = await _read_cached_round_state()
        if snapshot is None:
            snapshot, _, balances = await asyncio.to_thread(_advance_round)
            _state.update(snapshot)
            await _cache_round_state(snapshot)
        else:
            _state.update(snapshot)
            balances = []
    except Exception:
        logger.exception("Aviator state unavailable on socket connect")
        await ws.close(code=1013, reason="state_unavailable")
        return
    if balances:
        await _push_wallet_updates(balances)
    _connections[ws] = user_id
    ws_manager.active_connections.setdefault(user_id, []).append(ws)
    await ws_manager.broadcast_json({"code": "AVIATOR_EVENT", "data": {"event": "online_count", "count": len(_connections)}})
    try:
        full_state = await asyncio.to_thread(_personal_state, user_id)
        full_state.update(bots=_state["bots"][:50], bot_count=len(_state["bots"]), bots_label="Simulated players")
        await _send(ws, full_state)
        await _send(ws, await asyncio.to_thread(_bets_msg))
        await _send(ws, {"t": "top", "event": "top", "top": []})
        while True:
            data = await ws.receive_json()
            if not isinstance(data, dict):
                continue
            if data.get("t") == "auto_bet":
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
                state_hint = await _read_cached_round_state()
                result = await asyncio.to_thread(_act, user_id, data, state_hint)
            if not result.get("ok"):
                await _send(ws, {"t": "err", "event": "error", "msg": result.get("error", "Aviator action failed."),
                    "slot": slot, "request_id": data.get("request_id"), "data": result})
                continue
            await _send(ws, {"t": "ack", "event": "ack", "action": action, "slot": slot,
                "request_id": data.get("request_id"), "data": result})
            asyncio.create_task(_finish_action(user_id, str(action), int(slot), result))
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
