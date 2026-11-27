from fastapi import APIRouter, Depends, Request, Header
from typing import Optional
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.common import success_response
from app.schemas.auth import PhoneLoginRequest, PhoneRegisterRequest, SmsLoginRequest, SendSmsRequest
from app.services.auth_service import AuthService
from app.core.dependencies import get_current_user
from app.models.user import User

router = APIRouter(prefix="/account", tags=["Authentication & Identity"])


@router.post("/phone/login")
def phone_login(
    req: PhoneLoginRequest,
    request: Request,
    x_idempotency_key: Optional[str] = Header(None, alias="X-Idempotency-Key"),
    db: Session = Depends(get_db)
):
    client_ip = request.client.host if request.client else "127.0.0.1"
    auth_data = AuthService.phone_login(db, req, client_ip=client_ip)
    return success_response(data=auth_data.model_dump())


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
    db: Session = Depends(get_db)
):
    client_ip = request.client.host if request.client else "127.0.0.1"
    auth_data = AuthService.sms_login(db, req, client_ip=client_ip)
    return success_response(data=auth_data.model_dump())


@router.post("/sendSMS")
def send_sms(req: SendSmsRequest, db: Session = Depends(get_db)):
    result = AuthService.send_sms_otp(db, req)
    return success_response(data=result, message="SMS verification code dispatched")


@router.post("/logout")
def logout(
    token_header: Optional[str] = Header(None, alias="Token"),
    auth_header: Optional[str] = Header(None, alias="Authorization"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    token = token_header or (auth_header[7:] if auth_header else "")
    if token:
        AuthService.logout(token, db)
    return success_response(message="Logged out successfully")
