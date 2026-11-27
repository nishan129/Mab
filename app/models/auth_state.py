from datetime import datetime

from sqlalchemy import Column, DateTime, Index, Integer, String

from app.database import Base


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"

    token_hash = Column(String(64), primary_key=True)
    expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (Index("idx_revoked_tokens_expiry", "expires_at"),)


class SmsOtpChallenge(Base):
    __tablename__ = "sms_otp_challenges"

    phone = Column(String(20), primary_key=True)
    code_hash = Column(String(64), nullable=False)
    expires_at = Column(DateTime, nullable=False, index=True)
    attempts = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
