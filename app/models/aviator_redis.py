"""Aviator Redis architecture's isolated durable projection models."""
from datetime import datetime
from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, SmallInteger, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.model_base import Base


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
    wallet_stream_anchor: Mapped[str | None] = mapped_column(String(160), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class AviatorWalletRepair(Base):
    """Per-bet retry/backoff state for the three W3 wallet repairs."""
    __tablename__ = "aviator_wallet_repairs"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    case_type: Mapped[str] = mapped_column(String(24), nullable=False)
    bet_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    event_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    __table_args__ = (
        UniqueConstraint("case_type", "bet_id", name="uq_aviator_wallet_repair_case_bet"),
        CheckConstraint("case_type IN ('registration', 'cancel_refund', 'cashout_credit')",
            name="ck_aviator_wallet_repair_case"),
        CheckConstraint("attempt_count >= 0", name="ck_aviator_wallet_repair_attempts"),
        Index("ix_aviator_wallet_repair_due", "completed_at", "next_attempt_at"),
    )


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
