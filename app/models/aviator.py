from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Integer, Numeric, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from app.clock import utcnow
from app.database import Base


class AviatorRound(Base):
    __tablename__ = "aviator_rounds"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    crash: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class AviatorGameState(Base):
    """Singleton, restart-safe coordinator row for the current round."""
    __tablename__ = "aviator_game_state"
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    round_id: Mapped[int] = mapped_column(Integer, nullable=False)
    phase: Mapped[str] = mapped_column(String(12), nullable=False)
    crash: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    phase_started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    phase_ends_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    flight_started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_aviator_game_state_singleton"),
        CheckConstraint("phase IN ('WAITING', 'BETTING', 'RUNNING', 'CRASHED')", name="ck_aviator_game_state_phase"),
    )


