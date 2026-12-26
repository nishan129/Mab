import math
import asyncio
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy import create_engine

from app.models.aviator import AviatorAction, AviatorBet, AviatorGameState, AviatorRound
from app.models.aviator_redis import AviatorRedisRound
from app.models.user import User
from app.models.wallet import Wallet, WalletEntryType, WalletLedger
from app.services import aviator_games
from app.services.aviator_rounds import BETTING_SAFETY_MARGIN_MS
from app.services.aviator_games import MIN_BET, MAX_BET, _crash_point, _money, _multiplier, _public_crash_point, _public_round_reveal, _state_msg
from app.init_seed import _seed_games


def test_round_result_and_state_are_server_generated():
    # The published crash distribution has a long, unbounded tail.
    assert all(_crash_point() >= 1.0 for _ in range(100))
    state = _state_msg()
    assert state["wagering_enabled"] is False  # no committed betting round
    assert state["event"] in {"round_waiting", "round_start", "round_crash"}


def test_crash_point_is_hidden_until_round_crashed():
    assert _public_crash_point(Decimal("2.50"), "FLYING") is None
    assert _public_crash_point(Decimal("2.50"), "WAITING") is None
    assert _public_crash_point(Decimal("2.50"), "CRASHED") == 2.5


def test_websocket_player_snapshot_hides_crash_and_seed_before_crash():
    snapshot = {"crash_point": 3.5, "server_seed": "private-seed"}
    assert _public_round_reveal("RUNNING", snapshot) == {"crash": None, "server_seed": None}
    assert _public_round_reveal("CRASHED", snapshot) == {"crash": 3.5, "server_seed": "private-seed"}


def test_partial_game_catalog_seed_is_idempotent_and_preserves_existing_row():
    engine = create_engine("sqlite:///:memory:")
    from app.models.game import Game
    Game.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    with factory() as session:
        existing = Game(id="wingo_30s", name="Existing local catalog row",
            provider="INTERNAL", category="LOTTERY", is_hot=False, rtp=98.0)
        session.add(existing)
        session.commit()
        assert _seed_games(session) == 6
        assert _seed_games(session) == 0
        assert session.query(Game).filter_by(id="wingo_30s").one().name == "Existing local catalog row"
        assert session.query(Game).count() == 7
    engine.dispose()


def test_bet_amount_is_server_bounded_and_rounded():
    assert _money("1") == Decimal("1.00") == MIN_BET
    assert _money("100.005") == Decimal("100.01")
    assert _money("5000") == MAX_BET
    for invalid in ("0.99", "5000.01", "NaN", "Infinity", "not-money"):
        with pytest.raises(ValueError):
            _money(invalid)


def test_bet_table_enforces_one_panel_per_user_per_round():
    indexes = {index.name: index for index in AviatorBet.__table__.indexes}
    unique = indexes["uq_aviator_bet_round_user_panel"]
    assert unique.unique
    assert [column.name for column in unique.columns] == ["round_id", "user_id", "panel"]


def test_stale_running_round_multiplier_does_not_overflow():
    assert math.isinf(_multiplier(10_000))
    assert _multiplier(10_000) >= 1000.0


def test_server_has_no_queued_bet_targeting_path():
    assert not hasattr(aviator_games, "_bet_round_target")


def test_aviator_action_and_hot_path_indexes_are_declared():
    bet_indexes = {index.name for index in AviatorBet.__table__.indexes}
    assert {"ix_aviator_bets_user_round", "ix_aviator_bets_status", "ix_aviator_bets_round_status"} <= bet_indexes
    action_constraints = {constraint.name for constraint in AviatorAction.__table__.constraints}
    assert "uq_aviator_action_user_key" in action_constraints
    bet_status_check = next(check for check in AviatorBet.__table__.constraints
                            if check.name == "ck_aviator_bet_status")
    assert "queued" in str(bet_status_check.sqltext)


