from typing import Optional
from fastapi import Request, Depends, Header, HTTPException
from sqlalchemy.orm import Session, selectinload
from sqlalchemy import select, text
from starlette.concurrency import run_in_threadpool

from app.database import get_db
from app.models.user import User
from app.core.security import decode_token
from app.core.exceptions import UnauthorizedException, AccountHoldException, AppException
from app.core.compliance_guard import compliance_guard
from app.config import settings

ADMIN_ROLES = frozenset({"ADMIN", "SUPER_ADMIN"})
ROLE_CHANGE_LOCK = 2026122602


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
    user.auth_role = payload.get("role")
    user.auth_session_exp = payload.get("session_exp", payload["exp"])

    # Check Responsible Gambling Self-Exclusion
    compliance_guard.check_self_exclusion(db, user.id)

    return user


ADMIN_PERMISSIONS = frozenset({
    "reports.read", "payments.read", "payments.methods.write", "users.read", "users.status",
    "wallet.adjust", "deposits.review", "withdrawals.review", "withdrawals.process",
    "withdrawals.pay", "cricket.settle", "cricket.sync", "road.read", "road.configure",
    "road.resolve", "roulette.read", "roulette.refund", "roles.write",
})
ROLE_PERMISSIONS = {
    "ADMIN": ADMIN_PERMISSIONS - {"roles.write"},
    "SUPER_ADMIN": ADMIN_PERMISSIONS,
}


def require_admin(permission: str, *, verify: bool = False):
    if permission not in ADMIN_PERMISSIONS:
        raise ValueError("Unknown administrator permission")

    async def authorize(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        if (permission not in ROLE_PERMISSIONS.get(user.role, ()) or user.status != "ACTIVE"
                or user.is_guest or user.auth_role != user.role):
            raise HTTPException(403, "Administrative permissions required")
        db.info["admin_ip"] = request.client.host[:45] if request.client else None
        if verify:
            try:
                body = await request.json()
            except (ValueError, UnicodeError):
                body = {}
            if not isinstance(body, dict):
                body = {}
            if permission == "users.status" and body.get("role") is not None and "roles.write" not in ROLE_PERMISSIONS[user.role]:
                raise HTTPException(403, "Only a Super Admin can change roles")

            def confirm():
                if permission == "users.status":
                    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": ROLE_CHANGE_LOCK})
                current = db.execute(select(User.role, User.status, User.is_guest).where(User.id == user.id)
                                     .with_for_update(read=True)).one_or_none()
                if not current or current.role != user.auth_role or current.status != "ACTIVE" or current.is_guest:
                    raise HTTPException(403, "Administrative permissions required")
                require_verification(db, user.id, body.get("adminVerification"))

            from app.services.admin_mfa import require_verification
            await run_in_threadpool(confirm)
        return user

    authorize.admin_permission = permission
    return authorize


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
