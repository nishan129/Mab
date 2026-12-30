from datetime import datetime
from sqlalchemy import Column, Integer, BigInteger, String, Boolean, DateTime, ForeignKey, Index, UniqueConstraint, Uuid
from sqlalchemy.orm import relationship
from app.model_base import Base
from app.core.user_ids import new_user_id


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Uuid(as_uuid=True), nullable=False, default=new_user_id)
    signup_user_id = Column(String(30), nullable=True)
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_users_user_id"),
        UniqueConstraint("signup_user_id", name="uq_users_signup_user_id"),
    )
    mobile = Column(String(20), unique=True, index=True, nullable=True)
    email = Column(String(255), nullable=True)
    nickname = Column(String(50), nullable=True)
    avatar_id = Column(String(50), default="1")
    channel = Column(String(100), nullable=True, index=True)
    login_channel = Column(String(100), nullable=True)
    agent_id = Column(BigInteger, ForeignKey("users.id"), nullable=True, index=True)
    parent_agent_id = Column(BigInteger, ForeignKey("users.id"), nullable=True)
    signup_ip = Column(String(45), nullable=True)
    last_login_ip = Column(String(45), nullable=True)
    last_login_at = Column(DateTime, nullable=True)
    is_guest = Column(Boolean, default=False)
    status = Column(String(20), default="ACTIVE")  # ACTIVE, RESTRICTED, BANNED
    role = Column(String(20), default="PLAYER")    # PLAYER, ADMIN
    first_recharge_at = Column(DateTime, nullable=True)
    age_verified = Column(Boolean, default=True)   # Licensed compliance check
    state = Column(String(100), nullable=True)     # For Indian state jurisdiction checks
    withdraw_pin = Column(String(100), nullable=True)  # 6-digit withdrawal security PIN (hashed)
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    credentials = relationship("UserCredential", back_populates="user", cascade="all, delete-orphan")
    wallet = relationship("Wallet", back_populates="user", uselist=False, cascade="all, delete-orphan")
    vip_progress = relationship("UserVipProgress", back_populates="user", uselist=False, cascade="all, delete-orphan")
    payout_methods = relationship("PayoutMethod", back_populates="user", cascade="all, delete-orphan")
    payment_orders = relationship("PaymentOrder", back_populates="user", cascade="all, delete-orphan")
    withdrawal_orders = relationship("WithdrawalOrder", back_populates="user", cascade="all, delete-orphan")
    bets = relationship("Bet", back_populates="user", cascade="all, delete-orphan")
    game_sessions = relationship("GameSession", back_populates="user", cascade="all, delete-orphan")
    fantasy_entries = relationship("FantasyEntry", back_populates="user", cascade="all, delete-orphan")
    bag_items = relationship("UserBagItem", back_populates="user", cascade="all, delete-orphan")
    favorites = relationship("UserFavorite", back_populates="user", cascade="all, delete-orphan")
    responsible_limit = relationship("ResponsibleGamblingLimit", back_populates="user", uselist=False, cascade="all, delete-orphan")


class UserCredential(Base):
    __tablename__ = "user_credentials"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    identity_type = Column(String(30), nullable=False)  # PHONE_PASSWORD, GOOGLE_OAUTH, GUEST_KEY, SMS_OTP
    identifier = Column(String(255), nullable=False)    # Mobile number, Google sub ID, or Guest authKey
    credential_hash = Column(String(255), nullable=True)# Password hash or OAuth access secret
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User", back_populates="credentials")

    __table_args__ = (
        Index("uk_identity_type_identifier", "identity_type", "identifier", unique=True),
    )
