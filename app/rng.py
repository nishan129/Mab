"""Auditable, unbiased randomness.

Per round we create a secret `server_seed` with `secrets` (OS CSPRNG) and publish only its
SHA-256 *commitment* while betting is open. The result is derived from the seed with
HMAC-SHA256 as a deterministic stream. After settlement the seed is revealed, so anyone can
(1) check sha256(seed) == commitment and (2) recompute the exact result.

`randbelow` uses rejection sampling, so there is no modulo bias.
"""
import hashlib
import hmac
import secrets
from typing import MutableSequence


def new_server_seed() -> str:
    return secrets.token_hex(32)


def commitment(server_seed: str) -> str:
    return hashlib.sha256(bytes.fromhex(server_seed)).hexdigest()


class SeededStream:
    def __init__(self, server_seed: str, label: str):
        self._key = bytes.fromhex(server_seed)
        self._label = label.encode()
        self._counter = 0
        self._buf = b""

    def _next_byte(self) -> int:
        if not self._buf:
            msg = self._label + b":" + str(self._counter).encode()
            self._buf = hmac.new(self._key, msg, hashlib.sha256).digest()
            self._counter += 1
        b, self._buf = self._buf[0], self._buf[1:]
        return b

    def randbelow(self, n: int) -> int:
        """Uniform integer in [0, n)."""
        if n <= 0:
            raise ValueError("n must be positive")
        if n == 1:
            return 0
        nbytes = (n.bit_length() + 7) // 8
        limit = (256 ** nbytes // n) * n          # reject values in the biased tail
        while True:
            v = int.from_bytes(bytes(self._next_byte() for _ in range(nbytes)), "big")
            if v < limit:
                return v % n

    def shuffle(self, items: MutableSequence) -> None:
        """Fisher-Yates: every permutation is equally likely."""
        for i in range(len(items) - 1, 0, -1):
            j = self.randbelow(i + 1)
            items[i], items[j] = items[j], items[i]
