import asyncio
import os
import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import sessionmaker

from app.models.aviator import AviatorAction, AviatorBet
from app.models.aviator_redis import (AviatorEngineEpoch, AviatorProjectionEvent,
    AviatorRedisRound, AviatorRedisWallet)
from app.models.user import User
from app.models.wallet import Wallet, WalletEntryType, WalletLedger
from app.services import aviator_games


pytestmark = pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"),
    reason="Set TEST_DATABASE_URL to a migrated disposable PostgreSQL database")


@pytest.fixture
def main_wallet_player(monkeypatch):
    from conftest import test_engine
    if test_engine.dialect.name != "postgresql":
        pytest.skip("Main-wallet transaction tests require PostgreSQL row locks")
    factory = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)
    monkeypatch.setattr(aviator_games, "SessionLocal", factory)
    monkeypatch.setattr(aviator_games, "_check_rate_limit", lambda *_args: None)
    monkeypatch.setattr(aviator_games.settings, "AVIATOR_WALLET_MODE", "main")
    # Aviator round IDs map to PostgreSQL INTEGER, not BIGINT.
    rid = 1 + (uuid.uuid4().int % 2_000_000_000)
    class RedisRoundSnapshot:
        """Keep legacy registration-helper tests isolated from a real Redis service."""
        async def get(self, _key):
            return "up"
        def hgetall(self, _key):
            return {"state": "BETTING", "round_id": str(rid), "epoch": "0"}

    monkeypatch.setattr(aviator_games.ws_manager, "_redis", RedisRoundSnapshot())
    now = datetime.utcnow()
    original_anchor = None
    with factory() as db:
        user = User(mobile=f"avm{uuid.uuid4().hex[:17]}", nickname="Aviator Main Test",
            role="PLAYER", status="ACTIVE", age_verified=True, state="Maharashtra")
        db.add(user)
        db.flush()
        wallet = Wallet(user_id=user.id, cash_balance=Decimal("10000.00"))
        db.add(wallet)
        db.add(AviatorRedisRound(round_id=rid, server_seed_hash="a" * 64,
            client_seed="main-test", nonce=rid, crash_point=Decimal("10.00"),
            state="BETTING", betting_ends_at_ms=int(time.time() * 1000) + 30_000))
        epoch = db.get(AviatorEngineEpoch, 1)
        if epoch is None:
            db.add(AviatorEngineEpoch(id=1, epoch=0, wallet_stream_anchor="1-0|evt-anchor", updated_at=now))
        else:
            original_anchor = epoch.wallet_stream_anchor
        if epoch is not None and not epoch.wallet_stream_anchor:
            epoch.wallet_stream_anchor = "1-0|evt-anchor"
        db.commit()
        user_id = user.id
    yield factory, user_id, rid
    with factory() as db:
        db.query(AviatorAction).filter(AviatorAction.user_id == user_id).delete(synchronize_session=False)
        db.query(WalletLedger).filter(WalletLedger.user_id == user_id).delete(synchronize_session=False)
        db.query(AviatorBet).filter(AviatorBet.user_id == user_id).delete(synchronize_session=False)
        db.query(AviatorRedisWallet).filter(AviatorRedisWallet.user_id == user_id).delete(synchronize_session=False)
        db.query(AviatorRedisRound).filter(AviatorRedisRound.round_id == rid).delete(synchronize_session=False)
        epoch = db.get(AviatorEngineEpoch, 1)
        if epoch:
            epoch.epoch = 0
            epoch.wallet_stream_anchor = original_anchor
            epoch.updated_at = datetime.utcnow()
        db.query(Wallet).filter(Wallet.user_id == user_id).delete(synchronize_session=False)
        db.query(User).filter(User.id == user_id).delete(synchronize_session=False)
        db.commit()


def _key():
    return uuid.uuid4().hex + uuid.uuid4().hex[:16]


def test_main_bet_debits_once_and_same_key_replay_returns_prior(main_wallet_player):
    factory, user_id, _rid = main_wallet_player
    request = {"t": "bet", "slot": 1, "amount": "100.00", "idempotency_key": _key()}
    first = aviator_games._prepare_main_bet(user_id, request, 1, request["idempotency_key"])
    replay = aviator_games._prepare_main_bet(user_id, request, 1, request["idempotency_key"])
    assert first["ok"] and replay["bet"]["id"] == first["bet"]["id"]
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        debits = db.execute(select(WalletLedger).where(WalletLedger.user_id == user_id,
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_DEBIT.value)).scalars().all()
        bet = db.get(AviatorBet, first["bet"]["id"])
        assert wallet.cash_balance == Decimal("9900.00")
        assert len(debits) == 1 and bet.wallet_mode == "main" and bet.status == "pending"
        assert db.get(AviatorRedisWallet, user_id) is None


def test_concurrent_same_key_main_bet_replay_debits_once(main_wallet_player):
    factory, user_id, _rid = main_wallet_player
    key = _key()
    request = {"t": "bet", "slot": 1, "amount": "100.00", "idempotency_key": key}
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: aviator_games._prepare_main_bet(
            user_id, request, 1, key), range(2)))
    assert all(result.get("ok") for result in results)
    assert results[0]["bet"]["id"] == results[1]["bet"]["id"]
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        assert wallet.cash_balance == Decimal("9900.00")
        assert db.query(WalletLedger).filter(WalletLedger.user_id == user_id,
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_DEBIT.value).count() == 1


def test_main_insufficient_balance_writes_no_ledger_or_bet(main_wallet_player):
    factory, user_id, _rid = main_wallet_player
    with factory.begin() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id).with_for_update()).scalars().one()
        wallet.cash_balance = Decimal("10.00")
    request = {"t": "bet", "slot": 1, "amount": "100.00", "idempotency_key": _key()}
    result = aviator_games._prepare_main_bet(user_id, request, 1, request["idempotency_key"])
    assert result["ok"] is False and "Insufficient" in result["error"]
    with factory() as db:
        assert db.query(WalletLedger).filter(WalletLedger.user_id == user_id).count() == 0
        assert db.query(AviatorBet).filter(AviatorBet.user_id == user_id).count() == 0