@pytest.fixture
def aviator_action_db(monkeypatch):
    if not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("A dedicated PostgreSQL TEST_DATABASE_URL is required for Aviator transaction tests")
    from conftest import test_engine
    if test_engine.dialect.name != "postgresql":
        pytest.skip("Aviator action transactions require PostgreSQL row-lock semantics")

    factory = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)
    monkeypatch.setattr(aviator_games, "SessionLocal", factory)
    monkeypatch.setattr(aviator_games, "_check_rate_limit", lambda *_args: None)
    user_id = None
    # aviator_game_state.round_id is PostgreSQL INTEGER (signed 32-bit).
    rid = 1 + (uuid.uuid4().int % 2_000_000_000)
    now = datetime.utcnow()
    with factory() as db:
        user = User(mobile=f"avt{uuid.uuid4().hex[:17]}", nickname="Aviator Test",
                    role="PLAYER", status="ACTIVE", age_verified=True, state="Maharashtra")
        db.add(user)
        db.flush()
        user_id = user.id
        db.add(Wallet(user_id=user_id, cash_balance=Decimal("10000.00")))
        db.add(AviatorRound(id=rid, crash_multiplier=Decimal("100.00"), state="WAITING",
            server_seed="test-seed", server_seed_hash="a" * 64, client_seed="test", nonce=rid,
            started_at=None, crashed_at=None, created_at=now))
        db.add(AviatorRedisRound(round_id=rid, server_seed_hash="a" * 64,
            client_seed="test", nonce=rid, crash_point=Decimal("100.00"),
            state="BETTING", betting_ends_at_ms=int(time.time() * 1000) + 30_000))
        db.add(AviatorGameState(id=1, round_id=rid, phase="WAITING", crash=Decimal("100.00"),
            phase_started_at=now, phase_ends_at=now + timedelta(seconds=30), flight_started_at=None,
            bot_bets=[], updated_at=now))
        db.commit()
    yield factory, user_id, rid
    with factory() as db:
        db.query(AviatorAction).filter(AviatorAction.user_id == user_id).delete(synchronize_session=False)
        db.query(AviatorBet).filter(AviatorBet.user_id == user_id).delete(synchronize_session=False)
        db.query(WalletLedger).filter(WalletLedger.user_id == user_id).delete(synchronize_session=False)
        db.query(Wallet).filter(Wallet.user_id == user_id).delete(synchronize_session=False)
        db.query(AviatorGameState).filter(AviatorGameState.id == 1).delete(synchronize_session=False)
        db.query(AviatorRedisRound).filter(AviatorRedisRound.round_id == rid).delete(synchronize_session=False)
        db.query(AviatorRound).filter(AviatorRound.id.in_([rid, rid + 1])).delete(synchronize_session=False)
        db.query(User).filter(User.id == user_id).delete(synchronize_session=False)
        db.commit()


def _key():
    return uuid.uuid4().hex + uuid.uuid4().hex[:16]


@pytest.mark.asyncio
@pytest.mark.parametrize("state,kind,phase,seq,remaining,enabled", [
    ("BETTING", "betting", "waiting", 1, 10000, True),
    ("BETTING", "betting", "waiting", 1, 0, False),
    ("BETTING", "betting", "waiting", 1, 50, False),
    ("RUNNING", "start", "flying", 2, 10000, False),
    ("CRASHED", "crash", "crashed", 3, 10000, False),
])
async def test_broadcast_and_snapshot_match_locked_betting_gate(
        aviator_action_db, monkeypatch, state, kind, phase, seq, remaining, enabled):
    factory, user_id, rid = aviator_action_db
    now = int(time.time() * 1000)
    with factory.begin() as db:
        row = db.get(AviatorRedisRound, rid)
        row.state = state
        row.betting_ends_at_ms = now + remaining if remaining else 0
        row.started_at_ms = now if state != "BETTING" else None
        row.crashed_at_ms = now if state == "CRASHED" else None
    messages = []
    async def capture(message):
        messages.append(message)
    monkeypatch.setattr(aviator_games, "_broadcast", capture)
    # Even a delayed Redis notification with a future deadline cannot reopen betting.
    await aviator_games._aviator_fanout_event({"t": kind, "rid": rid, "ends": now + 30000, "ts": now})
    snapshot = aviator_games._postgres_personal_state(user_id)
    display = next(m for m in messages if m["t"] == "state")
    assert display["wagering_enabled"] is snapshot["wagering_enabled"] is enabled
    assert display["ends_ts"] == snapshot["ends_ts"]
    for message in [*messages, snapshot, aviator_games._me_msg(user_id), aviator_games._bets_msg()]:
        assert (message["rid"], message["phase_seq"]) == (rid, seq)
        assert message["phase"] == phase
    assert aviator_games._postgres_personal_state(-1)["wagering_enabled"] is False
    assert display["betting_closes_at_ms"] == (
        now + remaining - BETTING_SAFETY_MARGIN_MS if state == "BETTING" and remaining else 0)
    result = aviator_games._act(user_id, {"t": "bet", "round_id": rid, "slot": 1, "amount": "100",
        "idempotency_key": _key()})
    assert result["ok"] is enabled
    with factory() as db:
        assert db.query(WalletLedger).filter_by(user_id=user_id).count() == int(enabled)


