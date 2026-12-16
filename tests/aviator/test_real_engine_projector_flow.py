"""Real Redis engine and Postgres projection tests for deadline-only Aviator betting."""
import asyncio
import os
import time
import uuid
from decimal import Decimal
from urllib.parse import urlsplit

import pytest
import redis.asyncio as redis_async
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.models.aviator import AviatorAction, AviatorBet
from app.models.aviator_redis import (AviatorProjectionEvent, AviatorRedisRound,
    AviatorRedisWallet)
from app.models.user import User
from app.models.wallet import Wallet, WalletEntryType, WalletLedger
from app.services import aviator_engine, aviator_games, aviator_persistence, aviator_redis


pytestmark = [
    pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"),
        reason="Set TEST_DATABASE_URL to a migrated disposable PostgreSQL database"),
    pytest.mark.timeout(30),
]


def _test_redis_url():
    value = os.getenv("AVIATOR_TEST_REDIS_URL") or os.getenv("REDIS_URL")
    if not value:
        pytest.skip("Set local Redis DB 15 in AVIATOR_TEST_REDIS_URL or REDIS_URL")
    parsed = urlsplit(value)
    if parsed.hostname not in {"localhost", "127.0.0.1", "::1"} or parsed.path != "/15":
        pytest.fail("Engine integration test refuses Redis except local DB 15")
    return value


def _make_player(factory, mobile):
    with factory.begin() as db:
        user = User(mobile=mobile, nickname="Aviator engine test", role="PLAYER",
            status="ACTIVE", age_verified=True, state="Maharashtra")
        db.add(user)
        db.flush()
        wallet = Wallet(user_id=user.id, cash_balance=Decimal("10000.00"))
        db.add(wallet)
        db.flush()
        db.add(WalletLedger(user_id=user.id, wallet_id=wallet.id,
            transaction_id=f"engine-opening-{user.id}", field="cash_balance",
            entry_type=WalletEntryType.DEPOSIT.value, amount=Decimal("10000.00"),
            balance_before=Decimal("0.00"), balance_after=Decimal("10000.00"),
            idempotency_key=f"engine-opening-key-{user.id}"))
        return user.id


def _snapshot(factory, user_id):
    with factory() as db:
        bets = db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id)
            .order_by(AviatorBet.round_id, AviatorBet.panel)).scalars().all()
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        ledger = db.execute(select(WalletLedger).where(WalletLedger.wallet_id == wallet.id,
            WalletLedger.field == "cash_balance").order_by(WalletLedger.id)).scalars().all()
        legacy = db.get(AviatorRedisWallet, user_id)
        return bets, wallet.cash_balance, ledger, legacy


async def _wait_redis_state(redis, state, timeout=12):
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        current = await redis.hgetall(aviator_redis.ROUND_KEY)
        if current.get("state") == state:
            return current
        await asyncio.sleep(.025)
    raise AssertionError(f"engine never reached Redis state {state}")


async def _wait_projected(factory, round_id, state, timeout=5):
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        with factory() as db:
            projected = db.get(AviatorRedisRound, round_id)
            if projected and projected.state == state:
                return projected
        await asyncio.sleep(.025)
    raise AssertionError(f"projected round {round_id} never reached {state}")


