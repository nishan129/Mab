import math
import asyncio
import os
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
from app.models.user import User
from app.models.wallet import Wallet, WalletEntryType, WalletLedger
from app.services import aviator_games
from app.services.aviator_games import MIN_BET, MAX_BET, _bet_round_target, _crash_point, _money, _multiplier, _public_crash_point, _public_round_reveal, _state_msg
from app.init_seed import _seed_games


def test_round_result_and_state_are_server_generated():
    # The published crash distribution has a long, unbounded tail.
    assert all(_crash_point() >= 1.0 for _ in range(100))
    state = _state_msg()
    assert state["wagering_enabled"] is True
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


def test_waiting_and_flight_bets_queue_for_next_round():
    now = datetime.utcnow()
    current, current_status = _bet_round_target("WAITING", 42, now + timedelta(seconds=2), now)
    queued, queued_status = _bet_round_target("FLYING", 42, now, now)
    crashed, crashed_status = _bet_round_target("CRASHED", 42, now, now)
    assert (current, current_status) == (43, "queued")
    assert (queued, queued_status) == (43, "queued")
    assert (crashed, crashed_status) == (43, "queued")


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
        db.query(AviatorRound).filter(AviatorRound.id.in_([rid, rid + 1])).delete(synchronize_session=False)
        db.query(User).filter(User.id == user_id).delete(synchronize_session=False)
        db.commit()


def _key():
    return uuid.uuid4().hex + uuid.uuid4().hex[:16]


def _seed_main_active_bet(factory, user_id, rid, *, panel=1, crash=Decimal("10.00"),
        started_at=None, status="active", auto_cashout=None):
    now = datetime.utcnow()
    started_at = started_at or now - timedelta(seconds=1)
    with factory() as db:
        state = db.get(AviatorGameState, 1)
        state.phase, state.crash, state.flight_started_at = "FLYING", crash, started_at
        round_row = db.get(AviatorRound, rid)
        round_row.state, round_row.crash_multiplier, round_row.started_at = "FLYING", crash, started_at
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


def test_waiting_bet_queues_for_next_round(aviator_action_db):
    _factory, user_id, rid = aviator_action_db
    result = aviator_games._act(user_id, {"t": "bet", "slot": 1, "amount": "100",
        "idempotency_key": _key()})
    assert result["ok"] and result["round_id"] == rid + 1
    assert result["bet"]["status"] == "queued"


def test_flight_bet_queues_and_promotes_without_second_debit(aviator_action_db):
    factory, user_id, rid = aviator_action_db
    with factory() as db:
        state = db.get(AviatorGameState, 1)
        state.phase = "FLYING"
        state.flight_started_at = datetime.utcnow()
        db.commit()
    result = aviator_games._act(user_id, {"t": "bet", "slot": 1, "amount": "100",
        "idempotency_key": _key()})
    assert result["ok"] and result["round_id"] == rid + 1
    assert result["bet"]["status"] == "queued"
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        assert wallet.cash_balance == Decimal("9900.00")
        state = db.get(AviatorGameState, 1)
        state.round_id = rid + 1
        state.phase = "WAITING"
        state.phase_ends_at = datetime.utcnow() + timedelta(seconds=30)
        db.add(AviatorRound(id=rid + 1, crash_multiplier=Decimal("100.00"), state="WAITING",
            server_seed="next-seed", server_seed_hash="b" * 64, client_seed="test", nonce=rid + 1,
            started_at=None, crashed_at=None, created_at=datetime.utcnow()))
        db.flush()
        aviator_games._start_flight(db, state, datetime.utcnow())
        db.commit()
        bet = db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id)).scalars().one()
        assert bet.status == "active"
        assert db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one().cash_balance == Decimal("9900.00")


def test_cancel_queued_refunds_once_and_loses_to_round_start(aviator_action_db):
    factory, user_id, rid = aviator_action_db
    with factory() as db:
        state = db.get(AviatorGameState, 1)
        state.phase = "FLYING"
        state.flight_started_at = datetime.utcnow()
        db.commit()
    bet = aviator_games._act(user_id, {"t": "bet", "slot": 1, "amount": "100", "idempotency_key": _key()})
    cancel_key = _key()
    cancelled = aviator_games._act(user_id, {"t": "cancel", "slot": 1, "idempotency_key": cancel_key})
    assert cancelled["ok"] and cancelled["refunded"] == 100.0
    assert aviator_games._act(user_id, {"t": "cancel", "slot": 1, "idempotency_key": cancel_key}) == cancelled
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        refunds = db.execute(select(WalletLedger).where(WalletLedger.user_id == user_id,
            WalletLedger.entry_type == "BET_REFUND")).scalars().all()
        assert wallet.cash_balance == Decimal("10000.00") and len(refunds) == 1
        queued = db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id)).scalars().one()
        queued.status = "active"
        db.commit()
    rejected = aviator_games._act(user_id, {"t": "cancel", "slot": 1, "idempotency_key": _key()})
    assert not rejected["ok"] and "Too late" in rejected["error"]


