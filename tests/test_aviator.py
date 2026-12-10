import math
from decimal import Decimal

import pytest

from app.models.aviator import AviatorBet
from app.services.aviator_games import MIN_BET, MAX_BET, _crash_point, _money, _multiplier, _state_msg


def test_round_result_and_state_are_server_generated():
    assert all(1.0 <= _crash_point() <= 1000.0 for _ in range(100))
    state = _state_msg()
    assert state["wagering_enabled"] is True
    assert "crash" in state


def test_bet_amount_is_server_bounded_and_rounded():
    assert _money("1") == Decimal("1.00") == MIN_BET
    assert _money("100.005") == Decimal("100.01")
    assert _money("5000") == MAX_BET
    for invalid in ("0.99", "5000.01", "NaN", "Infinity", "not-money"):
        with pytest.raises(ValueError):
            _money(invalid)


def test_bet_table_enforces_one_panel_per_user_per_round():
    constraints = {constraint.name: constraint for constraint in AviatorBet.__table__.constraints}
    unique = constraints["uq_aviator_bet_round_user_panel"]
    assert [column.name for column in unique.columns] == ["round_id", "user_id", "panel"]


def test_stale_running_round_multiplier_does_not_overflow():
    assert math.isinf(_multiplier(10_000))
    assert _multiplier(10_000) >= 1000.0
