"""Idempotent repairs for the three W3 Main Balance Aviator failure windows."""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import time
import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.database import SessionLocal, verify_database_ready
from app.models.aviator import AviatorBet
from app.models.aviator_redis import (AviatorEngineEpoch, AviatorWalletRepair,
    AviatorRedisRound)
from app.models.wallet import Wallet, WalletEntryType, WalletLedger
from app.services import aviator_redis
from app.services.aviator_money import main_amount_to_minor, minor_to_main_amount
from app.services.aviator_persistence import (STREAM_KEY, read_wallet_stream_anchor,
    verify_wallet_stream_anchor)
from app.services.wallet_ledger_service import WalletLedgerService
from app.workers.metrics import increment_counter, publish
from app.workers.runtime import heartbeat

logger = logging.getLogger("sat_gaming.aviator.wallet_repair")
GRACE_SECONDS = 60
MAX_ATTEMPTS = 12
CLAIM_IDLE_MS = 5_000
BATCH_SIZE = 100
POLL_SECONDS = 1.0
CONSUMER = f"repair-{uuid.uuid4().hex}"
CASES = ("registration", "cancel_refund", "cashout_credit")


def _anchor_from_db() -> str | None:
    return read_wallet_stream_anchor()


def _anchor_parts(anchor: str) -> tuple[str, str]:
    stream_id, event_id = anchor.split("|", 1)
    return stream_id, event_id


def _stream_event_id(event: dict, stream_id: str) -> str:
    """Use the Redis stream ID for older records without an embedded event ID."""
    return str(event.get("event_id") or stream_id)


def _save_bootstrap_anchor(anchor: str) -> str:
    with SessionLocal() as db:
        authority = db.execute(select(AviatorEngineEpoch).where(AviatorEngineEpoch.id == 1)
            .with_for_update()).scalars().first()
        if authority is None:
            raise RuntimeError("Aviator engine epoch row is missing")
        if authority.wallet_stream_anchor and authority.wallet_stream_anchor != anchor:
            raise RuntimeError("A different Aviator stream anchor is already stored in Postgres")
        authority.wallet_stream_anchor = anchor
        db.commit()
        return anchor


async def bootstrap_stream_anchor(redis: Redis) -> str:
    """One-time operator command; normal worker startup never recreates an anchor."""
    stored = await asyncio.to_thread(_anchor_from_db)
    if stored:
        if not await verify_wallet_stream_anchor(redis, stored):
            raise RuntimeError("Stored Aviator stream anchor is missing; refusing to rebootstrap")
        return stored
    marker = await redis.get(aviator_redis.WALLET_STREAM_ANCHOR_KEY)
    if marker:
        anchor = marker.decode() if isinstance(marker, bytes) else str(marker)
    else:
        stream_type = await redis.type(STREAM_KEY)
        if stream_type not in ("stream", b"stream") or await redis.xlen(STREAM_KEY) == 0:
            raise RuntimeError("Cannot bootstrap an empty or missing Aviator event stream")
        rows = await redis.xrange(STREAM_KEY, min="-", max="+", count=1)
        if not rows:
            raise RuntimeError("Cannot read the first Aviator stream event")
        stream_id = rows[0][0].decode() if isinstance(rows[0][0], bytes) else str(rows[0][0])
        raw = rows[0][1].get("event", rows[0][1].get(b"event", "{}"))
        if isinstance(raw, bytes):
            raw = raw.decode()
        event = json.loads(raw)
        # Older Aviator round-history records predate event_id. Redis stream IDs
        # are unique and are already the projection/repair fallback for those rows.
        event_id = _stream_event_id(event, stream_id)
        anchor = f"{stream_id}|{event_id}"
        created = await redis.set(aviator_redis.WALLET_STREAM_ANCHOR_KEY, anchor, nx=True)
        if not created:
            marker = await redis.get(aviator_redis.WALLET_STREAM_ANCHOR_KEY)
            anchor = marker.decode() if isinstance(marker, bytes) else str(marker)
    if not await verify_wallet_stream_anchor(redis, anchor):
        raise RuntimeError("Aviator stream anchor verification failed")
    return await asyncio.to_thread(_save_bootstrap_anchor, anchor)


