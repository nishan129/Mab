from datetime import datetime, timedelta
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.database import get_db
from app.models.user import User
from app.models.compliance import ResponsibleGamblingLimit, SelfExclusion
from app.schemas.common import success_response
from app.schemas.compliance import (
    SetDepositLimitRequest,
    SelfExclusionRequest,
    VerifyAgeRequest,
    JurisdictionCheckRequest
)
from app.core.dependencies import get_current_user
from app.core.compliance_guard import compliance_guard

router = APIRouter(prefix="/compliance", tags=["Responsible Gambling & Regulatory Compliance"])


@router.post("/limits")
def set_responsible_limits(
    req: SetDepositLimitRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    stmt = select(ResponsibleGamblingLimit).where(ResponsibleGamblingLimit.user_id == current_user.id)
    limit_rec = db.execute(stmt).scalars().first()
    if not limit_rec:
        limit_rec = ResponsibleGamblingLimit(user_id=current_user.id)
        db.add(limit_rec)

    if req.dailyDepositLimit is not None:
        limit_rec.daily_deposit_limit = req.dailyDepositLimit
    if req.weeklyDepositLimit is not None:
        limit_rec.weekly_deposit_limit = req.weeklyDepositLimit
    if req.monthlyDepositLimit is not None:
        limit_rec.monthly_deposit_limit = req.monthlyDepositLimit
    if req.dailyLossLimit is not None:
        limit_rec.daily_loss_limit = req.dailyLossLimit
    if req.sessionTimeLimitMinutes is not None:
        limit_rec.session_time_limit_minutes = req.sessionTimeLimitMinutes

    limit_rec.updated_at = datetime.utcnow()
    db.commit()

    return success_response(
        data={
            "dailyDepositLimit": float(limit_rec.daily_deposit_limit) if limit_rec.daily_deposit_limit else None,
            "weeklyDepositLimit": float(limit_rec.weekly_deposit_limit) if limit_rec.weekly_deposit_limit else None,
            "monthlyDepositLimit": float(limit_rec.monthly_deposit_limit) if limit_rec.monthly_deposit_limit else None
        },
        message="Responsible gambling limits updated successfully"
    )


@router.post("/self-exclusion")
def self_exclusion(
    req: SelfExclusionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    start_at = datetime.utcnow()
    end_at = None
    is_perm = True

    if req.durationDays:
        end_at = start_at + timedelta(days=req.durationDays)
        is_perm = False

    exclusion = SelfExclusion(
        user_id=current_user.id,
        start_at=start_at,
        end_at=end_at,
        is_permanent=is_perm,
        reason=req.reason or "Voluntary self-exclusion"
    )
    db.add(exclusion)
    current_user.status = "RESTRICTED"
    db.commit()

    return success_response(
        data={
            "isPermanent": is_perm,
            "endAt": end_at.strftime("%Y-%m-%d %H:%M:%S") if end_at else "PERMANENT"
        },
        message="Self-exclusion activated. Account restricted."
    )


@router.post("/verify-age")
def verify_age(
    req: VerifyAgeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    compliance_guard.verify_age(req.birthYear)
    current_user.age_verified = True
    db.commit()
    return success_response(message="Age successfully verified as 18+")


@router.post("/jurisdiction-check")
def jurisdiction_check(req: JurisdictionCheckRequest):
    compliance_guard.verify_jurisdiction(req.state)
    return success_response(data={"permitted": True, "state": req.state}, message="Jurisdiction is permitted")
