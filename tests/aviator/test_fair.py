import math

import pytest

from app.services.aviator_fair import commitment, generate_crash_point, multiplier, time_to_crash


def test_crash_generation_is_reproducible_and_committed():
    assert generate_crash_point("server-seed", "client-seed", 19) == generate_crash_point(
        "server-seed", "client-seed", 19
    )
    assert generate_crash_point("server-seed", "client-seed", 19) != generate_crash_point(
        "server-seed", "client-seed", 20
    )
    assert commitment("server-seed") == commitment(b"server-seed")


def test_crash_distribution_is_bounded_and_has_configured_edge():
    values = [generate_crash_point("distribution-seed", "test", nonce) for nonce in range(10_000)]
    assert all(1.0 <= value <= 50.0 for value in values)
    # With a 3% edge, the uncapped distribution crashes before 2x about 51.5% of the time.
    under_two = sum(value < 2.0 for value in values) / len(values)
    assert under_two == pytest.approx(0.515, abs=0.025)
    assert sum(value == 50.0 for value in values) > 0


def test_multiplier_and_time_to_crash_are_inverse_functions():
    growth = 0.1
    point = 2.75
    seconds = time_to_crash(point, growth)
    assert multiplier(seconds, growth) == pytest.approx(point)
    assert multiplier(0, growth) == 1.0
    assert multiplier(-3, growth) == 1.0
    assert math.isclose(time_to_crash(1.0, growth), 0.0)


@pytest.mark.parametrize("point", [0.99, math.inf, math.nan])
def test_invalid_crash_points_are_rejected(point):
    with pytest.raises(ValueError):
        time_to_crash(point)
