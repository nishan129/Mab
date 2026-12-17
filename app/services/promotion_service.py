import hashlib
from decimal import Decimal
from datetime import datetime, timedelta
from typing import Dict, Any, List
from sqlalchemy.orm import Session
from sqlalchemy import select, func, desc

from app.models.user import User
from app.models.wallet import WalletEntryType
from app.services.wallet_ledger_service import WalletLedgerService
from app.models.promotion import AffiliateCommission
from app.schemas.promotion import PromotionSummaryResponse, SubordinateItem, ClaimCommissionResponse
from app.core.exceptions import BadRequestException


class PromotionService:
    @classmethod
    def get_summary(cls, session: Session, user_id: int) -> PromotionSummaryResponse:
        user = session.execute(select(User).where(User.id == user_id)).scalars().first()
        if not user:
            raise BadRequestException("User not found")

        # Generate unique referral code from user ID
        invite_code = f"BDG{user_id:04d}{hashlib.md5(str(user_id).encode()).hexdigest()[:4].upper()}"
        invite_link = f"https://bdgin9.com/#/register?r_code={invite_code}"

        # Count direct subordinates (Tier 1)
        direct_stmt = select(func.count(User.id)).where(User.agent_id == user_id)
        direct_count = session.execute(direct_stmt).scalar() or 0

        # Team subordinates (Tier 2/3)
        team_stmt = select(func.count(User.id)).where(User.parent_agent_id == user_id)
        team_count = session.execute(team_stmt).scalar() or 0

        # Unclaimed commission
        unclaimed_stmt = select(func.sum(AffiliateCommission.commission_amount)).where(
            AffiliateCommission.user_id == user_id,
            AffiliateCommission.status == "UNCLAIMED"
        )
        unclaimed_comm = float(session.execute(unclaimed_stmt).scalar() or 0.0)

        # Total commission
        total_stmt = select(func.sum(AffiliateCommission.commission_amount)).where(
            AffiliateCommission.user_id == user_id
        )
        total_comm = float(session.execute(total_stmt).scalar() or 0.0)

        # Yesterday commission
        yesterday_start = datetime.utcnow() - timedelta(days=1)
        yesterday_stmt = select(func.sum(AffiliateCommission.commission_amount)).where(
            AffiliateCommission.user_id == user_id,
            AffiliateCommission.created_at >= yesterday_start
        )
        yesterday_comm = float(session.execute(yesterday_stmt).scalar() or 0.0)

        rebate_rates = {
            "Tier 1 (Direct Referrals)": "0.60% of Turnover",
            "Tier 2 (Sub-agents)": "0.18% of Turnover",
            "Tier 3 (Team Subordinates)": "0.05% of Turnover"
        }

        return PromotionSummaryResponse(
            invitationCode=invite_code,
            invitationLink=invite_link,
            directSubordinates=direct_count,
            teamSubordinates=direct_count + team_count,
            yesterdayCommission=round(yesterday_comm, 2),
            totalCommission=round(total_comm, 2),
            unclaimedCommission=round(unclaimed_comm, 2),
            rebateRates=rebate_rates
        )

    @classmethod
    def get_subordinates(cls, session: Session, user_id: int) -> List[SubordinateItem]:
        stmt = (
            select(User)
            .where(User.agent_id == user_id)
            .order_by(desc(User.created_at))
            .limit(50)
        )
        subs = session.execute(stmt).scalars().all()
        return [
            SubordinateItem(
                userId=s.id,
                nickname=s.nickname or f"Mem***{s.id}",
                avatar=f"/assets/png/avatar-{s.avatar_id}.png",
                tier=1,
                joinedAt=s.created_at.strftime("%Y-%m-%d %H:%M"),
                totalDeposit=float(s.wallet.total_deposited) if s.wallet else 0.0
            )
            for s in subs
        ]

    @classmethod
    def claim_commission(cls, session: Session, user_id: int) -> ClaimCommissionResponse:
        stmt = select(AffiliateCommission).where(
            AffiliateCommission.user_id == user_id,
            AffiliateCommission.status == "UNCLAIMED"
        )
        unclaimed = session.scalars(stmt.order_by(AffiliateCommission.id)
            .with_for_update().execution_options(populate_existing=True)).all()
        if not unclaimed:
            raise BadRequestException("No unclaimed commission available to claim.")

        total_to_claim = sum((c.commission_amount for c in unclaimed), Decimal("0.00"))
        # The first locked commission uniquely identifies this atomic batch.
        reference = str(unclaimed[0].id)
        wallet = WalletLedgerService.lock_for_user(session, user_id)
        WalletLedgerService.credit(session, wallet.id, "cash_balance", total_to_claim,
            WalletEntryType.PROMOTION_CREDIT, f"commission:{reference}", "COMMISSION_CLAIM", reference)
        now = datetime.utcnow()
        for c in unclaimed:
            c.status = "CLAIMED"
            c.claimed_at = now

        session.commit()
        session.refresh(wallet)

        return ClaimCommissionResponse(
            claimedAmount=round(total_to_claim, 2),
            balance=float(wallet.cash_balance + wallet.bonus_balance),
            message=f"Successfully claimed ₹{total_to_claim:.2f} commission directly into your main balance!"
        )
