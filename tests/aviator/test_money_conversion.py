from decimal import Decimal

import pytest

from app.services.aviator_money import main_amount_to_minor, minor_to_main_amount


@pytest.mark.parametrize(("minor", "expected"), [
    (0, Decimal("0.00")), (1, Decimal("0.01")), (125, Decimal("1.25")),
    (-125, Decimal("-1.25")),
])
def test_minor_to_main_amount_is_exact(minor, expected):
    assert minor_to_main_amount(minor) == expected


@pytest.mark.parametrize(("amount", "expected"), [
    ("0.004", 0), ("0.005", 1), ("1.234", 123), ("1.235", 124),
    ("-1.235", -124),
])
def test_main_amount_to_minor_rounds_half_up_to_paisa(amount, expected):
    assert main_amount_to_minor(amount) == expected


@pytest.mark.parametrize("value", [True, 1.0, "1"])
def test_minor_units_require_integer(value):
    with pytest.raises(TypeError):
        minor_to_main_amount(value)


@pytest.mark.parametrize("value", ["NaN", "Infinity", "not-money"])
def test_main_amount_rejects_non_finite_or_invalid_values(value):
    with pytest.raises(ValueError):
        main_amount_to_minor(value)
