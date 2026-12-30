from datetime import datetime
from sqlalchemy import (BigInteger, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer,
                        Numeric, String, Text, UniqueConstraint)
from app.model_base import Base


class ExchangeOrder(Base):
    __tablename__ = "exchange_orders"
    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    order_uuid = Column(String(64), nullable=False, unique=True, index=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    match_id = Column(String(64), ForeignKey("cricket_matches.id", ondelete="RESTRICT"), nullable=False)
    market_type = Column(String(20), nullable=False)
    selection = Column(String(20), nullable=False)
    side = Column(String(4), nullable=False)
    price = Column(Numeric(8, 3), nullable=False)
    stake = Column(Numeric(14, 2), nullable=False)
    matched_stake = Column(Numeric(14, 2), nullable=False, default=0)
    unmatched_stake = Column(Numeric(14, 2), nullable=False)
    liability_reserved = Column(Numeric(14, 2), nullable=False)
    status = Column(String(20), nullable=False, default="OPEN")
    time_in_force = Column(String(3), nullable=False, default="GTC")
    idempotency_key = Column(String(128), nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    __table_args__ = (UniqueConstraint("user_id", "idempotency_key", name="uq_exchange_orders_user_idempotency"),
        CheckConstraint("stake > 0", name="ck_exchange_orders_stake_positive"),
        CheckConstraint("price >= 1.01 AND price <= 1000.000", name="ck_exchange_orders_price_range"),
        CheckConstraint("matched_stake >= 0 AND matched_stake <= stake", name="ck_exchange_orders_matched_range"),
        CheckConstraint("unmatched_stake = stake - matched_stake", name="ck_exchange_orders_unmatched_consistent"),
        CheckConstraint("side IN ('BACK','LAY')", name="ck_exchange_orders_side"),
        CheckConstraint("status IN ('OPEN','PARTIALLY_MATCHED','MATCHED','CANCELLED','EXPIRED','SETTLED','VOID')", name="ck_exchange_orders_status"),
        CheckConstraint("time_in_force IN ('GTC','IOC','FOK')", name="ck_exchange_orders_tif"),
        Index("ix_exchange_orders_book_priority", "match_id", "market_type", "selection", "side", "status", "price", "created_at", "id"))


class ExchangeMatch(Base):
    __tablename__ = "exchange_matches"
    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    match_uuid = Column(String(64), nullable=False, unique=True, index=True)
    match_id = Column(String(64), ForeignKey("cricket_matches.id", ondelete="RESTRICT"), nullable=False)
    market_type = Column(String(20), nullable=False)
    selection = Column(String(20), nullable=False)
    back_order_id = Column(BigInteger, ForeignKey("exchange_orders.id", ondelete="RESTRICT"), nullable=True)
    lay_order_id = Column(BigInteger, ForeignKey("exchange_orders.id", ondelete="RESTRICT"), nullable=True)
    back_user_id = Column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    lay_user_id = Column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    counterparty_type = Column(String(8), nullable=False)
    price = Column(Numeric(8, 3), nullable=False)
    matched_stake = Column(Numeric(14, 2), nullable=False)
    settled_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    __table_args__ = (CheckConstraint("matched_stake > 0", name="ck_exchange_matches_stake_positive"),
        CheckConstraint("counterparty_type IN ('USER','HOUSE')", name="ck_exchange_matches_counterparty"),
        CheckConstraint("(back_order_id IS NOT NULL OR lay_order_id IS NOT NULL) AND ((counterparty_type = 'USER' AND back_order_id IS NOT NULL AND lay_order_id IS NOT NULL) OR (counterparty_type = 'HOUSE' AND ((back_order_id IS NULL) != (lay_order_id IS NULL))) )", name="ck_exchange_matches_sides"),
        Index("ix_exchange_matches_market", "match_id", "market_type", "selection", "created_at"))


class ExchangeMarketState(Base):
    __tablename__ = "exchange_market_state"
    id = Column(Integer, primary_key=True, autoincrement=True)
    match_id = Column(String(64), ForeignKey("cricket_matches.id", ondelete="CASCADE"), nullable=False)
    market_type = Column(String(20), nullable=False)
    status = Column(String(10), nullable=False, default="OPEN")
    suspended_reason = Column(String(255), nullable=True)
    book_version = Column(BigInteger, nullable=False, default=0)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    __table_args__ = (UniqueConstraint("match_id", "market_type", name="uq_exchange_market_state_match_market"),
        CheckConstraint("status IN ('OPEN','SUSPENDED','SETTLED','VOID')", name="ck_exchange_market_state_status"))


class ExchangeAuditLog(Base):
    __tablename__ = "exchange_audit_log"
    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    actor_type = Column(String(10), nullable=False)
    actor_id = Column(String(64), nullable=True)
    action = Column(String(50), nullable=False)
    entity_type = Column(String(40), nullable=False)
    entity_id = Column(String(100), nullable=False)
    before_json = Column(Text, nullable=True)
    after_json = Column(Text, nullable=True)
    ip_address = Column(String(45), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