@pytest.mark.asyncio
async def test_missing_round_and_late_betting_event_cannot_open_the_display(monkeypatch):
    messages = []
    async def capture(message):
        messages.append(message)
    monkeypatch.setattr(aviator_games, "_broadcast", capture)
    await aviator_games._aviator_fanout_event({"t": "betting", "rid": 11, "ends": int(time.time()*1000) + 8000})
    assert not any(message.get("wagering_enabled") for message in messages)


def _seed_main_active_bet(factory, user_id, rid, *, panel=1, crash=Decimal("10.00"),
        started_at=None, status="active", auto_cashout=None):
    now = datetime.utcnow()
    started_at = started_at or now - timedelta(seconds=1)
    with factory() as db:
        state = db.get(AviatorGameState, 1)
        state.phase, state.crash, state.flight_started_at = "FLYING", crash, started_at
        round_row = db.get(AviatorRound, rid)
        round_row.state, round_row.crash_multiplier, round_row.started_at = "FLYING", crash, started_at
        projection = db.get(AviatorRedisRound, rid)
        projection.state = "RUNNING"
        projection.started_at_ms = int(time.time() * 1000) - 1000
        projection.crash_point = crash
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        wallet.cash_balance = Decimal("9900.00")
        bet = AviatorBet(user_id=user_id, round_id=rid, panel=panel, amount=Decimal("100.00"),
            auto_cashout=auto_cashout, payout=Decimal("0.00"), auto_bet=False, status=status,
            wallet_mode="main", redis_registration_state="registered", created_at=now)
        db.add(bet)
        db.flush()
        db.add(WalletLedger(user_id=user_id, wallet_id=wallet.id,
            transaction_id=f"test-debit-{bet.id}", field="cash_balance",
            entry_type=WalletEntryType.AVIATOR_BET_DEBIT.value, amount=Decimal("-100.00"),
            balance_before=Decimal("10000.00"), balance_after=Decimal("9900.00"),
            reference_type="AVIATOR_BET", reference_id=str(bet.id),
            idempotency_key=f"test-debit-{bet.id}"))
        db.commit()
        return bet.id


def _assert_cash_wallet_ledger_balanced(db, user_id):
    wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
    rows = db.execute(select(WalletLedger).where(WalletLedger.wallet_id == wallet.id,
        WalletLedger.field == "cash_balance").order_by(WalletLedger.id)).scalars().all()
    if rows:
        expected = Decimal(rows[0].balance_before) + sum(
            (Decimal(row.amount) for row in rows), Decimal("0.00"))
        assert Decimal(wallet.cash_balance) == expected


def test_bet_in_betting_window_is_active_immediately(aviator_action_db):
    factory, user_id, rid = aviator_action_db
    result = aviator_games._act(user_id, {"t": "bet", "round_id": rid, "slot": 1, "amount": "100",
        "idempotency_key": _key()})
    assert result["ok"] and result["round_id"] == rid
    assert result["bet"]["status"] == "active"
    with factory() as db:
        bet = db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id)).scalars().one()
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        debit = db.execute(select(WalletLedger).where(WalletLedger.user_id == user_id,
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_DEBIT.value)).scalars().all()
        assert bet.status == "active" and bet.round_id == rid
        assert wallet.cash_balance == Decimal("9900.00") and len(debit) == 1


def test_flight_bet_is_rejected_without_debit_or_bet_row(aviator_action_db):
    factory, user_id, rid = aviator_action_db
    with factory.begin() as db:
        row = db.get(AviatorRedisRound, rid)
        row.state = "RUNNING"
        row.started_at_ms = int(time.time() * 1000)
    result = aviator_games._act(user_id, {"t": "bet", "round_id": rid, "slot": 1, "amount": "100",
        "idempotency_key": _key()})
    assert result["ok"] is False and result["reason_code"] == "BETTING_CLOSED"
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        assert wallet.cash_balance == Decimal("10000.00")
        assert db.query(AviatorBet).filter_by(user_id=user_id).count() == 0
        assert db.query(WalletLedger).filter_by(user_id=user_id).count() == 0