async def _anchor_health(redis: Redis) -> tuple[bool, str | None]:
    anchor = await asyncio.to_thread(_anchor_from_db)
    return await verify_wallet_stream_anchor(redis, anchor), anchor


def _ledger_row(db, bet_id: int, entry_type: str):
    return db.execute(select(WalletLedger).where(WalletLedger.reference_type == "AVIATOR_BET",
        WalletLedger.reference_id == str(bet_id), WalletLedger.entry_type == entry_type))\
        .scalars().first()


def _claim_attempt(case_type: str, bet_id: int, event_id: str | None) -> bool:
    now = datetime.utcnow()
    with SessionLocal() as db:
        row = db.execute(select(AviatorWalletRepair).where(
            AviatorWalletRepair.case_type == case_type,
            AviatorWalletRepair.bet_id == bet_id).with_for_update()).scalars().first()
        if row is None:
            row = AviatorWalletRepair(case_type=case_type, bet_id=bet_id, event_id=event_id,
                attempt_count=0, first_seen_at=now, next_attempt_at=now)
            db.add(row)
            try:
                db.flush()
            except IntegrityError:
                db.rollback()
                return False
        if row.completed_at or row.attempt_count >= MAX_ATTEMPTS or row.next_attempt_at > now:
            return False
        row.attempt_count += 1
        row.last_attempt_at = now
        row.event_id = event_id or row.event_id
        delay = min(300, 2 ** min(row.attempt_count, 8))
        row.next_attempt_at = now + timedelta(seconds=delay)
        row.last_error = None
        db.commit()
        return True


def _record_failure(case_type: str, bet_id: int, message: str) -> None:
    now = datetime.utcnow()
    with SessionLocal() as db:
        row = db.execute(select(AviatorWalletRepair).where(
            AviatorWalletRepair.case_type == case_type,
            AviatorWalletRepair.bet_id == bet_id).with_for_update()).scalars().first()
        if row is None:
            return
        row.last_error = message[:500]
        row.next_attempt_at = now + timedelta(seconds=(24 * 60 * 60 if row.attempt_count >= MAX_ATTEMPTS
            else min(300, 2 ** min(row.attempt_count, 8))))
        db.commit()
    increment_counter("aviator_wallet_repair_failures_total")
    if row and row.attempt_count >= MAX_ATTEMPTS:
        _alert_once(f"repair-cap:{case_type}:{bet_id}",
            f"Aviator wallet repair attempt cap reached case={case_type} bet_id={bet_id}")


def _complete_attempt(case_type: str, bet_id: int) -> None:
    with SessionLocal() as db:
        row = db.execute(select(AviatorWalletRepair).where(
            AviatorWalletRepair.case_type == case_type,
            AviatorWalletRepair.bet_id == bet_id).with_for_update()).scalars().first()
        if row:
            row.completed_at = datetime.utcnow()
            row.last_error = None
            db.commit()


def _alert_once(key: str, message: str, level: str = "error") -> None:
    try:
        import sentry_sdk
        sentry_sdk.capture_message(message, level=level)
    except Exception:
        logger.exception("Could not send Aviator wallet repair alert key=%s", key)


async def _publish_repair(redis: Redis, user_id: int, bet_id: int, case_type: str) -> None:
    await redis.publish(aviator_redis.EVENTS_CHANNEL, json.dumps({
        "t": "wallet_repair", "u": int(user_id), "bet_id": int(bet_id),
        "case": case_type, "wallet_mode": "main"}, separators=(",", ":")))


async def _find_bet_event(redis: Redis, bet_id: int) -> tuple[str, str] | None:
    cursor = "-"
    while True:
        rows = await redis.xrange(STREAM_KEY, min=cursor, max="+", count=1000)
        if not rows:
            return None
        for stream_id, fields in rows:
            raw = fields.get("event", fields.get(b"event", "{}"))
            if isinstance(raw, bytes):
                raw = raw.decode()
            try:
                event = json.loads(raw)
            except (TypeError, ValueError):
                continue
            if event.get("op") == "bet" and event.get("wallet_mode") == "main" \
                    and str(event.get("bet_id")) == str(bet_id):
                sid = stream_id.decode() if isinstance(stream_id, bytes) else str(stream_id)
                return sid, str(event.get("event_id") or sid)
        last = rows[-1][0]
        last = last.decode() if isinstance(last, bytes) else str(last)
        cursor = f"({last}"
        if len(rows) < 1000:
            return None