@pytest.mark.parametrize("amount", ["1000.00", "1500.00"])
def test_main_wallet_823_20_rejects_1000_and_1500_bets(main_wallet_player, amount):
    factory, user_id, _rid = main_wallet_player
    with factory.begin() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)
            .with_for_update()).scalars().one()
        wallet.cash_balance = Decimal("823.20")

    key = _key()
    result = aviator_games._prepare_main_bet(user_id,
        {"t": "bet", "slot": 1, "amount": amount, "idempotency_key": key}, 1, key)
    assert result["ok"] is False
    assert result["error"] == "Insufficient Main Balance."
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        assert wallet.cash_balance == Decimal("823.20")
        assert db.query(WalletLedger).filter(WalletLedger.user_id == user_id).count() == 0
        assert db.query(AviatorBet).filter(AviatorBet.user_id == user_id).count() == 0


def test_concurrent_main_bets_over_823_20_cannot_debit_wallet(main_wallet_player):
    factory, user_id, _rid = main_wallet_player
    with factory.begin() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)
            .with_for_update()).scalars().one()
        wallet.cash_balance = Decimal("823.20")

    def submit(panel, amount):
        key = _key()
        return aviator_games._prepare_main_bet(user_id,
            {"t": "bet", "slot": panel, "amount": amount, "idempotency_key": key}, panel, key)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda args: submit(*args), ((1, "1000.00"), (2, "1500.00"))))
    assert all(result.get("ok") is False for result in results)
    assert all(result.get("error") == "Insufficient Main Balance." for result in results)
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        assert wallet.cash_balance == Decimal("823.20")
        assert db.query(WalletLedger).filter(WalletLedger.user_id == user_id).count() == 0
        assert db.query(AviatorBet).filter(AviatorBet.user_id == user_id).count() == 0


def test_main_registration_rejection_refunds_once(main_wallet_player):
    factory, user_id, _rid = main_wallet_player
    key = _key()
    request = {"t": "bet", "slot": 1, "amount": "100.00", "idempotency_key": key}
    prepared = aviator_games._prepare_main_bet(user_id, request, 1, key)
    aviator_games._refund_main_bet(user_id, key, prepared, "Redis rejected")
    aviator_games._refund_main_bet(user_id, key, prepared, "Redis rejected")
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        refunds = db.execute(select(WalletLedger).where(WalletLedger.user_id == user_id,
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_REFUND.value)).scalars().all()
        assert wallet.cash_balance == Decimal("10000.00") and len(refunds) == 1
    retry_key = _key()
    retry = aviator_games._prepare_main_bet(user_id,
        {"t": "bet", "slot": 1, "amount": "100.00", "idempotency_key": retry_key},
        1, retry_key)
    assert retry["ok"] is True
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        assert wallet.cash_balance == Decimal("9900.00")
        assert db.query(WalletLedger).filter(WalletLedger.user_id == user_id,
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_REFUND.value).count() == 1


def test_unknown_registration_remains_pending_until_repair_resolution(main_wallet_player):
    factory, user_id, _rid = main_wallet_player
    key = _key()
    request = {"t": "bet", "slot": 1, "amount": "100.00", "idempotency_key": key}
    prepared = aviator_games._prepare_main_bet(user_id, request, 1, key)
    pending = aviator_games._mark_main_bet_registration_unknown(user_id, key, prepared,
        "Bet registration is being verified.")
    replay = aviator_games._prepare_main_bet(user_id, request, 1, key)
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        bet = db.get(AviatorBet, prepared["bet"]["id"])
        refunds = db.query(WalletLedger).filter(WalletLedger.user_id == user_id,
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_REFUND.value).count()
        assert pending["state"] == "registration_pending"
        assert replay["_main_state"] == "registration_pending"
        assert wallet.cash_balance == Decimal("9900.00")
        assert bet.redis_registration_state == "unknown" and bet.status == "pending"
        assert refunds == 0


def test_main_cancel_refunds_once_and_persists_cancelled_bet(main_wallet_player):
    factory, user_id, _rid = main_wallet_player
    key = _key()
    request = {"t": "bet", "slot": 1, "amount": "100.00", "idempotency_key": _key()}
    prepared = aviator_games._prepare_main_bet(user_id, request, 1, request["idempotency_key"])
    bet = prepared["bet"]
    redis_bet = {"bet_id": str(bet["id"]), "user_id": user_id, "panel": 1,
        "round_id": bet["round_id"], "amount_minor": 10000}
    fingerprint = aviator_games._action_fingerprint("cancel", 1,
        {"t": "cancel", "slot": 1, "idempotency_key": key})
    first = aviator_games._refund_main_cancel(user_id, key, fingerprint, redis_bet, 1)
    replay = aviator_games._refund_main_cancel(user_id, key, fingerprint, redis_bet, 1)
    assert first["ok"] and replay["ok"]
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        bet_row = db.get(AviatorBet, bet["id"])
        refunds = db.execute(select(WalletLedger).where(WalletLedger.user_id == user_id,
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_REFUND.value)).scalars().all()
        assert wallet.cash_balance == Decimal("10000.00")
        assert bet_row.status == "cancelled" and len(refunds) == 1
    retry_key = _key()
    retry = aviator_games._prepare_main_bet(user_id,
        {"t": "bet", "slot": 1, "amount": "100.00", "idempotency_key": retry_key},
        1, retry_key)
    assert retry["ok"] is True


def test_main_cashout_credits_once_and_replay_does_not_double_credit(main_wallet_player):
    factory, user_id, _rid = main_wallet_player
    key = _key()
    request = {"t": "bet", "slot": 1, "amount": "100.00", "idempotency_key": _key()}
    prepared = aviator_games._prepare_main_bet(user_id, request, 1, request["idempotency_key"])
    bet = prepared["bet"]
    fingerprint = aviator_games._main_cashout_fingerprint(1, bet["round_id"])
    decision = {"ok": True, "bet_id": bet["id"], "w": 12345, "m": 1.2345,
        "round_id": bet["round_id"], "panel": 1, "wallet_mode": "main",
        "event_id": "evt-main-cashout-test", "epoch": 1}
    first = aviator_games._credit_main_cashout(user_id, key, fingerprint, decision)
    replay = aviator_games._credit_main_cashout(user_id, key, fingerprint, decision)
    assert first["ok"] and replay["ok"]
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        payout = db.execute(select(WalletLedger).where(WalletLedger.user_id == user_id,
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_PAYOUT.value)).scalars().all()
        assert wallet.cash_balance == Decimal("10023.45")
        assert len(payout) == 1 and payout[0].amount == Decimal("123.45")


