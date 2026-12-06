"""Seeded, verifiable RNG for lottery draws (drop-in for app/services/lottery_rng.py).

Design
------
* Per-period seed: 256 bits from the OS CSPRNG (``secrets``). Unpredictable, never reused.
* Stream: HMAC-SHA256 in counter mode keyed by the seed (HMAC-DRBG style).
  The HMAC message is length-unambiguous (NUL-separated, domain-tagged, counter-suffixed),
  so different (game, issue, label) tuples can never collide into the same stream.
* Sampling: rejection sampling over 64-bit words, so there is no modulo bias and
  every value in [0, upper) is exactly equally likely.
* Deterministic given the seed, so a revealed seed lets anyone re-verify a result
  against the published SHA-256 commitment.
"""
import hashlib
import hmac
import secrets
from typing import List

SEED_BYTES = 32
_DOMAIN = b"lottery-rng-v2"
_WORD_BITS = 64
_WORD_SPACE = 1 << _WORD_BITS


def new_seed() -> str:
    """Fresh 256-bit seed as 64 hex chars."""
    return secrets.token_hex(SEED_BYTES)


def commitment(seed_hex: str) -> str:
    return hashlib.sha256(bytes.fromhex(seed_hex)).hexdigest()


class SeededStream:
    """Deterministic byte stream derived from (seed, game_type, issue_number, label)."""

    __slots__ = ("_key", "_ctx", "_counter", "_buf")

    def __init__(self, seed_hex: str, game_type: str, issue_number: str, label: str):
        self._key = bytes.fromhex(seed_hex)
        self._ctx = b"\x00".join(
            (_DOMAIN, game_type.encode("utf-8"), issue_number.encode("utf-8"), label.encode("utf-8"))
        ) + b"\x00"
        self._counter = 0
        self._buf = b""

    def read(self, n: int) -> bytes:
        while len(self._buf) < n:
            self._buf += hmac.new(
                self._key, self._ctx + self._counter.to_bytes(8, "big"), hashlib.sha256
            ).digest()
            self._counter += 1
        out, self._buf = self._buf[:n], self._buf[n:]
        return out


def uniform_int(stream: SeededStream, upper: int) -> int:
    """Unbiased integer in [0, upper) via rejection sampling."""
    if upper <= 0:
        raise ValueError("upper must be positive")
    if upper == 1:
        return 0
    limit = _WORD_SPACE - (_WORD_SPACE % upper)  # largest multiple of upper <= 2**64
    while True:
        word = int.from_bytes(stream.read(_WORD_BITS // 8), "big")
        if word < limit:
            return word % upper


def draw_int(seed_hex: str, game_type: str, issue_number: str, label: str, upper: int) -> int:
    return uniform_int(SeededStream(seed_hex, game_type, issue_number, label), upper)


def _chi_square(counts: List[int], expected: float) -> float:
    return sum((c - expected) ** 2 / expected for c in counts)


if __name__ == "__main__":
    # Quick self-test: distribution, per-issue variation, and determinism.
    N = 60_000
    for upper, crit in ((10, 21.67), (6, 15.09)):  # chi-square critical values, p=0.01
        counts = [0] * upper
        for i in range(N):
            counts[draw_int(new_seed(), "wingo_1min", f"2026120600{i:04d}", "number", upper)] += 1
        chi = _chi_square(counts, N / upper)
        print(f"upper={upper}: chi2={chi:.2f} (fail if > {crit}) -> {'OK' if chi < crit else 'SUSPECT'}")

    s = new_seed()
    a = [draw_int(s, "k3_1min", "202612060001", f"die-{i}", 6) for i in range(3)]
    b = [draw_int(s, "k3_1min", "202612060001", f"die-{i}", 6) for i in range(3)]
    assert a == b, "same seed must reproduce the same draw"
    other = {draw_int(new_seed(), "k3_1min", "202612060001", "die-0", 1 << 32) for _ in range(1000)}
    assert len(other) > 990, "fresh seeds must give varied output"
    print("determinism + variation checks OK")