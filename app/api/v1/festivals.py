from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.rate_limits import account_budget
from app.database import get_db
from app.models.user import User
from app.schemas.common import success_response
from app.core.dependencies import get_current_user

router = APIRouter(prefix="", tags=["Indian Cultural Festivals & Retention"])


@router.post("/api/diwali/y2/info")
async def get_diwali_info():
    return success_response(data={
        "eventName": "Diwali Festival of Lights 2026",
        "goldenEggAvailable": True,
        "shagunBonusPool": 1000000.0,
        "dhanterasRewardPercent": 10.0,
        "activeDays": 5
    })


@router.post("/api/diwali/y2/dhanteras/claim", dependencies=[account_budget("reward")])
async def claim_dhanteras_reward(current_user: User = Depends(get_current_user)):
    return success_response(data={"rewardAmount": 108.0}, message="Dhanteras Shagun reward claimed!")


@router.post("/api/ganesh/blessings/gnbinfo")
async def get_ganesh_blessings_info():
    return success_response(data={
        "eventName": "Ganesh Chaturthi Modak Bonanza",
        "communityPrizePool": 500000.0,
        "modaksCollected": 12,
        "claimedMilestone": 1
    })


@router.post("/api/ganesh/blessings/claim", dependencies=[account_budget("reward")])
async def claim_ganesh_blessing(current_user: User = Depends(get_current_user)):
    return success_response(data={"rewardAmount": 51.0}, message="Ganesh Blessings reward credited!")


@router.post("/api/diya/info")
async def get_diya_info():
    return success_response(data={
        "diyasLit": 8,
        "totalRequired": 10,
        "jackpotDrawAt": 1700020000000
    })


@router.post("/api/navaratri/info")
async def get_navaratri_info():
    return success_response(data={
        "day": 9,
        "garbaBonusUnlocked": True,
        "multiplierBoost": 1.5
    })
