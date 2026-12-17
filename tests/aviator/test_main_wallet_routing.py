from types import SimpleNamespace

import pytest

from app.services import aviator_games


def _complete_without_event_loop(coroutine):
    try:
        coroutine.send(None)
    except StopIteration as result:
        return result.value
    raise AssertionError("test coroutine unexpectedly yielded to an event loop")


async def _immediate_to_thread(function, *args, **kwargs):
    return function(*args, **kwargs)


@pytest.mark.parametrize("wallet_mode", ["main", "legacy"])
def test_new_bet_always_uses_postgres_for_both_wallet_mode_values(monkeypatch, wallet_mode):
    request = {"t": "bet", "round_id": 12, "slot": 1, "amount": 50,
        "idempotency_key": "mode-independent-bet-1234"}
    calls = []
    def postgres_bet(user_id, data):
        calls.append((user_id, data))
        return {"ok": True, "action": "bet", "wallet_mode": "main", "round_id": 12,
            "balance": 50, "bet": {"id": 1, "status": "active"}}

    monkeypatch.setattr(aviator_games.settings, "AVIATOR_WALLET_MODE", wallet_mode)
    monkeypatch.setattr(aviator_games.asyncio, "to_thread", _immediate_to_thread)
    monkeypatch.setattr(aviator_games, "_main_bet_cancel_transaction", postgres_bet)
    monkeypatch.setattr(aviator_games.ws_manager, "_redis", None)

    result = _complete_without_event_loop(aviator_games._route_player_money_action(71, request))
    assert result["ok"] and result["wallet_mode"] == "main"
    assert result["bet"]["status"] == "active"
    assert calls == [(71, request)]


@pytest.mark.parametrize("wallet_mode", ["main", "legacy"])
@pytest.mark.parametrize("action", ["cancel", "cashout"])
def test_new_main_bet_settlement_uses_postgres_for_both_modes(monkeypatch, wallet_mode, action):
    request = {"t": action, "slot": 1, ("round_id" if action == "cancel" else "rid"): 12,
        "idempotency_key": "mode-independent-action-123"}
    existing = SimpleNamespace(id=8, wallet_mode="main", redis_registration_state="registered")
    calls = []
    def postgres_action(user_id, data):
        calls.append((user_id, data))
        return {"ok": True, "action": action, "wallet_mode": "main", "round_id": 12,
            "balance": 75, "bet": {"id": 8, "status": "won" if action == "cashout" else "cancelled"}}

    monkeypatch.setattr(aviator_games.settings, "AVIATOR_WALLET_MODE", wallet_mode)
    monkeypatch.setattr(aviator_games.asyncio, "to_thread", _immediate_to_thread)
    if action == "cancel":
        monkeypatch.setattr(aviator_games, "_current_main_bet", lambda *_: existing)
        monkeypatch.setattr(aviator_games, "_main_bet_cancel_transaction", postgres_action)
    else:
        monkeypatch.setattr(aviator_games, "_main_bet_for_cashout", lambda *_: existing)
        monkeypatch.setattr(aviator_games, "_main_cashout_transaction", postgres_action)

    result = _complete_without_event_loop(aviator_games._route_player_money_action(71, request))
    assert result["ok"] and result["wallet_mode"] == "main"
    assert calls == [(71, request)]


@pytest.mark.parametrize("action", ["cancel", "cashout"])
def test_existing_legacy_bets_keep_redis_settlement(monkeypatch, action):
    request = {"t": action, "slot": 2, ("round_id" if action == "cancel" else "rid"): 12,
        "idempotency_key": "legacy-settlement-key-123"}
    legacy = SimpleNamespace(id=9, wallet_mode="legacy")
    calls = []
    async def settle(user_id, data, op, panel, key):
        calls.append((user_id, data, op, panel, key))
        return {"ok": True, "wallet_mode": "legacy", "bet": {"status": "won"}}

    monkeypatch.setattr(aviator_games.settings, "AVIATOR_WALLET_MODE", "main")
    monkeypatch.setattr(aviator_games.asyncio, "to_thread", _immediate_to_thread)
    if action == "cancel":
        monkeypatch.setattr(aviator_games, "_current_main_bet", lambda *_: None)
        monkeypatch.setattr(aviator_games, "_legacy_bet_for_cancel", lambda *_: legacy)
    else:
        monkeypatch.setattr(aviator_games, "_main_bet_for_cashout", lambda *_: None)
        monkeypatch.setattr(aviator_games, "_legacy_bet_for_cashout", lambda *_: legacy)
    monkeypatch.setattr(aviator_games, "_legacy_redis_settlement", settle)

    result = _complete_without_event_loop(aviator_games._route_player_money_action(71, request))
    assert result["ok"] and result["wallet_mode"] == "legacy"
    assert calls and calls[0][2:4] == (action, 2)


def test_main_cancel_never_uses_redis_registration_repair(monkeypatch):
    request = {"t": "cancel", "round_id": 12, "slot": 1, "idempotency_key": "no-redis-cancel-key-123"}
    existing = SimpleNamespace(id=10, wallet_mode="main", status="active")
    calls = []
    def postgres_cancel(user_id, data):
        calls.append((user_id, data))
        return {"ok": True, "wallet_mode": "main"}

    monkeypatch.setattr(aviator_games.asyncio, "to_thread", _immediate_to_thread)
    monkeypatch.setattr(aviator_games, "_current_main_bet", lambda *_: existing)
    monkeypatch.setattr(aviator_games, "_main_bet_cancel_transaction", postgres_cancel)

    result = _complete_without_event_loop(aviator_games._route_player_money_action(71, request))
    assert result["ok"] and calls == [(71, request)]


@pytest.mark.parametrize("wallet_mode", ["main", "legacy"])
def test_auto_bets_cannot_create_a_legacy_wager(monkeypatch, wallet_mode):
    setting = SimpleNamespace(enabled=True)
    monkeypatch.setattr(aviator_games.settings, "AVIATOR_WALLET_MODE", wallet_mode)
    assert "unavailable" in aviator_games._update_auto_bet(71, {"enabled": True})
    assert aviator_games._queue_one_auto_bet(None, setting, 12, None) is None
    assert setting.enabled is False
