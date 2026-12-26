"""Aviator-only persistence helpers; shared wallet tables are never touched."""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError

from app.database import SessionLocal
from app.models.aviator_redis import (AviatorRedisBet, AviatorRedisRound,
    AviatorRedisWallet, AviatorRedisWalletLedger, AviatorEngineEpoch,
    AviatorProjectionEvent)
from app.models.aviator import AviatorBet
from app.services import aviator_fair, aviator_redis

logger = logging.getLogger("sat_gaming.aviator.persistence")
STREAM_KEY = f"{aviator_redis.PREFIX}stream:events"
STREAM_GROUP = f"{aviator_redis.PREFIX}postgres-projection"
STREAM_BATCH_SIZE = 100
STREAM_BLOCK_MS = 200
PROJECTION_CLAIM_IDLE_MS = 5_000
PROJECTION_HEARTBEAT_TTL_SECONDS = 10
PROJECTION_METRICS_INTERVAL_SECONDS = 1.0
PROJECTION_HEALTH_LOG_INTERVAL_SECONDS = 15.0
RECOVERY_INTERVAL_SECONDS = 5.0
UNSTARTED_ROUND_RECOVERY_GRACE_MS = 60_000
_last_projection_health_log = 0.0


class StaleAviatorEpochError(RuntimeError):
    """Raised when an Aviator engine write uses a superseded database epoch."""


def verify_engine_epoch(db, epoch: int) -> None:
    """Fence an engine transaction until it commits by locking its epoch row."""
    row = db.execute(select(AviatorEngineEpoch).where(
        AviatorEngineEpoch.id == 1).with_for_update()).scalars().first()
    if row is None or int(row.epoch) != int(epoch):
        current = int(row.epoch) if row is not None else None
        raise StaleAviatorEpochError(
            f"Stale Aviator engine epoch: lease={epoch}, current={current}")


def postgres_now_ms(db) -> int:
    """Read the database clock used to arbitrate Aviator betting deadlines."""
    return int(db.execute(select(func.floor(
        func.extract("epoch", func.clock_timestamp()) * 1000))).scalar_one())


def prepare_round(previous_id: int, epoch: int, window_ms: int, client_seed: str) -> dict:
    """Commit before publishing. A lease handover or failed publish reuses the same draw."""
    with SessionLocal.begin() as db:
        verify_engine_epoch(db, epoch)
        row = db.execute(select(AviatorRedisRound).order_by(AviatorRedisRound.round_id.desc())
            .limit(1).with_for_update()).scalars().first()
        if row is None or row.state == "CRASHED":
            rid = max(previous_id, row.round_id if row else 0) + 1
            seed = secrets.token_hex(32)
            row = AviatorRedisRound(round_id=rid, state="BETTING", server_seed=seed,
                server_seed_hash=aviator_fair.commitment(seed), client_seed=client_seed, nonce=rid,
                crash_point=aviator_fair.generate_crash_point(seed, client_seed, rid),
                betting_ends_at_ms=postgres_now_ms(db) + window_ms)
            db.add(row)
        elif row.round_id <= previous_id or not row.server_seed or not row.betting_ends_at_ms:
            raise RuntimeError("Aviator cannot publish an inconsistent round")
        return {"round_id": row.round_id, "state": row.state, "start_ts": row.started_at_ms or 0,
            "ends_ts": row.betting_ends_at_ms, "server_seed": row.server_seed,
            "server_seed_hash": row.server_seed_hash, "client_seed": row.client_seed,
            "nonce": row.nonce, "crash_point": f"{row.crash_point:.2f}", "epoch": epoch}


