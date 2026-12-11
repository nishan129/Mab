"""Aviator Redis architecture's isolated durable projection models."""
from datetime import datetime
from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, SmallInteger, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class AviatorRedisWallet(Base):
    __tablename__ = "aviator_wallets"
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    balance_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    __table_args__ = (CheckConstraint("balance_minor >= 0", name="ck_aviator_wallet_balance_nonnegative"),)


class AviatorRedisRound(Base):
    __tablename__ = "aviator_round_history"
    round_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    server_seed: Mapped[str | None] = mapped_column(String(64), nullable=True)
    server_seed_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    client_seed: Mapped[str] = mapped_column(String(128), nullable=False)
    nonce: Mapped[int] = mapped_column(BigInteger, nullable=False)
    crash_point: Mapped[float | None] = mapped_column(Numeric(8, 2), nullable=True)
    state: Mapped[str] = mapped_column(String(12), nullable=False)
    betting_ends_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    started_at_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    crashed_at_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    __table_args__ = (CheckConstraint("state IN ('BETTING', 'RUNNING', 'CRASHED')", name="ck_aviator_round_history_state"),)


class AviatorRedisBet(Base):
    __tablename__ = "aviator_bet_history"
    bet_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    round_id: Mapped[int] = mapped_column(Integer, ForeignKey("aviator_round_history.round_id", ondelete="CASCADE"), nullable=False)
    panel: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    auto_cashout_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    cashed_out: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cashout_multiplier: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    payout_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    created_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    __table_args__ = (
        UniqueConstraint("round_id", "user_id", "panel", name="uq_aviator_bet_history_user_round_panel"),
        CheckConstraint("panel IN (1, 2)", name="ck_aviator_bet_history_panel"),
        CheckConstraint("amount_minor > 0", name="ck_aviator_bet_history_amount"),
        CheckConstraint("status IN ('pending', 'queued', 'active', 'won', 'lost', 'cancelled')", name="ck_aviator_bet_history_status"),
        Index("ix_aviator_bet_history_user_round", "user_id", "round_id"),
        Index("ix_aviator_bet_history_round_status", "round_id", "status"),
    )


class AviatorRedisWalletLedger(Base):
    __tablename__ = "aviator_wallet_ledger"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("aviator_wallets.user_id", ondelete="CASCADE"), nullable=False)
    round_id: Mapped[int] = mapped_column(Integer, nullable=False)
    bet_id: Mapped[str] = mapped_column(String(80), nullable=False)
    panel: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    balance_before_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    balance_after_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_aviator_wallet_ledger_idem"),
        Index("ix_aviator_wallet_ledger_user_time", "user_id", "created_at"),
        Index("ix_aviator_wallet_ledger_round_action", "round_id", "action"),
    )


class AviatorEngineEpoch(Base):
    """Durable latest Aviator scheduler fencing epoch for projection validation."""
    __tablename__ = "aviator_engine_epoch"
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    epoch: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class AviatorProjectionEvent(Base):
    """Exactly-once DB marker and disposition for each Redis stream event."""
    __tablename__ = "aviator_projection_events"
    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    stream_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    epoch: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    projected_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    __table_args__ = (
        CheckConstraint("status IN ('projected', 'stale_epoch', 'ignored')",
                        name="ck_aviator_projection_events_status"),
        Index("ix_aviator_projection_events_epoch_status", "epoch", "status"),
    )
