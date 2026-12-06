import bcrypt
import hashlib
from datetime import datetime, timedelta
from typing import Optional, Any, Union
from jose import jwt, JWTError
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import settings
from app.models.auth_state import RevokedToken, RefreshToken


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
        "role": role,
        "mobile": mobile,
        "exp": expire,
        "iat": datetime.utcnow()
    }
    if family_id:
        to_encode["family_id"] = family_id
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY.get_secret_value(), algorithm=settings.ALGORITHM)
    return encoded_jwt


def decode_token(token: str, session: Optional[Session] = None) -> Optional[dict]:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY.get_secret_value(), algorithms=[settings.ALGORITHM])
        if session is not None:
            token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
            revoked = session.execute(
                select(RevokedToken.token_hash).where(RevokedToken.token_hash == token_hash)
            ).first()
            if revoked:
                return None
            family_id = payload.get("family_id")
            if family_id:
                revoked_family = session.execute(select(RefreshToken.token_hash).where(
                    RefreshToken.family_id == family_id,
                    RefreshToken.revoked_at.is_not(None),
                ).limit(1)).first()
                if revoked_family:
                    return None
        return payload
    except (JWTError, ValueError, TypeError):
        return None


def revoke_token(token: str, session: Session) -> None:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY.get_secret_value(), algorithms=[settings.ALGORITHM])
        expires_at = datetime.utcfromtimestamp(float(payload["exp"]))
    except (JWTError, KeyError, TypeError, ValueError):
        return

    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    existing = session.get(RevokedToken, token_hash)
    if existing is None:
        session.add(RevokedToken(token_hash=token_hash, expires_at=expires_at))
        session.commit()
