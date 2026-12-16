"""Local-only HTTP/WebSocket Aviator repro; requires sat_test and Redis DB 0."""
import asyncio
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from decimal import Decimal
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.parse import urlsplit


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--app-redis-db", action="store_true",
    help="Explicitly target local application Redis DB 0; the script never flushes Redis.")
ARGS = parser.parse_args()


def guard_environment():
    test_url = urlsplit(os.environ.get("TEST_DATABASE_URL", ""))
    app_url = urlsplit(os.environ.get("DATABASE_URL", ""))
    if (test_url.hostname not in {"localhost", "127.0.0.1", "::1"}
            or "test" not in (test_url.path or "").lower()
            or app_url != test_url):
        raise SystemExit("Refusing repro: set DATABASE_URL = TEST_DATABASE_URL for local sat_test.")
    redis_url = urlsplit(os.environ.get("REDIS_URL", ""))
    expected_db = "/0" if ARGS.app_redis_db else "/15"
    if (redis_url.scheme != "redis" or redis_url.hostname not in {"localhost", "127.0.0.1", "::1"}
            or redis_url.path != expected_db):
        raise SystemExit(f"Refusing repro: REDIS_URL must be local Redis DB {expected_db[1:]}.")
    if not os.environ.get("SECRET_KEY"):
        raise SystemExit("Refusing repro: set a harmless local SECRET_KEY.")
    if not os.environ.get("AVIATOR_REPRO_BASE"):
        raise SystemExit("Refusing repro: set AVIATOR_REPRO_BASE to the local API URL.")
    if not os.environ.get("AVIATOR_REPRO_PASSWORD"):
        raise SystemExit("Refusing repro: set AVIATOR_REPRO_PASSWORD to a disposable local test password.")


guard_environment()
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import redis
import websockets
from sqlalchemy import select
from app.database import SessionLocal
from app.models.aviator import AviatorBet
from app.models.aviator_redis import AviatorRedisRound
from app.models.wallet import Wallet, WalletLedger, WalletEntryType
from app.services.wallet_ledger_service import WalletLedgerService
from app.services import aviator_redis as ar

BASE = os.environ["AVIATOR_REPRO_BASE"].rstrip("/")
BASE_URL = urlsplit(BASE)
if (BASE_URL.scheme != "http" or BASE_URL.hostname not in {"127.0.0.1", "localhost", "::1"}
        or BASE_URL.port not in {80, 8000, 8080}):
    raise SystemExit("Refusing repro: AVIATOR_REPRO_BASE must be localhost.")
WS_BASE = "ws://" + BASE_URL.netloc
PASSWORD = os.environ["AVIATOR_REPRO_PASSWORD"]
AGE = int(os.getenv("AVIATOR_REPRO_AGE", "21"))
SEED_AMOUNT = Decimal(os.getenv("AVIATOR_REPRO_SEED", "10000.00"))
COOKIE_JAR = CookieJar()
OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(COOKIE_JAR))


def _safe_for_log(value):
    if isinstance(value, dict):
        return {key: ("<redacted>" if str(key).lower() in {
            "pwd", "password", "token", "acv", "ticket", "access_token"} else _safe_for_log(item))
            for key, item in value.items()}
    if isinstance(value, list):
        return [_safe_for_log(item) for item in value]
    return value


def call(method, path, payload=None, token=None):
    body = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer <redacted>"
    request_headers = {"Content-Type": "application/json"}
    if token:
        request_headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(BASE + path, data=body, headers=request_headers, method=method)
    print("\nHTTP_REQUEST", json.dumps({"method": method, "url": BASE + path,
        "headers": headers, "body": _safe_for_log(payload)}, sort_keys=True))
    try:
        with OPENER.open(req, timeout=15) as response:
            text = response.read().decode()
            try:
                rendered = json.dumps(_safe_for_log(json.loads(text)), sort_keys=True)
            except ValueError:
                rendered = text
            print("HTTP_RESPONSE", response.status, rendered)
            return response.status, json.loads(text) if text else None
    except urllib.error.HTTPError as exc:
        text = exc.read().decode()
        try:
            rendered = json.dumps(_safe_for_log(json.loads(text)), sort_keys=True)
        except ValueError:
            rendered = text
        print("HTTP_RESPONSE", exc.code, rendered)
        return exc.code, json.loads(text) if text else None
    except Exception as exc:
        print("HTTP_RESPONSE_ERROR", type(exc).__name__, str(exc))
        return 0, {"error": str(exc)}


