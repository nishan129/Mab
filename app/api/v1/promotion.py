from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.rate_limits import account_budget
from app.database import get_db
from app.models.user import User
from app.schemas.common import success_response
from app.services.promotion_service import PromotionService
from app.core.dependencies import get_current_user

router = APIRouter(prefix="/api/v1/promotion", tags=["Promotions & Affiliates"])


@router.get("/summary")
def get_promotion_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    summary = PromotionService.get_summary(db, current_user.id)
    return success_response(data=summary.model_dump())


@router.get("/subordinates")
def get_subordinates(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    subs = PromotionService.get_subordinates(db, current_user.id)
    return success_response(data=[s.model_dump() for s in subs])


@router.post("/claim", dependencies=[account_budget("reward")])
def claim_commission(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    res = PromotionService.claim_commission(db, current_user.id)
    return success_response(data=res.model_dump(), message=res.message)