def test_cancel_and_round_start_race_has_one_consistent_outcome(aviator_action_db):
    factory, user_id, rid = aviator_action_db
    with factory() as db:
        state = db.get(AviatorGameState, 1)
        state.phase = "FLYING"
        state.flight_started_at = datetime.utcnow()
        db.commit()
    queued = aviator_games._act(user_id, {"t": "bet", "slot": 1, "amount": "100",
        "idempotency_key": _key()})

    def start_next_round():
        with factory() as db:
            state = db.execute(select(AviatorGameState).where(AviatorGameState.id == 1)
                .with_for_update()).scalars().one()
            next_id = rid + 1
            state.round_id = next_id
            state.phase = "WAITING"
            state.phase_ends_at = datetime.utcnow() + timedelta(seconds=30)
            db.add(AviatorRound(id=next_id, crash_multiplier=Decimal("100.00"), state="WAITING",
                server_seed="race-seed", server_seed_hash="c" * 64, client_seed="test", nonce=next_id,
                started_at=None, crashed_at=None, created_at=datetime.utcnow()))
            db.flush()
            aviator_games._start_flight(db, state, datetime.utcnow())
            db.commit()

    with ThreadPoolExecutor(max_workers=2) as pool:
        cancel_future = pool.submit(aviator_games._act, user_id,
            {"t": "cancel", "slot": 1, "idempotency_key": _key()})
        start_future = pool.submit(start_next_round)
        cancelled = cancel_future.result()
        start_future.result()
    with factory() as db:
        bet = db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id)).scalars().one()
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        refunds = db.execute(select(WalletLedger).where(WalletLedger.user_id == user_id,
            WalletLedger.entry_type == "BET_REFUND")).scalars().all()
        if cancelled["ok"]:
            assert bet.status == "cancelled" and wallet.cash_balance == Decimal("10000.00")
            assert len(refunds) == 1
        else:
            assert "Too late" in cancelled["error"]
            assert bet.status == "active" and wallet.cash_balance == Decimal("9900.00")
            assert len(refunds) == 0


def test_parallel_duplicate_bets_return_same_idempotent_result(aviator_action_db):
    _factory, user_id, _rid = aviator_action_db
    request = {"t": "bet", "slot": 1, "amount": "100", "idempotency_key": _key()}
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: aviator_games._act(user_id, request), range(8)))
    assert all(result == results[0] and result["ok"] for result in results)
    with _factory() as db:
        bets = db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id)).scalars().all()
        debits = db.execute(select(WalletLedger).where(WalletLedger.user_id == user_id,
            WalletLedger.entry_type == "BET_DEBIT")).scalars().all()
        assert len(bets) == len(debits) == 1


def test_cashout_pays_once_and_rejects_after_crash(aviator_action_db):
    factory, user_id, rid = aviator_action_db
    now = datetime.utcnow()
    with factory() as db:
        state = db.get(AviatorGameState, 1)
        state.phase, state.flight_started_at = "FLYING", now - timedelta(seconds=1)
        round_row = db.get(AviatorRound, rid)
        round_row.state, round_row.started_at = "FLYING", now - timedelta(seconds=1)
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


def test_redis_down_uses_database_round_state(aviator_action_db, monkeypatch):
    class RedisDown:
        async def get(self, _key):
            raise ConnectionError("redis unavailable")
    monkeypatch.setattr(aviator_games.ws_manager, "_redis", RedisDown())
    assert asyncio.run(aviator_games._read_cached_round_state()) is None
    _factory, user_id, rid = aviator_action_db
    result = aviator_games._act(user_id, {"t": "bet", "slot": 1, "amount": "100",
        "idempotency_key": _key()}, state_hint=None)
    assert result["ok"] and result["round_id"] == rid + 1
    assert result["bet"]["status"] == "queued"
