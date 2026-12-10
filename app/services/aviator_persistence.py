"""Aviator-only persistence helpers; shared wallet tables are never touched."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError

from app.database import SessionLocal
from app.models.aviator_redis import (AviatorRedisBet, AviatorRedisRound,
    AviatorRedisWallet, AviatorRedisWalletLedger)
from app.services import aviator_redis

logger = logging.getLogger("sat_gaming.aviator.persistence")
STARTING_BALANCE_MINOR = int(os.getenv("AVIATOR_STARTING_BALANCE_MINOR", "1000000"))
STREAM_KEY = f"{aviator_redis.PREFIX}stream:events"
STREAM_GROUP = f"{aviator_redis.PREFIX}postgres-projection"
STREAM_BATCH_SIZE = 100
STREAM_BLOCK_MS = 200


def _get_or_create_wallet_minor(user_id: int) -> int:
    """Fetch or create a virtual balance using a single short DB transaction."""
    now = datetime.utcnow()
    with SessionLocal() as db:
        db.execute(text("""
            INSERT INTO aviator_wallets (user_id, balance_minor, created_at, updated_at)
            VALUES (:user_id, :balance, :now, :now)
            ON CONFLICT (user_id) DO NOTHING
        """), {"user_id": int(user_id), "balance": STARTING_BALANCE_MINOR, "now": now})
        balance = db.execute(text("SELECT balance_minor FROM aviator_wallets WHERE user_id=:user_id"),
            {"user_id": int(user_id)}).scalar_one()
        db.commit()
        return int(balance)


async def ensure_redis_wallet(redis, user_id: int) -> int:
    """Warm Redis once for an authenticated user's Aviator virtual wallet."""
    balance = await aviator_redis.get_wallet_balance(redis, user_id)
    if balance is not None:
        return balance
    durable = _get_or_create_wallet_minor(user_id)
    await aviator_redis.set_wallet_balance(redis, user_id, durable)
    # Resolve a concurrent first-login initializer without overwriting its value.
    return await aviator_redis.get_wallet_balance(redis, user_id) or durable


def _round_from_event(db, event: dict[str, Any]) -> AviatorRedisRound:
    rid = int(event["rid"])
    row = db.get(AviatorRedisRound, rid)
    if row is None:
        row = AviatorRedisRound(round_id=rid, server_seed_hash=event.get("server_seed_hash", ""),
            client_seed=event.get("client_seed", ""), nonce=int(event.get("nonce", rid)),
            crash_point=event.get("crash_point"), state="BETTING",
            betting_ends_at_ms=int(event.get("betting_ends_at_ms", 0)))
        db.add(row)
    return row


