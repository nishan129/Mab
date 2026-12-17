import random
from decimal import Decimal
from datetime import datetime, date, timedelta
from typing import Dict, Any, List
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.models.activity import DailyAttendance, GiftCode, UserGiftRedemption
from app.models.user import User
from app.models.wallet import WalletEntryType
from app.services.idempotency_service import execute_wallet_command
from app.services.wallet_ledger_service import WalletLedgerService
from app.schemas.activity import AttendanceStatusResponse, CheckInResponse, SpinWheelResponse, RedeemCodeResponse
from app.core.exceptions import BadRequestException


ATTENDANCE_REWARDS = [10.0, 15.0, 20.0, 25.0, 30.0, 50.0, 100.0]  # Day 1 to Day 7


class ActivityService:
    @classmethod
    def get_attendance_status(cls, session: Session, user_id: int) -> AttendanceStatusResponse:
        today = date.today()
        stmt = select(DailyAttendance).where(DailyAttendance.user_id == user_id)
        att = session.execute(stmt).scalars().first()

        streak_days = att.streak_days if att else 0
        is_checked_in = (att.last_checkin_date == today) if (att and att.last_checkin_date) else False
        total_claimed = float(att.total_claimed_bonus) if att else 0.0

        # Reset streak if missed more than 1 day
        if att and att.last_checkin_date and (today - att.last_checkin_date).days > 1:
            streak_days = 0

        calendar = []
        for d in range(1, 8):
            calendar.append({
                "day": d,
                "reward": ATTENDANCE_REWARDS[d - 1],
                "status": "CLAIMED" if d <= streak_days else ("AVAILABLE" if d == streak_days + 1 and not is_checked_in else "LOCKED")
            })

        today_bonus = ATTENDANCE_REWARDS[min(streak_days, 6)]

        return AttendanceStatusResponse(
            streakDays=streak_days,
            isCheckedInToday=is_checked_in,
            todayBonus=today_bonus,
            totalClaimed=total_claimed,
            calendar=calendar
        )

    @classmethod
    def check_in(cls, session: Session, user_id: int) -> CheckInResponse:
        today = date.today()
        # Serialize the first check-in too, when there is no attendance row to lock.
        session.execute(select(User.id).where(User.id == user_id).with_for_update())
        stmt = (select(DailyAttendance).where(DailyAttendance.user_id == user_id)
                .with_for_update().execution_options(populate_existing=True))
        att = session.execute(stmt).scalars().first()

        if att and att.last_checkin_date == today:
            raise BadRequestException("Already checked in today. Please return tomorrow!")

        if not att:
            att = DailyAttendance(user_id=user_id, streak_days=1, last_checkin_date=today)
            session.add(att)
        else:
            if att.last_checkin_date and (today - att.last_checkin_date).days == 1:
                att.streak_days = (att.streak_days % 7) + 1
            else:
                att.streak_days = 1
            att.last_checkin_date = today

        reward = ATTENDANCE_REWARDS[att.streak_days - 1]
        reward_dec = Decimal(str(reward))
        att.total_claimed_bonus = (att.total_claimed_bonus or Decimal(0)) + reward_dec
        wallet = WalletLedgerService.lock_for_user(session, user_id)
        reference = f"{user_id}:{today.isoformat()}"
        WalletLedgerService.credit(session, wallet.id, "bonus_balance", reward_dec,
            WalletEntryType.BONUS_CREDIT, f"attendance:{reference}", "ATTENDANCE", reference)

        session.commit()
        session.refresh(wallet)

        return CheckInResponse(
            streakDays=att.streak_days,
            rewardAmount=reward,
            balance=float(wallet.cash_balance + wallet.bonus_balance),
            message=f"Checked in for Day {att.streak_days}! Received ₹{reward:.2f} bonus!"
        )

    @classmethod
    def spin_wheel(cls, session: Session, user_id: int, idempotency_key: str | None = None) -> SpinWheelResponse:
        prizes = [
            {"index": 0, "amount": 5.0, "title": "₹5 Bonus"},
            {"index": 1, "amount": 10.0, "title": "₹10 Bonus"},
            {"index": 2, "amount": 20.0, "title": "₹20 Cash"},
            {"index": 3, "amount": 50.0, "title": "₹50 Cash"},
            {"index": 4, "amount": 100.0, "title": "₹100 Jackpot"},
            {"index": 5, "amount": 500.0, "title": "₹500 Grand Prize"}
        ]
        # Weighted random
        weights = [45, 30, 15, 7, 2.5, 0.5]
        def draw(reference: str):
            chosen = random.choices(prizes, weights=weights, k=1)[0]
            wallet = WalletLedgerService.lock_for_user(session, user_id)
            WalletLedgerService.credit(session, wallet.id, "cash_balance", Decimal(str(chosen["amount"])),
                WalletEntryType.BONUS_CREDIT, f"wheel:{reference}", "WHEEL_SPIN", reference)
            return SpinWheelResponse(
                prizeIndex=chosen["index"], rewardAmount=chosen["amount"],
                balance=float(wallet.cash_balance + wallet.bonus_balance), rewardTitle=chosen["title"]
            ).model_dump()

        result = execute_wallet_command(session, user_id, "/api/v1/activity/spin-wheel",
                                        idempotency_key, {}, draw)
        return SpinWheelResponse.model_validate(result)

    @classmethod
    def redeem_code(cls, session: Session, user_id: int, code_str: str) -> RedeemCodeResponse:
        code_clean = code_str.strip().upper()
        stmt = select(GiftCode).where(GiftCode.code == code_clean, GiftCode.is_active == True)
        gift = session.execute(stmt.with_for_update().execution_options(populate_existing=True)).scalars().first()
        if not gift:
            raise BadRequestException("Invalid or expired gift redemption code")

        if gift.used_count >= gift.max_uses:
            raise BadRequestException("This redemption code has reached maximum usage limit")

        # Check if already redeemed
        r_stmt = select(UserGiftRedemption).where(
            UserGiftRedemption.user_id == user_id,
            UserGiftRedemption.gift_code_id == gift.id
        )
        if session.execute(r_stmt).scalars().first():
            raise BadRequestException("You have already redeemed this gift code")

        # Record redemption
        redemption = UserGiftRedemption(
            user_id=user_id,
            gift_code_id=gift.id,
            code=gift.code,
            amount_rewarded=gift.reward_amount
        )
        gift.used_count += 1
        session.add(redemption)

        wallet = WalletLedgerService.lock_for_user(session, user_id)
        reference = f"{user_id}:{gift.id}"
        WalletLedgerService.credit(session, wallet.id, "bonus_balance", gift.reward_amount,
            WalletEntryType.BONUS_CREDIT, f"gift:{reference}", "GIFT_CODE", reference)

        session.commit()
        session.refresh(wallet)

        return RedeemCodeResponse(
            code=gift.code,
            rewardAmount=float(gift.reward_amount),
            balance=float(wallet.cash_balance + wallet.bonus_balance),
            message=f"Gift code redeemed successfully! Credited ₹{gift.reward_amount:.2f} to your bonus balance."
        )