def test_cancel_before_deadline_refunds_once_and_after_takeoff_is_rejected(aviator_action_db):
    factory, user_id, rid = aviator_action_db
    bet = aviator_games._act(user_id, {"t": "bet", "round_id": rid, "slot": 1, "amount": "100",
        "idempotency_key": _key()})
    cancel_key = _key()
    request = {"t": "cancel", "round_id": rid, "slot": 1, "idempotency_key": cancel_key}
    first = aviator_games._act(user_id, request)
    replay = aviator_games._act(user_id, request)
    assert first["ok"] and first == replay and first["refunded"] == 100.0
    with factory.begin() as db:
        row = db.get(AviatorRedisRound, rid)
        row.state, row.started_at_ms = "RUNNING", int(time.time() * 1000)
    late = aviator_games._act(user_id, {"t": "cancel", "round_id": rid, "slot": 1, "idempotency_key": _key()})
    assert late["ok"] is False and late["reason_code"] == "BETTING_CLOSED"
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        refunds = db.query(WalletLedger).filter_by(user_id=user_id,
            entry_type=WalletEntryType.AVIATOR_BET_REFUND.value).all()
        row = db.get(AviatorBet, bet["bet"]["id"])
        assert wallet.cash_balance == Decimal("10000.00")
        assert row.status == "cancelled" and len(refunds) == 1


def test_cancel_and_engine_takeoff_race_never_refunds_after_deadline(aviator_action_db):
    factory, user_id, rid = aviator_action_db
    from app.models.aviator_redis import AviatorEngineEpoch
    with factory() as db:
        engine_epoch = db.get(AviatorEngineEpoch, 1).epoch
    bet = aviator_games._act(user_id, {"t": "bet", "round_id": rid, "slot": 1, "amount": "100",
        "idempotency_key": _key()})
    with factory.begin() as db:
        row = db.get(AviatorRedisRound, rid)
        row.betting_ends_at_ms = int(time.time() * 1000) + 100
    barrier = threading.Barrier(2)

    def start_flight():
        barrier.wait()
        time.sleep(0.2)
        return aviator_games.aviator_persistence.start_round_if_due(rid, engine_epoch)

    def cancel_bet():
        barrier.wait()
        time.sleep(0.2)
        return aviator_games._act(user_id, {"t": "cancel", "round_id": rid, "slot": 1, "idempotency_key": _key()})

    with ThreadPoolExecutor(max_workers=2) as pool:
        start_future = pool.submit(start_flight)
        cancel_future = pool.submit(cancel_bet)
        started = start_future.result()
        cancelled = cancel_future.result()
    assert started["ok"] is True
    assert cancelled["ok"] is False and cancelled["reason_code"] == "BETTING_CLOSED"
    with factory() as db:
        row = db.get(AviatorRedisRound, rid)
        saved_bet = db.get(AviatorBet, bet["bet"]["id"])
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        refunds = db.query(WalletLedger).filter_by(user_id=user_id,
            entry_type=WalletEntryType.AVIATOR_BET_REFUND.value).count()
        assert row.state == "RUNNING" and saved_bet.status == "active"
        assert wallet.cash_balance == Decimal("9900.00") and refunds == 0

def test_parallel_duplicate_bets_return_same_idempotent_result(aviator_action_db):
    _factory, user_id, rid = aviator_action_db
    request = {"t": "bet", "round_id": rid, "slot": 1, "amount": "100", "idempotency_key": _key()}
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: aviator_games._act(user_id, request), range(8)))
    assert all(result == results[0] and result["ok"] for result in results)
    with _factory() as db:
        bets = db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id)).scalars().all()
        debits = db.execute(select(WalletLedger).where(WalletLedger.user_id == user_id,
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_DEBIT.value)).scalars().all()
        assert len(bets) == len(debits) == 1