def _mark_registration(bet_id: int, event_id: str | None = None,
        redis_status: str | None = None) -> None:
    with SessionLocal() as db:
        bet = db.execute(select(AviatorBet).where(AviatorBet.id == bet_id)
            .with_for_update()).scalars().first()
        if not bet or bet.wallet_mode != "main":
            raise RuntimeError("Main-mode bet row disappeared during registration repair")
        refund = db.execute(select(WalletLedger.id).where(WalletLedger.reference_type == "AVIATOR_BET",
            WalletLedger.reference_id == str(bet_id),
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_REFUND.value)).scalar_one_or_none()
        if refund:
            raise RuntimeError("Redis registration exists after an earlier refund; report-only mismatch")
        bet.redis_registration_state = "registered"
        if redis_status in {"pending", "queued", "active"}:
            bet.status = redis_status
        db.commit()


def _refund_missing_registration(bet_id: int) -> None:
    with SessionLocal() as db:
        bet = db.execute(select(AviatorBet).where(AviatorBet.id == bet_id)
            .with_for_update()).scalars().first()
        if not bet or bet.wallet_mode != "main":
            raise RuntimeError("Main-mode bet row disappeared during registration repair")
        wallet = db.execute(select(Wallet).where(Wallet.user_id == bet.user_id)
            .with_for_update()).scalars().first()
        if not wallet:
            raise RuntimeError("Main wallet is missing during registration repair")
        if not _ledger_row(db, bet_id, WalletEntryType.AVIATOR_BET_DEBIT.value):
            raise RuntimeError("Pending Main Balance bet has no debit; report-only mismatch")
        payout = _ledger_row(db, bet_id, WalletEntryType.AVIATOR_BET_PAYOUT.value)
        refund = _ledger_row(db, bet_id, WalletEntryType.AVIATOR_BET_REFUND.value)
        if payout:
            raise RuntimeError("Unregistered bet already has a payout; report-only mismatch")
        if not refund:
            refund_key = f"aviator-bet:{bet_id}:refund"
            WalletLedgerService.post(db, wallet.id, "cash_balance", Decimal(bet.amount),
                WalletEntryType.AVIATOR_BET_REFUND.value, transaction_id=refund_key,
                reference_type="AVIATOR_BET", reference_id=str(bet_id), idempotency_key=refund_key)
        bet.status = "cancelled"
        bet.redis_registration_state = "rejected"
        db.commit()


async def _repair_registration(redis: Redis, bet_id: int, user_id: int, panel: int,
        round_id: int, anchor: str) -> bool:
    if not _claim_attempt("registration", bet_id, None):
        return False
    try:
        field = f"{user_id}:{panel}"
        raw = await redis.hget(aviator_redis.bets_key(round_id), field)
        if raw:
            value = json.loads(raw)
            if str(value.get("bet_id")) != str(bet_id):
                raise RuntimeError("Redis bet hash contains a different bet id")
            await asyncio.to_thread(_mark_registration, bet_id, None, value.get("status"))
            _complete_attempt("registration", bet_id)
            await _publish_repair(redis, user_id, bet_id, "registration")
            return True
        registration = await redis.hget(aviator_redis.WALLET_BET_REGISTRATIONS_KEY, str(bet_id))
        if registration:
            await asyncio.to_thread(_mark_registration, bet_id)
            _complete_attempt("registration", bet_id)
            await _publish_repair(redis, user_id, bet_id, "registration")
            return True
        stream_event = await _find_bet_event(redis, bet_id)
        if stream_event:
            await redis.hset(aviator_redis.WALLET_BET_REGISTRATIONS_KEY, str(bet_id),
                f"{stream_event[0]}|{stream_event[1]}")
            await asyncio.to_thread(_mark_registration, bet_id, stream_event[1])
            _complete_attempt("registration", bet_id)
            await _publish_repair(redis, user_id, bet_id, "registration")
            return True
        claimed = await aviator_redis.claim_missing_registration(redis, bet_id=bet_id,
            user_id=user_id, panel=panel, round_id=round_id, stream_anchor=anchor)
        if not claimed.get("ok"):
            raise RuntimeError(str(claimed.get("error", "Redis registration fence failed")))
        if claimed.get("registered"):
            await asyncio.to_thread(_mark_registration, bet_id)
        else:
            await asyncio.to_thread(_refund_missing_registration, bet_id)
        _complete_attempt("registration", bet_id)
        await _publish_repair(redis, user_id, bet_id, "registration")
        return True
    except Exception as exc:
        logger.exception("Aviator registration repair failed bet_id=%s", bet_id)
        _record_failure("registration", bet_id, str(exc))
        _alert_once(f"registration:{bet_id}", f"Aviator registration repair failed bet_id={bet_id}")
        return False


