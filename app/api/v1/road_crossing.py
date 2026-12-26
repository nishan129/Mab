from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from fastapi import APIRouter, Depends, Header, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.rate_limits import account_budget
from app.config import settings
from app.core.dependencies import require_admin, get_current_user
from app.core.exceptions import AppException
from app.database import get_db
from app.models.game import Game
from app.models.road_crossing import RoadAction, RoadResolution, RoadRound, RoadRuleset
from app.models.user import User
from app.schemas.common import success_response
from app.services import road_crossing_free_service as arcade
from app.services.road_crossing_rules import FREE_RULESET_ID
from app.services.road_crossing_service import (approve_refund_resolution, approve_ruleset, cashout,
    config_view, create_commitment, execute_command, game_state, history_page, live_wins, paid_mode_availability, pause_wagering, play,
    request_refund_resolution, return_stake, submit_ruleset, advance)

def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/api/v1/road-crossing", tags=["Road Crossing"], dependencies=[Depends(no_store)])


class CommitmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    difficulty: str = Field(min_length=1, max_length=20)


class PlayRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=0)
    rules_hash: str = Field(min_length=64, max_length=64, pattern=r"^[a-f0-9]{64}$")
    stake_minor: int = Field(gt=0, le=100_000_000)
    client_seed: str = Field(min_length=16, max_length=128)


class FreePlayRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=0)
    rules_hash: str = Field(min_length=64, max_length=64, pattern=r"^[a-f0-9]{64}$")
    client_seed: str = Field(min_length=16, max_length=128)


class VersionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=0)


class ReasonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=3, max_length=500)


def _user(user: User, db: Session) -> None:
    from app.services.road_crossing_service import require_eligible
    require_eligible(user, db)


def _arcade_user(user: User) -> None:
    if user.is_guest or user.status != "ACTIVE":
        raise AppException(status=403, message="An active account is required for free play.", message_code="ROAD_ACCOUNT_INELIGIBLE")


RoadMode = Literal["FREE_PLAY", "PAY"]


def _arcade_mode(mode: RoadMode | None) -> bool:
    # Only selects a read model. Every command still checks the server policy
    # and the persisted ruleset; no client-supplied mode authorizes a bet.
    if mode is not None:
        return mode == "FREE_PLAY"
    return settings.ROAD_CROSSING_FREE_PLAY_ENABLED or settings.ENVIRONMENT.lower() == "production"


def _arcade_action(user: User, action: str) -> None:
    _arcade_user(user)
    from app.services.aviator_games import _check_rate_limit
    try:
        _check_rate_limit(user.id, f"road.free.{action}")
    except ValueError:
        raise AppException(status=429, message="Too many game actions. Please wait a few seconds.", message_code="ROAD_RATE_LIMITED") from None


def _key(value: str) -> str:
    value = value.strip()
    if not 1 <= len(value) <= 128:
        raise AppException(status=400, message="A valid Idempotency-Key is required.", message_code="ROAD_IDEMPOTENCY_KEY")
    return value