def test_main_cashout_credit_pending_response_then_worker_style_repair(main_wallet_player, monkeypatch):
    from app.workers import aviator_wallet_repair

    factory, user_id, _rid = main_wallet_player
    monkeypatch.setattr(aviator_wallet_repair, "SessionLocal", factory)
    request = {"t": "bet", "slot": 1, "amount": "100.00", "idempotency_key": _key()}
    prepared = aviator_games._prepare_main_bet(user_id, request, 1, request["idempotency_key"])
    bet = prepared["bet"]
    event = {"op": "cashout", "event_id": "evt-main-cashout-repair", "epoch": 1,
        "wallet_mode": "main", "bet_id": bet["id"], "uid": user_id, "p": 1,
        "rid": bet["round_id"], "amount_minor": 12345, "multiplier": 1.2345}
    aviator_wallet_repair._repair_decision_transaction(event, "cashout_credit")
    aviator_wallet_repair._repair_decision_transaction(event, "cashout_credit")
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        payout = db.execute(select(WalletLedger).where(WalletLedger.user_id == user_id,
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_PAYOUT.value)).scalars().all()
        assert wallet.cash_balance == Decimal("10023.45")
        assert len(payout) == 1


def test_two_repair_transactions_for_same_cashout_have_one_effect(main_wallet_player, monkeypatch):
    from app.workers import aviator_wallet_repair

    factory, user_id, _rid = main_wallet_player
    monkeypatch.setattr(aviator_wallet_repair, "SessionLocal", factory)
    request = {"t": "bet", "slot": 1, "amount": "100.00", "idempotency_key": _key()}
    prepared = aviator_games._prepare_main_bet(user_id, request, 1, request["idempotency_key"])
    bet = prepared["bet"]
    event = {"op": "cashout", "event_id": "evt-main-cashout-concurrent", "epoch": 1,
        "wallet_mode": "main", "bet_id": bet["id"], "uid": user_id, "p": 1,
        "rid": bet["round_id"], "amount_minor": 12345, "multiplier": 1.2345}

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: aviator_wallet_repair._repair_decision_transaction(
            event, "cashout_credit"), range(2)))
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        payout = db.execute(select(WalletLedger).where(WalletLedger.user_id == user_id,
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_PAYOUT.value)).scalars().all()
        assert wallet.cash_balance == Decimal("10023.45")
        assert len(payout) == 1


def test_concurrent_main_bets_cannot_overdraw_cash_balance(main_wallet_player):
    factory, user_id, _rid = main_wallet_player
    with factory.begin() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id).with_for_update()).scalars().one()
        wallet.cash_balance = Decimal("100.00")

    def submit(panel):
        key = _key()
        request = {"t": "bet", "slot": panel, "amount": "80.00", "idempotency_key": key}
        return aviator_games._prepare_main_bet(user_id, request, panel, key)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(submit, (1, 2)))
    assert sum(bool(result.get("ok")) for result in results) == 1
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        assert wallet.cash_balance == Decimal("20.00")
        assert db.query(WalletLedger).filter(WalletLedger.user_id == user_id,
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_DEBIT.value).count() == 1


async def _inline_to_thread(function, *args, **kwargs):
    return function(*args, **kwargs)


def _finish_without_event_loop(coroutine):
    try:
        coroutine.send(None)
    except StopIteration as result:
        return result.value
    raise AssertionError("coroutine unexpectedly required an event loop")


def test_http_state_and_websocket_snapshot_use_main_cash_without_any_bet(main_wallet_player, monkeypatch):
    factory, user_id, _rid = main_wallet_player
    from types import SimpleNamespace

    with factory.begin() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id).with_for_update()).scalars().one()
        wallet.cash_balance = Decimal("100.00")
        assert db.query(AviatorBet).filter_by(user_id=user_id).count() == 0
        assert db.get(AviatorRedisWallet, user_id) is None

    async def redis_snapshot(_redis, _user_id):
        return {"phase": "waiting", "rid": 12, "balance": 500.0,
            "mine": [], "wagering_enabled": True}

    async def should_not_initialize_legacy_wallet(*_args):
        raise AssertionError("state reads must not initialize a legacy Aviator wallet")

    monkeypatch.setattr(aviator_games.asyncio, "to_thread", _inline_to_thread)
    monkeypatch.setattr(aviator_games, "_redis_personal_state", redis_snapshot)
    monkeypatch.setattr(aviator_games, "_auto_settings_msg", lambda _user_id: [])
    monkeypatch.setattr(aviator_games.settings, "AVIATOR_WALLET_MODE", "legacy")
    monkeypatch.setattr(aviator_games.aviator_persistence, "ensure_redis_wallet", should_not_initialize_legacy_wallet)
    monkeypatch.setattr(aviator_games.ws_manager, "_redis", object())

    http_state = _finish_without_event_loop(aviator_games.aviator_state(SimpleNamespace(id=user_id)))
    socket_snapshot = _finish_without_event_loop(
        aviator_games._personal_state_for_user(object(), user_id))
    bets_response = aviator_games.my_bets(SimpleNamespace(id=user_id))
    assert http_state["balance"] == socket_snapshot["balance"] == 100.0
    assert bets_response["balance"] == 100.0
    assert http_state["wallet_mode"] == socket_snapshot["wallet_mode"] == "main"
    assert http_state["mine"] == socket_snapshot["mine"] == []
    with factory() as db:
        assert db.get(AviatorRedisWallet, user_id) is None
        assert db.query(AviatorBet).filter_by(user_id=user_id).count() == 0

    with factory.begin() as db:
        db.add(AviatorRedisWallet(user_id=user_id, balance_minor=50000,
            created_at=datetime.utcnow(), updated_at=datetime.utcnow()))
    legacy_http_state = _finish_without_event_loop(aviator_games.aviator_state(SimpleNamespace(id=user_id)))
    legacy_socket_snapshot = _finish_without_event_loop(
        aviator_games._personal_state_for_user(object(), user_id))
    legacy_bets_response = aviator_games.my_bets(SimpleNamespace(id=user_id))
    assert legacy_http_state["balance"] == legacy_socket_snapshot["balance"] == 100.0
    assert legacy_bets_response["balance"] == 100.0
    with factory() as db:
        assert db.query(AviatorRedisWallet).filter_by(user_id=user_id).one().balance_minor == 50000


