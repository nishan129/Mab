import hmac
from fastapi import APIRouter, Depends, Header, Query, HTTPException
from typing import Optional
from datetime import datetime
from sqlalchemy.orm import Session

from app.database import get_db
from app.config import settings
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
from app.workers.leadership import LOTTERY_LOCK_ID, advisory_leadership
from app.workers.metrics import prometheus_text
from fastapi.responses import PlainTextResponse

router = APIRouter(prefix="/api/v1/lottery", tags=["Lottery & Win Go"])


async def _fanout_event(event: dict) -> None:
    if event.get("code") == "UPD_BALANCE":
        data = event["data"]
        await ws_manager.push_balance_update(
            data["userId"], data["cash"], data["deposit"], data["bonus"], data["wagerReq"], data["balance"],
        )
    elif event.get("code") == "LOTTERY_BET_SETTLED":
        await ws_manager.send_personal_json(event["userId"], {"code": event["code"], "data": event["data"]})
    else:
        await ws_manager.broadcast_json(event)


async def _fanout_settled_result(result: dict) -> None:
    bet_updates = result.pop("betUpdates", [])
    wallet_updates = result.pop("walletUpdates", [])
    for update in bet_updates:
        await ws_manager.send_personal_json(
            update["userId"], {"code": "LOTTERY_BET_SETTLED", "data": {"result": result, "bet": update["bet"]}},
        )
    await ws_manager.broadcast_json({"code": "LOTTERY_RESULT", "data": result})
    for update in wallet_updates:
        await ws_manager.push_balance_update(
            update["userId"], update["cash"], update["deposit"], update["bonus"],
            update["wagerReq"], update["balance"],
        )


@router.get("/cron/tick")
@router.post("/cron/tick")
async def lottery_cron_tick(
    x_cron_secret: Optional[str] = Header(None, alias="X-Cron-Secret"),
    authorization: Optional[str] = Header(None, alias="Authorization"),
    db: Session = Depends(get_db),
):
    configured_secret = settings.LOTTERY_CRON_SECRET
    if not configured_secret:
        raise HTTPException(status_code=503, detail="Lottery cron endpoint is not configured")
    bearer_secret = authorization[7:].strip() if authorization and authorization.startswith("Bearer ") else None
    supplied_secret = x_cron_secret or bearer_secret
    if not supplied_secret or not hmac.compare_digest(supplied_secret, configured_secret.get_secret_value()):
        raise HTTPException(status_code=401, detail="Invalid cron secret")

    def run_if_leader():
        with advisory_leadership(db.get_bind(), LOTTERY_LOCK_ID) as lock_connection:
            if lock_connection is None:
                return None
            return LotteryService.tick(db)

    events = await run_in_threadpool(run_if_leader)
    if events is None:
        return success_response(data={"status": "leader_active", "eventCount": 0, "settlementCount": 0})
    for event in events:
        await _fanout_event(event)
    return success_response(data={
        "status": "ok",
        "eventCount": len(events),
        "settlementCount": sum(event.get("code") == "LOTTERY_RESULT" for event in events),
    })


@router.get("/metrics", include_in_schema=False, response_class=PlainTextResponse)
def worker_metrics():
    return prometheus_text().rstrip() + f"\nsat_websocket_connections {ws_manager.connection_count()}\n"


@router.get("/current-period")
async def get_current_period(
    game_type: str = Query("wingo_1min", alias="gameType"),
    db: Session = Depends(get_db)
):
    def load_current_period():
        settled = LotteryService.settle_expired_periods(db, game_type)
        response = LotteryService.get_period_response(db, game_type)
        return settled, response

    settled, response = await run_in_threadpool(load_current_period)
    for result in settled:
        await _fanout_settled_result(result)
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
async def get_lottery_history(
        game_type: str = Query("wingo_1min", alias="gameType"),
        limit: int = Query(20, ge=1, le=100),
        db: Session = Depends(get_db)
    ):
    await history = LotteryService.get_history(db, game_type, limit=limit)
    return success_response(data=[h.model_dump() for h in history])


@router.get("/trend")
async def get_lottery_trend(
    
    game_type: str = Query("wingo_1min", alias="gameType"),
    db: Session = Depends(get_db)
):
    await trend = LotteryService.get_trend(db, game_type)
    return success_response(data=trend)


@router.get("/changlong")
async def get_changlong_streaks(db: Session = Depends(get_db)):
    await streaks = LotteryService.get_changlong(db)
    return success_response(data=[s.model_dump() for s in streaks])


@router.get("/my-bets")
async def get_my_lottery_bets(
    game_type: Optional[str] = Query(None, alias="gameType"),
    limit: int = Query(20, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    await bets = LotteryService.get_my_bets(db, current_user.id, game_type=game_type, limit=limit)
    return success_response(data=[b.model_dump() for b in bets])
