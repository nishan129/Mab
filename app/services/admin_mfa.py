import base64
import binascii
import secrets
import time
from datetime import datetime, timedelta

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.twofactor.totp import TOTP
from fastapi import HTTPException
from sqlalchemy import select

from app.core.security import verify_password
from app.models.auth_state import AdminAuthenticator
from app.models.user import UserCredential
from app.services.data_encryption import active_key_id, seed_key

INTERVAL = 30


def parse_seed(value: str) -> bytes:
    normalized = "".join(value.upper().split()).rstrip("=")
    try:
        seed = base64.b32decode(normalized + "=" * (-len(normalized) % 8))
    except (ValueError, binascii.Error):
        raise ValueError("Invalid authenticator seed") from None
    if not 20 <= len(seed) <= 64:
        raise ValueError("Authenticator seed must contain 20 to 64 bytes")
    return seed


def _cipher(key_id: str) -> Fernet:
    return Fernet(base64.urlsafe_b64encode(seed_key("admin-totp", key_id)))


def encrypt_seed(seed: bytes) -> tuple[str, bytes]:
    key_id = active_key_id()
    return key_id, _cipher(key_id).encrypt(seed)


def matching_step(seed: bytes, code: str, after: int, now: float) -> int | None:
    if len(code) != 6 or not code.isascii() or not code.isdigit():
        return None
    generator = TOTP(seed, 6, hashes.SHA1(), INTERVAL)
    current = int(now // INTERVAL)
    for step in (current, current - 1, current + 1):
        if step > after and secrets.compare_digest(generator.generate(step * INTERVAL), code.encode("ascii")):
            return step
    return None


def require_verification(db, user_id: int, verification: object) -> None:
    if not isinstance(verification, dict):
        raise HTTPException(403, "Enter your password and authenticator code to confirm this action")
    password = verification.get("password")
    code = verification.get("code")
    if not isinstance(password, str) or not isinstance(code, str) or not 1 <= len(password.encode()) <= 72:
        raise HTTPException(403, "Invalid administrator verification")
    factor = db.scalar(select(AdminAuthenticator).where(AdminAuthenticator.user_id == user_id).with_for_update())
    if factor is None:
        raise HTTPException(403, "Administrator authenticator enrollment is required")
    now = datetime.utcnow()
    if factor.failure_window_until is None or factor.failure_window_until <= now:
        factor.failure_count = 0
        factor.failure_window_until = now + timedelta(minutes=15)
    if factor.failure_count >= 5:
        raise HTTPException(429, "Too many administrator verification attempts")
    credential = db.scalar(select(UserCredential).where(
        UserCredential.user_id == user_id, UserCredential.identity_type == "PHONE_PASSWORD",
    ))
    step = None
    if credential and verify_password(password, credential.credential_hash):
        try:
            seed = _cipher(factor.key_id).decrypt(factor.encrypted_seed)
        except (ValueError, InvalidToken):
            raise HTTPException(503, "Administrator verification is unavailable") from None
        step = matching_step(seed, code, factor.last_used_step, time.time())
    if step is None:
        factor.failure_count += 1
        db.commit()
        raise HTTPException(403, "Invalid or already used administrator verification")
    factor.last_used_step = step