def test_guests_have_no_balance_and_new_users_get_no_legacy_wallet(main_wallet_player, monkeypatch):
    _factory, user_id, _rid = main_wallet_player
    monkeypatch.setattr(aviator_games.asyncio, "to_thread", _inline_to_thread)

    async def guest_snapshot(_redis, user_id):
        assert user_id < 0
        return {"balance": None, "mine": [], "wagering_enabled": True}

    monkeypatch.setattr(aviator_games, "_redis_personal_state", guest_snapshot)
    snapshot = _finish_without_event_loop(aviator_games._personal_state_for_user(object(), -123))
    assert "balance" not in snapshot
    assert snapshot["wagering_enabled"] is False
    wager = _finish_without_event_loop(aviator_games._route_player_money_action(-123, {
        "t": "bet", "slot": 1, "amount": "10", "idempotency_key": _key()
    }))
    assert wager["ok"] is False
    with _factory() as db:
        assert db.get(AviatorRedisWallet, user_id) is None


def test_bet_cancel_and_cashout_responses_match_main_cash(main_wallet_player, monkeypatch):
    factory, user_id, rid = main_wallet_player
    monkeypatch.setattr(aviator_games.asyncio, "to_thread", _inline_to_thread)

    def assert_balance(result):
        assert result["ok"] and "balance" in result, result
        with factory() as db:
            wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
            assert Decimal(str(result["balance"])) == Decimal(wallet.cash_balance)

    bet_key = _key()
    bet = _finish_without_event_loop(aviator_games._route_player_money_action(user_id, {
        "t": "bet", "slot": 1, "amount": "100", "idempotency_key": bet_key
    }))
    assert_balance(bet)
    cancel = _finish_without_event_loop(aviator_games._route_player_money_action(user_id, {
        "t": "cancel", "slot": 1, "idempotency_key": _key()
    }))
    assert_balance(cancel)

    second_bet = _finish_without_event_loop(aviator_games._route_player_money_action(user_id, {
        "t": "bet", "slot": 1, "amount": "100", "idempotency_key": _key()
    }))
    assert_balance(second_bet)
    target_round = second_bet["round_id"]
    with factory.begin() as db:
        state = db.get(AviatorRedisRound, target_round)
        state.state = "RUNNING"
        state.started_at_ms = int(time.time() * 1000) - 1500
        state.crash_point = Decimal("100.00")
        active_bet = db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id,
            AviatorBet.round_id == target_round, AviatorBet.panel == 1,
            AviatorBet.status.in_(("pending", "queued"))).order_by(AviatorBet.id.desc())
            .with_for_update()).scalars().first()
        assert active_bet is not None
        active_bet.status = "active"
    with factory() as db:
        current_round = db.get(AviatorRedisRound, target_round)
        current_bet = db.get(AviatorBet, active_bet.id)
        assert current_round.state == "RUNNING" and current_round.started_at_ms
        assert current_bet.status == "active" and current_bet.wallet_mode == "main"
    cashout = _finish_without_event_loop(aviator_games._route_player_money_action(user_id, {
        "t": "cashout", "slot": 1, "rid": target_round, "idempotency_key": _key()
    }))
    assert_balance(cashout)


def test_bet_during_betting_window_queues_for_that_round_and_activation_does_not_debit_again(
        main_wallet_player):
    factory, user_id, round_id = main_wallet_player
    key = _key()
    result = aviator_games._main_bet_cancel_transaction(user_id, {
        "t": "bet", "slot": 1, "amount": "100", "idempotency_key": key
    })
    assert result["ok"] and result["bet"]["round_id"] == round_id
    assert result["bet"]["status"] == "queued" and result["balance"] == 9900.0
    with factory.begin() as db:
        assert aviator_games._promote_round_bets(db, round_id) == 1
    with factory() as db:
        bet = db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id,
            AviatorBet.round_id == round_id, AviatorBet.panel == 1)).scalars().one()
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        debits = db.execute(select(WalletLedger).where(WalletLedger.user_id == user_id,
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_DEBIT.value)).scalars().all()
        assert bet.status == "active" and wallet.cash_balance == Decimal("9900.00")
        assert len(debits) == 1


def test_bet_during_running_round_queues_for_next_round(main_wallet_player):
    factory, user_id, round_id = main_wallet_player
    with factory.begin() as db:
        state = db.get(AviatorRedisRound, round_id)
        state.state = "RUNNING"
        state.started_at_ms = int(time.time() * 1000) - 1000
    key = _key()
    result = aviator_games._main_bet_cancel_transaction(user_id, {
        "t": "bet", "slot": 1, "amount": "100", "idempotency_key": key
    })
    assert result["ok"] and result["bet"]["round_id"] == round_id + 1
    assert result["bet"]["status"] == "queued" and result["balance"] == 9900.0
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        debits = db.query(WalletLedger).filter_by(user_id=user_id,
            entry_type=WalletEntryType.AVIATOR_BET_DEBIT.value).all()
        assert wallet.cash_balance == Decimal("9900.00") and len(debits) == 1


def test_twenty_concurrent_new_bets_with_same_key_write_one_debit(main_wallet_player):
    factory, user_id, _round_id = main_wallet_player
    key = _key()
    payload = {"t": "bet", "slot": 1, "amount": "100.00", "idempotency_key": key}
    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(lambda _index: aviator_games._main_bet_cancel_transaction(
            user_id, payload), range(20)))
    assert all(result == results[0] and result["ok"] for result in results)
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        bets = db.query(AviatorBet).filter_by(user_id=user_id).all()
        debits = db.query(WalletLedger).filter_by(user_id=user_id,
            entry_type=WalletEntryType.AVIATOR_BET_DEBIT.value).all()
        assert wallet.cash_balance == Decimal("9900.00")
        assert len(bets) == len(debits) == 1