def test_cashout_pays_once_and_rejects_after_crash(aviator_action_db):
    factory, user_id, rid = aviator_action_db
    now = datetime.utcnow()
    with factory() as db:
        state = db.get(AviatorGameState, 1)
        state.phase, state.flight_started_at = "FLYING", now - timedelta(seconds=1)
        round_row = db.get(AviatorRound, rid)
        round_row.state, round_row.started_at = "FLYING", now - timedelta(seconds=1)
        projection = db.get(AviatorRedisRound, rid)
        projection.state = "RUNNING"
        projection.started_at_ms = int(time.time() * 1000) - 1000
        projection.crash_point = Decimal("100.00")
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        wallet.cash_balance = Decimal("9900.00")
        db.add(AviatorBet(user_id=user_id, round_id=rid, panel=1, amount=Decimal("100.00"),
            payout=Decimal("0.00"), auto_bet=False, status="active", wallet_mode="main", created_at=now))
        db.commit()
    paid = aviator_games._main_cashout_transaction(user_id,
        {"t": "cashout", "slot": 1, "rid": rid, "idempotency_key": _key()})
    assert paid["ok"] and paid["payout"] > 100
    second = aviator_games._main_cashout_transaction(user_id,
        {"t": "cashout", "slot": 1, "rid": rid, "idempotency_key": _key()})
    assert not second["ok"]
    with factory() as db:
        payouts = db.execute(select(WalletLedger).where(WalletLedger.user_id == user_id,
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_PAYOUT.value)).scalars().all()
        assert len(payouts) == 1
        state = db.get(AviatorGameState, 1)
        state.phase = "CRASHED"
        db.get(AviatorRedisRound, rid).state = "CRASHED"
        round_row = db.get(AviatorRound, rid)
        round_row.state = "CRASHED"
        db.commit()
        db.add(AviatorBet(user_id=user_id, round_id=rid, panel=2, amount=Decimal("100.00"),
            payout=Decimal("0.00"), auto_bet=False, status="active", wallet_mode="main", created_at=now))
        db.commit()
    late = aviator_games._main_cashout_transaction(user_id,
        {"t": "cashout", "slot": 2, "rid": rid, "idempotency_key": _key()})
    assert not late["ok"] and "crashed" in late["error"].lower()


def test_main_cashout_uses_server_multiplier_and_credits_once_for_both_retries(aviator_action_db, monkeypatch):
    factory, user_id, rid = aviator_action_db
    bet_id = _seed_main_active_bet(factory, user_id, rid)
    monkeypatch.setattr(aviator_games, "_multiplier", lambda _elapsed: 1.75)
    key = _key()
    request = {"t": "cashout", "slot": 1, "rid": rid, "idempotency_key": key,
        "multiplier": 99_999}
    first = aviator_games._main_cashout_transaction(user_id, request)
    replay = aviator_games._main_cashout_transaction(user_id, request)
    other_key = aviator_games._main_cashout_transaction(user_id, {**request, "idempotency_key": _key()})
    assert first["ok"] and first["payout"] == 175.0 and first["cashout_multiplier"] == 1.75
    assert replay == first
    assert other_key["ok"] is False and "already been cashed out" in other_key["error"]
    with factory() as db:
        bet = db.get(AviatorBet, bet_id)
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        payouts = db.execute(select(WalletLedger).where(WalletLedger.reference_id == str(bet_id),
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_PAYOUT.value)).scalars().all()
        assert bet.status == "won" and wallet.cash_balance == Decimal("10075.00")
        assert len(payouts) == 1 and payouts[0].amount == Decimal("175.00")
        _assert_cash_wallet_ledger_balanced(db, user_id)


@pytest.mark.parametrize("phase,elapsed_multiplier", [
    ("FLYING", 10.5), ("FLYING", 9.999), ("CRASHED", 1.5)])
def test_main_cashout_rejects_at_crash_boundary_without_credit(aviator_action_db, monkeypatch,
        phase, elapsed_multiplier):
    factory, user_id, rid = aviator_action_db
    bet_id = _seed_main_active_bet(factory, user_id, rid, crash=Decimal("10.00"))
    monkeypatch.setattr(aviator_games, "_multiplier", lambda _elapsed: elapsed_multiplier)
    if phase == "CRASHED":
        with factory() as db:
            db.get(AviatorGameState, 1).phase = "CRASHED"
            db.get(AviatorRedisRound, rid).state = "CRASHED"
            db.commit()
    result = aviator_games._main_cashout_transaction(user_id,
        {"t": "cashout", "slot": 1, "rid": rid, "idempotency_key": _key()})
    assert not result["ok"]
    with factory() as db:
        bet = db.get(AviatorBet, bet_id)
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        payouts = db.execute(select(WalletLedger).where(WalletLedger.reference_id == str(bet_id),
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_PAYOUT.value)).scalars().all()
        assert bet.status == "active" and wallet.cash_balance == Decimal("9900.00") and not payouts


