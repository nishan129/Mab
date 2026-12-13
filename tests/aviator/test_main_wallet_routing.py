from types import SimpleNamespace

from app.services import aviator_games


def _complete_without_event_loop(coroutine):
    try:
        coroutine.send(None)
    except StopIteration as result:
        return result.value
    raise AssertionError("test coroutine unexpectedly yielded to an event loop")


def test_main_mode_rejects_guest_before_wallet_or_redis(monkeypatch):
    monkeypatch.setattr(aviator_games.settings, "AVIATOR_WALLET_MODE", "main")
    monkeypatch.setattr(aviator_games.ws_manager, "_redis", None)
    result = _complete_without_event_loop(aviator_games._redis_player_action(-123, {
        "t": "bet", "slot": 1, "amount": 1, "idempotency_key": "guest-key-12345678"}))
    assert result["ok"] is False
    assert "Sign in" in result["error"]


def test_main_mode_bet_uses_postgres_when_redis_is_unavailable(monkeypatch):
    async def immediate_to_thread(function, *args, **kwargs):
        return function(*args, **kwargs)

    calls = []
    def postgres_bet(*args):
        calls.append(args)
        return {"ok": True, "action": "bet", "round_id": 12, "balance": 90,
            "bet": {"id": 1, "status": "queued"}}
    monkeypatch.setattr(aviator_games.settings, "AVIATOR_WALLET_MODE", "main")
    monkeypatch.setattr(aviator_games.asyncio, "to_thread", immediate_to_thread)
    monkeypatch.setattr(aviator_games, "_main_bet_cancel_transaction", postgres_bet)
    async def no_publish(*_args, **_kwargs):
        return None
    monkeypatch.setattr(aviator_games, "_push_wallet_updates", no_publish)
    monkeypatch.setattr(aviator_games, "_push_all", no_publish)
    monkeypatch.setattr(aviator_games.ws_manager, "_redis", None)
    result = _complete_without_event_loop(aviator_games._redis_player_action(55, {
        "t": "bet", "slot": 1, "amount": 10, "idempotency_key": "redis-outage-key-1234"}))
    assert result["ok"] is True and result["balance"] == 90
    assert len(calls) == 1


def test_main_mode_cashout_uses_postgres_transaction(monkeypatch):
    async def immediate_to_thread(function, *args, **kwargs):
        return function(*args, **kwargs)

    monkeypatch.setattr(aviator_games.settings, "AVIATOR_WALLET_MODE", "main")
    monkeypatch.setattr(aviator_games.asyncio, "to_thread", immediate_to_thread)
    called = []
    def main_cashout(*args):
        called.append(args)
        return {"ok": True, "action": "cashout", "round_id": 10, "balance": 100,
            "bet": {"id": 1, "status": "won"}, "payout": 10}
    monkeypatch.setattr(aviator_games, "_main_cashout_transaction", main_cashout)
    async def no_publish(*_args, **_kwargs):
        return None
    monkeypatch.setattr(aviator_games, "_push_wallet_updates", no_publish)
    monkeypatch.setattr(aviator_games, "_push_all", no_publish)
    monkeypatch.setattr(aviator_games.ws_manager, "_redis", None)
    result = _complete_without_event_loop(aviator_games._redis_player_action(55, {
        "t": "cashout", "slot": 1, "rid": 10, "idempotency_key": "cashout-key-123456"}))
    assert result["ok"] and result["payout"] == 10
    assert len(called) == 1


def test_main_bet_mode_survives_flag_flip_for_cancel(monkeypatch):
    async def immediate_to_thread(function, *args, **kwargs):
        return function(*args, **kwargs)

    async def main_cancel(*_args):
        return {"ok": False, "error": "cancel unavailable"}

    monkeypatch.setattr(aviator_games.settings, "AVIATOR_WALLET_MODE", "legacy")
    monkeypatch.setattr(aviator_games.asyncio, "to_thread", immediate_to_thread)
    monkeypatch.setattr(aviator_games, "_main_action_record", lambda *_: None)
    monkeypatch.setattr(aviator_games, "_current_main_bet", lambda *_: SimpleNamespace(wallet_mode="main"))
    monkeypatch.setattr(aviator_games, "_main_mode_cancel", main_cancel)
    result = _complete_without_event_loop(aviator_games._redis_player_action(55, {
        "t": "cancel", "slot": 1, "idempotency_key": "cancel-key-1234567"}))
    assert result == {"ok": False, "error": "cancel unavailable"}
