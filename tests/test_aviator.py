import math
import asyncio
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from sqlalchemy import create_engine

from app.models.aviator import AviatorAction, AviatorBet, AviatorGameState, AviatorRound
from app.models.user import User
from app.models.wallet import Wallet, WalletLedger
from app.services import aviator_games
from app.services.aviator_games import MIN_BET, MAX_BET, _bet_round_target, _crash_point, _money, _multiplier, _public_crash_point, _state_msg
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
    rid = int(time.time()) * 100 + (uuid.uuid4().int % 90)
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


def test_waiting_bet_is_direct_and_has_no_queued_status(aviator_action_db):
    _factory, user_id, rid = aviator_action_db
    result = aviator_games._act(user_id, {"t": "bet", "slot": 1, "amount": "100",
        "idempotency_key": _key()})
    assert result["ok"] and result["round_id"] == rid
    assert result["bet"]["status"] == "pending"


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
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        wallet.cash_balance = Decimal("9900.00")
        db.add(AviatorBet(user_id=user_id, round_id=rid, panel=1, amount=Decimal("100.00"),
            payout=Decimal("0.00"), auto_bet=False, status="active", created_at=now))
        db.commit()
    paid = aviator_games._act(user_id, {"t": "cashout", "slot": 1, "idempotency_key": _key()})
    assert paid["ok"] and paid["payout"] > 100
    second = aviator_games._act(user_id, {"t": "cashout", "slot": 1, "idempotency_key": _key()})
    assert not second["ok"]
    with factory() as db:
        payouts = db.execute(select(WalletLedger).where(WalletLedger.user_id == user_id,
            WalletLedger.entry_type == "BET_PAYOUT")).scalars().all()
        assert len(payouts) == 1
        state = db.get(AviatorGameState, 1)
        state.phase = "CRASHED"
        db.commit()
        db.add(AviatorBet(user_id=user_id, round_id=rid + 1, panel=2, amount=Decimal("100.00"),
            payout=Decimal("0.00"), auto_bet=False, status="active", created_at=now))
        db.commit()
    late = aviator_games._act(user_id, {"t": "cashout", "slot": 2, "idempotency_key": _key()})
    assert not late["ok"] and "Too late" in late["error"]


def test_redis_down_uses_database_round_state(aviator_action_db, monkeypatch):
    class RedisDown:
        async def get(self, _key):
            raise ConnectionError("redis unavailable")
    monkeypatch.setattr(aviator_games.ws_manager, "_redis", RedisDown())
    assert asyncio.run(aviator_games._read_cached_round_state()) is None
    _factory, user_id, rid = aviator_action_db
    result = aviator_games._act(user_id, {"t": "bet", "slot": 1, "amount": "100",
        "idempotency_key": _key()}, state_hint=None)
    assert result["ok"] and result["round_id"] == rid