def test_main_cashout_after_crash_returns_specific_reason_without_credit(aviator_action_db):
    factory, user_id, rid = aviator_action_db
    bet_id = _seed_main_active_bet(factory, user_id, rid, crash=Decimal("2.00"))
    with factory.begin() as db:
        row = db.get(AviatorRedisRound, rid)
        row.state = "CRASHED"
        bet = db.get(AviatorBet, bet_id)
        bet.status = "lost"
    result = aviator_games._main_cashout_transaction(user_id,
        {"t": "cashout", "slot": 1, "rid": rid, "idempotency_key": _key()})
    assert result["ok"] is False and result["reason_code"] == "ROUND_CRASHED"
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        assert wallet.cash_balance == Decimal("9900.00")
        assert db.execute(select(WalletLedger.id).where(
            WalletLedger.reference_id == str(bet_id),
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_PAYOUT.value)).first() is None


def test_main_auto_cashout_uses_cashout_settlement_and_skips_crash_boundary(aviator_action_db, monkeypatch):
    factory, user_id, rid = aviator_action_db
    bet_id = _seed_main_active_bet(factory, user_id, rid, crash=Decimal("10.00"), auto_cashout=Decimal("1.50"))
    monkeypatch.setattr(aviator_games, "_multiplier", lambda _elapsed: 1.50)
    now = datetime.utcnow()
    aviator_games._advance_round(now)
    with factory() as db:
        bet = db.get(AviatorBet, bet_id)
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        payouts = db.execute(select(WalletLedger).where(WalletLedger.reference_id == str(bet_id),
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_PAYOUT.value)).scalars().all()
        assert bet.status == "won" and bet.cashout_multiplier == Decimal("1.50")
        assert wallet.cash_balance == Decimal("10050.00") and len(payouts) == 1


def test_main_auto_cashout_is_not_triggered_at_or_after_crash(aviator_action_db, monkeypatch):
    factory, user_id, rid = aviator_action_db
    bet_id = _seed_main_active_bet(factory, user_id, rid, crash=Decimal("1.50"), auto_cashout=Decimal("1.50"))
    monkeypatch.setattr(aviator_games, "_multiplier", lambda _elapsed: 1.50)
    aviator_games._advance_round(datetime.utcnow())
    with factory() as db:
        bet = db.get(AviatorBet, bet_id)
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        payouts = db.execute(select(WalletLedger).where(WalletLedger.reference_id == str(bet_id),
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_PAYOUT.value)).scalars().all()
        assert bet.status == "lost" and wallet.cash_balance == Decimal("9900.00") and not payouts


@pytest.mark.parametrize("workers", [2, 10])
def test_parallel_main_cashouts_write_one_payout(aviator_action_db, monkeypatch, workers):
    factory, user_id, rid = aviator_action_db
    bet_id = _seed_main_active_bet(factory, user_id, rid)
    monkeypatch.setattr(aviator_games, "_multiplier", lambda _elapsed: 1.5)
    locked_bet_selects = []
    def observe_bet_lock(_conn, _cursor, statement, _params, _context, _many):
        if "aviator_bets" in statement.lower() and "FOR UPDATE" in statement.upper():
            locked_bet_selects.append(statement)
    engine = factory.kw["bind"]
    event.listen(engine, "before_cursor_execute", observe_bet_lock)
    def cashout(_):
        return aviator_games._main_cashout_transaction(user_id,
            {"t": "cashout", "slot": 1, "rid": rid, "idempotency_key": _key()})
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(cashout, range(workers)))
    finally:
        event.remove(engine, "before_cursor_execute", observe_bet_lock)
    assert locked_bet_selects, "cashout path must lock the bet before paying"
    assert sum(bool(result.get("ok")) for result in results) == 1
    with factory() as db:
        payouts = db.execute(select(WalletLedger).where(WalletLedger.reference_id == str(bet_id),
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_PAYOUT.value)).scalars().all()
        assert len(payouts) == 1
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        assert wallet.cash_balance == Decimal("10050.00")
        _assert_cash_wallet_ledger_balanced(db, user_id)


