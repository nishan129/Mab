from datetime import date
from decimal import Decimal
from typing import List, Dict, Any
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.models.vip import VipLevel, UserVipProgress
from app.models.wallet import WalletEntryType, WalletLedger
from app.services.wallet_ledger_service import WalletLedgerService
from app.schemas.vip import VipConfigItem, UserVipDetail
from app.core.exceptions import BadRequestException


class VipService:
    @classmethod
    def get_vip_config(cls, session: Session) -> List[VipConfigItem]:
        stmt = select(VipLevel).order_by(VipLevel.level.asc())
        levels = session.execute(stmt).scalars().all()
        return [
            VipConfigItem(
                level=lvl.level,
                requiredExperience=int(lvl.required_experience),
                levelUpBonus=float(lvl.level_up_bonus),
                dailyCashBack=float(lvl.daily_cashback_percent),
                monthlyCashBack=float(lvl.monthly_cashback_percent),
                weeklySalary=float(lvl.weekly_salary or 0.0)
            )
            for lvl in levels
        ]

    @classmethod
    def get_user_vip_detail(cls, session: Session, user_id: int) -> UserVipDetail:
        stmt = select(UserVipProgress).where(UserVipProgress.user_id == user_id)
        prog = session.execute(stmt).scalars().first()
        cur_level = prog.current_level if prog else 1
        cur_xp = int(prog.current_experience) if prog else 0

        next_lvl_stmt = select(VipLevel).where(VipLevel.level == cur_level + 1)
        next_lvl = session.execute(next_lvl_stmt).scalars().first()
        next_xp = int(next_lvl.required_experience) if next_lvl else cur_xp

        daily_cashback = round(cur_level * 15.5, 2)
        monthly_cashback = round(cur_level * 50.0, 2)

        return UserVipDetail(
            currentLevel=cur_level,
            currentExperience=cur_xp,
            nextLevelExperience=next_xp,
            dailyCashBackAvailable=daily_cashback,
            monthlyCashBackAvailable=monthly_cashback,
            dailyCashBackClaimed=float(prog.daily_cashback_claimed) if prog else 0.0,
            monthlyCashBackClaimed=float(prog.monthly_cashback_claimed) if prog else 0.0
        )

    @classmethod
    def claim_reward(cls, session: Session, user_id: int, reward_type: str) -> Dict[str, Any]:
        wallet = WalletLedgerService.lock_for_user(session, user_id)
        stmt = select(UserVipProgress).where(UserVipProgress.user_id == user_id).with_for_update().execution_options(populate_existing=True)
        prog = session.execute(stmt).scalars().first()
        if not prog:
            raise BadRequestException("User VIP progress not found")

        today = date.today()
        rewards = {
            "UPGRADE": (str(prog.current_level), Decimal("100.00")),
            "DAILY": (today.isoformat(), Decimal("15.50")),
            "MONTHLY": (today.strftime("%Y-%m"), Decimal("50.00")),
        }
        if reward_type not in rewards:
            raise BadRequestException("Invalid reward type")
        period, rate = rewards[reward_type]
        reference = f"{user_id}:{reward_type}:{period}"
        key = f"vip:{reference}"
        claim_amt = session.scalar(select(WalletLedger.amount).where(
            WalletLedger.wallet_id == wallet.id, WalletLedger.field == "bonus_balance",
            WalletLedger.idempotency_key == key))
        already_claimed = claim_amt is not None
        if claim_amt is None:
            claim_amt = prog.current_level * rate
            WalletLedgerService.credit(session, wallet.id, "bonus_balance", claim_amt,
                WalletEntryType.BONUS_CREDIT, key, "VIP_REWARD", reference)
            if reward_type == "DAILY":
                prog.daily_cashback_claimed += claim_amt
            elif reward_type == "MONTHLY":
                prog.monthly_cashback_claimed += claim_amt
        session.commit()

        return {
            "status": 200,
            "claimedAmount": 0.0 if already_claimed else float(claim_amt),
            "alreadyClaimed": already_claimed,
            "rewardType": reward_type,
            "message": ("Reward already claimed for this period." if already_claimed
                        else f"Successfully claimed ₹{claim_amt:.2f} VIP bonus reward!")
        }
