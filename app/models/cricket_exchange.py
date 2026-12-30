from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from app.model_base import Base


class Market(Base):
    __tablename__ = "cricket_markets"
    id = Column(BigInteger, primary_key=True, autoincrement="ignore_fk")
    match_id = Column(String(64), nullable=False)
    market_type = Column(Text, nullable=False)
    status = Column(Text, nullable=False)
    result_selection_id = Column(BigInteger)
    opens_at = Column(DateTime(timezone=True), nullable=False)
    closes_at = Column(DateTime(timezone=True), nullable=False)
    settled_at = Column(DateTime(timezone=True))
    settled_by = Column(Integer, ForeignKey("users.id"))
    version = Column(Integer, nullable=False, server_default="0")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    __table_args__ = (
        UniqueConstraint("match_id", "market_type"),
        CheckConstraint("market_type IN ('TOSS','MATCH_WINNER')"),
        CheckConstraint("status IN ('OPEN','SUSPENDED','SETTLED','VOID')"),
        ForeignKeyConstraint(
            ["id", "result_selection_id"],
            ["cricket_selections.market_id", "cricket_selections.id"],
            name="fk_cricket_winner",
            use_alter=True,
        ),
    )


class Selection(Base):
    __tablename__ = "cricket_selections"
    id = Column(BigInteger, primary_key=True)
    market_id = Column(BigInteger, ForeignKey("cricket_markets.id"), nullable=False)
    code = Column(Text, nullable=False)
    name = Column(Text, nullable=False)
    odds_back = Column(Numeric(8, 2), nullable=False)
    odds_lay = Column(Numeric(8, 2), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("market_id", "code"),
        UniqueConstraint("market_id", "id"),
        CheckConstraint("odds_lay >= odds_back"),
    )


class Wager(Base):
    __tablename__ = "cricket_exchange_bets"
    id = Column(Uuid, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    market_id = Column(BigInteger, ForeignKey("cricket_markets.id"), nullable=False)
    selection_id = Column(BigInteger, nullable=False)
    side = Column(Text, nullable=False)
    stake = Column(Numeric(18, 2), nullable=False)
    odds = Column(Numeric(8, 2), nullable=False)
    liability = Column(Numeric(18, 2), nullable=False)
    potential_payout = Column(Numeric(18, 2), nullable=False)
    status = Column(Text, nullable=False)
    payout = Column(Numeric(18, 2))
    idempotency_key = Column(String(64), nullable=False)
    request_hash = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    settled_at = Column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key"),
        ForeignKeyConstraint(
            ["market_id", "selection_id"], ["cricket_selections.market_id", "cricket_selections.id"]
        ),
        CheckConstraint("side IN ('BACK','LAY')"),
        CheckConstraint("stake>0"),
        CheckConstraint("odds>1.01"),
        CheckConstraint("liability>=0"),
        CheckConstraint("status IN ('OPEN','WON','LOST','VOID')"),
        Index("ix_cxb_market", "market_id", "status"),
        Index("ix_cxb_history", "user_id", created_at.desc(), id.desc()),
        Index("ix_cxb_selection", "selection_id", "side", "status"),
    )


class MarketEvent(Base):
    __tablename__ = "cricket_market_events"
    id = Column(BigInteger, primary_key=True)
    market_id = Column(BigInteger, ForeignKey("cricket_markets.id"), nullable=False)
    event_type = Column(Text, nullable=False)
    actor = Column(Text, nullable=False)
    payload = Column(JSONB, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
