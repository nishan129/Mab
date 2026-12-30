from datetime import datetime
from sqlalchemy import Column, BigInteger, Integer, String, Numeric, Boolean, DateTime, ForeignKey, Index
from sqlalchemy.orm import relationship
from app.model_base import Base


class UserBagItem(Base):
    __tablename__ = "user_bag_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    item_unique_id = Column(String(64), unique=True, nullable=False)
    item_id = Column(Integer, nullable=False)  # 101 = Free Cash, 102 = Deposit Voucher, 103 = Free Spin
    item_name = Column(String(100), nullable=False)
    value = Column(Numeric(10, 2), default=0.00, nullable=False)
    is_claimed = Column(Boolean, default=False)
    expire_time = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="bag_items")


class MailMessage(Base):
    __tablename__ = "mail_messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    title = Column(String(200), nullable=False)
    content = Column(String(1000), nullable=False)
    reward_amount = Column(Numeric(10, 2), default=0.00)
    is_reward_claimed = Column(Boolean, default=False)
    is_read = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class UserFavorite(Base):
    __tablename__ = "user_favorites"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    game_id = Column(String(100), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="favorites")

    __table_args__ = (
        Index("uk_user_game_fav", "user_id", "game_id", unique=True),
    )
