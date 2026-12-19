"""Immutable, INR-only rules for the SAT Mini Roulette configuration v1."""
from __future__ import annotations

import hashlib
import json

WHEEL = (5, 4, 10, 6, 12, 2, 8, 7, 3, 11, 1, 9)
RED = frozenset((1, 3, 5, 8, 10, 12))
CHIPS = (1, 10, 50, 100, 500, 1000, 10000)
MAX_TOTAL_RUPEES = 10000
MIN_BET_MINOR = 100
MAX_BET_MINOR = MAX_TOTAL_RUPEES * 100
MULTIPLIERS_MILLI = {"straight": 11640, "split": 5820, "corner": 2910, "outside": 1940}

POSITIONS: dict[str, tuple[str, tuple[int, ...], int]] = {}
for n in range(1, 13):
    POSITIONS[f"straight:{n}"] = ("straight", (n,), MULTIPLIERS_MILLI["straight"])

# The reference board is two rows by six columns with non-consecutive values.
for n in (1, 3, 5, 7, 9):
    values = (n, n + 2)
    POSITIONS[f"split:{n}-{n + 2}"] = ("split", values, MULTIPLIERS_MILLI["split"])
for n in (2, 4, 6, 8, 10):
    values = (n, n + 2)
    POSITIONS[f"split:{n}-{n + 2}"] = ("split", values, MULTIPLIERS_MILLI["split"])
for n in (1, 3, 5, 7, 9, 11):
    POSITIONS[f"split:{n}-{n + 1}"] = ("split", (n, n + 1), MULTIPLIERS_MILLI["split"])
for col in range(5):
    values = tuple(sorted((2 + col * 2, 4 + col * 2, 1 + col * 2, 3 + col * 2)))
    POSITIONS[f"corner:{'-'.join(map(str, values))}"] = ("corner", values, MULTIPLIERS_MILLI["corner"])
for name, values in (("red", tuple(sorted(RED))), ("black", tuple(sorted(set(range(1, 13)) - RED))),
                      ("odd", (1, 3, 5, 7, 9, 11)), ("even", (2, 4, 6, 8, 10, 12)),
                      ("low", (1, 2, 3, 4, 5, 6)), ("high", (7, 8, 9, 10, 11, 12))):
    POSITIONS[name] = ("outside", values, MULTIPLIERS_MILLI["outside"])

assert len(POSITIONS) == 39


def config_body() -> dict:
    return {"game_id": "mini_roulette", "version": 1, "currency": "INR", "min_bet_minor": MIN_BET_MINOR,
            "max_total_minor": MAX_BET_MINOR, "chips_rupees": list(CHIPS), "wheel": list(WHEEL),
            "red_numbers": sorted(RED), "positions": {key: {"type": kind, "numbers": list(numbers),
                "multiplier_milli": multiplier} for key, (kind, numbers, multiplier) in sorted(POSITIONS.items())},
            "rtp_bps": 9700, "rng_protocol": "v1"}


CONFIG = config_body()
CONFIG_HASH = hashlib.sha256(json.dumps(CONFIG, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def validate_bets(values: list[dict]) -> tuple[list[dict], int]:
    if not isinstance(values, list) or not 1 <= len(values) <= 39:
        raise ValueError("Place at least one valid bet")
    seen, normalized, total = set(), [], 0
    for item in values:
        if not isinstance(item, dict) or set(item) != {"position_id", "stake_minor"}:
            raise ValueError("Each bet must contain a position and stake")
        position = item["position_id"]
        stake = item["stake_minor"]
        if not isinstance(position, str) or position not in POSITIONS:
            raise ValueError("Unknown roulette betting position")
        if position in seen:
            raise ValueError("Combine chips on the same position")
        if isinstance(stake, bool) or not isinstance(stake, int) or stake < MIN_BET_MINOR or stake % 100:
            raise ValueError("Every position requires a whole INR stake of at least ₹1")
        seen.add(position)
        total += stake
        if total > MAX_BET_MINOR:
            raise ValueError("Maximum total stake per spin is ₹10,000")
        kind, covered, multiplier = POSITIONS[position]
        normalized.append({"position_id": position, "bet_type": kind, "covered_numbers": list(covered),
                           "stake_minor": stake, "multiplier_milli": multiplier})
    return normalized, total


def payout_minor(bet: dict, winning_number: int) -> int:
    if winning_number in bet["covered_numbers"]:
        return int(bet["stake_minor"]) * int(bet["multiplier_milli"]) // 1000
    return 0