def start_round_if_due(round_id: int, epoch: int) -> dict[str, int | bool | str]:
    """Take off under the same Postgres round lock used by bet placement."""
    with SessionLocal() as db:
        verify_engine_epoch(db, epoch)
        row = db.execute(select(AviatorRedisRound).where(
            AviatorRedisRound.round_id == int(round_id)).with_for_update()).scalars().first()
        if row is None:
            return {"ok": False, "reason": "round_not_projected"}
        if row.state == "RUNNING" and row.started_at_ms:
            return {"ok": True, "started_at_ms": int(row.started_at_ms), "replayed": True}
        if row.state != "BETTING" or int(row.betting_ends_at_ms or 0) <= 0:
            return {"ok": False, "reason": "betting_closed"}
        now_ms = postgres_now_ms(db)
        if now_ms < int(row.betting_ends_at_ms):
            return {"ok": False, "reason": "deadline_not_reached"}
        row.state = "RUNNING"
        row.started_at_ms = now_ms
        db.commit()
        logger.info("aviator.round.takeoff round_id=%s started_at_ms=%s deadline_ms=%s",
            int(round_id), now_ms, int(row.betting_ends_at_ms))
        return {"ok": True, "started_at_ms": now_ms, "replayed": False}


def engine_round_exists(round_id: int, epoch: int) -> bool:
    """Check whether a Redis-only round survived without its durable row."""
    with SessionLocal() as db:
        verify_engine_epoch(db, epoch)
        return db.execute(select(AviatorRedisRound.round_id).where(
            AviatorRedisRound.round_id == int(round_id))).scalar_one_or_none() is not None


def crash_round_in_postgres(round_id: int, crashed_at_ms: int, epoch: int) -> bool:
    """Settle active main-wallet bets as losses before the display event is sent."""
    with SessionLocal() as db:
        verify_engine_epoch(db, epoch)
        row = db.execute(select(AviatorRedisRound).where(
            AviatorRedisRound.round_id == int(round_id)).with_for_update()).scalars().first()
        if row is None:
            logger.error("aviator.round.crash_rejected round_id=%s reason=round_not_projected", round_id)
            return False
        if row.state == "CRASHED":
            return True
        if row.state != "RUNNING":
            logger.error("aviator.round.crash_rejected round_id=%s reason=not_running state=%s",
                round_id, row.state)
            return False
        if postgres_now_ms(db) < int(crashed_at_ms):
            return False
        row.state = "CRASHED"
        row.crashed_at_ms = int(crashed_at_ms)
        db.execute(update(AviatorBet).where(AviatorBet.round_id == int(round_id),
            AviatorBet.wallet_mode == "main", AviatorBet.status == "active")
            .values(status="lost").execution_options(synchronize_session=False))
        db.commit()
        logger.info("aviator.round.crash_settled round_id=%s crashed_at_ms=%s",
            int(round_id), int(crashed_at_ms))
        return True


def read_wallet_stream_anchor() -> str | None:
    with SessionLocal() as db:
        return db.execute(select(AviatorEngineEpoch.wallet_stream_anchor)
            .where(AviatorEngineEpoch.id == 1)).scalar_one_or_none()


async def verify_wallet_stream_anchor(redis, anchor: str | None = None) -> bool:
    """Fail closed if the append-only decision stream no longer contains its PG anchor."""
    anchor = anchor if anchor is not None else await asyncio.to_thread(read_wallet_stream_anchor)
    if not anchor or await redis.get(aviator_redis.WALLET_STREAM_ANCHOR_KEY) != anchor:
        return False
    try:
        stream_id, event_id = anchor.split("|", 1)
        rows = await redis.xrange(STREAM_KEY, min=stream_id, max=stream_id, count=1)
        if len(rows) != 1:
            return False
        fields = rows[0][1]
        raw = fields.get("event", fields.get(b"event"))
        if isinstance(raw, bytes):
            raw = raw.decode()
        event = json.loads(raw or "{}")
        # Legacy stream records may not carry an event_id; the Redis stream ID
        # is their stable unique identifier throughout Aviator projection.
        return str(event.get("event_id") or stream_id) == event_id
    except Exception:
        logger.exception("Aviator wallet decision stream anchor validation failed")
        return False