def account(label, seed=None):
    seed = SEED_AMOUNT if seed is None else Decimal(seed)
    phone = "98" + str(int(time.time() * 1000) % 10**8).zfill(8)
    _, registered = call("POST", "/api/account/register",
        {"phone": phone, "pwd": PASSWORD, "age": AGE})
    _, login = call("POST", "/api/account/phone/login",
        {"phone": phone, "pwd": PASSWORD, "age": AGE})
    data = (login or {}).get("data", {})
    token = data.get("acv") or next((cookie.value for cookie in COOKIE_JAR
        if cookie.name.lower().endswith("access_token")), "")
    uid = int(data.get("userId") or (registered or {}).get("data", {}).get("userId"))
    if not token:
        raise RuntimeError("Local login returned no access cookie/token.")
    with SessionLocal() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == uid)).scalars().one()
        WalletLedgerService.credit(db, wallet.id, "cash_balance", Decimal(seed),
            WalletEntryType.DEPOSIT.value, f"aviator-repro-seed-{uid}-{uuid.uuid4().hex}",
            reference_type="AVIATOR_REPRO", reference_id=f"seed-{uid}")
        db.commit()
    print("ACCOUNT", json.dumps({"label": label, "user_id": uid,
        "token_obtained": bool(token), "seeded_cash": str(seed)}))
    return uid, token


def ledger(uid, label):
    with SessionLocal() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == uid)).scalars().one()
        rows = db.execute(select(WalletLedger).where(WalletLedger.user_id == uid,
            WalletLedger.field == "cash_balance").order_by(WalletLedger.id)).scalars().all()
        print("BALANCE_LEDGER", label, json.dumps({"user_id": uid,
            "cash_balance": str(wallet.cash_balance), "entries": [{"type": row.entry_type,
            "amount": str(row.amount), "before": str(row.balance_before),
            "after": str(row.balance_after), "reference": row.reference_type + ":" +
            str(row.reference_id) if row.reference_type else None} for row in rows]}))


def lifecycle(uid, label):
    with SessionLocal() as db:
        rows = db.execute(select(AviatorBet, AviatorRedisRound.state).outerjoin(
            AviatorRedisRound, AviatorRedisRound.round_id == AviatorBet.round_id
        ).where(AviatorBet.user_id == uid).order_by(
            AviatorBet.created_at, AviatorBet.id)).all()
        print("POSTGRES_LIFECYCLE", label, json.dumps([{
            "bet_id": bet.id,
            "status": bet.status,
            "round_id": bet.round_id,
            "round_phase": phase,
            "created_at": bet.created_at.isoformat(),
            "updated_at": getattr(bet, "updated_at", None),
        } for bet, phase in rows], sort_keys=True))


async def wait_terminal_bet(uid, round_id, slot, timeout=60):
    until = time.time() + timeout
    while time.time() < until:
        with SessionLocal() as db:
            bet = db.execute(select(AviatorBet).where(AviatorBet.user_id == uid,
                AviatorBet.round_id == round_id, AviatorBet.panel == slot)).scalars().first()
            if bet and bet.status in {"won", "lost", "cancelled"}:
                return bet
        await asyncio.sleep(.1)
    return bet


async def wait_phase(wanted, timeout=35):
    client = redis.Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    expected = {"WAITING": "BETTING", "FLYING": "RUNNING"}.get(wanted, wanted)
    until, prior = time.time() + timeout, None
    try:
        while time.time() < until:
            state = (client.hget(ar.ROUND_KEY, "state") or "").upper()
            if state != prior:
                print("ENGINE_PHASE", state, "requested=", wanted)
                prior = state
            if state == expected:
                return int(client.hget(ar.ROUND_KEY, "round_id"))
            await asyncio.sleep(0.1)
    finally:
        client.close()
    raise RuntimeError("Timed out waiting for engine phase " + wanted)