@pytest.mark.asyncio
async def test_real_engine_deadline_bets_cancel_cashout_crash_and_restart(
        monkeypatch, caplog):
    """Exercise player actions while the real scheduler and projector advance rounds."""
    from conftest import TestSessionLocal

    factory = TestSessionLocal
    monkeypatch.setattr(aviator_games, "SessionLocal", factory)
    monkeypatch.setattr(aviator_persistence, "SessionLocal", factory)
    monkeypatch.setattr(aviator_games, "_check_rate_limit", lambda *_args: None)
    monkeypatch.setattr(aviator_games.settings, "AVIATOR_WALLET_MODE", "main")
    monkeypatch.setattr(aviator_engine, "BETTING_SECONDS", .8)
    monkeypatch.setattr(aviator_engine, "CRASH_PAUSE_SECONDS", .3)
    monkeypatch.setattr(aviator_engine.aviator_fair, "generate_crash_point", lambda *_: 1.5)
    monkeypatch.setattr(aviator_engine, "recover_stuck_bets", lambda: {})

    redis = redis_async.Redis.from_url(_test_redis_url(), decode_responses=True)
    winner_id = _make_player(factory, "aveng" + uuid.uuid4().hex[:12])
    loser_id = _make_player(factory, "aveng" + uuid.uuid4().hex[:12])
    cancel_id = _make_player(factory, "aveng" + uuid.uuid4().hex[:12])
    monkeypatch.setattr(aviator_games.ws_manager, "_redis", redis)
    await redis.flushdb()

    async def no_broadcast(_event):
        return None

    worker = asyncio.create_task(aviator_engine.run_aviator(redis, no_broadcast))
    try:
        betting = await _wait_redis_state(redis, "BETTING")
        round_id = int(betting["round_id"])
        await _wait_projected(factory, round_id, "BETTING")
        deadline_ms = int(betting["ends_ts"])

        winner_bet = await aviator_games._route_player_money_action(winner_id, {
            "t": "bet", "slot": 1, "amount": "100.00",
            "idempotency_key": "engine-winner-" + uuid.uuid4().hex})
        loser_bet = await aviator_games._route_player_money_action(loser_id, {
            "t": "bet", "slot": 1, "amount": "100.00",
            "idempotency_key": "engine-loser-" + uuid.uuid4().hex})
        cancel_bet = await aviator_games._route_player_money_action(cancel_id, {
            "t": "bet", "slot": 1, "amount": "100.00",
            "idempotency_key": "engine-cancel-bet-" + uuid.uuid4().hex})
        assert winner_bet["ok"] and winner_bet["bet"]["status"] == "active"
        assert loser_bet["ok"] and loser_bet["bet"]["status"] == "active"
        assert cancel_bet["ok"] and cancel_bet["bet"]["status"] == "active"
        for user_id, result in ((winner_id, winner_bet), (loser_id, loser_bet),
                (cancel_id, cancel_bet)):
            bets, balance, ledger, legacy = _snapshot(factory, user_id)
            assert len(bets) == 1 and bets[0].status == "active"
            assert balance == Decimal("9900.00")
            assert [row.entry_type for row in ledger].count(
                WalletEntryType.AVIATOR_BET_DEBIT.value) == 1
            assert legacy is None
            assert int(result["bet"]["round_id"]) == round_id

        cancelled = await aviator_games._route_player_money_action(cancel_id, {
            "t": "cancel", "slot": 1,
            "idempotency_key": "engine-cancel-" + uuid.uuid4().hex})
        assert cancelled["ok"] and cancelled["bet"]["status"] == "cancelled"
        cancel_replay = await aviator_games._route_player_money_action(cancel_id, {
            "t": "cancel", "slot": 1,
            "idempotency_key": "engine-cancel-again-" + uuid.uuid4().hex})
        assert not cancel_replay["ok"]
        _bets, cancel_balance, cancel_ledger, _legacy = _snapshot(factory, cancel_id)
        assert cancel_balance == Decimal("10000.00")
        assert sum(row.entry_type == WalletEntryType.AVIATOR_BET_REFUND.value
            for row in cancel_ledger) == 1

        running = await _wait_redis_state(redis, "RUNNING")
        await _wait_projected(factory, round_id, "RUNNING")
        rejected = await aviator_games._route_player_money_action(winner_id, {
            "t": "bet", "slot": 2, "amount": "100.00",
            "idempotency_key": "engine-running-" + uuid.uuid4().hex})
        assert not rejected["ok"] and rejected["reason_code"] == "BETTING_CLOSED"
        assert rejected["error"] == "Betting is closed. Place your bet in the next betting window."
        assert deadline_ms <= int(running["start_ts"])
        assert _snapshot(factory, winner_id)[0][0].status == "active"
        assert len(_snapshot(factory, winner_id)[0]) == 1

        # Stop and restart the actual scheduler/projector while its round is flying.
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        worker = asyncio.create_task(aviator_engine.run_aviator(redis, no_broadcast))
        await _wait_redis_state(redis, "RUNNING")
        cashout = await aviator_games._route_player_money_action(winner_id, {
            "t": "cashout", "slot": 1, "rid": round_id,
            "idempotency_key": "engine-cashout-" + uuid.uuid4().hex,
            "multiplier": "49.99"})
        assert cashout["ok"] and cashout["cashout_multiplier"] < 1.5
        double_cashout = await aviator_games._route_player_money_action(winner_id, {
            "t": "cashout", "slot": 1, "rid": round_id,
            "idempotency_key": "engine-cashout-again-" + uuid.uuid4().hex})
        assert not double_cashout["ok"]
        assert "already" in double_cashout["error"].lower()

        await _wait_redis_state(redis, "CRASHED", timeout=10)
        await _wait_projected(factory, round_id, "CRASHED")
        losing_bets, losing_balance, losing_ledger, _ = _snapshot(factory, loser_id)
        assert losing_bets[0].status == "lost"
        assert losing_balance == Decimal("9900.00")
        assert not any(row.entry_type == WalletEntryType.AVIATOR_BET_PAYOUT.value
            for row in losing_ledger)
        winner_bets, winner_balance, winner_ledger, _ = _snapshot(factory, winner_id)
        payout_rows = [row for row in winner_ledger
            if row.entry_type == WalletEntryType.AVIATOR_BET_PAYOUT.value]
        assert winner_bets[0].status == "won" and len(payout_rows) == 1
        assert winner_balance == Decimal("9900.00") + payout_rows[0].amount
        for user_id in (winner_id, loser_id, cancel_id):
            bets, balance, ledger, _ = _snapshot(factory, user_id)
            assert balance == sum((row.amount for row in ledger), Decimal("0.00"))
            print("ENGINE_LEDGER_BALANCE", user_id, balance,
                sum((row.amount for row in ledger), Decimal("0.00")))
            print("ENGINE_BET_LIFECYCLE", user_id,
                [(bet.round_id, bet.status, str(bet.amount)) for bet in bets])

        gap_bet = await aviator_games._route_player_money_action(loser_id, {
            "t": "bet", "slot": 2, "amount": "100.00",
            "idempotency_key": "engine-crash-gap-" + uuid.uuid4().hex})
        assert not gap_bet["ok"] and gap_bet["reason_code"] == "BETTING_CLOSED"
        assert len(_snapshot(factory, loser_id)[0]) == 1

        with factory() as db:
            events = db.execute(select(AviatorProjectionEvent).order_by(
                AviatorProjectionEvent.stream_id)).scalars().all()
            rounds = db.execute(select(AviatorRedisRound).order_by(
                AviatorRedisRound.round_id)).scalars().all()
            assert events and all(row.status == "projected" for row in events)
            event_types = [event.event_type for event in events]
            assert "round_open" in event_types and "round_start" in event_types and "crash" in event_types
            assert len(rounds) >= 1 and rounds[0].state == "CRASHED"
            print("ENGINE_ROUNDS", [(row.round_id, row.state,
                row.betting_ends_at_ms, row.started_at_ms, row.crashed_at_ms) for row in rounds])
            print("ENGINE_PROJECTION_EVENTS", [(row.event_type, row.status, row.stream_id)
                for row in events])
        assert "aviator_projection.health" in caplog.text
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        await redis.aclose()