def persist_engine_epoch(redis_epoch: int) -> int:
    """Persist each acquired Redis epoch before that leader starts transitions."""
    now = datetime.utcnow()
    with SessionLocal() as db:
        row = db.execute(select(AviatorEngineEpoch).where(AviatorEngineEpoch.id == 1)
            .with_for_update()).scalar_one_or_none()
        if row is None:
            raise RuntimeError("Aviator startup blocked: aviator_engine_epoch singleton row is missing; restore the migration-seeded row before starting the worker.")
        row.epoch = max(int(row.epoch) + 1, int(redis_epoch))
        row.updated_at = now
        db.commit()
        return int(row.epoch)


def recover_stuck_bets(epoch: int, limit: int = 500) -> dict[str, int]:
    """Refund queued or never-started main-wallet stakes; settle expired flights.

    Each candidate is handled in one Postgres transaction in round -> bet -> wallet
    order. A durable AviatorAction stores the recovery reason; ledger idempotency
    keys are stable per bet, so concurrent worker passes cannot move money twice.
    Active bets in crashed or superseded rounds are marked won only when a
    payout ledger row already exists; otherwise they are losses with no credit.
    """
    from app.models.aviator import AviatorAction
    from app.models.wallet import Wallet, WalletEntryType, WalletLedger
    from app.services.wallet_ledger_service import WalletLedgerService

    counts = {"refunded": 0, "already_refunded": 0, "cancelled_without_debit": 0,
        "lost": 0, "won": 0, "skipped": 0}
    with SessionLocal() as db:
        current_round_id = db.execute(select(func.max(AviatorRedisRound.round_id))).scalar_one_or_none()
        candidates = db.execute(select(AviatorBet.id).outerjoin(AviatorRedisRound,
            AviatorRedisRound.round_id == AviatorBet.round_id).where(
                AviatorBet.wallet_mode == "main",
                or_(AviatorBet.status.in_(("queued", "pending")),
                    and_(AviatorBet.status == "active",
                        or_(AviatorRedisRound.state.in_(("CRASHED", "VOID", "CANCELLED", "CANCELED")),
                            AviatorBet.round_id < int(current_round_id or 0),
                            AviatorRedisRound.round_id.is_(None),
                            AviatorRedisRound.betting_ends_at_ms
                                + UNSTARTED_ROUND_RECOVERY_GRACE_MS
                                < int(time.time() * 1000)))))
            .order_by(AviatorBet.round_id, AviatorBet.id).limit(limit)).scalars().all()

    for bet_id in candidates:
        outcome = None
        log_record = None
        with SessionLocal() as db:
            with db.begin():
                verify_engine_epoch(db, epoch)
                bet_round_id = db.execute(select(AviatorBet.round_id).where(
                    AviatorBet.id == bet_id)).scalar_one_or_none()
                if bet_round_id is None:
                    counts["skipped"] += 1
                    continue
                latest_round_id = db.execute(select(func.max(AviatorRedisRound.round_id))).scalar_one_or_none()
                lock_ids = sorted({int(bet_round_id), int(latest_round_id or bet_round_id)})
                rounds = db.execute(select(AviatorRedisRound).where(
                    AviatorRedisRound.round_id.in_(lock_ids)).order_by(
                        AviatorRedisRound.round_id).with_for_update()).scalars().all()
                round_by_id = {int(row.round_id): row for row in rounds}
                target_round = round_by_id.get(int(bet_round_id))
                bet = db.execute(select(AviatorBet).where(AviatorBet.id == bet_id)
                    .with_for_update()).scalars().first()
                if bet is None:
                    counts["skipped"] += 1
                    continue
                now_latest = max(round_by_id, default=int(latest_round_id or bet_round_id))
                queued_expired = bet.status in {"queued", "pending"}
                active_expired = bet.status == "active" and (
                    (target_round is not None and target_round.state in {
                        "CRASHED", "VOID", "CANCELLED", "CANCELED"})
                    or int(bet.round_id) < now_latest
                    or target_round is None
                    or (target_round is not None and target_round.state == "BETTING"
                        and int(target_round.betting_ends_at_ms or 0)
                            + UNSTARTED_ROUND_RECOVERY_GRACE_MS < int(time.time() * 1000)))
                active_never_started = (active_expired and (target_round is None
                    or (target_round.state in {"CRASHED", "VOID", "CANCELLED", "CANCELED"}
                        and not target_round.started_at_ms)
                    or (target_round.state == "BETTING" and not target_round.started_at_ms)))
                if bet.wallet_mode != "main" or not (queued_expired or active_expired):
                    counts["skipped"] += 1
                    continue

                from hashlib import sha256
                recovery_key = f"aviator-recovery:{bet.id}"
                prior_action = db.execute(select(AviatorAction).where(
                    AviatorAction.user_id == bet.user_id,
                    AviatorAction.idempotency_key == recovery_key)).scalars().first()
                if prior_action:
                    counts["skipped"] += 1
                    continue

                reason = ("queued_bet_removed" if queued_expired else
                    "round_never_started" if active_never_started else
                    "round_finished_without_cashout")
                if queued_expired or active_never_started:
                    payout = db.execute(select(WalletLedger).where(
                        WalletLedger.user_id == bet.user_id,
                        WalletLedger.reference_type == "AVIATOR_BET",
                        WalletLedger.reference_id == str(bet.id),
                        WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_PAYOUT.value,
                        WalletLedger.field == "cash_balance")).scalars().first()
                    if payout:
                        bet.status = "won"
                        bet.payout = payout.amount
                        outcome = "won"
                        reason = "cashout_already_committed"
                    else:
                        prior_refund = db.execute(select(WalletLedger).where(
                            WalletLedger.user_id == bet.user_id,
                            WalletLedger.reference_type == "AVIATOR_BET",
                            WalletLedger.reference_id == str(bet.id),
                            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_REFUND.value,
                            WalletLedger.field == "cash_balance")).scalars().first()
                        if prior_refund:
                            bet.status = "cancelled"
                            outcome = "already_refunded"
                            reason = "stake_already_refunded"
                    if outcome:
                        pass
                    else:
                        debit = db.execute(select(WalletLedger).where(
                            WalletLedger.user_id == bet.user_id,
                            WalletLedger.reference_type == "AVIATOR_BET",
                            WalletLedger.reference_id == str(bet.id),
                            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_DEBIT.value,
                            WalletLedger.field == "cash_balance")).scalars().first()
                        if debit is not None:
                            wallet_id = db.execute(select(Wallet.id).where(
                                Wallet.user_id == bet.user_id)).scalar_one_or_none()
                            if wallet_id is None:
                                raise RuntimeError(f"Aviator recovery cannot find main wallet for bet {bet.id}")
                            WalletLedgerService.refund(db, wallet_id, "cash_balance", bet.amount,
                                WalletEntryType.AVIATOR_BET_REFUND.value,
                                f"aviator-recovery-refund:{bet.id}", "AVIATOR_BET", str(bet.id))
                            outcome = "refunded"
                        else:
                            outcome = "cancelled_without_debit"
                        bet.status = "cancelled"
                else:
                    payout = db.execute(select(WalletLedger).where(
                        WalletLedger.user_id == bet.user_id,
                        WalletLedger.reference_type == "AVIATOR_BET",
                        WalletLedger.reference_id == str(bet.id),
                        WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_PAYOUT.value,
                        WalletLedger.field == "cash_balance")).scalars().first()
                    if payout:
                        bet.status = "won"
                        bet.payout = payout.amount
                        outcome = "won"
                    else:
                        bet.status = "lost"
                        outcome = "lost"
                fingerprint = sha256(f"{reason}:{bet.id}:{bet.amount}".encode()).hexdigest()
                db.add(AviatorAction(user_id=bet.user_id, idempotency_key=recovery_key,
                    request_hash=fingerprint, action="cancel", round_id=bet.round_id,
                    panel=bet.panel, result={"ok": True, "recovered": True,
                        "reason": reason, "outcome": outcome, "bet_id": bet.id},
                    created_at=datetime.utcnow()))
                log_record = (bet.id, bet.user_id, bet.amount, reason, outcome)
        if log_record:
            logger.warning("aviator_recovery.action bet_id=%s user_id=%s amount=%s reason=%s outcome=%s",
                *log_record)
        if outcome in counts:
            counts[outcome] += 1
        elif outcome == "cancelled_without_debit":
            counts["skipped"] += 1
    return counts


