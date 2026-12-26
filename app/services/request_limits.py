"""Distributed request budgets for authentication and wallet operations."""

import hashlib
import hmac
from functools import lru_cache

from fastapi import HTTPException
from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

from app.config import settings

# (window seconds, per account, per IP). Aliases share a budget.
POLICIES = {
    "auth-entry": (900, 120, 120),
    "register": (900, 5, 20),
    "login": (900, 10, 30),
    "refresh": (60, 30, 180),
    "otp-entry": (900, 60, 60),
    "step-up": (900, 8, 60),
    "password-change": (900, 8, 60),
    "payment": (60, 20, 200),
    "withdrawal": (60, 12, 120),
    "wallet": (60, 30, 240),
    "financial-read": (60, 120, 900),
    "bet": (10, 20, 200),
    "aviator": (10, 20, 200),
    "arcade": (10, 45, 360),
    "reward": (60, 12, 120),
    "payment-webhook": (60, 600, 600),
    "admin-finance": (60, 30, 180),
}

# Check and reserve both dimensions together. A blocked request cannot exhaust
# another dimension or extend the window. The keys share a Redis Cluster slot.
_RESERVE = """
local retry = 0
for i, key in ipairs(KEYS) do
    if tonumber(redis.call('GET', key) or '0') >= tonumber(ARGV[i + 1]) then
        local ttl = redis.call('TTL', key)
        if ttl < 0 then
            redis.call('EXPIRE', key, tonumber(ARGV[1]))
            ttl = tonumber(ARGV[1])
        end
        retry = math.max(retry, ttl, 1)
    end
end
if retry > 0 then return retry end
for _, key in ipairs(KEYS) do
    local count = redis.call('INCR', key)
    if count == 1 or redis.call('TTL', key) < 0 then
        redis.call('EXPIRE', key, tonumber(ARGV[1]))
    end
end
return 0
"""


@lru_cache(maxsize=2)
def _redis(dsn: str) -> Redis:
    return Redis.from_url(dsn, socket_connect_timeout=0.5, socket_timeout=0.5,
                          retry=Retry(NoBackoff(), 0))


def _client() -> Redis:
    if settings.REDIS_URL is None:
        raise ValueError("Redis is unavailable")
    return _redis(settings.REDIS_URL.get_secret_value())


def client_ip(connection) -> str:
    # Use the ASGI peer after trusted proxy processing. Do not parse forwarding
    # headers in application code.
    return connection.client.host if connection.client else "unknown"


def _fingerprint(value: str) -> str:
    return hmac.new(settings.SECRET_KEY.get_secret_value().encode(), value.encode(),
                    hashlib.sha256).hexdigest()


def reserve(bucket: str, ip: str, account: str | int | None,
            *, policy: tuple[int, int, int] | None = None) -> None:
    window, account_limit, ip_limit = policy or POLICIES[bucket]
    prefix = f"sat:limits:{{{bucket}}}"
    keys = [f"{prefix}:ip:{_fingerprint(ip)}"]
    limits = [ip_limit]
    if account is not None:
        keys.append(f"{prefix}:account:{_fingerprint(str(account))}")
        limits.append(account_limit)
    try:
        retry = _client().eval(
            _RESERVE, len(keys), *keys, window, *limits,
        )
    except (RedisError, ValueError):
        raise HTTPException(503, "Request verification is temporarily unavailable") from None
    if retry:
        raise HTTPException(429, "Too many requests. Try again later.", headers={"Retry-After": str(retry)})
