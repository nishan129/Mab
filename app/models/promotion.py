from datetime import datetime
from sqlalchemy import Column, Integer, BigInteger, String, Numeric, DateTime, ForeignKey, Index
from sqlalchemy.orm import relationship
from app.model_base import Base


class AffiliateCommission(Base):
    __tablename__ = "affiliate_commissions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)      # Agent
    from_user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True) # Downline player
    tier = Column(Integer, default=1, nullable=False)                                                          # 1=Direct, 2=Sub, 3=Team
    turnover_amount = Column(Numeric(15, 2), nullable=False)                                                  # Bet volume
    commission_rate = Column(Numeric(5, 4), default=0.0060, nullable=False)                                   # 0.6% = 0.0060
    commission_amount = Column(Numeric(15, 2), nullable=False)
    status = Column(String(20), default="UNCLAIMED", index=True)                                              # UNCLAIMED, CLAIMED
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    claimed_at = Column(DateTime, nullable=True)

    agent = relationship("User", foreign_keys=[user_id])
    subordinate = relationship("User", foreign_keys=[from_user_id])