def test_main_cashout_racing_crash_settlement_has_one_terminal_outcome(aviator_action_db, monkeypatch):
    factory, user_id, rid = aviator_action_db
    bet_id = _seed_main_active_bet(factory, user_id, rid, crash=Decimal("2.00"),
        started_at=datetime.utcnow() - timedelta(seconds=10))
    monkeypatch.setattr(aviator_games, "_multiplier", lambda _elapsed: 2.5)
    def settle():
        return aviator_games._advance_round(datetime.utcnow())
    def cashout():
        return aviator_games._main_cashout_transaction(user_id,
            {"t": "cashout", "slot": 1, "rid": rid, "idempotency_key": _key()})
    with ThreadPoolExecutor(max_workers=2) as pool:
        crash_future = pool.submit(settle)
        cash_future = pool.submit(cashout)
        crash_future.result()
        cash_future.result()
    with factory() as db:
        bet = db.get(AviatorBet, bet_id)
        payouts = db.execute(select(WalletLedger).where(WalletLedger.reference_id == str(bet_id),
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_PAYOUT.value)).scalars().all()
        assert bet.status in {"lost", "won"}
        assert len(payouts) == (1 if bet.status == "won" else 0)


def test_crash_settlement_is_idempotent_and_preserves_won_and_queued_bets(aviator_action_db, monkeypatch):
    factory, user_id, rid = aviator_action_db
    active_id = _seed_main_active_bet(factory, user_id, rid, panel=2, crash=Decimal("2.00"),
        started_at=datetime.utcnow() - timedelta(seconds=10))
    queued_id = None
    with factory() as db:
        now = datetime.utcnow()
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        db.add(AviatorBet(user_id=user_id, round_id=rid, panel=1, amount=Decimal("100.00"),
            payout=Decimal("100.00"), auto_bet=False, status="won", wallet_mode="main", created_at=now))
        queued = AviatorBet(user_id=user_id, round_id=rid + 1, panel=1, amount=Decimal("100.00"),
            payout=Decimal("0.00"), auto_bet=False, status="queued", wallet_mode="main", created_at=now)
        db.add(queued)
        wallet.cash_balance = Decimal("9900.00")
        db.add_all([
            WalletLedger(user_id=user_id, wallet_id=wallet.id, transaction_id="test-queued-debit",
                field="cash_balance", entry_type=WalletEntryType.AVIATOR_BET_DEBIT.value,
                amount=Decimal("-100.00"), balance_before=Decimal("9900.00"),
                balance_after=Decimal("9800.00"), reference_type="AVIATOR_BET",
                reference_id="queued-test", idempotency_key="queued-test-debit"),
            WalletLedger(user_id=user_id, wallet_id=wallet.id, transaction_id="test-won-payout",
                field="cash_balance", entry_type=WalletEntryType.AVIATOR_BET_PAYOUT.value,
                amount=Decimal("100.00"), balance_before=Decimal("9800.00"),
                balance_after=Decimal("9900.00"), reference_type="AVIATOR_BET",
                reference_id="won-test", idempotency_key="won-test-payout"),
        ])
        db.commit()
        queued_id = queued.id
    monkeypatch.setattr(aviator_games, "_multiplier", lambda _elapsed: 2.0)
    now = datetime.utcnow()
    first = aviator_games._advance_round(now)
    second = aviator_games._advance_round(now + timedelta(seconds=1))
    with factory() as db:
        active = db.get(AviatorBet, active_id)
        queued = db.get(AviatorBet, queued_id)
        won = db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id,
            AviatorBet.round_id == rid, AviatorBet.panel == 1)).scalars().one()
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        payouts = db.execute(select(WalletLedger).where(WalletLedger.user_id == user_id,
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_PAYOUT.value)).scalars().all()
        assert active.status == "lost" and won.status == "won" and queued.status == "queued"
        assert wallet.cash_balance == Decimal("9900.00")
        assert len(payouts) == 1 and payouts[0].reference_id == "won-test"
        _assert_cash_wallet_ledger_balanced(db, user_id)
        assert first[1] is True and second[1] is False


def test_redis_down_does_not_block_database_bet(aviator_action_db, monkeypatch):
    class RedisDown:
        async def get(self, _key):
            raise ConnectionError("redis unavailable")
    monkeypatch.setattr(aviator_games.ws_manager, "_redis", RedisDown())
    assert asyncio.run(aviator_games._read_cached_round_state()) is None
    _factory, user_id, rid = aviator_action_db
    result = aviator_games._act(user_id, {"t": "bet", "round_id": rid, "slot": 1, "amount": "100",
        "idempotency_key": _key()}, state_hint=None)
    assert result["ok"] and result["round_id"] == rid
    assert result["bet"]["status"] == "active"
