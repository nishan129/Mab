"""Verify recent Firebase phone sign-ins before creating a SAT account."""

import re
from dataclasses import dataclass
from threading import Lock
from time import monotonic, time

import httpx
from cryptography.x509 import load_pem_x509_certificate
from fastapi import HTTPException
from jose import JWTError, jwt

from app.config import settings

_CERT_URL = "https://www.googleapis.com/robot/v1/metadata/x509/securetoken@system.gserviceaccount.com"
_MAX_AUTH_AGE_SECONDS = 10 * 60
_cert_lock = Lock()
_certs: dict[str, str] = {}
_certs_until = 0.0


@dataclass(frozen=True)
class VerifiedSignupPhone:
    phone: str
    identity: str


def _certificates() -> dict[str, str]:
    global _certs, _certs_until
    with _cert_lock:
        if monotonic() < _certs_until:
            return _certs
        response = httpx.get(_CERT_URL, timeout=httpx.Timeout(4, connect=1.5))
        response.raise_for_status()
        keys = response.json()
        if not isinstance(keys, dict) or not keys or not all(isinstance(cert, str) for cert in keys.values()):
            raise ValueError("Firebase certificate response is invalid")
        max_age = re.search(r"(?:^|,)\s*max-age=(\d+)", response.headers.get("cache-control", ""), re.I)
        cache_seconds = min(int(max_age[1]), 21600) if max_age else 0
        _certs = keys
        _certs_until = monotonic() + cache_seconds
        return _certs


def verify_signup_phone(token: str) -> VerifiedSignupPhone:
    project_id = settings.FIREBASE_PROJECT_ID
    if not project_id:
        raise HTTPException(503, "Signup phone verification is temporarily unavailable.")
    invalid = HTTPException(400, "Phone verification is invalid or expired. Verify your mobile number again.")
    try:
        header = jwt.get_unverified_header(token)
    except (JWTError, ValueError, TypeError):
        raise invalid from None
    key_id = header.get("kid")
    if header.get("alg") != "RS256" or not isinstance(key_id, str) or not key_id:
        raise invalid
    try:
        certificate = _certificates().get(key_id)
        if certificate is None:
            raise invalid
        key = load_pem_x509_certificate(certificate.encode("ascii")).public_key()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, "Signup phone verification is temporarily unavailable.") from None
    try:
        claims = jwt.decode(
            token, key, algorithms=["RS256"], audience=project_id,
            issuer=f"https://securetoken.google.com/{project_id}",
            options={"require_aud": True, "require_iss": True, "require_exp": True,
                     "require_iat": True, "require_sub": True},
        )
    except (JWTError, ValueError, TypeError):
        raise invalid from None
    now = int(time())
    phone, subject, auth_time = claims.get("phone_number"), claims.get("sub"), claims.get("auth_time")
    provider = claims.get("firebase")
    if (claims.get("aud") != project_id or not isinstance(subject, str) or not 1 <= len(subject) <= 128
            or not isinstance(provider, dict) or provider.get("sign_in_provider") != "phone"
            or not isinstance(phone, str) or not re.fullmatch(r"\+[1-9][0-9]{9,14}", phone)
            or type(claims.get("iat")) is not int or type(claims.get("exp")) is not int
            or type(auth_time) is not int or not 0 < auth_time <= claims["iat"] <= now < claims["exp"]
            or now - auth_time > _MAX_AUTH_AGE_SECONDS):
        raise invalid
    return VerifiedSignupPhone(phone=phone[1:], identity=f"{project_id}:{subject}")
