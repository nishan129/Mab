import uuid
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

router = APIRouter(prefix="/account", tags=["Authentication & Identity"])
session_router = APIRouter(prefix="/auth", tags=["Authentication & Identity"])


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
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE and not settings.TESTING,
        samesite="lax" if settings.TESTING else "none",
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
    )
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=True,
        samesite="none",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        path=f"{settings.API_V1_STR}/auth/refresh",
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
    client_ip = request.client.host if request.client else "127.0.0.1"
    auth_data = AuthService.phone_login(db, req, client_ip=client_ip)
    return success_response(data=_set_auth_cookie(response, auth_data, request, db))


@router.post("/register")
def register(
    req: PhoneRegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
):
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
    client_ip = request.client.host if request.client else "127.0.0.1"
    auth_data = AuthService.sms_login(db, req, client_ip=client_ip)
    return success_response(data=_set_auth_cookie(response, auth_data, request, db))


@router.post("/sendSMS")
def send_sms(req: SendSmsRequest, db: Session = Depends(get_db)):
    result = AuthService.send_sms_otp(db, req)
    return success_response(data=result, message="SMS verification code dispatched")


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
    response.delete_cookie(settings.AUTH_COOKIE_NAME, path="/", httponly=True,
        secure=settings.AUTH_COOKIE_SECURE and not settings.TESTING,
        samesite="lax" if settings.TESTING else "none")
    response.delete_cookie(settings.REFRESH_COOKIE_NAME, path=f"{settings.API_V1_STR}/auth/refresh",
        httponly=True, secure=True, samesite="none")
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
        failed.delete_cookie(settings.AUTH_COOKIE_NAME, path="/", httponly=True,
            secure=settings.AUTH_COOKIE_SECURE and not settings.TESTING,
            samesite="lax" if settings.TESTING else "none")
        failed.delete_cookie(settings.REFRESH_COOKIE_NAME,
            path=f"{settings.API_V1_STR}/auth/refresh", httponly=True, secure=True, samesite="none")
        return failed

    response.set_cookie(settings.AUTH_COOKIE_NAME, rotated["access_token"], httponly=True,
        secure=settings.AUTH_COOKIE_SECURE and not settings.TESTING,
        samesite="lax" if settings.TESTING else "none",
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60, path="/")
    response.set_cookie(settings.REFRESH_COOKIE_NAME, rotated["refresh_token"], httponly=True,
        secure=True, samesite="none",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        path=f"{settings.API_V1_STR}/auth/refresh")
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
