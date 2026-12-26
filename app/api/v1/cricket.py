from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, Header
from typing import Optional
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field
from decimal import Decimal

from app.core.rate_limits import account_budget
from app.database import get_db
from app.models.user import User
from app.schemas.common import success_response
from app.services import cricket_listings
from app.services.cricket_service import CricketService
from app.services.cricket_demo_service import CricketDemoService
from app.core.dependencies import get_current_user, require_admin
from app.config import settings
from app.services.idempotency_service import execute_idempotent
from app.core.websocket_manager import ws_manager
from app.models.wallet import Wallet
from sqlalchemy import select
import json
from uuid import UUID
from fastapi import HTTPException
from typing import Literal
from app.services import cricket_exchange_service as exchange

router = APIRouter(prefix="/cricket", tags=["Cricket Arena & Match Betting"])


def exchange_enabled():
    if not settings.EXCHANGE_BETTING_ENABLED:
        raise HTTPException(404, "Cricket exchange is disabled.")


def exchange_transaction(db: Session = Depends(get_db)):
    with db.begin():
        yield db


# Begin before authentication's SELECT and commit before sending the response.
exchange_routes = APIRouter(dependencies=[Depends(exchange_enabled), Depends(exchange_transaction, scope="function")])


class ExchangeWagerRequest(BaseModel):
    marketId: int = Field(gt=0)
    selectionId: int = Field(gt=0)
    side: Literal["BACK", "LAY"]
    stake: Decimal
    odds: Decimal


class ExchangeSettlementRequest(BaseModel):
    winningSelectionId: int = Field(gt=0)


class ExchangeVoidRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


@exchange_routes.get("/matches/{match_id}/markets")
def exchange_markets(match_id: str, db: Session = Depends(get_db)):
    return success_response(exchange.ensure_markets(db, match_id))


async def decimal_bet_body(request: Request, payload: ExchangeWagerRequest) -> ExchangeWagerRequest:
    # FastAPI validates the documented schema using the standard JSON parser.
    # Recover the original numeric literals before checking cents and price ticks.
    raw = json.loads(await request.body(), parse_float=Decimal)
    return payload.model_copy(update={"stake": raw["stake"], "odds": raw["odds"]})


