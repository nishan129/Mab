"""Shared Redis throttling for password login attempts."""
from __future__ import annotations

import hashlib
import hmac
from functools import lru_cache

from fastapi import HTTPException
from redis import Redis
from redis.exceptions import RedisError

from app.config import settings

WINDOW_SECONDS = 15 * 60
MAX_PER_IP = 30
MAX_PER_PHONE = 10


@lru_cache(maxsize=1)
def _redis_client() -> Redis:
    if not settings.REDIS_URL:
        raise RuntimeError("Redis is required for shared login throttling")
    return Redis.from_url(settings.REDIS_URL.get_secret_value(), socket_connect_timeout=1, socket_timeout=1)


def _key_fingerprint(value: str) -> str:
    return hmac.new(settings.SECRET_KEY.get_secret_value().encode(), value.encode(), hashlib.sha256).hexdigest()


def _keys(phone: str, client_ip: str) -> tuple[str, str]:
    return (f"sat:auth:login:ip:{_key_fingerprint(client_ip)}",
            f"sat:auth:login:phone:{_key_fingerprint(phone)}")


def _client() -> Redis:
    try:
        return _redis_client()
    except (RedisError, RuntimeError):
        raise HTTPException(status_code=503, detail="Login is temporarily unavailable") from None


def enforce_phone_login_limit(phone: str, client_ip: str) -> None:
    """Check shared failure counters without penalizing successful logins."""
    if settings.ENVIRONMENT.lower() != "production":
        return
    ip_key, phone_key = _keys(phone, client_ip)
    try:
        counts = _client().mget(ip_key, phone_key)
    except RedisError:
        raise HTTPException(status_code=503, detail="Login is temporarily unavailable") from None
    if int(counts[0] or 0) >= MAX_PER_IP or int(counts[1] or 0) >= MAX_PER_PHONE:
        raise HTTPException(status_code=429, detail="Too many login attempts. Try again later.")


def record_failed_phone_login(phone: str, client_ip: str) -> None:
    if settings.ENVIRONMENT.lower() != "production":
        return
    ip_key, phone_key = _keys(phone, client_ip)
    script = """
    local ip_count = redis.call('INCR', KEYS[1])
    if ip_count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
    local phone_count = redis.call('INCR', KEYS[2])
    if phone_count == 1 then redis.call('EXPIRE', KEYS[2], ARGV[1]) end
    if ip_count > tonumber(ARGV[2]) or phone_count > tonumber(ARGV[3]) then return 0 end
    return 1
    """
    try:
        allowed = _client().eval(script, 2, ip_key, phone_key,
            WINDOW_SECONDS, MAX_PER_IP, MAX_PER_PHONE)
    except RedisError:
        raise HTTPException(status_code=503, detail="Login is temporarily unavailable") from None
    if not allowed:
        raise HTTPException(status_code=429, detail="Too many login attempts. Try again later.")
