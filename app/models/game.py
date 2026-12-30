from datetime import datetime
from sqlalchemy import Column, String, Numeric, Boolean, Integer, DateTime
from sqlalchemy.orm import relationship
from app.model_base import Base


class Game(Base):
    __tablename__ = "games"

    id = Column(String(100), primary_key=True)
    name = Column(String(150), nullable=False)
    provider = Column(String(50), nullable=False, index=True)  # JILI, PG, PP, EVO, AWC, BTI, PNG, SPRIBE, INTERNAL
    category = Column(String(50), nullable=False, index=True)  # SLOT, LIVE, CRICKET, TABLE, CRASH, FISHING, LOTTERY
    icon_url = Column(String(255), nullable=True)
    is_hot = Column(Boolean, default=False)
    is_new = Column(Boolean, default=False)
    min_bet = Column(Numeric(10, 2), default=1.00)
    max_bet = Column(Numeric(10, 2), default=50000.00)
    rtp = Column(Numeric(5, 2), default=96.50)  # Theoretical Return to Player %
    status = Column(String(20), default="ACTIVE")
    created_at = Column(DateTime, default=datetime.utcnow)

    sessions = relationship("GameSession", back_populates="game", cascade="all, delete-orphan")
