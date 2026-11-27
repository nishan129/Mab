from typing import List, Optional
from pydantic import BaseModel


class MailListRequest(BaseModel):
    page: int = 1
    pageSize: int = 20


class MailItem(BaseModel):
    mailId: int
    title: str
    content: str
    rewardAmount: float = 0.0
    isRewardClaimed: bool = False
    isRead: bool = False
    createTime: int


class ReadMailRequest(BaseModel):
    mailId: int


class ClaimMailRewardRequest(BaseModel):
    mailId: int


class BagItem(BaseModel):
    itemUniqueId: str
    itemId: int
    itemName: str
    value: float
    isClaimed: bool
    expireTime: Optional[int] = None
