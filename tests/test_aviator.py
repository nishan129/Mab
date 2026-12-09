from app.services.aviator_games import _act, _crash_point, _state_msg


def test_real_money_actions_are_rejected_without_wallet_mutations():
    for action in ("bet", "cancel", "cashout"):
        assert _act(42, {"t": action, "panel": 0, "amount": 100}) == (
            "Real-money Aviator wagering is unavailable in this deployment."
        )


def test_round_result_and_state_are_server_generated():
    assert all(1.0 <= _crash_point() <= 1000.0 for _ in range(100))
    state = _state_msg()
    assert state["wagering_enabled"] is False
    assert "crash" in state
