from typing import Optional
from pydantic import BaseModel


class SetDepositLimitRequest(BaseModel):
    dailyDepositLimit: Optional[float] = None
    weeklyDepositLimit: Optional[float] = None
    monthlyDepositLimit: Optional[float] = None
    dailyLossLimit: Optional[float] = None
    sessionTimeLimitMinutes: Optional[int] = None


class SelfExclusionRequest(BaseModel):
    durationDays: Optional[int] = None  # None for permanent self-exclusion
    reason: Optional[str] = None


class VerifyAgeRequest(BaseModel):
    birthYear: int
    isAgeConfirmed: bool = True


class JurisdictionCheckRequest(BaseModel):
    state: str