@exchange_routes.post("/bets", dependencies=[account_budget("bet")])
def submit_exchange_bet(payload: ExchangeWagerRequest = Depends(decimal_bet_body), key: str = Header(alias="Idempotency-Key"),
                        user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services.aviator_games import _check_rate_limit
    try:
        _check_rate_limit(user.id, "cricket.exchange.bet")
    except ValueError:
        raise HTTPException(429, "Too many cricket bet requests.", headers={"Retry-After": "10"}) from None
    return success_response(exchange.place_bet(db, user.id, payload.marketId, payload.selectionId,
                                              payload.side, payload.stake, payload.odds, key))


@exchange_routes.get("/bets/my")
def exchange_history(matchId: str | None = None, cursor: UUID | None = None, limit: int = Query(50, ge=1, le=100),
                     user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return success_response(exchange.my_bets(db, user.id, matchId, cursor, limit))


@exchange_routes.post("/markets/{market_id}/settle", dependencies=[account_budget("admin-finance")])
def finalize_exchange_market(market_id: int, payload: ExchangeSettlementRequest, admin: User = Depends(require_admin("cricket.settle")),
                             db: Session = Depends(get_db)):
    return success_response(exchange.settle_market(db, market_id, payload.winningSelectionId, admin.id))


@exchange_routes.post("/markets/{market_id}/void", dependencies=[account_budget("admin-finance")])
def void_exchange_market(market_id: int, payload: ExchangeVoidRequest, admin: User = Depends(require_admin("cricket.settle")),
                         db: Session = Depends(get_db)):
    return success_response(exchange.void_market(db, market_id, payload.reason, admin.id))


router.include_router(exchange_routes)


class CricketBetRequest(BaseModel):
    matchId: str = Field(..., description="Unique Match Identifier")
    marketType: str = Field(..., description="TOSS_WINNER or MATCH_WINNER")
    selectedTeam: str = Field(..., description="Team Code (e.g. IND, AUS, MI, CSK)")
    odds: float = Field(..., gt=1.0, description="Multiplier Odds (e.g. 1.95)")
    betType: str = Field("BACK", pattern="^(?i:BACK|LAY)$")
    betAmount: float = Field(..., ge=50.0, le=50000.0, description="Wager Amount in INR (min ₹50)")
    idempotencyKey: Optional[str] = Field(None, min_length=1, max_length=128, description="Optional command idempotency key")


class CricketBetCalculationRequest(BaseModel):
    betType: str = Field(..., pattern="^(?i:BACK|LAY)$")
    stake: float = Field(..., gt=0)
    odds: float = Field(..., gt=1)


class CricketDemoBetRequest(BaseModel):
    marketType: str = Field("MATCH_WINNER", pattern="^MATCH_WINNER$")
    selectedTeam: str = Field(..., pattern="^(CSK|MI)$")
    betType: str = Field(..., pattern="^(?i:BACK|LAY)$")
    betAmount: Decimal = Field(..., ge=50, le=50000)
    odds: Decimal = Field(..., gt=1)
    idempotencyKey: str = Field(..., min_length=16, max_length=128)


@router.get("/matches")
def get_cricket_matches(
    category: Optional[str] = Query(None, description="LIVE, TODAY, TOMORROW, COMPLETED, or ALL"),
    db: Session = Depends(get_db)
):
    matches = CricketService.get_matches(session=db, category=category)
    return success_response(data={"matches": matches, "total": len(matches)})


@router.get("/matches/live")
@router.get("/matches/today")
@router.get("/matches/tomorrow")
@router.get("/matches/all")
@router.get("/matches/completed")
def list_provider_matches(request: Request, db: Session = Depends(get_db)):
    tab = request.url.path.rstrip("/").rsplit("/", 1)[-1]
    if settings.CRICKET_LOW_QUOTA_MODE:
        return success_response(data=cricket_listings.stored_listings(db, tab))
    return success_response(data=cricket_listings.listings.get(tab))


@router.get("/demo/match")
def get_demo_cricket_match(db: Session = Depends(get_db)):
    """Return and advance only the fake CSK vs MI simulation."""
    return success_response(data=CricketDemoService.get_match(db))


@router.post("/demo/bets", dependencies=[account_budget("bet")])
def place_demo_cricket_bet(
    req: CricketDemoBetRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Record a simulated selection without touching a wallet or real bet table."""
    result = CricketDemoService.place_bet(
        db,
        user_id=current_user.id,
        market_type=req.marketType,
        selected_team=req.selectedTeam,
        bet_type=req.betType.upper(),
        stake=req.betAmount,
        odds=req.odds,
        idempotency_key=req.idempotencyKey,
    )
    return success_response(data=result, message="Simulated bet accepted. No real funds were used.")


@router.get("/match/{match_id}")
def get_match_detail(
    match_id: str,
    db: Session = Depends(get_db)
):
    match = CricketService.get_match_by_id(session=db, match_id=match_id)
    if not match:
        return success_response(data=None, message="Match not found")
    return success_response(data=match)


@router.get("/match/{match_id}/prediction")
def get_cricket_prediction(match_id: str, db: Session = Depends(get_db)):
    prediction = CricketService.get_prediction(db, match_id)
    return success_response(data=prediction)


@router.post("/bet/calculate")
def calculate_cricket_bet(payload: CricketBetCalculationRequest):
    result = CricketService.calculate_bet(payload.betType, payload.stake, payload.odds)
    return success_response(data=result)


@router.get("/match/{match_id}/exposure")
def get_cricket_exposure(
    match_id: str,
    marketType: str = Query("MATCH_WINNER"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return success_response(data=CricketService.get_exposure(db, current_user.id, match_id, marketType))


@router.get("/match/{match_id}/fantasy")
def get_cricket_fantasy_data(match_id: str, db: Session = Depends(get_db)):
    """Return cached, provider-backed squad, scorecard, and fantasy points."""
    return success_response(data=CricketService.get_fantasy_data(session=db, match_id=match_id))


@router.post("/bet", dependencies=[account_budget("bet")])
def place_cricket_bet(
    req: CricketBetRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key", max_length=128),
    legacy_idempotency_key: Optional[str] = Header(None, alias="X-Idempotency-Key", max_length=128),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    client_ip = request.client.host if request.client else "127.0.0.1"
    idem_key = idempotency_key or legacy_idempotency_key or req.idempotencyKey
    def command():
        result = CricketService.place_bet(
            session=db, user_id=current_user.id, match_id=req.matchId,
            market_type=req.marketType, selected_team=req.selectedTeam,
            odds=req.odds, bet_type=req.betType, bet_amount=req.betAmount,
            idempotency_key=(None if (settings.IDEMPOTENCY_ENABLED and idem_key) else req.idempotencyKey),
            ip_address=client_ip, commit=not (settings.IDEMPOTENCY_ENABLED and bool(idem_key)))
        return success_response(data=result, message="Cricket wager processed successfully")
    response = execute_idempotent(db, user_id=current_user.id, command_type="cricket.bet",
        key=idem_key, body=req.model_dump(exclude={"idempotencyKey"}),
        request_path="/api/cricket/bet", operation=command)
    result = response.get("data", {}) if isinstance(response, dict) else {}
    wallet = db.execute(select(Wallet).where(Wallet.user_id == current_user.id)).scalars().first()
    if wallet:
        background_tasks.add_task(ws_manager.push_balance_update, current_user.id,
            float(wallet.cash_balance), float(wallet.deposit_balance), float(wallet.bonus_balance),
            float(wallet.wager_requirement), float(wallet.total_balance))
    background_tasks.add_task(ws_manager.send_personal_json, current_user.id,
        {"type": "bet_update", "code": "BET_UPDATE", "data": {"bet": result}})
    return response


@router.get("/my-bets")
def get_my_cricket_bets(
    marketType: Optional[str] = Query(None, description="TOSS_WINNER, MATCH_WINNER, or ALL"),
    status: Optional[str] = Query(None, description="WON, LOST, PENDING, or ALL"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    history = CricketService.get_user_bets(
        session=db,
        user_id=current_user.id,
        market_type=marketType,
        status=status,
        limit=limit,
        offset=offset
    )
    return success_response(data=history)


@router.post("/sync")
def sync_cricket_matches(current_admin: User = Depends(require_admin("cricket.sync")), db: Session = Depends(get_db)):
    """Admin-only manual provider sync; scheduled deployments use the dedicated worker."""
    result = CricketService.sync_live_matches(db)
    result["providerConfigured"] = bool(settings.CRICKET_API_KEY.strip())
    return success_response(data=result, message="Cricket provider snapshot refreshed")
