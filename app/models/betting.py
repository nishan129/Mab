from datetime import datetime
from sqlalchemy import Column, Integer, BigInteger, String, Numeric, DateTime, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import relationship
from app.model_base import Base


# Legacy generic bet table; still referenced by admin/history/cricket paths, so retained.
class Bet(Base):
    __tablename__ = "bets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    provider_id = Column(String(50), nullable=False)  # JILI, EVO, PP, BTI, PG, SPRIBE, INTERNAL
    game_id = Column(String(100), nullable=False, index=True)
    game_name = Column(String(150), nullable=False)
    game_type = Column(String(50), nullable=True, index=True)
    round_number = Column(String(100), nullable=True, index=True)
    selected_option = Column(String(150), nullable=True)
    result = Column(String(255), nullable=True)
    bet_amount = Column(Numeric(15, 2), nullable=False)
    win_amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    refund_amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    actual_profit_loss = Column(Numeric(15, 2), nullable=True)
    multiplier = Column(Numeric(10, 2), default=0.00, nullable=False)
    status = Column(String(20), default="SETTLED", nullable=False)  # PENDING, SETTLED, CANCELLED
    idempotency_key = Column(String(128), nullable=True)
    placed_at = Column(DateTime, default=datetime.utcnow, index=True)
    settled_at = Column(DateTime, nullable=True)

    user = relationship("User", back_populates="bets")

    __table_args__ = (
        Index("idx_bets_user_placed_at", "user_id", "placed_at"),
        Index("idx_bets_user_status_placed", "user_id", "status", "placed_at"),
        UniqueConstraint("user_id", "idempotency_key", name="uq_bets_user_idempotency"),
    )