def test_twenty_concurrent_bets_cannot_spend_same_wallet_twice(main_wallet_player):
    factory, user_id, _round_id = main_wallet_player
    with factory.begin() as db:
        wallet = db.query(Wallet).filter_by(user_id=user_id).one()
        wallet.cash_balance = Decimal("9000.00")
        db.add(WalletLedger(user_id=user_id, wallet_id=wallet.id,
            transaction_id="aviator-concurrency-opening-" + _key(), field="cash_balance",
            entry_type=WalletEntryType.DEPOSIT.value, amount=Decimal("9000.00"),
            balance_before=Decimal("0.00"), balance_after=Decimal("9000.00"),
            idempotency_key="aviator-concurrency-opening-" + _key()))
    payloads = [{"t": "bet", "slot": 1 + index % 2, "amount": "5000.00",
        "idempotency_key": _key()} for index in range(20)]
    locked_wallet_selects = []
    def observe_wallet_lock(_conn, _cursor, statement, _params, _context, _many):
        if "wallets" in statement.lower() and "FOR UPDATE" in statement.upper():
            locked_wallet_selects.append(statement)
    engine = factory.kw["bind"]
    event.listen(engine, "before_cursor_execute", observe_wallet_lock)
    try:
        with ThreadPoolExecutor(max_workers=20) as pool:
            results = list(pool.map(lambda payload: aviator_games._main_bet_cancel_transaction(
                user_id, payload), payloads))
    finally:
        event.remove(engine, "before_cursor_execute", observe_wallet_lock)
    assert locked_wallet_selects, "bet path must acquire a wallet row lock"
    assert sum(bool(result.get("ok")) for result in results) == 1
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        debits = db.query(WalletLedger).filter_by(user_id=user_id,
            entry_type=WalletEntryType.AVIATOR_BET_DEBIT.value).all()
        assert wallet.cash_balance == Decimal("4000.00")
        assert len(debits) == 1
        assert wallet.cash_balance >= 0
        rows = db.query(WalletLedger).filter_by(user_id=user_id, field="cash_balance").all()
        assert wallet.cash_balance == sum((row.amount for row in rows), Decimal("0.00"))


def test_cancel_racing_projected_round_start_has_one_wallet_outcome(main_wallet_player):
    factory, user_id, round_id = main_wallet_player
    placed = aviator_games._main_bet_cancel_transaction(user_id, {
        "t": "bet", "slot": 1, "amount": "100", "idempotency_key": _key()
    })
    assert placed["ok"]
    cancel_request = {"t": "cancel", "slot": 1, "idempotency_key": _key()}
    locked_bet_selects = []
    def observe_bet_lock(_conn, _cursor, statement, _params, _context, _many):
        if "aviator_bets" in statement.lower() and "FOR UPDATE" in statement.upper():
            locked_bet_selects.append(statement)
    engine = factory.kw["bind"]
    event.listen(engine, "before_cursor_execute", observe_bet_lock)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            cancel_future = pool.submit(aviator_games._main_bet_cancel_transaction,
                user_id, cancel_request)
            start_future = pool.submit(lambda: _promote_round_bets_in_transaction(factory, round_id))
            cancel_result = cancel_future.result()
            promoted = start_future.result()
    finally:
        event.remove(engine, "before_cursor_execute", observe_bet_lock)
    assert locked_bet_selects, "cancel path must lock the bet before refunding it"
    assert cancel_result.get("ok") or promoted == 1
    with factory() as db:
        bet = db.query(AviatorBet).filter_by(user_id=user_id, round_id=round_id, panel=1).one()
        wallet = db.query(Wallet).filter_by(user_id=user_id).one()
        debits = db.query(WalletLedger).filter_by(user_id=user_id,
            entry_type=WalletEntryType.AVIATOR_BET_DEBIT.value).all()
        refunds = db.query(WalletLedger).filter_by(user_id=user_id,
            entry_type=WalletEntryType.AVIATOR_BET_REFUND.value).all()
        assert (bet.status == "cancelled" and len(refunds) == 1 and wallet.cash_balance == Decimal("10000.00")) or (
            bet.status == "active" and not refunds and wallet.cash_balance == Decimal("9900.00"))
        assert len(debits) == 1 and wallet.cash_balance >= 0


def _promote_round_bets_in_transaction(factory, round_id):
    with factory.begin() as db:
        return aviator_games._promote_round_bets(db, round_id)


def test_projected_crash_replay_loses_only_active_main_bets_without_wallet_credit(
        main_wallet_player, monkeypatch):
    factory, user_id, round_id = main_wallet_player
    now = datetime.utcnow()
    with factory.begin() as db:
        db.add_all([
            AviatorBet(user_id=user_id, round_id=round_id, panel=1, amount=Decimal("100.00"),
                payout=Decimal("0.00"), auto_bet=False, status="active", wallet_mode="main", created_at=now),
            AviatorBet(user_id=user_id, round_id=round_id, panel=2, amount=Decimal("100.00"),
                payout=Decimal("100.00"), auto_bet=False, status="won", wallet_mode="main", created_at=now),
            AviatorBet(user_id=user_id, round_id=round_id + 1, panel=1, amount=Decimal("100.00"),
                payout=Decimal("0.00"), auto_bet=False, status="queued", wallet_mode="main", created_at=now),
        ])
    from app.services import aviator_persistence
    monkeypatch.setattr(aviator_persistence, "SessionLocal", factory)
    with factory() as db:
        epoch = db.get(AviatorEngineEpoch, 1).epoch
    event = json.dumps({"op": "crash", "event_id": "phase2-crash-replay-" + _key(),
        "epoch": epoch, "rid": round_id, "server_seed": "private", "server_seed_hash": "a" * 64,
        "client_seed": "test", "crash_point": 2.0,
        "crashed_at_ms": int(time.time() * 1000)})
    event_id = json.loads(event)["event_id"]
    first = aviator_persistence._persist_batch([("1900000000000-0", event)])
    replay = aviator_persistence._persist_batch([("1900000000000-0", event)])
    assert first["projected"] == 1 and replay["duplicate"] == 1
    with factory() as db:
        bets = db.query(AviatorBet).filter(AviatorBet.user_id == user_id).order_by(
            AviatorBet.round_id, AviatorBet.panel).all()
        wallet = db.query(Wallet).filter_by(user_id=user_id).one()
        movement_count = db.query(WalletLedger).filter_by(user_id=user_id).count()
        marker = db.get(AviatorProjectionEvent, event_id)
        assert [bet.status for bet in bets] == ["lost", "won", "queued"]
        assert wallet.cash_balance == Decimal("10000.00")
        assert movement_count == 0 and marker.status == "projected"
        assert db.get(AviatorRedisWallet, user_id) is None


