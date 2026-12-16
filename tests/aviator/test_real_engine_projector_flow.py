import asyncio
import os
import time
import uuid
from decimal import Decimal
from urllib.parse import urlsplit

import pytest
import redis.asyncio as redis_async
from sqlalchemy import func, select

from app.models.aviator import AviatorBet
from app.models.aviator_redis import AviatorProjectionEvent, AviatorRedisRound
from app.models.user import User
from app.models.wallet import Wallet, WalletEntryType, WalletLedger
from app.services import aviator_engine, aviator_games, aviator_redis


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


def _bet_snapshot(factory, user_id, round_id):
    with factory() as db:
        rows = db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id,
            AviatorBet.round_id == round_id).order_by(AviatorBet.panel)).scalars().all()
        return [(row.id, row.status, row.amount, row.created_at) for row in rows]


def _wait_db_bet(factory, user_id, round_id, panel, status, timeout=8):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with factory() as db:
            bet = db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id,
                AviatorBet.round_id == round_id, AviatorBet.panel == panel)).scalars().first()
            if bet and bet.status == status:
                return bet.id
        time.sleep(.025)
    raise AssertionError(f"bet user={user_id} round={round_id} panel={panel} never reached {status}")


async def _wait_redis_state(redis, state, timeout=10):
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        current = await redis.hgetall(aviator_redis.ROUND_KEY)
        if current.get("state") == state:
            return current
        await asyncio.sleep(.025)
    raise AssertionError(f"engine never reached Redis state {state}")