async def ensure_redis_wallet(redis, user_id: int) -> int:
    """Warm Redis from an existing legacy row for settlement of an old bet only.

    Never create a legacy wallet or assign a starting balance to a new user.
    Callers must first establish that an old legacy bet is being settled.
    """
    balance = await aviator_redis.get_wallet_balance(redis, user_id)
    if balance is not None:
        return balance
    with SessionLocal() as db:
        durable = db.execute(select(AviatorRedisWallet.balance_minor).where(
            AviatorRedisWallet.user_id == int(user_id))).scalar_one_or_none()
    if durable is None:
        raise RuntimeError("Legacy Aviator wallet is missing for settlement")
    durable = int(durable)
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


def _capture_stale_event(event_id: str, event_epoch: int, current_epoch: int) -> None:
    logger.error("aviator_projection.stale_epoch event_id=%s event_epoch=%s current_epoch=%s",
        event_id, event_epoch, current_epoch)
    try:
        import sentry_sdk
        with sentry_sdk.push_scope() as scope:
            scope.set_tag("component", "aviator_projection")
            scope.set_tag("reason", "stale_epoch")
            sentry_sdk.capture_message("Aviator Redis event rejected for stale fencing epoch", level="error")
    except Exception:
        logger.exception("Could not report stale Aviator projection event to Sentry")


