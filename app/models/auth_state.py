from datetime import datetime

from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, Index, Integer, LargeBinary, String

from app.model_base import Base


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"

    token_hash = Column(String(64), primary_key=True)
    expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (Index("idx_revoked_tokens_expiry", "expires_at"),)


class SmsVerificationChallenge(Base):
    __tablename__ = "sms_verification_challenges"

    phone = Column(String(20), primary_key=True)
    scope = Column(String(32), primary_key=True)
    generation = Column(String(32), nullable=False)
    code_hash = Column(String(64), nullable=False)
    expires_at = Column(DateTime, nullable=False, index=True)


class SmsRateBucket(Base):
    __tablename__ = "sms_rate_buckets"

    key = Column(String(64), primary_key=True)
    count = Column(Integer, nullable=False)
    expires_at = Column(DateTime, nullable=False)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    token_hash = Column(String(64), primary_key=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    family_id = Column(String(36), nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False, index=True)
    # The PostgreSQL migration also supplies a UTC fallback for older replicas.
    session_started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    used_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    replaced_by = Column(String(64), nullable=True)
    ip = Column(String(45), nullable=True)
    user_agent = Column(String(512), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class AdminAuthenticator(Base):
    __tablename__ = "admin_authenticators"

    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    key_id = Column(String(64), nullable=False)
    encrypted_seed = Column(LargeBinary, nullable=False)
    last_used_step = Column(BigInteger, default=-1, nullable=False)
    failure_count = Column(Integer, default=0, nullable=False)
    failure_window_until = Column(DateTime, nullable=True)


class StepUpToken(Base):
    __tablename__ = "step_up_tokens"

    token_hash = Column(String(64), primary_key=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    action = Column(String(40), nullable=False)
    expires_at = Column(DateTime, nullable=False, index=True)
    used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
