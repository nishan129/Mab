from fastapi import APIRouter, Depends, Request, Header, Response
from typing import Optional
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.common import success_response
from app.schemas.auth import PhoneLoginRequest, PhoneRegisterRequest, SmsLoginRequest, SendSmsRequest
from app.services.auth_service import AuthService
from app.core.dependencies import get_current_user
from app.models.user import User
from app.config import settings

router = APIRouter(prefix="/account", tags=["Authentication & Identity"])


def _set_auth_cookie(response: Response, auth_data) -> dict:
    token = auth_data.acv
    response.set_cookie(
        key=settings.AUTH_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE and not settings.TESTING,
        samesite="lax" if settings.TESTING else "none",
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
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
    return success_response(data=_set_auth_cookie(response, auth_data))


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
    return success_response(data=_set_auth_cookie(response, auth_data))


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
    return success_response(message="Logged out successfully")
