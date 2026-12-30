from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from app.core.rate_limits import account_budget
from app.database import get_db
from app.models.user import User
from app.schemas.common import success_response
from app.schemas.activity import (
    RedeemCodeRequest,
    AttendanceStatusResponse,
    CheckInResponse,
    SpinWheelResponse,
    RedeemCodeResponse
)
from app.services.activity_service import ActivityService
from app.core.dependencies import get_current_user

router = APIRouter(prefix="/api/v1/activity", tags=["Activity & Rewards"])


@router.get("/attendance")
def get_attendance_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    status = ActivityService.get_attendance_status(db, current_user.id)
    return success_response(data=status.model_dump())


@router.post("/attendance/checkin", dependencies=[account_budget("reward")])
def daily_checkin(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    res = ActivityService.check_in(db, current_user.id)
    return success_response(data=res.model_dump(), message=res.message)


@router.post("/spin-wheel", dependencies=[account_budget("reward")])
def spin_lucky_wheel(
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    res = ActivityService.spin_wheel(db, current_user.id, idempotency_key)
    return success_response(data=res.model_dump(), message=f"You won {res.rewardTitle}!")


@router.post("/redeem-code", dependencies=[account_budget("reward")])
def redeem_gift_code(
    req: RedeemCodeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    res = ActivityService.redeem_code(db, current_user.id, req.code)
    return success_response(data=res.model_dump(), message=res.message)
