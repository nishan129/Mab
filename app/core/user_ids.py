"""Generate UUID v7 identifiers on Python versions without uuid.uuid7."""
import secrets
import time
import uuid


def new_user_id() -> uuid.UUID:
    timestamp_ms = time.time_ns() // 1_000_000
    random_bits = secrets.randbits(74)
    random_a = random_bits >> 62
    random_b = random_bits & ((1 << 62) - 1)
    return uuid.UUID(int=(timestamp_ms << 80) | (7 << 76)
                     | (random_a << 64) | (2 << 62) | random_b)
