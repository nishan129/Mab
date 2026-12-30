from datetime import datetime

from sqlalchemy import CheckConstraint, Column, DateTime, Index, Integer, JSON, String, UniqueConstraint

from app.model_base import Base


class OutboxEvent(Base):
    __tablename__ = "outbox_events"

    event_id = Column(String(36), primary_key=True)
    aggregate_type = Column(String(100), nullable=False)
    aggregate_id = Column(String(100), nullable=False)
    event_type = Column(String(100), nullable=False)
    payload = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    available_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    status = Column(String(16), nullable=False, default="pending", server_default="pending")
    attempts = Column(Integer, nullable=False, default=0, server_default="0")
    last_error = Column(String(500), nullable=True)
    dedup_key = Column(String(255), nullable=False)

    __table_args__ = (
        CheckConstraint("status IN ('pending', 'sent', 'failed')", name="ck_outbox_events_status"),
        CheckConstraint("attempts >= 0", name="ck_outbox_events_attempts_nonnegative"),
        UniqueConstraint("dedup_key", name="uq_outbox_events_dedup_key"),
        Index("ix_outbox_events_status_available_created", "status", "available_at", "created_at"),
        Index("ix_outbox_events_status_created", "status", "created_at"),
    )