@pytest.mark.asyncio
async def test_real_engine_projector_bet_cashout_queue_cancel_crash_and_restart(
        monkeypatch, caplog):
    """Run the actual Redis engine and stream projector with short real timings."""
    from conftest import TestSessionLocal

    factory = TestSessionLocal
    redis = redis_async.Redis.from_url(_test_redis_url(), decode_responses=True)
    user_id = _make_player(factory, "aveng" + uuid.uuid4().hex[:12])
    queued_user_id = _make_player(factory, "aveng" + uuid.uuid4().hex[:12])
    monkeypatch.setattr(aviator_games.ws_manager, "_redis", redis)
    monkeypatch.setattr(aviator_engine, "BETTING_SECONDS", .8)
    monkeypatch.setattr(aviator_engine, "CRASH_PAUSE_SECONDS", 1.0)
    monkeypatch.setattr(aviator_engine.aviator_fair, "generate_crash_point", lambda *_: 1.5)
    await redis.flushdb()

    async def no_broadcast(_event):
        return None

    worker = asyncio.create_task(aviator_engine.run_aviator(redis, no_broadcast))
    try:
        current = await _wait_redis_state(redis, "BETTING")
        round_id = int(current["round_id"])
        deadline = asyncio.get_running_loop().time() + 5
        while (await redis.get(aviator_redis.PROJECTION_HEALTH_KEY)) != "up":
            if asyncio.get_running_loop().time() >= deadline:
                raise AssertionError("projector did not publish healthy startup state")
            await asyncio.sleep(.025)
        for _ in range(100):
            with factory() as db:
                projected = db.get(AviatorRedisRound, round_id)
            if projected and projected.state == "BETTING":
                break
            await asyncio.sleep(.025)
        assert projected and projected.state == "BETTING"

        first_key = "engine-bet-" + uuid.uuid4().hex
        first = await aviator_games._route_player_money_action(user_id, {
            "t": "bet", "slot": 1, "amount": "100.00", "idempotency_key": first_key})
        assert first["ok"] and first["bet"]["status"] == "queued"
        first_bet_id = int(first["bet"]["id"])
        with factory() as db:
            debit_rows = db.execute(select(WalletLedger).where(
                WalletLedger.reference_id == str(first_bet_id),
                WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_DEBIT.value)).scalars().all()
        assert len(debit_rows) == 1
        await asyncio.to_thread(_wait_db_bet, factory, user_id, round_id, 1, "active")

        # A RUNNING bet queues for the next round and can be cancelled exactly once.
        running = await _wait_redis_state(redis, "RUNNING")
        second_round_id = int(running["round_id"])
        running_bet = await aviator_games._route_player_money_action(user_id, {
            "t": "bet", "slot": 2, "amount": "50.00",
            "idempotency_key": "engine-running-" + uuid.uuid4().hex})
        assert running_bet["ok"] and running_bet["bet"]["status"] == "queued"
        cancel = await aviator_games._route_player_money_action(queued_user_id, {
            "t": "bet", "slot": 1, "amount": "25.00",
            "idempotency_key": "engine-cancel-bet-" + uuid.uuid4().hex})
        assert cancel["ok"]
        cancelled = await aviator_games._route_player_money_action(queued_user_id, {
            "t": "cancel", "slot": 1,
            "idempotency_key": "engine-cancel-" + uuid.uuid4().hex})
        assert cancelled["ok"]
        cancelled_again = await aviator_games._route_player_money_action(queued_user_id, {
            "t": "cancel", "slot": 1,
            "idempotency_key": "engine-cancel-again-" + uuid.uuid4().hex})
        assert cancelled_again["ok"] is False

        # Restart the real worker with one active and one queued bet in Postgres.
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        worker = asyncio.create_task(aviator_engine.run_aviator(redis, no_broadcast))
        await asyncio.to_thread(_wait_db_bet, factory, user_id, round_id, 1, "active")
        await asyncio.to_thread(_wait_db_bet, factory, user_id, second_round_id + 1, 2, "queued")
        cash_key = "engine-cashout-" + uuid.uuid4().hex
        cashout = await aviator_games._route_player_money_action(user_id, {
            "t": "cashout", "slot": 1, "rid": round_id, "idempotency_key": cash_key})
        assert cashout["ok"] and cashout.get("cashout_multiplier")
        replay = await aviator_games._route_player_money_action(user_id, {
            "t": "cashout", "slot": 1, "rid": round_id, "idempotency_key": cash_key})
        assert replay["ok"] and replay["payout"] == cashout["payout"]

        await _wait_redis_state(redis, "CRASHED")
        # Let the RUNNING-queued bet activate and lose at crash.
        await asyncio.to_thread(_wait_db_bet, factory, user_id,
            second_round_id + 1, 2, "active")
        await _wait_redis_state(redis, "CRASHED", timeout=8)
        await asyncio.to_thread(_wait_db_bet, factory, user_id,
            second_round_id + 1, 2, "lost", timeout=10)
        # Find the next round whose active bet was lost and place another wager in
        # the post-crash gap; it must target the following round.
        with factory() as db:
            current_pg = db.execute(select(AviatorRedisRound).order_by(
                AviatorRedisRound.round_id.desc()).limit(1)).scalars().one()
        gap_bet = await aviator_games._route_player_money_action(user_id, {
            "t": "bet", "slot": 1, "amount": "40.00",
            "idempotency_key": "engine-gap-" + uuid.uuid4().hex})
        assert gap_bet["ok"] and gap_bet["bet"]["round_id"] > current_pg.round_id
        gap_round_id = int(gap_bet["bet"]["round_id"])
        await asyncio.to_thread(_wait_db_bet, factory, user_id, gap_round_id, 1, "active")
        await asyncio.to_thread(_wait_db_bet, factory, user_id, gap_round_id, 1, "lost", timeout=10)

        with factory() as db:
            all_bets = db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id)
                .order_by(AviatorBet.round_id, AviatorBet.panel)).scalars().all()
            payout_rows = db.execute(select(WalletLedger).where(
                WalletLedger.reference_type == "AVIATOR_BET",
                WalletLedger.reference_id == str(first_bet_id),
                WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_PAYOUT.value)).scalars().all()
            wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
            ledger_sum = db.execute(select(func.sum(WalletLedger.amount)).where(
                WalletLedger.wallet_id == wallet.id, WalletLedger.field == "cash_balance")).scalar_one()
            events = db.execute(select(AviatorProjectionEvent).order_by(
                AviatorProjectionEvent.stream_id)).scalars().all()
            assert wallet.cash_balance == ledger_sum
            assert len(payout_rows) == 1
            assert all(row.status in {"won", "lost", "cancelled"} for row in all_bets)
            assert events and all(row.status == "projected" for row in events)
            projected_types = [row.event_type for row in events]
            assert projected_types.index("round_open") < projected_types.index("round_start")
            assert projected_types.index("round_start") < projected_types.index("promote_round")
            assert projected_types.index("promote_round") < projected_types.index("crash")
            print("ENGINE_LIFECYCLE", [(row.id, row.round_id, row.status,
                row.created_at.isoformat()) for row in all_bets])
            print("ENGINE_LEDGER", [(row.entry_type, str(row.amount), row.reference_id)
                for row in db.execute(select(WalletLedger).where(
                    WalletLedger.user_id == user_id).order_by(WalletLedger.id)).scalars().all()])
            print("ENGINE_PROJECTION_EVENTS", [(row.event_type, row.status, row.stream_id)
                for row in events])
            print("ENGINE_WALLET_RECONCILIATION", str(wallet.cash_balance), str(ledger_sum))
        assert "aviator_projection.health" in caplog.text
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        await redis.aclose()
