"""Database-backed idempotency primitives for PostgreSQL command handlers."""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta
from typing import Any, Callable

from fastapi.encoders import jsonable_encoder
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.models.compliance import IdempotencyRecord


class IdempotencyConflict(HTTPException):
    def __init__(self, detail: str = "Idempotency key was used with a different request"):
        super().__init__(status_code=409, detail=detail)


def request_fingerprint(body: Any) -> str:
    payload = jsonable_encoder(body)
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def execute_idempotent(
    session: Session, *, user_id: int, command_type: str, key: str | None,
    body: Any, request_path: str, operation: Callable[[], Any],
    durable: bool = False,
) -> Any:
    """Run an operation and persist its response in the same caller transaction.

    `operation` must not commit. Concurrent unique-key inserts serialize in the
    database; the losing request loads and returns the winner's committed result.
    """
    if not durable and (not settings.IDEMPOTENCY_ENABLED or not key):
        return operation()
    if not key or len(key) > 128 or not key.strip():
        raise HTTPException(status_code=422, detail="Idempotency-Key must be 1 to 128 characters")

    now = datetime.utcnow()
    fingerprint = request_fingerprint(body)
    scope = (IdempotencyRecord.user_id == user_id,
             IdempotencyRecord.command_type == command_type,
             IdempotencyRecord.idempotency_key == key)
    existing = session.execute(select(IdempotencyRecord).where(*scope).with_for_update()).scalars().first()
    if existing and existing.expires_at and existing.expires_at <= now:
        session.delete(existing)
        session.flush()
        existing = None
    if existing:
        if existing.request_hash != fingerprint:
            raise IdempotencyConflict()
        if existing.status == "completed":
            return json.loads(existing.response_body)
        raise HTTPException(status_code=409, detail="A request with this Idempotency-Key is still in progress")

    record = IdempotencyRecord(
        key=uuid.uuid4().hex, user_id=user_id, command_type=command_type,
        idempotency_key=key, request_path=request_path, request_hash=fingerprint,
        response_status=200, response_body="null", status="in_progress",
        created_at=now,
        expires_at=None if durable else now + timedelta(hours=max(1, settings.IDEMPOTENCY_RETENTION_HOURS)),
    )
    session.add(record)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        winner = session.execute(select(IdempotencyRecord).where(*scope)).scalars().first()
        if winner and winner.expires_at and winner.expires_at <= datetime.utcnow():
            session.delete(winner)
            session.commit()
            return execute_idempotent(session, user_id=user_id, command_type=command_type,
                key=key, body=body, request_path=request_path, operation=operation, durable=durable)
        if winner and winner.request_hash != fingerprint:
            raise IdempotencyConflict()
        if winner and winner.status == "completed":
            return json.loads(winner.response_body)
        raise HTTPException(status_code=409, detail="A request with this Idempotency-Key is still in progress")

    try:
        result = operation()
        snapshot = jsonable_encoder(result)
        record.response_body = json.dumps(snapshot, separators=(",", ":"), ensure_ascii=False)
        record.status = "completed"
        session.commit()
        return result
    except Exception:
        session.rollback()
        raise


def execute_wallet_command(session: Session, user_id: int, path: str, key: str | None,
                           body: Any, operation: Callable[[str], Any]) -> Any:
    """Persist the original draw or transfer result alongside its ledger movements."""
    # Older callers without a request key submit a distinct command on each call.
    if key is None:
        key = uuid.uuid4().hex
    reference = uuid.uuid5(uuid.NAMESPACE_URL, f"{user_id}:{path}:{key}").hex
    return execute_idempotent(session, user_id=user_id, command_type=path, key=key,
        body=body, request_path=path, operation=lambda: operation(reference), durable=True)