@pytest.mark.asyncio
async def test_projection_health_exports_round_event_age_and_lag(main_wallet_player, monkeypatch):
    from datetime import timedelta
    from app.services import aviator_persistence

    class RedisMetricsStub:
        def __init__(self):
            self.values = {}

        async def xinfo_groups(self, _stream):
            return [{"name": aviator_persistence.STREAM_GROUP,
                "lag": 0, "last-delivered-id": "0-0"}]

        async def xpending(self, *_args):
            return {"pending": 0}

        async def time(self):
            now = time.time()
            return int(now), int((now % 1) * 1_000_000)

        async def xpending_range(self, *_args):
            return []

        async def xrange(self, *_args, **_kwargs):
            return []

        async def xlen(self, _stream):
            return 0

        async def hset(self, _key, *, mapping):
            self.values.update(mapping)

        async def set(self, _key, _value, **_kwargs):
            return True

    now = datetime.utcnow()
    monkeypatch.setattr(aviator_persistence, "_latest_projected_round_event_at",
        lambda: now - timedelta(seconds=7))
    redis = RedisMetricsStub()
    metrics = await aviator_persistence.update_projection_metrics(redis)
    assert metrics["projection_round_event_age_seconds"] >= 7
    assert metrics["projection_lag_seconds"] == 0
    assert redis.values["projection_round_event_age_seconds"] >= 7


@pytest.mark.asyncio
async def test_engine_restart_crashes_expired_round_once_and_projects_main_bet_loss(
        main_wallet_player, monkeypatch):
    import redis.asyncio as redis_async
    from app.services import aviator_engine, aviator_persistence, aviator_redis

    factory, user_id, round_id = main_wallet_player
    redis_url = os.environ.get("AVIATOR_TEST_REDIS_URL") or os.environ["REDIS_URL"]
    redis = redis_async.Redis.from_url(redis_url, decode_responses=True)
    monkeypatch.setattr(aviator_persistence, "SessionLocal", factory)
    monkeypatch.setattr(aviator_engine, "persist_engine_epoch", aviator_persistence.persist_engine_epoch)
    try:
        await redis.flushdb()
        await aviator_redis.preload_scripts(redis)
        now_ms = int(time.time() * 1000)
        with factory.begin() as db:
            authority = db.get(AviatorEngineEpoch, 1)
            authority.epoch = 1
            round_row = db.get(AviatorRedisRound, round_id)
            round_row.state = "RUNNING"
            round_row.started_at_ms = now_ms - 60_000
            round_row.crash_point = Decimal("1.50")
            wallet = db.query(Wallet).filter_by(user_id=user_id).one()
            wallet.cash_balance = Decimal("9800.00")
            active = AviatorBet(user_id=user_id, round_id=round_id, panel=1,
                amount=Decimal("100.00"), payout=Decimal("0.00"), auto_bet=False,
                status="active", wallet_mode="main", created_at=datetime.utcnow())
            won = AviatorBet(user_id=user_id, round_id=round_id, panel=2,
                amount=Decimal("100.00"), payout=Decimal("150.00"), auto_bet=False,
                status="won", wallet_mode="main", created_at=datetime.utcnow())
            queued = AviatorBet(user_id=user_id, round_id=round_id + 1, panel=1,
                amount=Decimal("100.00"), payout=Decimal("0.00"), auto_bet=False,
                status="queued", wallet_mode="main", created_at=datetime.utcnow())
            db.add_all([active, won, queued])
            db.flush()
            db.add(WalletLedger(user_id=user_id, wallet_id=wallet.id,
                transaction_id=f"restart-opening-{active.id}", field="cash_balance",
                entry_type=WalletEntryType.DEPOSIT.value, amount=Decimal("10000.00"),
                balance_before=Decimal("0.00"), balance_after=Decimal("10000.00"),
                idempotency_key=f"restart-opening-key-{active.id}"))
            for index, (bet, before, after) in enumerate(((active, "10000.00", "9900.00"),
                    (queued, "9900.00", "9800.00"))):
                db.add(WalletLedger(user_id=user_id, wallet_id=wallet.id,
                    transaction_id=f"restart-ledger-{active.id}-{index}", field="cash_balance",
                    entry_type=WalletEntryType.AVIATOR_BET_DEBIT.value, amount=Decimal("-100.00"),
                    balance_before=Decimal(before), balance_after=Decimal(after),
                    reference_type="AVIATOR_BET", reference_id=str(bet.id),
                    idempotency_key=f"restart-ledger-key-{active.id}-{index}"))
        token = "engine-restart-test"
        await redis.set(aviator_redis.LEADER_EPOCH_KEY, 1)
        await redis.hset(aviator_redis.ROUND_KEY, mapping={"round_id": round_id,
            "state": "RUNNING", "start_ts": now_ms - 60_000,
            "crash_ts": now_ms - 1_000, "crash_point": "1.50", "server_seed": "seed",
            "server_seed_hash": "a" * 64, "client_seed": "test", "nonce": round_id,
            "epoch": 1})
        new_epoch = await aviator_redis.acquire_leader(redis, token, 30)
        assert new_epoch == 2
        durable_epoch = await asyncio.to_thread(aviator_persistence.persist_engine_epoch, new_epoch)
        assert durable_epoch == 2
        assert await aviator_redis.reconcile_leader_epoch(redis, f"{token}:2", token,
            durable_epoch, 30)

        await aviator_engine._process_phase(redis, lease_token=f"{token}:{durable_epoch}",
            epoch=durable_epoch)
        events = await redis.xrange(aviator_persistence.STREAM_KEY)
        crash_events = [json.loads(fields["event"]) for _, fields in events
            if json.loads(fields["event"]).get("op") == "crash"]
        assert len(crash_events) == 1
        stream_id = events[-1][0]
        raw_event = json.dumps(crash_events[0])
        first = aviator_persistence._persist_batch([(stream_id, raw_event)])

        # A second leader invocation after the restart sees CRASHED and does not emit another settlement.
        await aviator_engine._process_phase(redis, lease_token=f"{token}:{durable_epoch}",
            epoch=durable_epoch)
        all_events = await redis.xrange(aviator_persistence.STREAM_KEY)
        assert sum(json.loads(fields["event"]).get("op") == "crash"
            for _, fields in all_events) == 1
        replay = aviator_persistence._persist_batch([(stream_id, raw_event)])
        assert first["projected"] == 1 and replay["duplicate"] == 1
        with factory() as db:
            bets = db.query(AviatorBet).filter(AviatorBet.user_id == user_id).order_by(
                AviatorBet.round_id, AviatorBet.panel).all()
            wallet = db.query(Wallet).filter_by(user_id=user_id).one()
            payouts = db.query(WalletLedger).filter_by(user_id=user_id,
                entry_type=WalletEntryType.AVIATOR_BET_PAYOUT.value).count()
            debits = db.query(WalletLedger).filter_by(user_id=user_id,
                entry_type=WalletEntryType.AVIATOR_BET_DEBIT.value).count()
            assert [bet.status for bet in bets] == ["lost", "won", "queued"]
            assert wallet.cash_balance == Decimal("9800.00")
            assert payouts == 0 and debits == 2
            assert wallet.cash_balance == sum((entry.amount for entry in db.query(WalletLedger)
                .filter_by(user_id=user_id, field="cash_balance").all()), Decimal("0.00"))
    finally:
        await redis.flushdb()
        await redis.aclose()