def _persist_batch(stream_events: list[tuple[str, str]], engine_epoch: int) -> dict[str, int]:
    """Apply a Redis batch atomically with event-ID dedupe and durable epoch checks."""
    now = datetime.utcnow()
    stale_events: list[tuple[str, int, int]] = []
    counts = {"projected": 0, "duplicate": 0, "stale_epoch": 0, "ignored": 0}
    with SessionLocal() as db:
        verify_engine_epoch(db, engine_epoch)
        current_epoch = int(db.execute(select(AviatorEngineEpoch.epoch)
            .where(AviatorEngineEpoch.id == 1)).scalar_one())
        for stream_id, raw in stream_events:
            try:
                event = json.loads(raw)
            except (TypeError, ValueError):
                logger.error("Rejecting malformed Aviator stream event stream_id=%s", stream_id)
                event = {"op": "malformed"}
            event_id = str(event.get("event_id") or stream_id)
            event_epoch = int(event.get("epoch") or 0)
            op = str(event.get("op") or "unknown")
            insert_factory = pg_insert
            if db.get_bind().dialect.name == "sqlite":
                from sqlalchemy.dialects.sqlite import insert as insert_factory
            marker = insert_factory(AviatorProjectionEvent).values(
                event_id=event_id, stream_id=str(stream_id), event_type=op,
                epoch=event_epoch, status="projected", projected_at=now,
            ).on_conflict_do_nothing(index_elements=["event_id"]).returning(
                AviatorProjectionEvent.event_id)
            inserted = db.execute(marker)
            # Psycopg 3 reports rowcount=-1 for INSERT ... ON CONFLICT without
            # RETURNING. Use the returned key to distinguish a new event from
            # an idempotent replay; otherwise every round event is discarded.
            if inserted.scalar_one_or_none() is None:
                logger.debug("aviator_projection.event_skipped event_id=%s op=%s reason=duplicate",
                    event_id, op)
                counts["duplicate"] += 1
                continue

            if event_epoch != current_epoch:
                logger.error("aviator_projection.event_skipped event_id=%s op=%s reason=stale_epoch event_epoch=%s current_epoch=%s",
                    event_id, op, event_epoch, current_epoch)
                db.execute(update(AviatorProjectionEvent).where(
                    AviatorProjectionEvent.event_id == event_id).values(status="stale_epoch"))
                stale_events.append((event_id, event_epoch, current_epoch))
                counts["stale_epoch"] += 1
                continue

            if op == "round_open":
                row = _round_from_event(db, event)
                # Older streams may be the first source for a historical row.
                # Never replace the engine's committed deadline or draw on replay.
                if row in db.new:
                    row.server_seed = event["server_seed"]
            elif op == "round_start":
                row = _round_from_event(db, event)
                # Projection is display/history data and must not regress a round
                # that the engine has already crashed in the money database.
                if row.state != "CRASHED":
                    row.state, row.started_at_ms = "RUNNING", int(event["started_at_ms"])
            elif op == "crash":
                row = _round_from_event(db, event)
                row.server_seed = event.get("server_seed")
                row.server_seed_hash = event.get("server_seed_hash", row.server_seed_hash)
                row.client_seed = event.get("client_seed", row.client_seed)
                row.crash_point = event.get("crash_point")
                row.state, row.crashed_at_ms = "CRASHED", int(event["crashed_at_ms"])
                db.execute(update(AviatorRedisBet).where(AviatorRedisBet.round_id == int(event["rid"]),
                    AviatorRedisBet.status == "active").values(status="lost"))
            elif op == "promote_round":
                db.execute(update(AviatorRedisBet).where(AviatorRedisBet.round_id == int(event["rid"]),
                    AviatorRedisBet.status.in_(["pending", "queued"])).values(status="active"))
            elif op in {"bet", "cancel", "cashout"}:
                user_id, rid = int(event["uid"]), int(event["rid"])
                wallet_mode = str(event.get("wallet_mode") or "legacy")
                if user_id <= 0:  # guest virtual wallets are ephemeral and not FK-backed
                    logger.info("aviator_projection.event_skipped event_id=%s op=%s reason=guest_wallet user_id=%s",
                        event_id, op, user_id)
                    db.execute(update(AviatorProjectionEvent).where(
                        AviatorProjectionEvent.event_id == event_id).values(status="ignored"))
                    counts["ignored"] += 1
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
                else:
                    db.execute(update(AviatorRedisBet).where(AviatorRedisBet.bet_id == int(event["bet_id"]),
                        AviatorRedisBet.status == "active").values(status="won", cashed_out=True,
                            cashout_multiplier=event["multiplier"], payout_minor=int(event["amount_minor"])))

                if wallet_mode != "main":
                    db.add(AviatorRedisWalletLedger(user_id=user_id, round_id=rid,
                        bet_id=str(event["bet_id"]), panel=int(event["p"]), action=op,
                        amount_minor=int(event["delta_minor"]),
                        balance_before_minor=int(event["balance_before_minor"]),
                        balance_after_minor=int(event["balance_after_minor"]), idempotency_key=event_id,
                        created_at=datetime.utcfromtimestamp(int(event["created_at_ms"]) / 1000)))
                    wallet = db.get(AviatorRedisWallet, user_id)
                    if wallet is None:
                        db.add(AviatorRedisWallet(user_id=user_id,
                            balance_minor=int(event["balance_after_minor"]), created_at=now, updated_at=now))
                    else:
                        wallet.balance_minor = int(event["balance_after_minor"])
                        wallet.updated_at = now
            else:
                logger.error("aviator_projection.event_skipped event_id=%s op=%s reason=unsupported_operation",
                    event_id, op)
                db.execute(update(AviatorProjectionEvent).where(
                    AviatorProjectionEvent.event_id == event_id).values(status="ignored"))
                counts["ignored"] += 1
                continue
            counts["projected"] += 1
        db.commit()
    for event_id, event_epoch, expected in stale_events:
        _capture_stale_event(event_id, event_epoch, expected)
    return counts


