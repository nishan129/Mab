"""Money is stored as integer cents (1.00 credit = 100). Never floats: floats cannot represent
0.10 exactly and drift over many additions. Payout multipliers are integer basis points
(10000 bps = 1.00x), so every payout is exact integer arithmetic (floored)."""
from decimal import Decimal, InvalidOperation

from app.exceptions import AppException


def to_cents(value) -> int:
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise AppException(422, "Invalid amount", "ERR_INVALID_AMOUNT")
    if not d.is_finite() or d <= 0 or d != d.quantize(Decimal("0.01")):
        raise AppException(422, "Amount must be positive with at most 2 decimals", "ERR_INVALID_AMOUNT")
    return int(d * 100)


def from_cents(cents: int) -> float:
    return cents / 100


def payout_cents(stake_cents: int, multiplier_bps: int) -> int:
    return stake_cents * multiplier_bps // 10_000