def test_new_money_path_cancel_replay_and_different_key_refund_once(main_wallet_player):
    factory, user_id, _round_id = main_wallet_player
    bet = aviator_games._main_bet_cancel_transaction(user_id, {
        "t": "bet", "slot": 1, "amount": "100", "idempotency_key": _key()
    })
    key = _key()
    request = {"t": "cancel", "slot": 1, "idempotency_key": key}
    first = aviator_games._main_bet_cancel_transaction(user_id, request)
    replay = aviator_games._main_bet_cancel_transaction(user_id, request)
    again = aviator_games._main_bet_cancel_transaction(user_id,
        {**request, "idempotency_key": _key()})
    assert bet["ok"] and first["ok"] and replay == first
    assert again["ok"] is False
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        refunds = db.query(WalletLedger).filter_by(user_id=user_id,
            entry_type=WalletEntryType.AVIATOR_BET_REFUND.value).all()
        assert wallet.cash_balance == Decimal("10000.00") and len(refunds) == 1


@pytest.mark.parametrize("amount", ["0", "-1", "0.99", "5000.01", "not-money"])
def test_new_money_path_rejects_invalid_bet_amount_without_writes(main_wallet_player, amount):
    factory, user_id, _round_id = main_wallet_player
    result = aviator_games._main_bet_cancel_transaction(user_id, {
        "t": "bet", "slot": 1, "amount": amount, "idempotency_key": _key()
    })
    assert result["ok"] is False
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        assert wallet.cash_balance == Decimal("10000.00")
        assert db.query(AviatorBet).filter_by(user_id=user_id).count() == 0
        assert db.query(WalletLedger).filter_by(user_id=user_id).count() == 0


def test_new_money_path_same_key_replay_and_payload_mismatch(main_wallet_player):
    factory, user_id, _round_id = main_wallet_player
    key = _key()
    first = aviator_games._main_bet_cancel_transaction(user_id, {
        "t": "bet", "slot": 1, "amount": "100", "idempotency_key": key
    })
    replay = aviator_games._main_bet_cancel_transaction(user_id, {
        "t": "bet", "slot": 1, "amount": Decimal("100.00"), "idempotency_key": key
    })
    mismatch = aviator_games._main_bet_cancel_transaction(user_id, {
        "t": "bet", "slot": 1, "amount": "101", "idempotency_key": key
    })
    assert first["ok"] and replay == first
    assert mismatch["ok"] is False and "different action" in mismatch["error"]
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        assert wallet.cash_balance == Decimal("9900.00")
        assert db.query(WalletLedger).filter_by(user_id=user_id,
            entry_type=WalletEntryType.AVIATOR_BET_DEBIT.value).count() == 1


def test_guest_account_cannot_wager_on_new_money_path(main_wallet_player):
    factory, user_id, _round_id = main_wallet_player
    with factory.begin() as db:
        db.get(User, user_id).is_guest = True
    result = aviator_games._main_bet_cancel_transaction(user_id, {
        "t": "bet", "slot": 1, "amount": "10", "idempotency_key": _key()
    })
    assert result["ok"] is False and "not eligible" in result["error"].lower()
    with factory() as db:
        assert db.query(AviatorBet).filter_by(user_id=user_id).count() == 0
        assert db.query(WalletLedger).filter_by(user_id=user_id).count() == 0
        assert db.get(AviatorRedisWallet, user_id) is None


def _activate_projected_bet(factory, user_id, round_id):
    with factory.begin() as db:
        state = db.get(AviatorRedisRound, round_id)
        state.state = "RUNNING"
        state.started_at_ms = int(time.time() * 1000) - 1500
        state.crash_point = Decimal("100.00")
        bet = db.execute(select(AviatorBet).where(AviatorBet.user_id == user_id,
            AviatorBet.round_id == round_id, AviatorBet.panel == 1,
            AviatorBet.status.in_(("pending", "queued"))).with_for_update()).scalars().one()
        bet.status = "active"


def _assert_wallet_matches_flow(factory, user_id, *, expected_balance):
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        entries = db.execute(select(WalletLedger).where(WalletLedger.wallet_id == wallet.id,
            WalletLedger.field == "cash_balance")).scalars().all()
        debits = [entry for entry in entries if entry.entry_type == WalletEntryType.AVIATOR_BET_DEBIT.value]
        payouts = [entry for entry in entries if entry.entry_type == WalletEntryType.AVIATOR_BET_PAYOUT.value]
        assert wallet.cash_balance == Decimal(expected_balance)
        assert wallet.cash_balance == Decimal("10000.00") + sum(
            (entry.amount for entry in entries), Decimal("0.00"))
        assert len(debits) == 1 and len(payouts) == 1
        assert db.get(AviatorRedisWallet, user_id) is None