async def consume_stream(redis, consumer_name: str, engine_epoch: int) -> None:
    """Project idempotently, reclaim dead consumers, and publish lag/backpressure state."""
    try:
        await redis.xgroup_create(STREAM_KEY, STREAM_GROUP, id="0-0", mkstream=True)
    except Exception as exc:
        if "BUSYGROUP" not in str(exc):
            raise
    claim_cursor = "0-0"
    last_metrics_at = 0.0
    await update_projection_metrics(redis)
    while True:
        try:
            claimed = await redis.xautoclaim(STREAM_KEY, STREAM_GROUP, consumer_name,
                min_idle_time=PROJECTION_CLAIM_IDLE_MS, start_id=claim_cursor, count=STREAM_BATCH_SIZE)
            claim_cursor = claimed[0] or "0-0"
            messages = list(claimed[1] or [])
            if claim_cursor == "0-0":
                batches = await redis.xreadgroup(STREAM_GROUP, consumer_name,
                    {STREAM_KEY: ">"}, count=STREAM_BATCH_SIZE, block=STREAM_BLOCK_MS)
                messages.extend(batches[0][1] if batches else [])
            if not messages:
                now = asyncio.get_running_loop().time()
                if now - last_metrics_at >= PROJECTION_METRICS_INTERVAL_SECONDS:
                    await update_projection_metrics(redis)
                    last_metrics_at = now
                continue
            ids, values = [], []
            for message_id, fields in messages:
                ids.append(message_id)
                raw = fields.get("event") or fields.get(b"event")
                stream_id = message_id.decode() if isinstance(message_id, bytes) else str(message_id)
                values.append((stream_id,
                    raw.decode() if isinstance(raw, bytes) else raw if raw is not None else "{}"))
            try:
                await asyncio.to_thread(_persist_batch, values, engine_epoch)
            except Exception:
                logger.exception("aviator_projection.batch_failed event_ids=%s; entries remain pending", ids)
                raise
            if ids:
                await redis.xack(STREAM_KEY, STREAM_GROUP, *ids)
            now = asyncio.get_running_loop().time()
            if now - last_metrics_at >= PROJECTION_METRICS_INTERVAL_SECONDS:
                await update_projection_metrics(redis)
                last_metrics_at = now
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Aviator history batch persistence failed; stream entries remain pending")
            try:
                await redis.set(aviator_redis.PROJECTION_LAG_KEY,
                    aviator_redis.PROJECTION_MAX_LAG_MS + 1,
                    ex=PROJECTION_HEARTBEAT_TTL_SECONDS)
            except Exception:
                logger.exception("Could not assert Aviator projection backpressure")
            await asyncio.sleep(1)


