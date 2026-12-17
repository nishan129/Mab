import bcrypt
import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Optional, Any, Union
from jose import jwt, JWTError
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import settings
from app.models.auth_state import RevokedToken, RefreshToken


ACCESS_PURPOSE = "access"
ACCESS_AUDIENCE = "sat_api"
REFRESH_PURPOSE = "refresh"
REFRESH_AUDIENCE = "sat_auth_refresh"
SOCKET_TICKET_PURPOSE = "ws_ticket"


def verify_password(plain_password: str, hashed_password: str) -> bool:
    if not hashed_password:
        return False
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8")[:72], hashed_password.encode("utf-8"))
    except Exception:
        return False


def get_password_hash(password: str) -> str:
    # 10 rounds is standard, fast and secure
    salt = bcrypt.gensalt(rounds=10)
    return bcrypt.hashpw(password.encode("utf-8")[:72], salt).decode("utf-8")


def create_access_token(
    subject: Union[str, Any],
    role: str = "PLAYER",
    mobile: Optional[str] = None,
    expires_delta: Optional[timedelta] = None,
    family_id: Optional[str] = None,
) -> str:
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    
    to_encode = {
        "sub": str(subject),
        "purpose": ACCESS_PURPOSE,
        "aud": ACCESS_AUDIENCE,
        "role": role,
        "mobile": mobile,
        "exp": expire,
        "iat": datetime.utcnow()
    }
    if family_id:
        to_encode["family_id"] = family_id
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY.get_secret_value(), algorithm=settings.ALGORITHM)
    return encoded_jwt


def create_refresh_token(user_id: int, *, issued_at: datetime, expires_at: datetime) -> str:
    return jwt.encode({
        "sub": str(user_id),
        "purpose": REFRESH_PURPOSE,
        "aud": REFRESH_AUDIENCE,
        "iat": issued_at,
        "exp": expires_at,
        "jti": secrets.token_urlsafe(32),
    }, settings.SECRET_KEY.get_secret_value(), algorithm=settings.ALGORITHM)


def decode_credential(token: str, *, purpose: str, audience: str) -> Optional[dict]:
    """Validate the signature, expiry and exact credential type."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY.get_secret_value(),
            algorithms=[settings.ALGORITHM], audience=audience,
            options={"require_aud": True, "require_exp": True, "require_sub": True})
    except (JWTError, ValueError, TypeError):
        return None
    if payload.get("purpose") != purpose or payload["aud"] != audience:
        return None
    return payload


def credential_is_revoked(token: str, payload: dict, session: Session) -> bool:
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    if session.get(RevokedToken, token_hash) is not None:
        return True
    family_id = payload.get("family_id")
    return bool(family_id and session.execute(select(RefreshToken.token_hash).where(
        RefreshToken.family_id == family_id,
        RefreshToken.revoked_at.is_not(None),
    ).limit(1)).first())


def decode_token(token: str, session: Optional[Session] = None) -> Optional[dict]:
    """Decode an access token for HTTP auth or a legacy generic socket."""
    payload = decode_credential(token, purpose=ACCESS_PURPOSE, audience=ACCESS_AUDIENCE)
    if payload and session is not None and credential_is_revoked(token, payload, session):
        return None
    return payload


def decode_refresh_token(token: str) -> Optional[dict]:
    return decode_credential(token, purpose=REFRESH_PURPOSE, audience=REFRESH_AUDIENCE)


def revoke_token(token: str, session: Session) -> None:
    payload = decode_token(token)
    if not payload:
        return
    expires_at = datetime.utcfromtimestamp(float(payload["exp"]))

    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    existing = session.get(RevokedToken, token_hash)
    if existing is None:
        session.add(RevokedToken(token_hash=token_hash, expires_at=expires_at))
        session.commit()
