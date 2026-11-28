from fastapi import APIRouter, Depends, Header, Query
from typing import Optional
from datetime import datetime
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.schemas.common import success_response
from app.schemas.lottery import (
    LotteryBetRequest,
    LotteryPeriodResponse
)
from app.services.lottery_service import LotteryService
from app.core.dependencies import get_current_user
from app.core.websocket_manager import ws_manager
from app.models.wallet import Wallet
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

router = APIRouter(prefix="/api/v1/lottery", tags=["Lottery & Win Go"])


@router.get("/current-period")
def get_current_period(
    game_type: str = Query("wingo_1min", alias="gameType"),
    db: Session = Depends(get_db)
):
    response = LotteryService.get_period_response(db, game_type)
    return success_response(data=response.model_dump())


@router.post("/bet")
async def place_lottery_bet(
    req: LotteryBetRequest,
    idempotency_key: str = Header(..., alias="X-Idempotency-Key", min_length=16, max_length=128),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    res = await run_in_threadpool(LotteryService.place_bet, db, current_user.id, req, idempotency_key=idempotency_key)
    wallet = await run_in_threadpool(lambda: db.execute(select(Wallet).where(Wallet.user_id == current_user.id)).scalars().first())
    if wallet:
        await ws_manager.push_balance_update(
            current_user.id,
            float(wallet.cash_balance),
            float(wallet.deposit_balance),
            float(wallet.bonus_balance),
            float(wallet.wager_requirement),
            float(wallet.total_balance),
        )
    return success_response(data=res.model_dump(), message="Lottery bet placed successfully!")


@router.get("/history")
def get_lottery_history(
    game_type: str = Query("wingo_1min", alias="gameType"),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db)
):
    history = LotteryService.get_history(db, game_type, limit=limit)
    return success_response(data=[h.model_dump() for h in history])


@router.get("/trend")
def get_lottery_trend(
    game_type: str = Query("wingo_1min", alias="gameType"),
    db: Session = Depends(get_db)
):
    trend = LotteryService.get_trend(db, game_type)
    return success_response(data=trend)


@router.get("/changlong")
def get_changlong_streaks(db: Session = Depends(get_db)):
    streaks = LotteryService.get_changlong(db)
    return success_response(data=[s.model_dump() for s in streaks])


@router.get("/my-bets")
def get_my_lottery_bets(
    game_type: Optional[str] = Query(None, alias="gameType"),
    limit: int = Query(20, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    bets = LotteryService.get_my_bets(db, current_user.id, game_type=game_type, limit=limit)
    return success_response(data=[b.model_dump() for b in bets])
