"""SMS delivery and one-time verification for login and initial phone binding."""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta
from typing import Protocol
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException
from sqlalchemy import case, delete, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import settings
from app.models.auth_state import SmsRateBucket, SmsVerificationChallenge
from app.services.request_limits import reserve


OTP_TTL_SECONDS = 300
RATE_WINDOW_SECONDS = 900
SEND_LIMITS = (3, 12)
ATTEMPT_LIMITS = (5, 30)
LOGIN_SCOPE = "login"


class SmsProvider(Protocol):
    def send_verification_code(self, phone: str, code: str) -> None: ...


class HttpSmsProvider:
    """Forward a verification message to an operator-configured SMS relay."""

    def __init__(self, url: str, token: str):
        self._url = url
        self._token = token

    def send_verification_code(self, phone: str, code: str) -> None:
        with httpx.Client(timeout=httpx.Timeout(5, connect=2), trust_env=False) as client:
            response = client.post(
                self._url,
                headers={"Authorization": f"Bearer {self._token}"},
                json={"to": f"+{phone}", "code": code, "expiresIn": OTP_TTL_SECONDS},
            )
            response.raise_for_status()


def get_sms_provider() -> SmsProvider:
    url = settings.SMS_OTP_PROVIDER_URL or ""
    token = settings.SMS_OTP_PROVIDER_TOKEN
    try:
        parsed = urlsplit(url)
        if (parsed.scheme == "https" and parsed.hostname and not parsed.username
                and not parsed.password and not parsed.query and not parsed.fragment
                and token and token.get_secret_value().strip()):
            return HttpSmsProvider(url, token.get_secret_value())
    except ValueError:
        pass
    raise HTTPException(status_code=503, detail="SMS delivery is unavailable")


def require_sms_enabled() -> None:
    if not settings.SMS_OTP_ENABLED:
        raise HTTPException(status_code=404, detail="SMS verification is disabled")


def binding_scope(user_id: int) -> str:
    return f"bind:{user_id}"


def _digest(*parts: str) -> str:
    message = "\0".join(("sat-sms-v1", *parts)).encode()
    return hmac.new(settings.SECRET_KEY.get_secret_value().encode(), message, hashlib.sha256).hexdigest()


def _reserve_rate_budget(
    db: Session, operation: str, phone: str, ip: str, limits: tuple[int, int],
) -> None:
    reserve(f"otp-{operation}", ip, phone, policy=(RATE_WINDOW_SECONDS, *limits))
    # Shared across instances and independent of the challenge. Resends never change
    # the verification counters. Retain these counters across Redis resets and rollout.
    now = datetime.utcnow()
    expires_at = now + timedelta(seconds=RATE_WINDOW_SECONDS)
    for dimension, value, maximum in (("phone", phone, limits[0]), ("ip", ip, limits[1])):
        key = _digest("rate", operation, dimension, value)
        expired = SmsRateBucket.expires_at <= now
        statement = insert(SmsRateBucket).values(key=key, count=1, expires_at=expires_at)
        reserved = db.scalar(statement.on_conflict_do_update(
            index_elements=[SmsRateBucket.key],
            set_={
                "count": case((expired, 1), else_=SmsRateBucket.count + 1),
                "expires_at": case((expired, expires_at), else_=SmsRateBucket.expires_at),
            },
            where=or_(expired, SmsRateBucket.count < maximum),
        ).returning(SmsRateBucket.key))
        if reserved is None:
            db.rollback()
            raise HTTPException(
                status_code=429, detail="Too many SMS requests. Try again later.",
                headers={"Retry-After": str(RATE_WINDOW_SECONDS)},
            )
    db.commit()


def send_code(db: Session, phone: str, scope: str, ip: str) -> None:
    require_sms_enabled()
    provider = get_sms_provider()
    _reserve_rate_budget(db, "send", phone, ip, SEND_LIMITS)
    code = f"{secrets.randbelow(100_000_000):08d}"
    generation = secrets.token_hex(16)
    values = {
        "generation": generation,
        "code_hash": _digest("challenge", phone, scope, generation, code),
        "expires_at": datetime.utcnow() + timedelta(seconds=OTP_TTL_SECONDS),
    }
    db.execute(insert(SmsVerificationChallenge).values(phone=phone, scope=scope, **values)
        .on_conflict_do_update(
            index_elements=[SmsVerificationChallenge.phone, SmsVerificationChallenge.scope],
            set_=values,
        ))
    db.commit()
    try:
        provider.send_verification_code(phone, code)
    except Exception:
        # A failed delivery must not leave a usable challenge or erase a newer resend.
        db.execute(delete(SmsVerificationChallenge).where(
            SmsVerificationChallenge.phone == phone,
            SmsVerificationChallenge.scope == scope,
            SmsVerificationChallenge.generation == generation,
        ))
        db.commit()
        raise HTTPException(status_code=503, detail="SMS delivery is unavailable") from None


def consume_code(db: Session, phone: str, scope: str, code: object, ip: str) -> None:
    """Consume within the caller's transaction, alongside its login or phone write."""
    require_sms_enabled()
    _reserve_rate_budget(db, "verify", phone, ip, ATTEMPT_LIMITS)
    challenge = db.scalar(select(SmsVerificationChallenge).where(
        SmsVerificationChallenge.phone == phone,
        SmsVerificationChallenge.scope == scope,
    ).with_for_update())
    candidate = str(code) if type(code) in (int, str) else ""
    if (challenge is None or challenge.expires_at <= datetime.utcnow()
            or len(candidate) != 8 or not candidate.isascii() or not candidate.isdigit()
            or not hmac.compare_digest(
                challenge.code_hash, _digest("challenge", phone, scope, challenge.generation, candidate),
            )):
        db.rollback()
        raise HTTPException(status_code=400, detail="Invalid or expired SMS verification code")
    db.delete(challenge)
