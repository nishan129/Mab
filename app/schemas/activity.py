from typing import List, Optional
from pydantic import BaseModel, Field


class AttendanceStatusResponse(BaseModel):
    streakDays: int
    isCheckedInToday: bool
    todayBonus: float
    totalClaimed: float
    calendar: List[dict]


class CheckInResponse(BaseModel):
    streakDays: int
    rewardAmount: float
    balance: float
    message: str


class SpinWheelResponse(BaseModel):
    prizeIndex: int
    rewardAmount: float
    balance: float
    rewardTitle: str


class RedeemCodeRequest(BaseModel):
    code: str = Field(..., min_length=3, max_length=50)


class RedeemCodeResponse(BaseModel):
    code: str
    rewardAmount: float
    balance: float
    message: str
