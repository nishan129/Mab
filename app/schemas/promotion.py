from typing import List, Optional
from pydantic import BaseModel


class PromotionSummaryResponse(BaseModel):
    invitationCode: str
    invitationLink: str
    directSubordinates: int
    teamSubordinates: int
    yesterdayCommission: float
    totalCommission: float
    unclaimedCommission: float
    rebateRates: dict


class SubordinateItem(BaseModel):
    userId: int
    nickname: str
    avatar: str
    tier: int
    joinedAt: str
    totalDeposit: float


class ClaimCommissionResponse(BaseModel):
    claimedAmount: float
    balance: float
    message: str