def _persist_batch(serialized_events: list[str]) -> None:
    now = datetime.utcnow()
    with SessionLocal() as db:
        for raw in serialized_events:
            try:
                event = json.loads(raw)
            except (TypeError, ValueError):
                logger.error("Discarding invalid Aviator persistence stream record")
                continue
            op = event.get("op")
            if op == "round_open":
                row = _round_from_event(db, event)
                row.server_seed = event["server_seed"]
                row.server_seed_hash = event["server_seed_hash"]
                row.client_seed, row.nonce = event["client_seed"], int(event["nonce"])
                row.crash_point = event["crash_point"]
                row.state, row.betting_ends_at_ms = "BETTING", int(event["betting_ends_at_ms"])
                continue
            if op == "round_start":
                row = _round_from_event(db, event)
                row.state, row.started_at_ms = "RUNNING", int(event["started_at_ms"])
                continue
            if op == "crash":
                row = _round_from_event(db, event)
                row.server_seed = event.get("server_seed")
                row.server_seed_hash = event.get("server_seed_hash", row.server_seed_hash)
                row.client_seed = event.get("client_seed", row.client_seed)
                row.crash_point = event.get("crash_point")
                row.state, row.crashed_at_ms = "CRASHED", int(event["crashed_at_ms"])
                db.execute(update(AviatorRedisBet).where(AviatorRedisBet.round_id == int(event["rid"]),
                    AviatorRedisBet.status == "active").values(status="lost"))
                continue
            if op == "promote_round":
                db.execute(update(AviatorRedisBet).where(AviatorRedisBet.round_id == int(event["rid"]),
                    AviatorRedisBet.status.in_(["pending", "queued"])).values(status="active"))
                continue
            if op not in {"bet", "cancel", "cashout"}:
                continue

            user_id, rid = int(event["uid"]), int(event["rid"])
            if user_id <= 0:  # guest virtual wallets are ephemeral and not FK-backed
                continue
            key = str(event["idempotency_key"])
            ledger_exists = db.execute(select(AviatorRedisWalletLedger.id).where(
                AviatorRedisWalletLedger.user_id == user_id,
                AviatorRedisWalletLedger.idempotency_key == key)).scalar_one_or_none()
            if ledger_exists:
                continue

            if op == "bet":
                if db.get(AviatorRedisBet, int(event["bet_id"])) is None:
                    _round_from_event(db, {"rid": rid})
                    db.add(AviatorRedisBet(bet_id=int(event["bet_id"]), user_id=user_id,
                        round_id=rid, panel=int(event["p"]), amount_minor=int(event["amount_minor"]),
                        auto_cashout_minor=event.get("auto_cashout_minor"), cashed_out=False,
                        payout_minor=0, status=event["status"], created_at_ms=int(event["created_at_ms"])))
            elif op == "cancel":
                db.execute(update(AviatorRedisBet).where(AviatorRedisBet.bet_id == int(event["bet_id"]),
                    AviatorRedisBet.status.in_(["pending", "queued"])).values(status="cancelled"))
            elif op == "cashout":
                db.execute(update(AviatorRedisBet).where(AviatorRedisBet.bet_id == int(event["bet_id"]),
                    AviatorRedisBet.status == "active").values(status="won", cashed_out=True,
                        cashout_multiplier=event["multiplier"], payout_minor=int(event["amount_minor"])))

            db.add(AviatorRedisWalletLedger(user_id=user_id, round_id=rid,
                bet_id=str(event["bet_id"]), panel=int(event["p"]), action=op,
                amount_minor=int(event["delta_minor"]),
                balance_before_minor=int(event["balance_before_minor"]),
                balance_after_minor=int(event["balance_after_minor"]), idempotency_key=key,
                created_at=datetime.utcfromtimestamp(int(event["created_at_ms"]) / 1000)))
            wallet = db.get(AviatorRedisWallet, user_id)
            if wallet is None:
                wallet = AviatorRedisWallet(user_id=user_id,
                    balance_minor=int(event["balance_after_minor"]), created_at=now, updated_at=now)
                db.add(wallet)
            else:
                wallet.balance_minor = int(event["balance_after_minor"])
                wallet.updated_at = now
        db.commit()


async def consume_stream(redis, consumer_name: str) -> None:
    """Project Redis actions to isolated PostgreSQL history in short batches."""
    try:
        await redis.xgroup_create(STREAM_KEY, STREAM_GROUP, id="0-0", mkstream=True)
    except Exception as exc:
        if "BUSYGROUP" not in str(exc):
            raise
    claim_cursor = "0-0"
    while True:
        try:
            claimed = await redis.xautoclaim(STREAM_KEY, STREAM_GROUP, consumer_name,
                min_idle_time=1000, start_id=claim_cursor, count=STREAM_BATCH_SIZE)
            claim_cursor = claimed[0] or "0-0"
            messages = list(claimed[1] or [])
            if claim_cursor == "0-0":
                batches = await redis.xreadgroup(STREAM_GROUP, consumer_name,
                    {STREAM_KEY: ">"}, count=STREAM_BATCH_SIZE, block=STREAM_BLOCK_MS)
                messages.extend(batches[0][1] if batches else [])
            if not messages:
                continue
            ids, values = [], []
            for message_id, fields in messages:
                ids.append(message_id)
                raw = fields.get("event") or fields.get(b"event")
                if raw is not None:
                    values.append(raw.decode() if isinstance(raw, bytes) else raw)
            await asyncio.to_thread(_persist_batch, values)
            await redis.xack(STREAM_KEY, STREAM_GROUP, *ids)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Aviator history batch persistence failed; stream entries remain pending")
            await asyncio.sleep(1)
