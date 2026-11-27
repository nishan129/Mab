from datetime import datetime
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy import select
from app.config import settings
from app.models.compliance import ResponsibleGamblingLimit, SelfExclusion
from app.core.exceptions import AppException


class ComplianceGuard:
    @staticmethod
    def verify_age(birth_year: int) -> bool:
        current_year = datetime.utcnow().year
        age = current_year - birth_year
        if age < settings.MIN_AGE_REQUIREMENT:
            raise AppException(
                status=403,
                message=f"Strictly 18+ only. Users under {settings.MIN_AGE_REQUIREMENT} are legally prohibited from participating.",
                message_code="ERR_AGE_RESTRICTION"
            )
        return True

    @staticmethod
    def verify_jurisdiction(state: Optional[str]) -> bool:
        if not state:
            return True
        for restricted in settings.RESTRICTED_INDIAN_STATES:
            if restricted.lower() in state.lower():
                raise AppException(
                    status=403,
                    message=f"Access from state '{state}' is restricted due to regional statutory gambling regulations.",
                    message_code="ERR_JURISDICTION_RESTRICTED"
                )
        return True

    @staticmethod
    def check_self_exclusion(session: Session, user_id: int):
        stmt = select(SelfExclusion).where(
            SelfExclusion.user_id == user_id
        ).order_by(SelfExclusion.created_at.desc())
        exclusion = session.execute(stmt).scalars().first()
        if exclusion:
            if exclusion.is_permanent:
                raise AppException(
                    status=8,
                    message="Account is under permanent voluntary self-exclusion.",
                    message_code="ERR_SELF_EXCLUDED_PERMANENT"
                )
            if exclusion.end_at and exclusion.end_at > datetime.utcnow():
                raise AppException(
                    status=8,
                    message=f"Account is in temporary cooling-off self-exclusion until {exclusion.end_at.strftime('%Y-%m-%d %H:%M')}.",
                    message_code="ERR_SELF_EXCLUDED_TEMPORARY"
                )

    @staticmethod
    def check_deposit_limit(session: Session, user_id: int, new_deposit_amount: float):
        stmt = select(ResponsibleGamblingLimit).where(ResponsibleGamblingLimit.user_id == user_id)
        limit_record = session.execute(stmt).scalars().first()
        if not limit_record:
            return

        if limit_record.daily_deposit_limit and float(limit_record.daily_deposit_limit) > 0:
            if new_deposit_amount > float(limit_record.daily_deposit_limit):
                raise AppException(
                    status=400,
                    message=f"Deposit exceeds your responsible gambling daily limit of ₹{limit_record.daily_deposit_limit:.2f}.",
                    message_code="ERR_DEPOSIT_LIMIT_EXCEEDED"
                )


compliance_guard = ComplianceGuard()
