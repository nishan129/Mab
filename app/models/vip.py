from datetime import datetime
from sqlalchemy import Column, BigInteger, Integer, Numeric, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from app.model_base import Base


class VipLevel(Base):
    __tablename__ = "vip_levels"

    level = Column(Integer, primary_key=True)  # 0 to 10
    required_experience = Column(BigInteger, nullable=False)  # Turnover threshold in cents or INR
    level_up_bonus = Column(Numeric(10, 2), nullable=False)
    daily_cashback_percent = Column(Numeric(5, 2), nullable=False)
    monthly_cashback_percent = Column(Numeric(5, 2), nullable=False)
    weekly_salary = Column(Numeric(10, 2), default=0.00)

    user_progresses = relationship("UserVipProgress", back_populates="vip_level")


class UserVipProgress(Base):
    __tablename__ = "user_vip_progress"

    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    current_level = Column(Integer, ForeignKey("vip_levels.level"), default=1, nullable=False)
    current_experience = Column(BigInteger, default=0, nullable=False)
    daily_cashback_claimed = Column(Numeric(10, 2), default=0.00)
    monthly_cashback_claimed = Column(Numeric(10, 2), default=0.00)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User", back_populates="vip_progress")
    vip_level = relationship("VipLevel", back_populates="user_progresses")