def _repair_decision_transaction(event: dict, case_type: str) -> None:
    bet_id = int(event["bet_id"])
    user_id, panel, round_id = int(event["uid"]), int(event["p"]), int(event["rid"])
    amount_minor = int(event["amount_minor"])
    amount = minor_to_main_amount(amount_minor)
    if amount_minor <= 0:
        raise RuntimeError("Decision event has a non-positive amount")
    with SessionLocal() as db:
        bet = db.execute(select(AviatorBet).where(AviatorBet.id == bet_id)
            .with_for_update()).scalars().first()
        if (not bet or bet.wallet_mode != "main" or bet.user_id != user_id
                or bet.panel != panel or bet.round_id != round_id):
            raise RuntimeError("Decision event does not match a Main Balance bet")
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)
            .with_for_update()).scalars().first()
        if not wallet:
            raise RuntimeError("Main wallet is missing for decision repair")
        debit = _ledger_row(db, bet_id, WalletEntryType.AVIATOR_BET_DEBIT.value)
        if not debit:
            raise RuntimeError("Decision bet has no durable debit")
        refund = _ledger_row(db, bet_id, WalletEntryType.AVIATOR_BET_REFUND.value)
        payout = _ledger_row(db, bet_id, WalletEntryType.AVIATOR_BET_PAYOUT.value)
        if case_type == "cancel_refund":
            if payout:
                raise RuntimeError("Cancel event conflicts with an existing payout")
            if not refund:
                refund_key = f"aviator-bet:{bet_id}:refund"
                WalletLedgerService.post(db, wallet.id, "cash_balance", amount,
                    WalletEntryType.AVIATOR_BET_REFUND.value, transaction_id=refund_key,
                    reference_type="AVIATOR_BET", reference_id=str(bet_id), idempotency_key=refund_key)
            bet.status = "cancelled"
        else:
            if refund:
                raise RuntimeError("Cashout event conflicts with an existing refund")
            if payout and Decimal(payout.amount).quantize(Decimal("0.01")) != amount:
                raise RuntimeError("Cashout event payout conflicts with the ledger")
            if not payout:
                payout_key = f"aviator-bet:{bet_id}:payout"
                WalletLedgerService.post(db, wallet.id, "cash_balance", amount,
                    WalletEntryType.AVIATOR_BET_PAYOUT.value, transaction_id=payout_key,
                    reference_type="AVIATOR_BET", reference_id=str(bet_id), idempotency_key=payout_key)
            bet.status = "won"
            bet.payout = amount
            bet.cashout_multiplier = Decimal(str(event["multiplier"]))
        db.commit()


