import uuid
import logging
import httpx
from fastapi import APIRouter, Depends, Request, Header, Response, HTTPException
from fastapi.responses import JSONResponse
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.common import success_response
from app.schemas.auth import PhoneLoginRequest, PhoneRegisterRequest, StepUpRequest
from app.services.auth_service import AuthService
from app.core.dependencies import get_current_user
from app.models.user import User
from app.config import settings
from app.core.security import create_access_token, decode_refresh_token, decode_token
from app.core.exceptions import UnauthorizedException, AppException, BadRequestException
from app.services.request_limits import client_ip, reserve
from app.core.rate_limits import account_budget
from app.services.firebase_phone import verify_signup_phone


def _cookie_options(path: str) -> dict:
    # Host-only cookies stay scoped to api.example.com; app.example.com does not need
    # access to the token value because fetch/WebSocket ticket requests include credentials.
    return {
        "httponly": True,
        "secure": settings.AUTH_COOKIE_SECURE and not settings.TESTING,
        "samesite": "lax" if settings.TESTING else settings.AUTH_COOKIE_SAMESITE,
        "path": path,
    }

router = APIRouter(prefix="/account", tags=["Authentication & Identity"])
session_router = APIRouter(prefix="/auth", tags=["Authentication & Identity"])
logger = logging.getLogger(__name__)


def _require_turnstile(token: str | None, *, required: bool = False) -> None:
    """Verify the browser challenge in production, or whenever SMS is enabled."""
    if not required and (settings.TESTING or settings.ENVIRONMENT.lower() != "production"):
        return
    if not token:
        raise AppException(status=403, message="Complete the security check and try again.",
            message_code="ERR_TURNSTILE_REQUIRED")
    try:
        response = httpx.post(
            "https://challenges.cloudflare.com/turnstile/v0/siteverify",
            data={"secret": settings.TURNSTILE_SECRET_KEY, "response": token},
            timeout=httpx.Timeout(4.0, connect=1.5),
        )
        response.raise_for_status()
        verified = response.json()
    except (httpx.HTTPError, ValueError):
        logger.warning("turnstile verification service unavailable")
        raise AppException(status=503, message="Security verification is temporarily unavailable.",
            message_code="ERR_TURNSTILE_UNAVAILABLE") from None
    if not isinstance(verified, dict) or verified.get("success") is not True:
        raise AppException(status=403, message="Security check failed. Please try again.",
            message_code="ERR_TURNSTILE_INVALID")


def _set_auth_cookie(response: Response, auth_data, request: Request, db: Session) -> dict:
    family_id = str(uuid.uuid4())
    started = datetime.utcnow()
    token = create_access_token(auth_data.userId, role=auth_data.role, mobile=auth_data.mobile,
                                family_id=family_id, not_after=AuthService.session_deadline(started))
    refresh_token = AuthService.issue_refresh_token(
        db, auth_data.userId, family_id,
        request.client.host if request.client else None,
        request.headers.get("user-agent"),
        started_at=started,
    )
    response.set_cookie(
        key=settings.AUTH_COOKIE_NAME,
        value=token,
        max_age=_cookie_age(decode_token(token)),
        **_cookie_options("/"),
    )
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=_cookie_age(decode_refresh_token(refresh_token)),
        **_cookie_options(f"{settings.API_V1_STR}/auth/refresh"),
    )
    data = auth_data.model_dump()
    data["acv"] = ""
    return data


@router.post("/phone/login")
def phone_login(
    req: PhoneLoginRequest,
    request: Request,
    response: Response,
    x_idempotency_key: Optional[str] = Header(None, alias="X-Idempotency-Key"),
    db: Session = Depends(get_db)
):
    reserve("auth-entry", client_ip(request), None)
    _require_turnstile(req.turnstileToken)
    _auth_budget("login", request, None if req.loginType in {"guest", "google"} else req.phone)
    auth_data = AuthService.phone_login(db, req, client_ip=client_ip(request))
    return success_response(data=_set_auth_cookie(response, auth_data, request, db))


@router.post("/register")
def register(
    req: PhoneRegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    reserve("auth-entry", client_ip(request), None)
    _require_turnstile(req.turnstileToken)
    _auth_budget("register", request, req.phone)
    verification = verify_signup_phone(req.firebaseIdToken.get_secret_value())
    result = AuthService.register_phone(db, req, verification, client_ip=client_ip(request))
    return success_response(data=result, message="Registration complete. Sign in with your mobile number and password.")


def _auth_budget(bucket: str, request: Request, phone: str | None) -> None:
    try:
        account = AuthService._normalize_phone(phone) if phone else None
    except BadRequestException:
        reserve(bucket, client_ip(request), None)
        raise
    reserve(bucket, client_ip(request), account)


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    token_header: Optional[str] = Header(None, alias="Token"),
    auth_header: Optional[str] = Header(None, alias="Authorization"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    token = token_header or (auth_header[7:] if auth_header else "") or request.cookies.get(settings.AUTH_COOKIE_NAME, "")
    if token:
        AuthService.logout(token, db)
    response.delete_cookie(settings.AUTH_COOKIE_NAME, **_cookie_options("/"))
    response.delete_cookie(settings.REFRESH_COOKIE_NAME,
        **_cookie_options(f"{settings.API_V1_STR}/auth/refresh"))
    return success_response(message="Logged out successfully")


@session_router.post("/refresh")
def refresh_session(request: Request, response: Response, db: Session = Depends(get_db)):
    raw_token = request.cookies.get(settings.REFRESH_COOKIE_NAME)
    claims = decode_refresh_token(raw_token) if raw_token else None
    reserve("refresh", client_ip(request), claims["sub"] if claims else None)
    try:
        if not raw_token:
            raise UnauthorizedException("Refresh token is missing")
        rotated = AuthService.rotate_refresh_token(
            db, raw_token, request.client.host if request.client else None,
            request.headers.get("user-agent"),
        )
    except UnauthorizedException as exc:
        failed = JSONResponse(status_code=401, content={
            "status": 2, "message": exc.message, "messageCode": exc.message_code, "data": None,
        })
        failed.delete_cookie(settings.AUTH_COOKIE_NAME, **_cookie_options("/"))
        failed.delete_cookie(settings.REFRESH_COOKIE_NAME,
            **_cookie_options(f"{settings.API_V1_STR}/auth/refresh"))
        return failed

    access_age = _cookie_age(decode_token(rotated["access_token"]))
    response.set_cookie(settings.AUTH_COOKIE_NAME, rotated["access_token"],
        max_age=access_age, **_cookie_options("/"))
    response.set_cookie(settings.REFRESH_COOKIE_NAME, rotated["refresh_token"],
        max_age=_cookie_age(decode_refresh_token(rotated["refresh_token"])),
        **_cookie_options(f"{settings.API_V1_STR}/auth/refresh"))
    return success_response(data={"expiresIn": access_age})


def _cookie_age(claims: dict | None) -> int:
    return max(0, claims["exp"] - int(datetime.now(timezone.utc).timestamp())) if claims else 0


@session_router.post("/step-up", dependencies=[account_budget("step-up")])
def step_up(request: Request, req: StepUpRequest, current_user: User = Depends(get_current_user),
            db: Session = Depends(get_db)):
    try:
        token = AuthService.create_step_up_token(
            db, current_user.id, req.password,
            request.client.host if request.client else None,
        )
    except AppException as exc:
        if exc.status == 403:
            raise HTTPException(status_code=403, detail=exc.message) from None
        raise
    return success_response(data={"token": token, "expiresIn": settings.STEP_UP_TOKEN_EXPIRE_MINUTES * 60})
