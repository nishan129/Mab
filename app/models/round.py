from datetime import datetime
from typing import Optional

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.clock import utcnow
from app.model_base import Base





# Deprecated generic round table; retained until a later data migration.
class Round(Base):
    __tablename__ = "rounds"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    game_id: Mapped[str] = mapped_column(ForeignKey("games.id"))
    period: Mapped[str] = mapped_column(String(24))                     # YYYYMMDD + 5-digit index
    status: Mapped[str] = mapped_column(String(10), default="BETTING")  # BETTING|CLOSED|SETTLED|VOID
    start_at: Mapped[datetime] = mapped_column(DateTime)
    bet_close_at: Mapped[datetime] = mapped_column(DateTime)
    end_at: Mapped[datetime] = mapped_column(DateTime)
    server_seed: Mapped[str] = mapped_column(String(64))                # secret until settled
    seed_commitment: Mapped[str] = mapped_column(String(64))            # public sha256(server_seed)
    result: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    result_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    total_staked: Mapped[int] = mapped_column(Integer, default=0)
    total_paid: Mapped[int] = mapped_column(Integer, default=0)
    settled_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    void_reason: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    __table_args__ = (
        UniqueConstraint("game_id", "period", name="game_round_game_period"),   # no duplicate rounds
        Index("ix_rounds_status_end", "status", "end_at"),
    )