async def _repair_decision_event(redis: Redis, event: dict) -> bool:
    op = str(event.get("op"))
    if event.get("wallet_mode") != "main" or op not in {"cancel", "cashout"}:
        return True
    case_type = "cancel_refund" if op == "cancel" else "cashout_credit"
    try:
        bet_id = int(event["bet_id"])
        event_id = str(event["event_id"])
    except (KeyError, TypeError, ValueError):
        logger.error("Malformed Main Balance Aviator decision event: %r", event)
        return False
    if int(event.get("epoch") or 0) <= 0:
        _alert_once(f"stale:{event_id}", f"Aviator decision has invalid epoch event_id={event_id}")
        return False
    if not _claim_attempt(case_type, bet_id, event_id):
        with SessionLocal() as db:
            record = db.execute(select(AviatorWalletRepair).where(
                AviatorWalletRepair.case_type == case_type,
                AviatorWalletRepair.bet_id == bet_id)).scalars().first()
            if record and record.completed_at:
                return True
        return False
    try:
        await asyncio.to_thread(_repair_decision_transaction, event, case_type)
        _complete_attempt(case_type, bet_id)
        await _publish_repair(redis, int(event["uid"]), bet_id, case_type)
        return True
    except Exception as exc:
        logger.exception("Aviator decision repair failed case=%s bet_id=%s", case_type, bet_id)
        _record_failure(case_type, bet_id, str(exc))
        _alert_once(f"{case_type}:{bet_id}", f"Aviator wallet decision repair failed case={case_type} bet_id={bet_id}")
        return False


async def _process_stream_entry(redis: Redis, stream_id: str, raw: str) -> bool:
    try:
        event = json.loads(raw)
    except (TypeError, ValueError):
        logger.error("Malformed Aviator stream entry stream_id=%s", stream_id)
        return False
    event_id = str(event.get("event_id") or stream_id)
    op = str(event.get("op") or "")
    if op == "bet" and event.get("wallet_mode") == "main":
        bet_id = str(event.get("bet_id"))
        await redis.hset(aviator_redis.WALLET_BET_REGISTRATIONS_KEY, bet_id,
            f"{stream_id}|{event_id}")
        try:
            await asyncio.to_thread(_mark_registration, int(bet_id), event_id)
        except Exception:
            logger.exception("Could not mark projected Main Balance registration bet=%s", bet_id)
            _alert_once(f"registration-event:{bet_id}",
                f"Aviator Main Balance registration event conflicts with Postgres bet_id={bet_id}")
            return False
        _complete_attempt("registration", int(bet_id))
        await _publish_repair(redis, int(event["uid"]), int(bet_id), "registration")
        return True
    return await _repair_decision_event(redis, event)


async def _consume_decisions(redis: Redis) -> None:
    try:
        await redis.xgroup_create(STREAM_KEY, aviator_redis.WALLET_REPAIR_GROUP,
            id="0-0", mkstream=False)
    except Exception as exc:
        if "BUSYGROUP" not in str(exc):
            raise
    claim_cursor = "0-0"
    while True:
        healthy, _ = await _anchor_health(redis)
        if not healthy:
            await asyncio.sleep(POLL_SECONDS)
            continue
        claimed = await redis.xautoclaim(STREAM_KEY, aviator_redis.WALLET_REPAIR_GROUP,
            CONSUMER, min_idle_time=CLAIM_IDLE_MS, start_id=claim_cursor, count=BATCH_SIZE)
        claim_cursor = claimed[0] or "0-0"
        messages = list(claimed[1] or [])
        if claim_cursor == "0-0":
            batches = await redis.xreadgroup(aviator_redis.WALLET_REPAIR_GROUP, CONSUMER,
                {STREAM_KEY: ">"}, count=BATCH_SIZE, block=200)
            messages.extend(batches[0][1] if batches else [])
        for stream_id, fields in messages:
            stream_id = stream_id.decode() if isinstance(stream_id, bytes) else str(stream_id)
            raw = fields.get("event", fields.get(b"event", "{}"))
            raw = raw.decode() if isinstance(raw, bytes) else raw
            done = await _process_stream_entry(redis, stream_id, raw)
            if done:
                try:
                    event = json.loads(raw)
                    if event.get("wallet_mode") == "main" and event.get("event_id"):
                        await redis.srem(aviator_redis.WALLET_PENDING_EVENTS_KEY, str(event["event_id"]))
                    await redis.xack(STREAM_KEY, aviator_redis.WALLET_REPAIR_GROUP, stream_id)
                except Exception:
                    logger.exception("Could not acknowledge repaired Aviator event stream_id=%s", stream_id)