def _stream_id_ms(stream_id: Any) -> int:
    value = stream_id.decode() if isinstance(stream_id, bytes) else str(stream_id)
    return int(value.split("-", 1)[0])


async def update_projection_metrics(redis) -> dict[str, int]:
    """Compute pending/unread lag off the action path and refresh fail-closed gate."""
    try:
        groups = await redis.xinfo_groups(STREAM_KEY)
        group = next((item for item in groups
            if (item.get("name") or item.get(b"name")) == STREAM_GROUP
            or (item.get("name") or item.get(b"name")) == STREAM_GROUP.encode()), None)
        if group is None:
            raise RuntimeError("Aviator projection consumer group is missing")
        lag_count = group.get("lag", group.get(b"lag"))
        last_delivered = group.get("last-delivered-id", group.get(b"last-delivered-id"))
        if isinstance(last_delivered, bytes):
            last_delivered = last_delivered.decode()
        pending_summary = await redis.xpending(STREAM_KEY, STREAM_GROUP)
        pending_count = int(pending_summary.get("pending", pending_summary.get(b"pending", 0)))
        now_seconds, now_microseconds = await redis.time()
        now_ms = int(now_seconds) * 1000 + int(now_microseconds) // 1000
        latest_round_projection = await asyncio.to_thread(_latest_projected_round_event_at)
        round_event_age_seconds = (max(0, int(datetime.utcnow().timestamp() - latest_round_projection.timestamp()))
            if latest_round_projection is not None else None)

        oldest_ids: list[int] = []
        pending_first = await redis.xpending_range(STREAM_KEY, STREAM_GROUP, "-", "+", 1)
        if pending_first:
            oldest_ids.append(_stream_id_ms(pending_first[0].get("message_id", pending_first[0].get(b"message_id"))))
        unread = await redis.xrange(STREAM_KEY, min=f"({last_delivered}", max="+", count=1)
        if unread:
            oldest_ids.append(_stream_id_ms(unread[0][0]))
        lag_ms = max(0, now_ms - min(oldest_ids)) if oldest_ids else 0
        oldest_pending_age = max(0, now_ms - _stream_id_ms(pending_first[0].get(
            "message_id", pending_first[0].get(b"message_id")))) if pending_first else 0
        metrics = {
            "projection_status": "up",
            "projection_lag_ms": int(lag_ms),
            "projection_lag_seconds": int(lag_ms // 1000),
            "projection_round_event_age_seconds": (round_event_age_seconds
                if round_event_age_seconds is not None else -1),
            "projection_pending_entries": pending_count,
            "projection_unread_entries": int(lag_count) if lag_count is not None else int(bool(unread)),
            "projection_oldest_pending_age_ms": int(oldest_pending_age),
            "projection_stream_length": int(await redis.xlen(STREAM_KEY)),
            "projection_updated_at_ms": now_ms,
        }
        await redis.hset(aviator_redis.PROJECTION_METRICS_KEY, mapping=metrics)
        await redis.set(aviator_redis.PROJECTION_LAG_KEY, int(lag_ms),
            ex=PROJECTION_HEARTBEAT_TTL_SECONDS)
        await redis.set(aviator_redis.PROJECTION_HEALTH_KEY, "up",
            ex=PROJECTION_HEARTBEAT_TTL_SECONDS)
        global _last_projection_health_log
        monotonic_now = time.monotonic()
        if monotonic_now - _last_projection_health_log >= PROJECTION_HEALTH_LOG_INTERVAL_SECONDS:
            logger.info("aviator_projection.health lag_seconds=%.3f round_event_age_seconds=%s pending=%d unread=%d",
                lag_ms / 1000, round_event_age_seconds, pending_count,
                metrics["projection_unread_entries"])
            _last_projection_health_log = monotonic_now
        if lag_ms > aviator_redis.PROJECTION_MAX_LAG_MS:
            should_alert = await redis.set("aviator:projection:lag-alert", "1", nx=True, ex=60)
            logger.error("aviator_projection.lag_exceeded lag_ms=%d pending=%d unread=%d",
                lag_ms, pending_count, metrics["projection_unread_entries"])
            if should_alert:
                try:
                    import sentry_sdk
                    sentry_sdk.capture_message("Aviator projection lag exceeded 60 seconds", level="error")
                except Exception:
                    logger.exception("Could not report Aviator projection lag to Sentry")
        return metrics
    except Exception:
        try:
            await redis.hset(aviator_redis.PROJECTION_METRICS_KEY, mapping={
                "projection_status": "down",
                "projection_error": "projection_metrics_failed",
            })
            await redis.set(aviator_redis.PROJECTION_HEALTH_KEY, "down",
                ex=PROJECTION_HEARTBEAT_TTL_SECONDS)
            await redis.set(aviator_redis.PROJECTION_LAG_KEY,
                aviator_redis.PROJECTION_MAX_LAG_MS + 1,
                ex=PROJECTION_HEARTBEAT_TTL_SECONDS)
        except Exception:
            logger.exception("Could not assert Aviator projection backpressure")
        raise


def _latest_projected_round_event_at() -> datetime | None:
    with SessionLocal() as db:
        return db.execute(select(func.max(AviatorProjectionEvent.projected_at)).where(
            AviatorProjectionEvent.event_type.in_(("round_open", "round_start", "crash", "promote_round")),
            AviatorProjectionEvent.status == "projected")).scalar_one_or_none()


def latest_projected_round_id() -> int | None:
    with SessionLocal() as db:
        return db.execute(select(func.max(AviatorRedisRound.round_id))).scalar_one_or_none()
