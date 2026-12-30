import re
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field, SecretStr, field_validator
from pydantic_core import PydanticCustomError
from app.core.password_policy import SIGNUP_PASSWORD_RULES, validate_new_password, validate_password_length


class PhoneLoginRequest(BaseModel):
    phone: Optional[str] = None
    pwd: Optional[str] = None
    isLogin: bool = True
    loginDevice: Optional[str] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
    headimgurl: Optional[str] = ""
    referrer: Optional[str] = None
    af: Optional[str] = None
    apkPackageName: Optional[str] = None
    comeBackCode: Optional[str] = None
    turnstileToken: Optional[str] = None
    loginType: Optional[str] = None  # "google", "guest", or None for phone/pwd
    clientId: Optional[str] = None
    credential: Optional[str] = None
    gCode: Optional[str] = None
    authKey: Optional[str] = None
    state: Optional[str] = None
    age: Optional[int] = 21

    @field_validator("pwd")
    @classmethod
    def password_fits_bcrypt(cls, value: str | None) -> str | None:
        return validate_password_length(value)


class PhoneRegisterRequest(BaseModel):
    phone: str = Field(pattern=r"^\+[1-9][0-9]{9,14}$")
    signupUserId: str = Field(min_length=3, max_length=30)
    firebaseIdToken: SecretStr = Field(min_length=1, max_length=8192)
    pwd: str = Field(strict=True, min_length=8, max_length=8, pattern=r"^[A-Za-z0-9@#]+$")
    age: int = Field(default=21, ge=18, le=120)
    referrer: Optional[str] = Field(default=None, max_length=100)

    @field_validator("signupUserId", mode="before")
    @classmethod
    def normalize_signup_user_id(cls, value):
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("signupUserId")
    @classmethod
    def validate_signup_user_id(cls, value: str) -> str:
        if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{2,29}", value):
            raise ValueError("Use 3–30 letters, numbers, dots, hyphens or underscores, starting with a letter or number")
        return value

    @field_validator("pwd")
    @classmethod
    def validate_signup_password(cls, value: str) -> str:
        for code, (pattern, message) in SIGNUP_PASSWORD_RULES.items():
            if not re.search(pattern, value):
                raise PydanticCustomError(code, message)
        return validate_new_password(value)


class SmsLoginRequest(BaseModel):
    phone: str
    code: Any  # int or str
    source: Optional[str] = "login"
    loginDevice: Optional[str] = None
    referrer: Optional[str] = None
    af: Optional[str] = None
    turnstileToken: Optional[str] = None


class SendSmsRequest(BaseModel):
    phone: str
    type: Optional[str] = "login"
    turnstileToken: Optional[str] = None


class StepUpRequest(BaseModel):
    password: str = Field(min_length=1, max_length=72)


class VipInfo(BaseModel):
    vipLevel: int = 1
    experience: int = 0
    dailyCashBack: float = 0.5
    monthlyCashBack: float = 1.0


class WalletSnapshot(BaseModel):
    balance: float = 0.00
    cash: float = 0.00
    bonus: float = 0.00
    deposit: float = 0.00
    vip: VipInfo = Field(default_factory=VipInfo)


class AuthResponseData(BaseModel):
    acn: str = "TOKEN_NAME"
    acv: str
    userId: int
    user_id: str
    role: str = "PLAYER"
    aid: Optional[str] = None
    paid: Optional[str] = None
    createTime: int
    mobile: Optional[str] = None
    email: Optional[str] = None
    nickName: Optional[str] = None
    head: str = "1"
    isReg: bool = False
    frType: int = 1
    info: WalletSnapshot