def _pending_registration_candidates(limit: int = 50) -> list[tuple[int, int, int, int]]:
    before = datetime.utcnow() - timedelta(seconds=GRACE_SECONDS)
    with SessionLocal() as db:
        return [(int(row.id), int(row.user_id), int(row.panel), int(row.round_id))
            for row in db.execute(select(AviatorBet).where(AviatorBet.wallet_mode == "main",
                AviatorBet.redis_registration_state.in_(("pending", "unknown")),
                AviatorBet.created_at < before).order_by(AviatorBet.created_at)
                .with_for_update(skip_locked=True).limit(limit)).scalars().all()]


def _stale_registration_candidates_for_slot(user_id: int, panel: int) -> list[tuple[int, int, int, int]]:
    before = datetime.utcnow() - timedelta(seconds=GRACE_SECONDS)
    with SessionLocal() as db:
        return [(int(row.id), int(row.user_id), int(row.panel), int(row.round_id))
            for row in db.execute(select(AviatorBet).where(AviatorBet.wallet_mode == "main",
                AviatorBet.user_id == int(user_id), AviatorBet.panel == int(panel),
                AviatorBet.status.in_(("pending", "queued", "active")),
                AviatorBet.redis_registration_state.in_(("pending", "unknown")),
                AviatorBet.created_at < before).order_by(AviatorBet.created_at)
                .with_for_update(skip_locked=True)).scalars().all()]


async def repair_stale_registration_for_slot(redis: Redis, user_id: int, panel: int) -> int:
    """Resolve aged registration ambiguity before another wager can use the slot."""
    rows = await asyncio.to_thread(_stale_registration_candidates_for_slot, user_id, panel)
    if not rows:
        return 0
    anchor = await asyncio.to_thread(_anchor_from_db)
    if not await verify_wallet_stream_anchor(redis, anchor):
        logger.error("Aviator stale slot cleanup paused reason=wallet_stream_anchor_unavailable")
        return 0
    repaired = 0
    for bet_id, candidate_user_id, candidate_panel, round_id in rows:
        if await _repair_registration(redis, bet_id, candidate_user_id, candidate_panel,
                round_id, anchor):
            repaired += 1
    return repaired


async def _repair_registration_candidates(redis: Redis, anchor: str) -> None:
    rows = await asyncio.to_thread(_pending_registration_candidates)
    for bet_id, user_id, panel, round_id in rows:
        await _repair_registration(redis, bet_id, user_id, panel, round_id, anchor)


