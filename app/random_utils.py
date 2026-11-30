from collections.abc import Callable


def randbelow(n: int, next_byte: Callable[[], int]) -> int:
    """Return a uniform integer in [0, n) using rejection sampling.

    `next_byte` supplies deterministic or cryptographic bytes from the caller's
    chosen source. Rejecting the biased tail avoids modulo bias.
    """
    if n <= 0:
        raise ValueError("n must be positive")
    if n == 1:
        return 0
    nbytes = (n.bit_length() + 7) // 8
    limit = (256 ** nbytes // n) * n
    while True:
        value = int.from_bytes(bytes(next_byte() for _ in range(nbytes)), "big")
        if value < limit:
            return value % n
