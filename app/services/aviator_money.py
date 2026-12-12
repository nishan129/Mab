"""Exact conversion between Aviator integer minor units and wallet decimals."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


CENT = Decimal("0.01")


def minor_to_main_amount(amount_minor: int) -> Decimal:
    """Convert integer paisa to rupees without passing through binary floats."""
    if isinstance(amount_minor, bool) or not isinstance(amount_minor, int):
        raise TypeError("Aviator minor amount must be an integer")
    return (Decimal(amount_minor) / Decimal(100)).quantize(CENT)


def main_amount_to_minor(amount) -> int:
    """Convert rupees to paisa, rounding half a paisa away from zero."""
    try:
        value = Decimal(str(amount))
        if not value.is_finite():
            raise InvalidOperation
        rounded = value.quantize(CENT, rounding=ROUND_HALF_UP)
        return int(rounded * 100)
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("Main wallet amount must be a finite decimal") from exc
