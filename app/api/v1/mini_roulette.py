from __future__ import annotations

import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.dependencies import get_current_user
from app.core.exceptions import AppException
from app.core.compliance_guard import compliance_guard
from app.database import get_db
from app.models.mini_roulette import MiniRouletteRound
from app.models.user import User
from app.models.wallet import Wallet
from app.schemas.common import success_response
from app.services.mini_roulette_rules import CHIPS, CONFIG, CONFIG_HASH, MAX_BET_MINOR, MIN_BET_MINOR
from app.services.mini_roulette_rng import proof_key_info
from app.services.mini_roulette_service import (commitment_view, create_commitment, round_view,
                                                refund_reviewed_round, require_wagering,
                                                settle_accepted_round, submit_spin, wagering_unavailable_reason)

router = APIRouter(prefix="/api/v1/mini-roulette", tags=["Mini Roulette"])


def _eligible(user: User, db: Session) -> None:
    if user.is_guest or user.status != "ACTIVE" or not user.age_verified:
        raise AppException(status=403, message="This account cannot use Mini Roulette.", message_code="MR_ACCOUNT_INELIGIBLE")
    compliance_guard.verify_jurisdiction(user.state)
    compliance_guard.check_self_exclusion(db, user.id)


def _round_for_user(db: Session, user_id: int, round_id: str) -> MiniRouletteRound:
    row = db.scalar(select(MiniRouletteRound).where(
        MiniRouletteRound.id == round_id, MiniRouletteRound.user_id == user_id))
    if row is None:
        raise AppException(status=404, message="Roulette round not found.", message_code="MR_ROUND_NOT_FOUND")
    return row


class SpinRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    round_id: str = Field(min_length=36, max_length=36)
    commitment_id: str = Field(min_length=36, max_length=36)
    client_seed: str = Field(min_length=16, max_length=128)
    bets: list[dict] = Field(min_length=1, max_length=39)


class RefundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=500)


@router.get("/config")
def game_config():
    unavailable = wagering_unavailable_reason()
    key_info = proof_key_info()
    return success_response({**CONFIG, "config_hash": CONFIG_HASH,
        "fairness": {"outcome_algorithm": "HMAC-SHA256/REJECTION-SAMPLING-v1",
            "commitment_algorithm": "SHA-256", "signature_algorithm": key_info["algorithm"],
            "public_key": key_info["public_key"], "key_id": key_info["key_id"]},
        "wagering_enabled": unavailable is None, "unavailable_reason": unavailable,
        "availability": "OPEN" if unavailable is None else "PAUSED"})


def _expire_commitment(db: Session, row: MiniRouletteRound) -> MiniRouletteRound:
    if row.status != "COMMITTED" or (
            row.encrypted_server_seed and row.server_seed_iv
            and row.commitment_expires_at and row.commitment_expires_at > datetime.utcnow()):
        return row
    # Recheck under the round lock. A concurrent spin may have reserved the stake.
    row = db.scalar(select(MiniRouletteRound).where(MiniRouletteRound.id == row.id)
                    .with_for_update().execution_options(populate_existing=True))
    if row.status == "COMMITTED" and (
            not row.encrypted_server_seed or not row.server_seed_iv
            or not row.commitment_expires_at or row.commitment_expires_at <= datetime.utcnow()):
        row.status = "EXPIRED"
    db.commit()
    return row


def _active_round(db: Session, user_id: int) -> MiniRouletteRound | None:
    active = db.scalar(select(MiniRouletteRound).where(MiniRouletteRound.user_id == user_id,
        MiniRouletteRound.status.in_(("COMMITTED", "ACCEPTED", "REVIEW_REQUIRED"))))
    if active:
        active = _expire_commitment(db, active)
    if active and active.status == "ACCEPTED":
        round_id = active.id
        settle_accepted_round(round_id, db)
        db.expire_all()
        active = _round_for_user(db, user_id, round_id)
    return active if active and active.status in {"COMMITTED", "ACCEPTED", "REVIEW_REQUIRED"} else None


@router.get("/state")
def game_state(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _eligible(user, db)
    active = _active_round(db, user.id)
    wallet = db.scalar(select(Wallet).where(Wallet.user_id == user.id).execution_options(populate_existing=True))
    history = db.scalars(select(MiniRouletteRound).where(MiniRouletteRound.user_id == user.id,
        MiniRouletteRound.status.in_(("SETTLED", "REFUNDED"))).order_by(
            MiniRouletteRound.created_at.desc(), MiniRouletteRound.id.desc()).limit(20)).all()
    unavailable = wagering_unavailable_reason()
    return success_response({"game_id": "mini_roulette", "wagering_enabled": unavailable is None,
        "availability": "OPEN" if unavailable is None else "PAUSED", "unavailable_reason": unavailable,
        "server_time": datetime.now(timezone.utc).isoformat(),
        "currency": "INR", "cash_balance": str(wallet.cash_balance) if wallet else "0.00",
        "wallet_version": wallet.balance_version if wallet else 0,
        "active_round": round_view(active) if active else None,
        "history": [round_view(row) for row in history]})


@router.post("/commitments")
def issue_commitment(*, idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
                     user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _eligible(user, db)
    require_wagering()
    return success_response(create_commitment(db, user_id=user.id, idempotency_key=idempotency_key))


@router.get("/rounds/active")
def active_round(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _eligible(user, db)
    row = _active_round(db, user.id)
    return success_response({"round": round_view(row) if row else None})


@router.post("/spins")
def spin(request: SpinRequest, idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
         user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _eligible(user, db)
    result = submit_spin(db, user_id=user.id, round_id=request.round_id, commitment_id=request.commitment_id,
        client_seed=request.client_seed, bets=request.bets, idempotency_key=idempotency_key)
    return success_response(result)


@router.get("/rounds/{round_id}")
def get_round(round_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _eligible(user, db)
    row = _expire_commitment(db, _round_for_user(db, user.id, round_id))
    if row.status == "ACCEPTED":
        settle_accepted_round(row.id, db)
        db.expire_all()
        row = _round_for_user(db, user.id, round_id)
    return success_response(round_view(row))


@router.get("/rounds/{round_id}/proof")
def get_proof(round_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _eligible(user, db)
    row = _round_for_user(db, user.id, round_id)
    if row.status != "SETTLED" or not row.rng_receipt:
        raise AppException(status=409, message="The roulette fairness receipt is not ready yet.", message_code="MR_PROOF_PENDING")
    return success_response(row.rng_receipt)


@router.post("/admin/rounds/{round_id}/refund")
def refund_round(round_id: str, request: RefundRequest,
                 idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role != "ADMIN":
        raise AppException(status=403, message="Administrator access is required.", message_code="ERR_FORBIDDEN")
    row = refund_reviewed_round(db, round_id=round_id, operator_user_id=user.id,
        reason=request.reason, idempotency_key=idempotency_key)
    return success_response(round_view(row))


@router.get("/admin/review-queue")
def review_queue(limit: int = Query(default=50, ge=1, le=100),
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role != "ADMIN":
        raise AppException(status=403, message="Administrator access is required.", message_code="ERR_FORBIDDEN")
    rows = db.scalars(select(MiniRouletteRound).where(
        MiniRouletteRound.status == "REVIEW_REQUIRED").order_by(
            MiniRouletteRound.accepted_at.asc(), MiniRouletteRound.id.asc()).limit(limit)).all()
    return success_response({"rounds": [{**round_view(row), "userId": row.user_id,
        "walletHoldId": row.wallet_hold_id} for row in rows]})
