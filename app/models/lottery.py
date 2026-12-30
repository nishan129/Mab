from datetime import datetime
from sqlalchemy import Column, Integer, BigInteger, String, Numeric, DateTime, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import relationship
from app.model_base import Base


class LotteryPeriod(Base):
    __tablename__ = "lottery_periods"

    id = Column(Integer, primary_key=True, autoincrement=True)
    game_type = Column(String(50), nullable=False, index=True)  # wingo_30s, wingo_1min, wingo_3min, wingo_5min, trx_1min, k3_1min, 5d_1min
    issue_number = Column(String(50), nullable=False, index=True)
    
    # Outcomes
    result_number = Column(Integer, nullable=True)             # 0-9 for WinGo/TRX, sum for K3/5D
    result_color = Column(String(50), nullable=True)           # green, red, violet, red_violet, green_violet
    result_size = Column(String(20), nullable=True)            # big, small
    block_hash = Column(String(100), nullable=True)            # For TRX Win Go verification
    extra_data = Column(String(255), nullable=True)            # Dice faces for K3 (e.g. "3,4,5") or digits for 5D
    seed_commitment = Column(String(64), nullable=True)
    server_seed = Column(String(64), nullable=True)
    
    status = Column(String(20), default="OPEN", index=True)    # OPEN, SEALED, SETTLED
    start_time = Column(DateTime, nullable=False)
    end_time = Column(DateTime, nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    bets = relationship("LotteryBet", back_populates="period", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("game_type", "issue_number", name="uq_lottery_game_issue"),
        Index("idx_lottery_game_status", "game_type", "status"),
        Index("idx_lottery_game_end_time", "game_type", "end_time"),
    )


class LotteryBet(Base):
    __tablename__ = "lottery_bets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    period_id = Column(Integer, ForeignKey("lottery_periods.id", ondelete="CASCADE"), nullable=False, index=True)
    
    game_type = Column(String(50), nullable=False, index=True)
    issue_number = Column(String(50), nullable=False, index=True)
    
    bet_type = Column(String(30), nullable=False)              # COLOR, NUMBER, SIZE, SUM
    bet_select = Column(String(50), nullable=False)            # green, red, violet, 0..9, big, small
    bet_amount = Column(Numeric(15, 2), nullable=False)        # Gross stake (e.g. 100.00)
    multiple = Column(Integer, default=1, nullable=False)      # Stake multiplier (e.g. 5x)
    fee_amount = Column(Numeric(15, 2), default=0.00)          # 2% platform commission
    net_amount = Column(Numeric(15, 2), nullable=False)        # Stake after 2% fee
    win_amount = Column(Numeric(15, 2), default=0.00)          # Net winning payout
    
    status = Column(String(20), default="PENDING", index=True) # PENDING, WON, LOST, CANCELLED
    placed_at = Column(DateTime, default=datetime.utcnow, index=True)
    settled_at = Column(DateTime, nullable=True)
    idempotency_key = Column(String(128), nullable=True)
    request_hash = Column(String(64), nullable=True)

    user = relationship("User")
    period = relationship("LotteryPeriod", back_populates="bets")

    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_lottery_bet_user_idempotency"),
        Index("idx_lottery_bets_user_placed", "user_id", "placed_at"),
    )