async def ws_action(token, payload):
    _, ticket_response = call("GET", "/api/aviator/ws-ticket", token=token)
    ticket = (ticket_response or {}).get("data", {}).get("ticket")
    url = WS_BASE + "/ws/aviator?ticket=" + str(ticket)
    print("WS_CONNECT", WS_BASE + "/ws/aviator?ticket=<redacted>")
    async with websockets.connect(url, open_timeout=10, close_timeout=2) as socket:
        snapshot = None
        for _ in range(12):
            raw = await asyncio.wait_for(socket.recv(), 8)
            parsed = json.loads(raw)
            if parsed.get("t") == "state":
                snapshot = parsed
                break
        print("WS_FIRST_SNAPSHOT", json.dumps(snapshot, sort_keys=True))
        print("WS_REQUEST", json.dumps(payload, sort_keys=True))
        await socket.send(json.dumps(payload))
        for _ in range(24):
            raw = await asyncio.wait_for(socket.recv(), 8)
            parsed = json.loads(raw)
            if (parsed.get("t") == "err" or (parsed.get("t") == "ack"
                    and (parsed.get("action") == payload.get("t")
                         or parsed.get("data", {}).get("action") == payload.get("t")))):
                print("WS_RESPONSE", json.dumps(parsed, sort_keys=True))
                return parsed
        raise RuntimeError("No WebSocket action acknowledgement received.")


def current_projection():
    with SessionLocal() as db:
        return db.execute(select(AviatorRedisRound).order_by(
            AviatorRedisRound.round_id.desc()).limit(1)).scalars().one()


def force_local_betting_round(round_id):
    with SessionLocal.begin() as db:
        row = db.get(AviatorRedisRound, round_id)
        row.state = "BETTING"
        row.betting_ends_at_ms = int(time.time() * 1000) + 30_000
        row.crash_point = Decimal("100.00")


def force_local_active_bet(user_id, round_id, slot):
    with SessionLocal.begin() as db:
        row = db.get(AviatorRedisRound, round_id)
        row.state = "RUNNING"
        row.started_at_ms = int(time.time() * 1000) - 1_000
        row.crash_point = Decimal("100.00")
        bet = db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id,
            AviatorBet.round_id == round_id, AviatorBet.panel == slot).with_for_update()).scalars().one()
        bet.status = "active"


async def running_stack_repro():
    _, token = account("initial-state")
    _, state = call("GET", "/api/aviator/state", token=token)
    if not state or not state.get("phase"):
        raise RuntimeError("State endpoint did not return a phase.")
    print("INITIAL_STATE_PHASE", state.get("phase"))
    # WAITING in the UI is the engine's BETTING phase.
    for wanted, transport in ((phase, transport) for phase in ("BETTING", "RUNNING", "WAITING")
            for transport in ("http", "ws")):
        uid, token = account(f"{wanted}-{transport}")
        rid = await wait_phase(wanted)
        slot = 1 if transport == "http" else 2
        payload = {"slot": slot, "amount": "5.00", "idempotency_key": uuid.uuid4().hex + "aviator"}
        if transport == "http":
            _, response = call("POST", "/api/aviator/bet", payload, token)
            result = (response or {}).get("data", {})
        else:
            response = await ws_action(token, {"t": "bet", **payload})
            result = response.get("data", {})
        print("BET_RESULT", wanted, transport, json.dumps(result, sort_keys=True))
        lifecycle(uid, wanted + "-" + transport + "-after-bet")
        ledger(uid, wanted + "-" + transport + "-after-bet")
        cancel_payload = {"slot": slot, "idempotency_key": uuid.uuid4().hex + "cancel"}
        if transport == "http":
            _, cancel_response = call("POST", "/api/aviator/cancel", cancel_payload, token)
            cancel_result = (cancel_response or {}).get("data", {})
        else:
            cancel_result = (await ws_action(token, {"t": "cancel", **cancel_payload})).get("data", {})
        print("CANCEL_RESULT", json.dumps(cancel_result, sort_keys=True))
        lifecycle(uid, wanted + "-" + transport + "-after-cancel")
        ledger(uid, wanted + "-" + transport + "-after-cancel")

    # Give a fresh HTTP bet a real active-round cashout opportunity.
    uid, token = account("cashout-live")
    for _ in range(6):
        rid = await wait_phase("BETTING")
        key = uuid.uuid4().hex + "cashout"
        _, bet_response = call("POST", "/api/aviator/bet", {
            "slot": 1, "amount": "5.00", "idempotency_key": key}, token)
        bet_result = (bet_response or {}).get("data", {})
        ledger(uid, "cashout-attempt-after-bet")
        if not bet_result.get("ok"):
            await asyncio.sleep(0.3)
            continue
        end = time.time() + 8
        while time.time() < end:
            with SessionLocal() as db:
                bet = db.execute(select(AviatorBet).where(AviatorBet.user_id == uid,
                    AviatorBet.round_id == rid, AviatorBet.panel == 1)).scalars().first()
                if bet and bet.status == "active":
                    break
                if bet and bet.status in {"lost", "won"}:
                    break
            await asyncio.sleep(0.05)
        if bet and bet.status == "active":
            _, response = call("POST", "/api/aviator/cashout", {
                "slot": 1, "rid": rid, "idempotency_key": uuid.uuid4().hex + "cashout"}, token)
            print("CASHOUT_RESULT", json.dumps((response or {}).get("data", {}), sort_keys=True))
            lifecycle(uid, "cashout-after-action")
            ledger(uid, "cashout-live-final")
            return
    print("LIVE_CASHOUT_NOT_REACHED: six sampled rounds ended before the HTTP call could claim an active bet")