@router.get("/config")
def get_config(mode: RoadMode | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if _arcade_mode(mode):
        _arcade_user(user)
        return success_response(arcade.config_view(db))
    _user(user, db)
    return success_response(config_view(db))


@router.get("/state")
def get_state(mode: RoadMode | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if _arcade_mode(mode):
        _arcade_user(user)
        return success_response(arcade.state_view(db, user.id))
    _user(user, db)
    return success_response(game_state(db, user))


@router.post("/free/commitments", dependencies=[account_budget("arcade")])
def new_free_commitment(request: CommitmentRequest, idempotency_key: str = Header(..., alias="Idempotency-Key"),
                        user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _arcade_action(user, "commitment")
    if request.difficulty != "free":
        raise AppException(status=422, message="The arcade difficulty is free.", message_code="ROAD_FREE_DIFFICULTY")
    return success_response(execute_command(db, user_id=user.id, path="road:free:commitment", key=_key(idempotency_key),
        body=request.model_dump(), operation=lambda: arcade.commitment(db, user.id)))


@router.post("/free/rounds/{round_id}/play", dependencies=[account_budget("arcade")])
def play_free_round(round_id: str, request: FreePlayRequest, idempotency_key: str = Header(..., alias="Idempotency-Key"),
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _arcade_action(user, "play")
    body = request.model_dump()
    return success_response(execute_command(db, user_id=user.id, path=f"road:free:play:{round_id}", key=_key(idempotency_key),
        body=body, operation=lambda: arcade.play(db, user.id, round_id, **body)))


@router.post("/free/rounds/{round_id}/advance", dependencies=[account_budget("arcade")])
def advance_free_round(round_id: str, request: VersionRequest, idempotency_key: str = Header(..., alias="Idempotency-Key"),
                       user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _arcade_action(user, "advance")
    return success_response(execute_command(db, user_id=user.id, path=f"road:free:advance:{round_id}", key=_key(idempotency_key),
        body=request.model_dump(), operation=lambda: arcade.advance(db, user.id, round_id, request.expected_version)))


@router.post("/free/rounds/{round_id}/stop", dependencies=[account_budget("arcade")])
def stop_free_round(round_id: str, request: VersionRequest, idempotency_key: str = Header(..., alias="Idempotency-Key"),
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _arcade_action(user, "stop")
    return success_response(execute_command(db, user_id=user.id, path=f"road:free:stop:{round_id}", key=_key(idempotency_key),
        body=request.model_dump(), operation=lambda: arcade.stop(db, user.id, round_id, request.expected_version)))


@router.post("/commitments", dependencies=[account_budget("bet")])
def new_commitment(request: CommitmentRequest, idempotency_key: str = Header(..., alias="Idempotency-Key"),
                   user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _user(user, db)
    key, body = _key(idempotency_key), {"difficulty": request.difficulty.lower()}
    result = execute_command(db, user_id=user.id, path="road:commitment", key=key, body=body,
        operation=lambda: create_commitment(db, user_id=user.id, difficulty=request.difficulty))
    return success_response(result)


@router.post("/rounds/{round_id}/play", dependencies=[account_budget("bet")])
def play_round(round_id: str, request: PlayRequest, idempotency_key: str = Header(..., alias="Idempotency-Key"),
               user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _user(user, db)
    body = request.model_dump()
    result = execute_command(db, user_id=user.id, path=f"road:play:{round_id}", key=_key(idempotency_key),
        body={"round_id": round_id, **body}, operation=lambda: play(db, user_id=user.id, round_id=round_id, **body))
    return success_response(result)


@router.post("/rounds/{round_id}/advance", dependencies=[account_budget("bet")])
def advance_round(round_id: str, request: VersionRequest, idempotency_key: str = Header(..., alias="Idempotency-Key"),
                  user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _user(user, db)
    body = {"expected_version": request.expected_version}
    result = execute_command(db, user_id=user.id, path=f"road:advance:{round_id}", key=_key(idempotency_key),
        body={"round_id": round_id, **body}, operation=lambda: advance(db, user_id=user.id, round_id=round_id, **body))
    return success_response(result)


@router.post("/rounds/{round_id}/cashout", dependencies=[account_budget("bet")])
def cashout_round(round_id: str, request: VersionRequest, idempotency_key: str = Header(..., alias="Idempotency-Key"),
                  user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _user(user, db)
    body = {"expected_version": request.expected_version}
    result = execute_command(db, user_id=user.id, path=f"road:cashout:{round_id}", key=_key(idempotency_key),
        body={"round_id": round_id, **body}, operation=lambda: cashout(db, user_id=user.id, round_id=round_id, **body))
    return success_response(result)


@router.post("/rounds/{round_id}/return", dependencies=[account_budget("bet")])
def return_round_stake(round_id: str, request: VersionRequest, idempotency_key: str = Header(..., alias="Idempotency-Key"),
                       user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _user(user, db)
    body = {"expected_version": request.expected_version}
    result = execute_command(db, user_id=user.id, path=f"road:return:{round_id}", key=_key(idempotency_key),
        body={"round_id": round_id, **body}, operation=lambda: return_stake(db, user_id=user.id, round_id=round_id, **body))
    return success_response(result)


@router.get("/rounds/{round_id}")
def get_round(round_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.scalar(select(RoadRound).options(selectinload(RoadRound.ruleset)).where(
        RoadRound.id == round_id, RoadRound.user_id == user.id))
    if row is None:
        raise AppException(status=404, message="Road Crossing round not found.", message_code="ROAD_ROUND_NOT_FOUND")
    if row.ruleset_id == FREE_RULESET_ID:
        _arcade_user(user)
    else:
        _user(user, db)
    from app.services.road_crossing_service import _snapshot, process_timeout
    if row.status in {"COMMITTED", "ACTIVE"} and row.expires_at and row.expires_at <= datetime.now(timezone.utc).replace(tzinfo=None):
        row = process_timeout(db, row.id)
    return success_response(_snapshot(db, row))


@router.get("/rounds/{round_id}/proof")
def round_proof(round_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.scalar(select(RoadRound).where(RoadRound.id == round_id, RoadRound.user_id == user.id))
    if row is None:
        raise AppException(status=404, message="Road Crossing round not found.", message_code="ROAD_ROUND_NOT_FOUND")
    if row.ruleset_id == FREE_RULESET_ID:
        _arcade_user(user)
    else:
        _user(user, db)
    if row.status not in {"LOST", "FINISHED", "CASHED_OUT", "REFUNDED"} or not row.receipt:
        raise AppException(status=409, message="The Road Crossing receipt is not ready.", message_code="ROAD_PROOF_PENDING")
    return success_response(row.receipt)


@router.get("/history")
def rounds_history(cursor: str | None = None, limit: int = Query(default=20, ge=1, le=50), mode: RoadMode | None = None,
                   user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if _arcade_mode(mode):
        _arcade_user(user)
        return success_response(arcade.history(db, user.id, cursor, limit))
    _user(user, db)
    return success_response(history_page(db, user.id, cursor=cursor, limit=limit))


@router.get("/live-wins")
def recent_road_wins(mode: RoadMode | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if _arcade_mode(mode):
        _arcade_user(user)
        return success_response({"wins": []})
    _user(user, db)
    return success_response({"wins": live_wins(db)})


@router.get("/admin/rulesets")
def admin_rulesets(user: User = Depends(require_admin("road.read")), db: Session = Depends(get_db)):
    rows = db.scalars(select(RoadRuleset).order_by(RoadRuleset.created_at.desc())).all()
    game = db.get(Game, "road_crossing")
    enabled, reason = paid_mode_availability(db)
    return success_response({"gameStatus": game.status if game else None,
        "wageringConfigured": settings.ROAD_CROSSING_WAGERING_ENABLED,
        "wageringEnabled": enabled, "availabilityReason": reason,
        "rulesets": [{"id": row.id, "difficulty": row.difficulty, "version": row.version,
        "hash": row.rules_hash, "status": row.status, "submittedBy": row.submitted_by,
        "approvedBy": row.approved_by, "submittedAt": row.submitted_at, "approvedAt": row.approved_at,
        "terms": row.terms} for row in rows]})


@router.post("/admin/rulesets/{ruleset_id}/submit")
def submit_admin_ruleset(ruleset_id: str, request: ReasonRequest,
                         user: User = Depends(require_admin("road.configure")), db: Session = Depends(get_db)):
    return success_response(submit_ruleset(db, ruleset_id=ruleset_id, admin_id=user.id, reason=request.reason))


@router.post("/admin/rulesets/{ruleset_id}/approve")
def approve_admin_ruleset(ruleset_id: str, request: ReasonRequest,
                          user: User = Depends(require_admin("road.configure")), db: Session = Depends(get_db)):
    return success_response(approve_ruleset(db, ruleset_id=ruleset_id, admin_id=user.id, reason=request.reason))


@router.post("/admin/pause")
def pause_admin_wagering(request: ReasonRequest, user: User = Depends(require_admin("road.configure")), db: Session = Depends(get_db)):
    return success_response(pause_wagering(db, admin_id=user.id, reason=request.reason))


@router.get("/admin/reviews")
def admin_reviews(limit: int = Query(default=50, ge=1, le=100), user: User = Depends(require_admin("road.read")),
                  db: Session = Depends(get_db)):
    rows = db.scalars(select(RoadRound).options(selectinload(RoadRound.ruleset)).where(
        RoadRound.status == "REVIEW_REQUIRED").order_by(RoadRound.accepted_at, RoadRound.id).limit(limit)).all()
    from app.services.road_crossing_service import _snapshot
    return success_response({"rounds": [{**_snapshot(db, row), "userId": row.user_id,
        "walletHoldId": row.wallet_hold_id, "betId": row.bet_id} for row in rows]})


@router.post("/admin/rounds/{round_id}/resolution-request", dependencies=[account_budget("admin-finance")])
def request_admin_resolution(round_id: str, request: ReasonRequest,
                             idempotency_key: str = Header(..., alias="Idempotency-Key"),
                             user: User = Depends(require_admin("road.resolve")), db: Session = Depends(get_db)):
    key = _key(idempotency_key)
    body = {"round_id": round_id, "reason": request.reason}
    result = execute_command(db, user_id=user.id, path=f"road:refund-resolution:{round_id}", key=key,
        body=body, operation=lambda: request_refund_resolution(db, round_id=round_id, admin_id=user.id,
            reason=request.reason, key=key))
    return success_response(result)


@router.get("/admin/resolutions")
def admin_resolutions(limit: int = Query(default=50, ge=1, le=100), user: User = Depends(require_admin("road.read")),
                      db: Session = Depends(get_db)):
    rows = db.scalars(select(RoadResolution).where(RoadResolution.status == "PENDING")
        .order_by(RoadResolution.created_at).limit(limit)).all()
    return success_response({"resolutions": [{"id": row.id, "roundId": row.round_id,
        "requestedBy": row.requested_by, "reason": row.reason, "createdAt": row.created_at.isoformat()} for row in rows]})


@router.post("/admin/resolutions/{resolution_id}/approve", dependencies=[account_budget("admin-finance")])
def approve_admin_resolution(resolution_id: str, user: User = Depends(require_admin("road.resolve")), db: Session = Depends(get_db)):
    return success_response(approve_refund_resolution(db, resolution_id=resolution_id, admin_id=user.id))
