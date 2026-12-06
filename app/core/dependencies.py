from typing import Optional
from fastapi import Request, Depends, Header
from sqlalchemy.orm import Session, selectinload
from sqlalchemy import select

from app.database import get_db
from app.models.user import User
from app.core.security import decode_token
from app.core.exceptions import UnauthorizedException, AccountHoldException, AppException
from app.core.compliance_guard import compliance_guard
from app.config import settings


def get_token_from_header(
    request: Request,
    token_header: Optional[str] = Header(None, alias="Token"),
    auth_header: Optional[str] = Header(None, alias="Authorization")
) -> str:
    
    if token_header:
        return token_header.strip()
    

    if auth_header and auth_header.startswith("Bearer "):
        return auth_header[7:].strip()
    cookie_token = request.cookies.get(settings.AUTH_COOKIE_NAME)
    if cookie_token:
        return cookie_token

    raise UnauthorizedException()


def get_current_user(
    token: str = Depends(get_token_from_header),
    db: Session = Depends(get_db)
) -> User:
    payload = decode_token(token, db)
    if not payload:
        raise UnauthorizedException()

    user_id_str = payload.get("sub")
    if not user_id_str:
        raise UnauthorizedException()

    try:
        user_id = int(user_id_str)
    except ValueError:
        raise UnauthorizedException()

    stmt = (
        select(User)
        .options(selectinload(User.wallet), selectinload(User.vip_progress))
        .where(User.id == user_id)
    )
    user = db.execute(stmt).scalars().first()

    if not user:
        raise UnauthorizedException(message="User not found")

    # Check Account Hold / Banned (Status 8)
    if user.status in ["BANNED", "RESTRICTED"]:
        raise AccountHoldException()

    # Used by logout and password change to revoke this login's refresh family.
    user.auth_family_id = payload.get("family_id")

    # Check Responsible Gambling Self-Exclusion
    compliance_guard.check_self_exclusion(db, user.id)

    return user


def get_current_admin(
    current_user: User = Depends(get_current_user)
) -> User:
    if current_user.role != "ADMIN":
        raise AppException(status=403, message="Administrative permissions required", message_code="ERR_FORBIDDEN")
    return current_user


def get_optional_user(
    request: Request,
    token_header: Optional[str] = Header(None, alias="Token"),
    auth_header: Optional[str] = Header(None, alias="Authorization"),
    db: Session = Depends(get_db)
) -> Optional[User]:
    token = None
    if token_header:
        token = token_header.strip()
    elif auth_header and auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
    else:
        token = request.cookies.get(settings.AUTH_COOKIE_NAME)

    if not token:
        return None

    payload = decode_token(token, db)
    if not payload:
        return None

    user_id_str = payload.get("sub")
    if not user_id_str:
        return None

    try:
        user_id = int(user_id_str)
    except ValueError:
        return None

    stmt = (
        select(User)
        .options(selectinload(User.wallet), selectinload(User.vip_progress))
        .where(User.id == user_id)
    )
    return db.execute(stmt).scalars().first()
