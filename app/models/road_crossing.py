from __future__ import annotations

from datetime import datetime
from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, JSON, LargeBinary, Numeric, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.model_base import Base


class RoadRuleset(Base):
    __tablename__ = "road_rulesets"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    difficulty: Mapped[str] = mapped_column(String(20), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    terms: Mapped[dict] = mapped_column(JSON, nullable=False)
    rules_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="DRAFT")
    submitted_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime)
    approved_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("difficulty", "version", name="uq_road_ruleset_difficulty_version"),
        CheckConstraint("status IN ('DRAFT','PENDING_APPROVAL','ACTIVE','PAUSED','RETIRED')", name="ck_road_ruleset_status"),
        Index("ix_road_ruleset_active", "difficulty", "status"),
    )


class RoadRound(Base):
    __tablename__ = "road_rounds"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    ruleset_id: Mapped[str] = mapped_column(String(64), ForeignKey("road_rulesets.id", ondelete="RESTRICT"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="COMMITTED")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    stake_minor: Mapped[int | None] = mapped_column(BigInteger)
    last_safe_lane: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    attempted_lane: Mapped[int | None] = mapped_column(Integer)
    gross_offered_minor: Mapped[int | None] = mapped_column(BigInteger)
    gross_paid_minor: Mapped[int | None] = mapped_column(BigInteger)
    refund_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    net_result_minor: Mapped[int | None] = mapped_column(BigInteger)
    result_reason: Mapped[str | None] = mapped_column(String(32))
    bet_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("bets.id", ondelete="RESTRICT"), unique=True)
    wallet_hold_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("wallet_holds.id", ondelete="RESTRICT"), unique=True)
    nonce: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    commitment_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    commitment_receipt: Mapped[dict] = mapped_column(JSON, nullable=False)
    encrypted_server_seed: Mapped[bytes | None] = mapped_column(LargeBinary)
    server_seed_iv: Mapped[bytes | None] = mapped_column(LargeBinary)
    client_seed: Mapped[str | None] = mapped_column(String(128))
    receipt: Mapped[dict | None] = mapped_column(JSON)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    hard_expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    settled_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    ruleset: Mapped[RoadRuleset] = relationship()
    actions: Mapped[list[RoadAction]] = relationship(back_populates="round", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint("currency = 'INR'", name="ck_road_round_currency_inr"),
        CheckConstraint("version >= 0 AND last_safe_lane >= 0", name="ck_road_round_progress_nonnegative"),
        CheckConstraint("stake_minor IS NULL OR stake_minor > 0", name="ck_road_round_stake_positive"),
        CheckConstraint("gross_paid_minor IS NULL OR gross_paid_minor >= 0", name="ck_road_round_gross_nonnegative"),
        CheckConstraint("refund_minor >= 0", name="ck_road_round_refund_nonnegative"),
        CheckConstraint("status IN ('COMMITTED','ACTIVE','LOST','FINISHED','CASHED_OUT','REFUNDED','EXPIRED','REVIEW_REQUIRED')", name="ck_road_round_status"),
        Index("ix_road_round_user_created", "user_id", "created_at", "id"),
        Index("ix_road_round_due", "status", "expires_at", "id"),
        Index("uq_road_one_unresolved_round_per_user", "user_id", unique=True,
              postgresql_where=text("status IN ('COMMITTED','ACTIVE','REVIEW_REQUIRED')"),
              sqlite_where=text("status IN ('COMMITTED','ACTIVE','REVIEW_REQUIRED')")),
    )


class RoadAction(Base):
    __tablename__ = "road_actions"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    round_id: Mapped[str] = mapped_column(String(36), ForeignKey("road_rounds.id", ondelete="RESTRICT"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(24), nullable=False)
    outcome: Mapped[str | None] = mapped_column(String(16))
    lane: Mapped[int | None] = mapped_column(Integer)
    multiplier_bps: Mapped[int | None] = mapped_column(Integer)
    gross_offered_minor: Mapped[int | None] = mapped_column(BigInteger)
    draw_digest: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    round: Mapped[RoadRound] = relationship(back_populates="actions")

    __table_args__ = (
        UniqueConstraint("round_id", "version", name="uq_road_action_round_version"),
        CheckConstraint("action IN ('PLAY','ADVANCE','FINISH','CASH_OUT','RETURN','TIMEOUT','ADMIN_REFUND','REVIEW')", name="ck_road_action_type"),
        Index("ix_road_action_round", "round_id", "version"),
    )


class RoadResolution(Base):
    __tablename__ = "road_resolutions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    round_id: Mapped[str] = mapped_column(String(36), ForeignKey("road_rounds.id", ondelete="RESTRICT"), nullable=False)
    requested_by: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    approved_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(16), nullable=False, default="REFUND")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    request_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)

    __table_args__ = (
        UniqueConstraint("round_id", "status", name="uq_road_resolution_round_status"),
        CheckConstraint("action = 'REFUND'", name="ck_road_resolution_action"),
        CheckConstraint("status IN ('PENDING','APPROVED','CANCELLED')", name="ck_road_resolution_status"),
        Index("ix_road_resolution_queue", "status", "created_at"),
    )
