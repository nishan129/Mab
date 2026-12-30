from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field
from app.schemas.auth import WalletSnapshot
from app.core.password_policy import validate_new_password
from pydantic import field_validator


class UpdateNameRequest(BaseModel):
    name: str


class UpdateEmailRequest(BaseModel):
    email: str
    code: Optional[str] = None


class UpdatePasswordRequest(BaseModel):
    oldPwd: str
    newPwd: str = Field(min_length=12, max_length=72)

    @field_validator("newPwd")
    @classmethod
    def password_is_not_common(cls, value: str) -> str:
        return validate_new_password(value)


class UpdateHeadRequest(BaseModel):
    head: str


class BindPhoneRequest(BaseModel):
    phone: str
    code: Any
    turnstileToken: Optional[str] = None


class FavoriteGameRequest(BaseModel):
    gameId: str


class ClaimItemRequest(BaseModel):
    itemId: int
    itemUniqueId: str


class UserInfoResponse(BaseModel):
    userId: int
    user_id: str
    mobile: Optional[str] = None
    email: Optional[str] = None
    nickName: Optional[str] = None
    head: str = "1"
    status: str = "ACTIVE"
    role: str = "PLAYER"
    aid: Optional[str] = None
    createTime: int
    info: WalletSnapshot