def _metrics_snapshot() -> dict[str, float]:
    now = datetime.utcnow()
    values: dict[str, float] = {}
    with SessionLocal() as db:
        for case_type in CASES:
            rows = db.execute(select(AviatorWalletRepair.first_seen_at).where(
                AviatorWalletRepair.case_type == case_type,
                AviatorWalletRepair.completed_at.is_(None))).scalars().all()
            values[f"aviator_wallet_repair_unrepaired_candidates_{case_type}"] = float(len(rows))
            oldest = min(rows) if rows else None
            values[f"aviator_wallet_repair_oldest_age_seconds_{case_type}"] = float(
                max(0, int((now - oldest).total_seconds())) if oldest else 0)
        values["aviator_wallet_repair_attempts_total"] = float(db.execute(
            select(func.coalesce(func.sum(AviatorWalletRepair.attempt_count), 0))).scalar_one())
        values["aviator_wallet_repair_failures_total"] = float(db.execute(select(func.count(
            AviatorWalletRepair.id)).where(AviatorWalletRepair.last_error.is_not(None))).scalar_one())
        candidate_count = db.execute(select(func.count(AviatorBet.id)).where(
            AviatorBet.wallet_mode == "main",
            AviatorBet.redis_registration_state.in_(("pending", "unknown")),
            AviatorBet.created_at < now - timedelta(seconds=GRACE_SECONDS))).scalar_one()
        values["aviator_wallet_debit_without_registration"] = float(candidate_count)
        for case_type, metric in (("cashout_credit", "aviator_wallet_decided_cashout_without_credit"),
                ("cancel_refund", "aviator_wallet_refund_missing")):
            n = db.execute(select(func.count(AviatorWalletRepair.id)).where(
                AviatorWalletRepair.case_type == case_type,
                AviatorWalletRepair.completed_at.is_(None))).scalar_one()
            values[metric] = float(n)
        values["aviator_wallet_repair_attempt_cap_reached"] = float(db.execute(select(
            func.count(AviatorWalletRepair.id)).where(AviatorWalletRepair.completed_at.is_(None),
                AviatorWalletRepair.attempt_count >= MAX_ATTEMPTS)).scalar_one())
        user_ids = db.execute(select(WalletLedger.user_id).where(
            WalletLedger.reference_type == "AVIATOR_BET").distinct().limit(1000)).scalars().all()
        mismatch = 0
        for user_id in user_ids:
            wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().first()
            if not wallet:
                mismatch += 1
                continue
            # Reconcile the complete cash ledger: non-Aviator wallet movements
            # also change this balance and must not look like an Aviator error.
            rows = db.execute(select(WalletLedger).where(WalletLedger.wallet_id == wallet.id,
                WalletLedger.field == "cash_balance").order_by(WalletLedger.id)).scalars().all()
            if rows:
                expected = Decimal(rows[0].balance_before) + sum(
                    (Decimal(row.amount) for row in rows), Decimal("0.00"))
                if expected.quantize(Decimal("0.01")) != Decimal(wallet.cash_balance).quantize(Decimal("0.01")):
                    mismatch += 1
        values["aviator_wallet_vs_ledger_mismatch"] = float(mismatch)
    return values


async def run_worker(redis: Redis) -> None:
    await aviator_redis.preload_scripts(redis)
    stream_consumer = None
    while True:
        try:
            healthy, anchor = await _anchor_health(redis)
            if not healthy:
                logger.error("Aviator wallet repair paused: decision stream anchor is missing or mismatched")
                increment_counter("aviator_wallet_stream_anchor_failures_total")
                _alert_once("stream-anchor", "Aviator wallet repair paused: Redis decision stream continuity failed")
                publish("aviator_wallet_repair", {"aviator_wallet_stream_healthy": 0.0})
                await asyncio.sleep(POLL_SECONDS)
                continue
            if stream_consumer is None or stream_consumer.done():
                stream_consumer = asyncio.create_task(_consume_decisions(redis),
                    name="aviator-wallet-decision-repair")
            publish("aviator_wallet_repair", {"aviator_wallet_stream_healthy": 1.0,
                **await asyncio.to_thread(_metrics_snapshot)})
            await _repair_registration_candidates(redis, str(anchor))
            await asyncio.sleep(POLL_SECONDS)
        except asyncio.CancelledError:
            if stream_consumer and not stream_consumer.done():
                stream_consumer.cancel()
                await asyncio.gather(stream_consumer, return_exceptions=True)
            raise
        except Exception:
            logger.exception("Aviator wallet repair iteration failed; events remain unacknowledged")
            increment_counter("aviator_wallet_repair_worker_errors_total")
            await asyncio.sleep(POLL_SECONDS)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bootstrap-stream-anchor", action="store_true")
    args = parser.parse_args()
    if not settings.REDIS_URL:
        raise RuntimeError("REDIS_URL is required by the Aviator wallet repair worker")
    redis = Redis.from_url(settings.REDIS_URL.get_secret_value(), decode_responses=True)
    health_task = None
    try:
        if args.bootstrap_stream_anchor:
            print(await bootstrap_stream_anchor(redis))
            return
        health_task = asyncio.create_task(heartbeat("aviator_wallet_repair", asyncio.Event()))
        healthy, _ = await _anchor_health(redis)
        if not healthy:
            logger.error("Wallet repair worker started without a valid stream anchor; main actions remain fail-closed")
        await run_worker(redis)
    finally:
        if health_task is not None:
            health_task.cancel()
            await asyncio.gather(health_task, return_exceptions=True)
        await redis.aclose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    verify_database_ready()
    asyncio.run(main())
