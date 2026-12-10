"""Deterministic, verifiable Aviator round outcome generation."""
from __future__ import annotations

import hashlib
import hmac
import math
import os
from decimal import Decimal, ROUND_DOWN, localcontext

AVIATOR_HOUSE_EDGE = Decimal(os.getenv("AVIATOR_HOUSE_EDGE", "0.03"))
AVIATOR_GROWTH_RATE = float(os.getenv("AVIATOR_GROWTH_RATE", os.getenv("AVIATOR_GROWTH", "0.1")))
MAX_CRASH_POINT = Decimal("50.00")

if not Decimal("0") <= AVIATOR_HOUSE_EDGE < Decimal("1"):
    raise RuntimeError("AVIATOR_HOUSE_EDGE must be in [0, 1)")
if not math.isfinite(AVIATOR_GROWTH_RATE) or AVIATOR_GROWTH_RATE <= 0:
    raise RuntimeError("AVIATOR_GROWTH_RATE must be positive and finite")


def generate_crash_point(
    server_seed: str | bytes,
    client_seed: str = "aviator-client-v1",
    nonce: int = 0,
    house_edge: Decimal | str | float = AVIATOR_HOUSE_EDGE,
) -> float:
    """Generate a deterministic crash point in [1.00, 50.00].

    The first 64 bits of HMAC-SHA256 provide a uniform input to the standard
    edge-adjusted crash formula. Keep the server seed private until the round
    is settled; publish its SHA-256 commitment before betting opens.
    """
    if nonce < 0:
        raise ValueError("nonce must be non-negative")
    seed = server_seed.encode("utf-8") if isinstance(server_seed, str) else server_seed
    digest = hmac.new(seed, f"{client_seed}:{nonce}".encode("utf-8"), hashlib.sha256).digest()
    uniform = Decimal(int.from_bytes(digest[:8], "big")) / Decimal(2**64)
    edge = Decimal(str(house_edge))
    if not edge.is_finite() or edge < 0 or edge >= 1:
        raise ValueError("house_edge must be in [0, 1)")
    with localcontext() as ctx:
        ctx.prec = 60
        raw = Decimal(100) * (Decimal(1) - edge) / (Decimal(1) - uniform)
        rounded = (raw.to_integral_value(rounding=ROUND_DOWN) / Decimal(100)).quantize(Decimal("0.01"))
    return float(min(MAX_CRASH_POINT, max(Decimal("1.00"), rounded)))


def multiplier(elapsed_seconds: float, growth_rate: float = AVIATOR_GROWTH_RATE) -> float:
    """Return e^(K*t), with negative elapsed time treated as zero."""
    elapsed = max(0.0, float(elapsed_seconds))
    rate = float(growth_rate)
    if not math.isfinite(elapsed) or not math.isfinite(rate) or rate <= 0:
        raise ValueError("elapsed time must be finite and growth_rate must be positive")
    try:
        return math.exp(rate * elapsed)
    except OverflowError:
        return math.inf


def time_to_crash(crash_point: float, growth_rate: float = AVIATOR_GROWTH_RATE) -> float:
    """Return ln(crash_point)/K, the exact scheduled flight duration."""
    point, rate = float(crash_point), float(growth_rate)
    if not math.isfinite(point) or point < 1.0 or not math.isfinite(rate) or rate <= 0:
        raise ValueError("crash_point must be >= 1 and growth_rate must be positive")
    return math.log(point) / rate


def commitment(server_seed: str | bytes) -> str:
    """Return the public SHA-256 commitment for a private round seed."""
    seed = server_seed.encode("utf-8") if isinstance(server_seed, str) else server_seed
    return hashlib.sha256(seed).hexdigest()
