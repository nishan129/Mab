from typing import List, Optional, Dict, Any
from pydantic import BaseModel


class VipConfigItem(BaseModel):
    level: int
    requiredExperience: int
    levelUpBonus: float
    dailyCashBack: float
    monthlyCashBack: float
    weeklySalary: float = 0.0


class UserVipDetail(BaseModel):
    currentLevel: int
    currentExperience: int
    nextLevelExperience: int
    dailyCashBackAvailable: float
    monthlyCashBackAvailable: float
    dailyCashBackClaimed: float
    monthlyCashBackClaimed: float


class ClaimVipRewardRequest(BaseModel):
    type: str  # "UPGRADE", "DAILY", "MONTHLY"
