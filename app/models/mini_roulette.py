from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, JSON, LargeBinary, Numeric, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.model_base import Base


class MiniRouletteRound(Base):
    __tablename__ = "mini_roulette_rounds"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    wallet_hold_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("wallet_holds.id", ondelete="RESTRICT"), unique=True)
    commitment_idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    layout_hash: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="COMMITTED")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    config_version: Mapped[int] = mapped_column(Integer, nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    total_stake_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    gross_payout_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    net_result_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    commitment_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    commitment_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    commitment_receipt: Mapped[dict] = mapped_column(JSON, nullable=False)
    nonce: Mapped[int] = mapped_column(BigInteger, nullable=False)
    encrypted_server_seed: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    server_seed_iv: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    client_seed: Mapped[str | None] = mapped_column(String(128))
    winning_number: Mapped[int | None] = mapped_column(Integer)
    rng_receipt: Mapped[dict | None] = mapped_column(JSON)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime)
    commitment_expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    drawn_at: Mapped[datetime | None] = mapped_column(DateTime)
    settled_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    bets: Mapped[list[MiniRouletteBet]] = relationship(back_populates="round", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_mr_round_user_idempotency"),
        UniqueConstraint("user_id", "commitment_idempotency_key", name="uq_mr_commitment_user_idempotency"),
        UniqueConstraint("nonce", name="uq_mr_round_rng_nonce"),
        CheckConstraint("currency = 'INR'", name="ck_mr_round_currency_inr"),
        CheckConstraint("total_stake_minor >= 0 AND total_stake_minor <= 1000000", name="ck_mr_round_total_stake"),
        CheckConstraint("gross_payout_minor >= 0", name="ck_mr_round_payout"),
        CheckConstraint("winning_number IS NULL OR winning_number BETWEEN 1 AND 12", name="ck_mr_round_winning_number"),
        CheckConstraint("status IN ('COMMITTED','ACCEPTED','SETTLED','REFUNDED','EXPIRED','REVIEW_REQUIRED')", name="ck_mr_round_status"),
        Index("ix_mr_rounds_user_created", "user_id", "created_at"),
        Index("ix_mr_rounds_pending", "status", "created_at"),
        Index("ix_mr_rounds_accepted", "status", "accepted_at", "id"),
        Index("uq_mr_one_unresolved_round_per_user", "user_id", unique=True,
              postgresql_where=text("status IN ('COMMITTED','ACCEPTED','REVIEW_REQUIRED')"),
              sqlite_where=text("status IN ('COMMITTED','ACCEPTED','REVIEW_REQUIRED')")),
    )


class MiniRouletteBet(Base):
    __tablename__ = "mini_roulette_bets"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    round_id: Mapped[str] = mapped_column(String(36), ForeignKey("mini_roulette_rounds.id", ondelete="RESTRICT"), nullable=False)
    position_id: Mapped[str] = mapped_column(String(48), nullable=False)
    bet_type: Mapped[str] = mapped_column(String(16), nullable=False)
    covered_numbers: Mapped[list[int]] = mapped_column(JSON, nullable=False)
    stake_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    multiplier_milli: Mapped[int] = mapped_column(Integer, nullable=False)
    is_winner: Mapped[bool | None] = mapped_column(nullable=True)
    payout_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    round: Mapped[MiniRouletteRound] = relationship(back_populates="bets")

    __table_args__ = (
        UniqueConstraint("round_id", "position_id", name="uq_mr_bet_round_position"),
        CheckConstraint("stake_minor > 0 AND stake_minor % 100 = 0", name="ck_mr_bet_stake_whole_rupee"),
        CheckConstraint("payout_minor >= 0", name="ck_mr_bet_payout"),
        CheckConstraint("multiplier_milli > 0", name="ck_mr_bet_multiplier"),
        Index("ix_mr_bets_round", "round_id"),
    )


class MiniRouletteRoundResolution(Base):
    """Auditable operator resolution for a round whose RNG receipt failed verification."""
    __tablename__ = "mini_roulette_round_resolutions"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    round_id: Mapped[str] = mapped_column(String(36), ForeignKey("mini_roulette_rounds.id", ondelete="RESTRICT"), nullable=False, unique=True)
    operator_user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        CheckConstraint("action = 'REFUND'", name="ck_mr_resolution_refund_only"),
        Index("ix_mr_resolution_operator_created", "operator_user_id", "created_at"),
    )
