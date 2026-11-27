from datetime import datetime
from sqlalchemy import Column, BigInteger, String, Numeric, Boolean, Integer, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship
from app.database import Base


class ResponsibleGamblingLimit(Base):
    __tablename__ = "responsible_gambling_limits"

    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    daily_deposit_limit = Column(Numeric(15, 2), nullable=True)
    weekly_deposit_limit = Column(Numeric(15, 2), nullable=True)
    monthly_deposit_limit = Column(Numeric(15, 2), nullable=True)
    daily_loss_limit = Column(Numeric(15, 2), nullable=True)
    session_time_limit_minutes = Column(Integer, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User", back_populates="responsible_limit")


class SelfExclusion(Base):
    __tablename__ = "self_exclusions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    start_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    end_at = Column(DateTime, nullable=True)  # None = permanent
    is_permanent = Column(Boolean, default=False)
    reason = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    admin_id = Column(BigInteger, nullable=True, index=True)
    action = Column(String(100), nullable=False)  # FREEZE_ACCOUNT, APPROVE_WITHDRAWAL, RECONCILE_UTR, etc.
    target_type = Column(String(50), nullable=False)  # USER, PAYMENT_ORDER, WITHDRAWAL_ORDER
    target_id = Column(String(100), nullable=False)
    details = Column(String(1000), nullable=True)
    ip_address = Column(String(45), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"

    key = Column(String(128), primary_key=True)
    request_path = Column(String(255), nullable=False)
    request_hash = Column(String(64), nullable=False)
    response_status = Column(Integer, nullable=False)
    response_body = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
