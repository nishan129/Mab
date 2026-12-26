import uuid
import logging
import httpx
from fastapi import APIRouter, Depends, Request, Header, Response, HTTPException
from fastapi.responses import JSONResponse
from typing import Optional
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.common import success_response
from app.schemas.auth import PhoneLoginRequest, PhoneRegisterRequest, SmsLoginRequest, SendSmsRequest, StepUpRequest
from app.services.auth_service import AuthService
from app.core.dependencies import get_current_user
from app.models.user import User
from app.config import settings
from app.core.security import create_access_token
from app.core.exceptions import UnauthorizedException, AppException
from app.services.login_rate_limit import enforce_phone_login_limit, record_failed_phone_login
from app.services.sms_verification import LOGIN_SCOPE, OTP_TTL_SECONDS, require_sms_enabled, send_code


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
    token = create_access_token(auth_data.userId, role=auth_data.role, mobile=auth_data.mobile,
                                family_id=family_id)
    refresh_token = AuthService.issue_refresh_token(
        db, auth_data.userId, family_id,
        request.client.host if request.client else None,
        request.headers.get("user-agent"),
    )
    response.set_cookie(
        key=settings.AUTH_COOKIE_NAME,
        value=token,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        **_cookie_options("/"),
    )
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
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
    _require_turnstile(req.turnstileToken)
    client_ip = request.client.host if request.client else "127.0.0.1"
    if req.loginType not in {"guest", "google"}:
        enforce_phone_login_limit(AuthService._normalize_phone(req.phone or ""), client_ip)
    try:
        auth_data = AuthService.phone_login(db, req, client_ip=client_ip)
    except AppException as exc:
        if exc.message_code == "ERR_INVALID_CREDENTIALS":
            record_failed_phone_login(AuthService._normalize_phone(req.phone or ""), client_ip)
        raise
    return success_response(data=_set_auth_cookie(response, auth_data, request, db))


@router.post("/register")
def register(
    req: PhoneRegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    _require_turnstile(req.turnstileToken)
    client_ip = request.client.host if request.client else "127.0.0.1"
    result = AuthService.register_phone(db, req, client_ip=client_ip)
    return success_response(data=result, message="Registration complete. Sign in with your mobile number and password.")


@router.post("/phone/sms/login")
def sms_login(
    req: SmsLoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    require_sms_enabled()
    _require_turnstile(req.turnstileToken, required=True)
    client_ip = request.client.host if request.client else "unknown"
    auth_data = AuthService.sms_login(db, req, client_ip=client_ip)
    return success_response(data=_set_auth_cookie(response, auth_data, request, db))


@router.post("/sendSMS")
def send_sms(req: SendSmsRequest, request: Request, db: Session = Depends(get_db)):
    require_sms_enabled()
    _require_turnstile(req.turnstileToken, required=True)
    if req.type not in {None, "login"}:
        raise HTTPException(status_code=400, detail="Unsupported SMS verification purpose")
    phone = AuthService._normalize_phone(req.phone)
    send_code(db, phone, LOGIN_SCOPE, request.client.host if request.client else "unknown")
    return success_response(data={"status": "SENT", "expiresIn": OTP_TTL_SECONDS})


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

    response.set_cookie(settings.AUTH_COOKIE_NAME, rotated["access_token"],
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60, **_cookie_options("/"))
    response.set_cookie(settings.REFRESH_COOKIE_NAME, rotated["refresh_token"],
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        **_cookie_options(f"{settings.API_V1_STR}/auth/refresh"))
    return success_response(data={"expiresIn": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60})


@session_router.post("/step-up")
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