async def losing_bet_repro():
    uid, token = account("loss-at-crash")
    rid = await wait_phase("BETTING")
    key = uuid.uuid4().hex + "loss"
    _, response = call("POST", "/api/aviator/bet", {
        "slot": 1, "amount": "5.00", "idempotency_key": key}, token)
    result = (response or {}).get("data", {})
    print("LOSING_BET_RESULT", json.dumps(result, sort_keys=True))
    lifecycle(uid, "loss-after-bet")
    ledger(uid, "loss-after-debit")
    bet = await wait_terminal_bet(uid, rid, 1)
    print("LOSING_BET_TERMINAL", json.dumps({
        "status": getattr(bet, "status", None), "round_id": getattr(bet, "round_id", rid)}, sort_keys=True))
    lifecycle(uid, "loss-terminal")
    ledger(uid, "loss-after-crash")


async def stopped_redis_repro():
    # Redis is deliberately stopped. The round state is forced in local sat_test
    # so the real API/socket money handlers can be exercised deterministically.
    projection = current_projection()
    rid = int(projection.round_id)
    force_local_betting_round(rid)
    uid, token = account("redis-stopped")
    _, state = call("GET", "/api/aviator/state", token=token)
    print("STOPPED_REDIS_STATE", json.dumps(state, sort_keys=True))
    bet_key = uuid.uuid4().hex + "stopped"
    _, bet_response = call("POST", "/api/aviator/bet", {
        "slot": 1, "amount": "5.00", "idempotency_key": bet_key}, token)
    print("STOPPED_REDIS_BET", json.dumps(bet_response, sort_keys=True))
    ledger(uid, "redis-stopped-after-bet")
    force_local_active_bet(uid, rid, 1)
    cashout = await ws_action(token, {"t": "cashout", "slot": 1, "rid": rid,
        "idempotency_key": uuid.uuid4().hex + "stoppedcash"})
    print("STOPPED_REDIS_CASHOUT", json.dumps(cashout, sort_keys=True))
    ledger(uid, "redis-stopped-after-cashout")
    # Also exercise a WebSocket bet during RUNNING and cancel the queued next-round bet.
    queued = await ws_action(token, {"t": "bet", "slot": 2, "amount": "5.00",
        "idempotency_key": uuid.uuid4().hex + "stoppedqueue"})
    print("STOPPED_REDIS_QUEUED_BET", json.dumps(queued, sort_keys=True))
    canceled = call("POST", "/api/aviator/cancel", {"slot": 2,
        "idempotency_key": uuid.uuid4().hex + "stoppedcancel"}, token)[1]
    print("STOPPED_REDIS_CANCEL", json.dumps(canceled, sort_keys=True))
    ledger(uid, "redis-stopped-final")


if __name__ == "__main__":
    if os.getenv("AVIATOR_REDIS_STOPPED") == "1":
        asyncio.run(stopped_redis_repro())
    else:
        async def live_run():
            await running_stack_repro()
            await losing_bet_repro()
        asyncio.run(live_run())
