"""Draft, inactive Road Crossing rules derived from the recorded Easy ladder."""
from __future__ import annotations

import hashlib
import json

MULTIPLIERS_BPS = (10100, 10300, 10600, 11000, 11500, 11900, 12400, 13000, 13500, 14200,
    14800, 15600, 16500, 17500, 18500, 19800, 21200, 22800, 24700, 27000,
    29600, 32800, 37000, 41100, 46400, 53900, 65000, 83600, 120800, 232400)
PROBABILITY_SCALE = 10_000_000
TARGET_RTP_BPS = 9550
SURVIVAL_THRESHOLDS = tuple(TARGET_RTP_BPS * PROBABILITY_SCALE // multiplier
    for multiplier in MULTIPLIERS_BPS)

TERMS = {
    "game_id": "road_crossing", "difficulty": "easy", "version": 1,
    "currency": "INR", "lane_count": len(MULTIPLIERS_BPS),
    "multipliers_bps": list(MULTIPLIERS_BPS),
    "survival_thresholds": list(SURVIVAL_THRESHOLDS), "probability_scale": PROBABILITY_SCALE,
    "target_rtp_bps": TARGET_RTP_BPS, "minimum_stake_minor": 1000,
    "maximum_stake_minor": 100000, "stake_increment_minor": 1000,
    "quick_stakes_minor": [1000, 5000, 10000, 50000],
    "maximum_gross_payout_minor": 2_324_000, "rounding": "gross stake * multiplier / 10000, floor to one paise",
    "commitment_seconds": 120, "idle_timeout_seconds": 300, "hard_timeout_seconds": 1800,
    "rng_protocol": "road-crossing-hmac-rejection-v1", "approval_required": True,
}
CANONICAL_TERMS = json.dumps(TERMS, sort_keys=True, separators=(",", ":"))
RULESET_HASH = hashlib.sha256(CANONICAL_TERMS.encode("ascii")).hexdigest()
RULESET_ID = "road-crossing-easy-v1"

FREE_RULESET_ID = "road-crossing-free-v1"
FREE_TERMS = {
    "game_id": "road_crossing", "mode": "FREE_PLAY", "difficulty": "free", "version": 1,
    "lane_count": len(MULTIPLIERS_BPS), "lane_scores": list(range(1, len(MULTIPLIERS_BPS) + 1)),
    "survival_thresholds": list(SURVIVAL_THRESHOLDS), "probability_scale": PROBABILITY_SCALE,
    "commitment_seconds": 120, "idle_timeout_seconds": 300, "hard_timeout_seconds": 1800,
    "rng_protocol": "road-crossing-hmac-rejection-v1", "score_policy": "One point per safe crossing; no monetary value",
}
FREE_RULESET_HASH = hashlib.sha256(json.dumps(FREE_TERMS, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()

# A previously deployed version used these two incorrect display labels while
# retaining the same free-only mechanics. Keep its exact hash recognizable so
# existing commitments and signed receipts remain verifiable.
LEGACY_FREE_TERMS = {**FREE_TERMS, "mode": "PAY", "difficulty": "easy"}
LEGACY_FREE_RULESET_HASH = hashlib.sha256(json.dumps(LEGACY_FREE_TERMS,
    sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()


def valid_free_ruleset(ruleset) -> bool:
    return (ruleset.id == FREE_RULESET_ID and ruleset.difficulty == "free" and ruleset.version == 1
        and ((ruleset.rules_hash == FREE_RULESET_HASH and ruleset.terms == FREE_TERMS)
             or (ruleset.rules_hash == LEGACY_FREE_RULESET_HASH and ruleset.terms == LEGACY_FREE_TERMS)))


def gross_payout_minor(stake_minor: int, multiplier_bps: int) -> int:
    return stake_minor * multiplier_bps // 10_000


def public_terms(terms: dict | None = None) -> dict:
    value = terms or TERMS
    thresholds = value["survival_thresholds"]
    prior = value["probability_scale"]
    conditional = []
    for threshold in thresholds:
        conditional.append({"numerator": threshold, "denominator": prior,
            "probability_bps": threshold * 10_000 // prior})
        prior = threshold
    return {**value, "conditional_survival": conditional}
