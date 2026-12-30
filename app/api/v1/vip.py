from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.rate_limits import account_budget
from app.database import get_db
from app.models.user import User
from app.schemas.common import success_response
from app.schemas.vip import ClaimVipRewardRequest
from app.services.vip_service import VipService
from app.core.dependencies import get_current_user

router = APIRouter(prefix="/vip", tags=["VIP Loyalty Engine"])


@router.post("/getVipLevel")
def get_user_vip_level(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    detail = VipService.get_user_vip_detail(db, current_user.id)
    return success_response(data=detail.model_dump())


@router.get("/getVipLevelConfig")
@router.post("/getVipLevelConfig")
def get_vip_level_config(db: Session = Depends(get_db)):
    configs = VipService.get_vip_config(db)
    return success_response(data=[c.model_dump() for c in configs])


@router.post("/get/vip/reward")
def get_vip_rewards(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    detail = VipService.get_user_vip_detail(db, current_user.id)
    return success_response(data={
        "upgradeReward": detail.currentLevel * 100.0,
        "dailyCashback": detail.dailyCashBackAvailable,
        "monthlyCashback": detail.monthlyCashBackAvailable
    })


@router.post("/col/vip/reward", dependencies=[account_budget("reward")])
def claim_vip_reward(
    req: ClaimVipRewardRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    result = VipService.claim_reward(db, current_user.id, req.type)
    return success_response(data=result)


@router.post("/moneyPot/info")
def get_moneypot_info(current_user: User = Depends(get_current_user)):
    return success_response(data={
        "accumulated": 450.00,
        "unlockLevel": 2,
        "canClaim": True
    })


@router.post("/moneyPot/claim", dependencies=[account_budget("reward")])
def claim_moneypot(current_user: User = Depends(get_current_user)):
    return success_response(data={"claimed": 450.00}, message="MoneyPot claimed successfully")
