from datetime import datetime, date
from sqlalchemy import Column, Integer, BigInteger, String, Numeric, DateTime, Date, ForeignKey, Index, Boolean
from sqlalchemy.orm import relationship
from app.model_base import Base


class DailyRewardClaim(Base):
    __tablename__ = "daily_reward_claims"

    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True)
    reward = Column(String(32), primary_key=True)
    claim_day = Column(Date, primary_key=True)


class DailyAttendance(Base):
    __tablename__ = "daily_attendances"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    streak_days = Column(Integer, default=0, nullable=False)   # 1 to 7 days
    last_checkin_date = Column(Date, nullable=True)
    total_claimed_bonus = Column(Numeric(15, 2), default=0.00)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User")


class GiftCode(Base):
    __tablename__ = "gift_codes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(50), unique=True, nullable=False, index=True)  # e.g. "BDG2026", "WELCOME500"
    reward_amount = Column(Numeric(15, 2), nullable=False)
    max_uses = Column(Integer, default=1000)
    used_count = Column(Integer, default=0)
    is_active = Column(Boolean, default=True)
    expires_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class UserGiftRedemption(Base):
    __tablename__ = "user_gift_redemptions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    gift_code_id = Column(Integer, ForeignKey("gift_codes.id", ondelete="CASCADE"), nullable=False)
    code = Column(String(50), nullable=False)
    amount_rewarded = Column(Numeric(15, 2), nullable=False)
    redeemed_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User")
    gift = relationship("GiftCode")

    __table_args__ = (
        Index("uk_user_gift_redemption", "user_id", "gift_code_id", unique=True),
    )
