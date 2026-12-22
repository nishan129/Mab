from typing import Optional, Dict, Any, List
from pydantic import BaseModel
from app.schemas.auth import WalletSnapshot


class UpdateNameRequest(BaseModel):
    name: str


class UpdateEmailRequest(BaseModel):
    email: str
    code: Optional[str] = None


class UpdatePasswordRequest(BaseModel):
    oldPwd: str
    newPwd: str


class UpdateHeadRequest(BaseModel):
    head: str


class BindPhoneRequest(BaseModel):
    phone: str
    code: Any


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
