from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, BigInteger, JSON, Numeric, SmallInteger, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.clock import utcnow
from app.model_base import Base


class AviatorRound(Base):
    __tablename__ = "aviator_rounds"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    server_seed_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    server_seed: Mapped[str | None] = mapped_column(String(64), nullable=True)
    client_seed: Mapped[str | None] = mapped_column(String(128), nullable=True)
    nonce: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    crash_multiplier: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    state: Mapped[str] = mapped_column(String(12), nullable=False, default="WAITING")
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    crashed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    __table_args__ = (
        CheckConstraint("state IN ('WAITING', 'FLYING', 'CRASHED', 'VOID')", name="ck_aviator_round_state"),
    )


class AviatorGameState(Base):
    """Singleton, restart-safe coordinator row for the current round."""
    __tablename__ = "aviator_game_state"
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    round_id: Mapped[int] = mapped_column(Integer, nullable=False)
    phase: Mapped[str] = mapped_column(String(12), nullable=False)
    crash: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    phase_started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    phase_ends_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    flight_started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    bot_bets: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_aviator_game_state_singleton"),
        CheckConstraint("phase IN ('WAITING', 'FLYING', 'CRASHED')", name="ck_aviator_game_state_phase"),
    )


class AviatorBet(Base):
    __tablename__ = "aviator_bets"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    # AviatorRound rows are written on crash, so round_id intentionally has no FK.
    round_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    panel: Mapped[int] = mapped_column(Integer, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    auto_cashout: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    cashout_multiplier: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    payout: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    auto_bet: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="pending")
    wallet_mode: Mapped[str] = mapped_column(String(8), nullable=False, default="legacy", server_default="legacy")
    redis_registration_state: Mapped[str] = mapped_column(String(12), nullable=False,
        default="registered", server_default="registered")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    __table_args__ = (
        Index("ix_aviator_bets_user_round", "user_id", "round_id"),
        Index("ix_aviator_bets_status", "status"),
        Index("ix_aviator_bets_round_status", "round_id", "status"),
        Index("ix_aviator_bets_user_created", "user_id", "created_at"),
        Index("uq_aviator_bet_round_user_panel", "round_id", "user_id", "panel", unique=True,
            postgresql_where=text("status IN ('pending', 'queued', 'active')"),
            sqlite_where=text("status IN ('pending', 'queued', 'active')")),
        CheckConstraint("panel IN (1, 2)", name="ck_aviator_bet_panel"),
        CheckConstraint("amount >= 1 AND amount <= 5000", name="ck_aviator_bet_amount"),
        CheckConstraint("auto_cashout IS NULL OR (auto_cashout >= 1.01 AND auto_cashout <= 5000)", name="ck_aviator_bet_auto_cashout"),
        CheckConstraint("status IN ('pending', 'queued', 'active', 'won', 'lost', 'cancelled')", name="ck_aviator_bet_status"),
        CheckConstraint("wallet_mode IN ('legacy', 'main')", name="ck_aviator_bet_wallet_mode"),
        CheckConstraint("redis_registration_state IN ('pending', 'registered', 'rejected', 'unknown')",
            name="ck_aviator_bet_redis_registration_state"),
    )


class AviatorAction(Base):
    """Durable idempotency result for player initiated Aviator actions."""
    __tablename__ = "aviator_actions"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(80), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(12), nullable=False)
    round_id: Mapped[int] = mapped_column(Integer, nullable=False)
    panel: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    result: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_aviator_action_user_key"),
        Index("ix_aviator_actions_created_at", "created_at"),
    )


class AviatorAutoBetSetting(Base):
    __tablename__ = "aviator_auto_bet_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    panel: Mapped[int] = mapped_column(Integer, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    auto_cashout: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    stop_on_win: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    stop_on_loss: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    rounds_remaining: Mapped[int | None] = mapped_column(Integer, nullable=True)
    realized_net: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    __table_args__ = (
        UniqueConstraint("user_id", "panel", name="uq_aviator_auto_bet_user_panel"),
        CheckConstraint("panel IN (1, 2)", name="ck_aviator_auto_bet_panel"),
        CheckConstraint("amount >= 1 AND amount <= 5000", name="ck_aviator_auto_bet_amount"),
        CheckConstraint("rounds_remaining IS NULL OR rounds_remaining >= 0", name="ck_aviator_auto_bet_rounds"),
    )