def test_http_bet_cashout_flow_uses_postgres_when_redis_is_unreachable(
        main_wallet_player, client, monkeypatch, caplog):
    factory, user_id, round_id = main_wallet_player
    monkeypatch.setattr(aviator_games.ws_manager, "_redis", None)
    with factory.begin() as db:
        projected_round = db.get(AviatorRedisRound, round_id)
        projected_round.server_seed = "http-secret-seed-must-not-leak"
        projected_round.crash_point = Decimal("10.00")
    from types import SimpleNamespace
    user = SimpleNamespace(id=user_id, is_guest=False, auth_family_id=None)
    client.app.dependency_overrides[aviator_games.get_current_user] = lambda: user

    state_response = client.get("/api/aviator/state")
    assert state_response.status_code == 200
    assert state_response.json()["balance"] == 10000.0
    assert state_response.json().get("crash") is None
    assert state_response.json().get("server_seed") is None
    assert "crash_point" not in state_response.text
    assert "http-secret-seed-must-not-leak" not in "\n".join(record.getMessage()
        for record in caplog.records)
    assert state_response.json()["crash"] is None and state_response.json()["server_seed"] is None
    with factory() as db:
        assert db.get(AviatorRedisRound, round_id).crash_point == Decimal("10.00")

    bet_key = _key()
    bet_response = client.post("/api/aviator/bet", json={
        "slot": 1, "amount": 100, "idempotency_key": bet_key})
    assert bet_response.status_code == 200, bet_response.text
    bet = bet_response.json()["data"]
    assert bet["ok"] and bet["balance"] == 9900.0
    _activate_projected_bet(factory, user_id, round_id)

    cashout_response = client.post("/api/aviator/cashout", json={
        "slot": 1, "rid": round_id, "idempotency_key": _key()})
    assert cashout_response.status_code == 200, cashout_response.text
    cashout = cashout_response.json()["data"]
    expected = Decimal("9900.00") + Decimal(str(cashout["payout"]))
    assert cashout["ok"] and Decimal(str(cashout["balance"])) == expected
    _assert_wallet_matches_flow(factory, user_id,
        expected_balance=expected)


def test_websocket_bet_cashout_flow_uses_postgres_when_redis_is_unreachable(
        main_wallet_player, client, monkeypatch, caplog):
    factory, user_id, round_id = main_wallet_player
    monkeypatch.setattr(aviator_games.ws_manager, "_redis", None)
    with factory.begin() as db:
        projected_round = db.get(AviatorRedisRound, round_id)
        projected_round.server_seed = "websocket-secret-seed-must-not-leak"
        projected_round.crash_point = Decimal("10.00")
    from types import SimpleNamespace
    user = SimpleNamespace(id=user_id, is_guest=False, auth_family_id=None)
    client.app.dependency_overrides[aviator_games.get_current_user] = lambda: user
    ticket_response = client.get("/api/aviator/ws-ticket")
    assert ticket_response.status_code == 200
    ticket = ticket_response.json()["data"]["ticket"]

    with client.websocket_connect(f"/ws/aviator?ticket={ticket}") as socket:
        snapshot = socket.receive_json()
        while snapshot.get("t") != "state":
            snapshot = socket.receive_json()
        assert snapshot["balance"] == 10000.0
        assert snapshot.get("crash") is None
        assert snapshot.get("server_seed") is None
        assert "crash_point" not in json.dumps(snapshot)
        assert "websocket-secret-seed-must-not-leak" not in "\n".join(
            record.getMessage() for record in caplog.records)
        assert snapshot["crash"] is None and snapshot["server_seed"] is None
        bet_key = _key()
        socket.send_json({"t": "bet", "slot": 1, "amount": "100", "idempotency_key": bet_key})
        bet_ack = socket.receive_json()
        while bet_ack.get("t") != "ack" or bet_ack.get("action") != "bet":
            bet_ack = socket.receive_json()
        assert bet_ack["data"]["ok"] and bet_ack["data"]["balance"] == 9900.0
        _activate_projected_bet(factory, user_id, round_id)
        socket.send_json({"t": "cashout", "slot": 1, "rid": round_id,
            "idempotency_key": _key()})
        cashout_ack = socket.receive_json()
        while cashout_ack.get("t") != "ack" or cashout_ack.get("action") != "cashout":
            cashout_ack = socket.receive_json()
        cashout = cashout_ack["data"]
        assert cashout["ok"]
        _assert_wallet_matches_flow(factory, user_id,
            expected_balance=Decimal("9900.00") + Decimal(str(cashout["payout"])))


@pytest.mark.parametrize("health,projected", [("down", 0), ("up", None), ("up", "behind")])
def test_bet_fails_before_debit_when_projection_is_down_missing_or_behind(
        main_wallet_player, monkeypatch, health, projected):
    factory, user_id, round_id = main_wallet_player
    monkeypatch.setattr(aviator_games.asyncio, "to_thread", _inline_to_thread)

    class ProjectionRedis:
        async def get(self, _key):
            return health
        async def hgetall(self, _key):
            return {"state": "BETTING", "round_id": str(round_id + 1)}

    monkeypatch.setattr(aviator_games.ws_manager, "_redis", ProjectionRedis())
    if projected is None:
        monkeypatch.setattr(aviator_games.aviator_persistence,
            "latest_projected_round_id", lambda: None)
    elif projected == "behind":
        monkeypatch.setattr(aviator_games.aviator_persistence,
            "latest_projected_round_id", lambda: round_id)
    result = _finish_without_event_loop(aviator_games._route_player_money_action(user_id, {
        "t": "bet", "slot": 1, "amount": "100.00", "idempotency_key": _key()
    }))
    assert result == {"ok": False,
        "error": "Aviator game temporarily unavailable. Please retry shortly."}
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        assert wallet.cash_balance == Decimal("10000.00")
        assert db.execute(select(WalletLedger.id).where(WalletLedger.user_id == user_id,
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_DEBIT.value)).first() is None
        assert db.execute(select(AviatorBet.id).where(AviatorBet.user_id == user_id)).first() is None


def test_http_bet_returns_projection_unavailable_before_debit(
        main_wallet_player, client, monkeypatch):
    factory, user_id, _round_id = main_wallet_player
    monkeypatch.setattr(aviator_games.asyncio, "to_thread", _inline_to_thread)

    class DownRedis:
        async def get(self, _key):
            return "down"
        async def hgetall(self, _key):
            return {}

    monkeypatch.setattr(aviator_games.ws_manager, "_redis", DownRedis())
    from types import SimpleNamespace
    client.app.dependency_overrides[aviator_games.get_current_user] = lambda: SimpleNamespace(
        id=user_id, is_guest=False, auth_family_id=None)
    response = client.post("/api/aviator/bet", json={
        "slot": 1, "amount": "100.00", "idempotency_key": _key()})
    assert response.status_code == 200
    assert response.json()["data"]["error"] == (
        "Aviator game temporarily unavailable. Please retry shortly.")
    with factory() as db:
        wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().one()
        assert wallet.cash_balance == Decimal("10000.00")
        assert db.execute(select(WalletLedger.id).where(WalletLedger.user_id == user_id,
            WalletLedger.entry_type == WalletEntryType.AVIATOR_BET_DEBIT.value)).first() is None
        assert db.execute(select(AviatorBet.id).where(AviatorBet.user_id == user_id)).first() is None
