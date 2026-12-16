import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.models.aviator import AviatorAction, AviatorBet
from app.models.aviator_redis import AviatorEngineEpoch, AviatorRedisRound, AviatorRedisWallet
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
        def hgetall(self, _key):
            return {"state": "BETTING", "round_id": str(rid), "epoch": "0"}

    monkeypatch.setattr(aviator_games.ws_manager, "_redis", RedisRoundSnapshot())
    now = datetime.utcnow()
    original_anchor = None
    epoch_created = False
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
            epoch_created = True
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
            if epoch_created:
                db.delete(epoch)
            else:
                epoch.wallet_stream_anchor = original_anchor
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
        main_wallet_player, client, monkeypatch):
    factory, user_id, round_id = main_wallet_player
    monkeypatch.setattr(aviator_games.ws_manager, "_redis", None)
    from types import SimpleNamespace
    user = SimpleNamespace(id=user_id, is_guest=False, auth_family_id=None)
    client.app.dependency_overrides[aviator_games.get_current_user] = lambda: user

    state_response = client.get("/api/aviator/state")
    assert state_response.status_code == 200
    assert state_response.json()["balance"] == 10000.0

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
        main_wallet_player, client, monkeypatch):
    factory, user_id, round_id = main_wallet_player
    monkeypatch.setattr(aviator_games.ws_manager, "_redis", None)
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
