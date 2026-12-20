from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.models.outbox import OutboxEvent
from app.config import settings


def producer_enabled(event_type: str) -> bool:
    """Per-event rollout switch; unset lottery switch preserves Phase 2A behavior."""
    if event_type == "LOTTERY_RESULT":
        specific = settings.OUTBOX_LOTTERY_SETTLEMENT_ENABLED
        return settings.OUTBOX_ENABLED if specific is None else bool(specific)
    if event_type == "CRICKET_SETTLEMENT":
        return bool(settings.OUTBOX_CRICKET_SETTLEMENT_ENABLED)
    if event_type == "WALLET_STATUS":
        return bool(settings.OUTBOX_WALLET_STATUS_ENABLED)
    if event_type.startswith("MINI_ROULETTE_"):
        return bool(settings.OUTBOX_MINI_ROULETTE_ENABLED)
    if event_type.startswith("ROAD_CROSSING_"):
        return bool(settings.OUTBOX_ROAD_CROSSING_ENABLED)
    return False


def queue_wallet_status_event(session: Session, *, user_id: int, aggregate_id: str, status: str) -> None:
    if not producer_enabled("WALLET_STATUS"):
        return
    add_outbox_event(session, aggregate_type="payment", aggregate_id=aggregate_id,
        event_type="WALLET_STATUS", dedup_key=f"wallet-status:{aggregate_id}:{status}",
        payload={"userId": int(user_id), "message": {"code": "PAYMENT_STATUS_UPDATED",
            "data": {"orderId": aggregate_id, "status": status}}})


def add_outbox_event(
    session: Session,
    *,
    aggregate_type: str,
    aggregate_id: str | int,
    event_type: str,
    payload: dict[str, Any],
    dedup_key: str,
    available_at: datetime | None = None,
) -> OutboxEvent:
    """Stage an event in the caller's transaction; this function never commits."""
    event = OutboxEvent(
        event_id=str(uuid.uuid4()),
        aggregate_type=aggregate_type,
        aggregate_id=str(aggregate_id),
        event_type=event_type,
        payload=payload,
        dedup_key=dedup_key,
        available_at=available_at or datetime.utcnow(),
    )
    session.add(event)
    return event
