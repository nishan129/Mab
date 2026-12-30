from fastapi import APIRouter, Depends, Header, Response, status
from typing import Optional
from sqlalchemy.orm import Session

from app.core.rate_limits import account_budget
from app.database import get_db
from app.models.user import User
from app.schemas.common import success_response
from app.schemas.fantasy import JoinContestRequest
from app.services.fantasy_service import FantasyService
from app.core.dependencies import get_current_user

router = APIRouter(prefix="", tags=["Fantasy Sports & Cricket"])


@router.get("/api/merchant/v3/lobby/public")
def get_public_cricket_lobby(
    response: Response,
    currencyCode: str = "INR",
    if_none_match: Optional[str] = Header(None, alias="If-None-Match"),
    db: Session = Depends(get_db)
):
    etag, lobby_data = FantasyService.get_public_lobby(db, currency_code=currencyCode)

    if if_none_match and if_none_match == etag:
        response.status_code = status.HTTP_304_NOT_MODIFIED
        return response

    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = "public, max-age=30"
    return lobby_data.model_dump()


@router.get("/api/merchant/v2/lobby-card/public")
@router.get("/api/merchant/v2/lobby-card")
def get_lobby_cards(
    currencyCode: str = "INR",
    db: Session = Depends(get_db)
):
    _, lobby_data = FantasyService.get_public_lobby(db, currency_code=currencyCode)
    return success_response(data=lobby_data.data)


@router.post("/api/merchant/v2/lobby-card", dependencies=[account_budget("bet")])
def join_fantasy_contest(
    req: JoinContestRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    result = FantasyService.join_contest(db, current_user.id, req)
    return success_response(data=result, message="Joined fantasy contest")


@router.post("/api/og/game/dream11/free-pass/spin", dependencies=[account_budget("reward")])
def spin_free_pass(
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    result = FantasyService.spin_free_pass(db, current_user.id, idempotency_key)
    return success_response(data=result)
