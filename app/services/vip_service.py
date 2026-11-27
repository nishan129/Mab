from typing import List, Dict, Any
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.models.vip import VipLevel, UserVipProgress
from app.models.wallet import Wallet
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
        stmt = select(UserVipProgress).where(UserVipProgress.user_id == user_id)
        prog = session.execute(stmt).scalars().first()
        if not prog:
            raise BadRequestException("User VIP progress not found")

        wallet_stmt = select(Wallet).where(Wallet.user_id == user_id)
        wallet = session.execute(wallet_stmt).scalars().first()
        if not wallet:
            raise BadRequestException("User wallet not found")

        claim_amt = 0.0
        if reward_type == "UPGRADE":
            claim_amt = float(prog.current_level * 100.0)
        elif reward_type == "DAILY":
            claim_amt = round(prog.current_level * 15.5, 2)
            prog.daily_cashback_claimed = float(prog.daily_cashback_claimed) + claim_amt
        elif reward_type == "MONTHLY":
            claim_amt = round(prog.current_level * 50.0, 2)
            prog.monthly_cashback_claimed = float(prog.monthly_cashback_claimed) + claim_amt
        else:
            raise BadRequestException("Invalid reward type")

        wallet.bonus_balance = float(wallet.bonus_balance) + claim_amt
        session.commit()

        return {
            "status": 200,
            "claimedAmount": claim_amt,
            "rewardType": reward_type,
            "message": f"Successfully claimed ₹{claim_amt:.2f} VIP bonus reward!"
        }
