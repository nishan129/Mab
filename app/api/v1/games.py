from fastapi import APIRouter, Depends, Body
from typing import Dict, Any
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.database import get_db
from app.models.user import User
from app.models.wallet import Wallet
from app.schemas.common import success_response
from app.schemas.betting import (
    GameLaunchRequest,
    SingleWalletDebitRequest,
    SingleWalletCreditRequest
)
from app.services.game_service import GameService
from app.core.dependencies import get_current_user
from app.core.exceptions import AppException

router = APIRouter(prefix="", tags=["Merchant & Game Aggregation"])


@router.post("/api/get/game/list")
def get_game_list(
    payload: Dict[str, Any] = Body(default={}),
    db: Session = Depends(get_db)
):
    category = payload.get("category")
    provider = payload.get("provider")
    search = payload.get("search")
    games = GameService.get_game_list(db, category=category, provider=provider, search=search)
    return success_response(data={"games": games, "total": len(games)})


@router.post("/api/home/res/load/home/group/config")
def get_home_group_config(db: Session = Depends(get_db)):
    lottery = GameService.get_game_list(db, category="LOTTERY")
    hot_games = GameService.get_game_list(db, category="HOT")
    slots = GameService.get_game_list(db, category="SLOT")
    live = GameService.get_game_list(db, category="LIVE")
    crash = GameService.get_game_list(db, category="CRASH")

    config = [
        {"groupId": "lottery", "title": "Fast Rounds", "icon": "sparkles", "games": lottery},
        {"groupId": "hot", "title": "Hot Games", "icon": "fire", "games": hot_games[:10]},
        {"groupId": "slots", "title": "Top Slots", "icon": "slot", "games": slots[:10]},
        {"groupId": "live", "title": "Live Casino", "icon": "cards", "games": live[:10]},
        {"groupId": "crash", "title": "Crash & Aviator", "icon": "rocket", "games": crash[:10]}
    ]
    config = [group for group in config if group["games"]]
    return success_response(data=config)


@router.post("/api/home/res/load/home/banners")
def get_home_banners():
    banners = [
        {
            "id": 1,
            "imageUrl": "/images/banners/banner_diwali_2026.webp",
            "title": "Grand Festival 100% Deposit Bonus",
            "link": "/PromotionDetail?id=1"
        },
        {
            "id": 2,
            "imageUrl": "/images/banners/banner_cricket_mega.webp",
            "title": "Mega Cricket League ₹2,50,000 Prize Pool",
            "link": "/"
        },
        {
            "id": 3,
            "imageUrl": "/images/banners/banner_vip_cashback.webp",
            "title": "VIP Club Daily & Monthly Cashbacks",
            "link": "/vipClub"
        }
    ]
    return success_response(data=banners)


@router.post("/api/og/game/url")
def launch_game(
    req: GameLaunchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    result = GameService.launch_game(db, current_user.id, req)
    return success_response(data=result.model_dump())


@router.post("/api/bonus-console/JILI/singleWallet/LoginWithoutRedirect")
@router.post("/api/bonus-console/pp/game/url")
@router.post("/api/bonus-console/pg/getLaunchURLHTML")
@router.post("/api/bonus-console/evo/login")
@router.post("/api/bonus-console/awc/login")
@router.post("/api/bonus-console/awc/createMember")
@router.post("/api/bonus-console/bf/launchGame")
@router.post("/api/bonus-console/png/loginUrl")
def direct_provider_launch(
    payload: Dict[str, Any] = Body(default={}),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    game_id = payload.get("gameId") or payload.get("game_id") or "jili_cai_shen"
    req = GameLaunchRequest(gameId=game_id, language=payload.get("language", "en"))
    result = GameService.launch_game(db, current_user.id, req)
    return success_response(data=result.model_dump())


@router.post("/api/bonus-console/wallet/balance")
def s2s_get_balance(
    payload: Dict[str, Any] = Body(...),
    db: Session = Depends(get_db)
):
    raise AppException(status=503, message="Provider wallet callbacks are disabled until signed provider credentials are configured", message_code="ERR_PROVIDER_UNAVAILABLE")


@router.post("/api/bonus-console/wallet/debit")
def s2s_debit_wager(
    req: SingleWalletDebitRequest,
    db: Session = Depends(get_db)
):
    raise AppException(status=503, message="Provider wallet callbacks are disabled until signed provider credentials are configured", message_code="ERR_PROVIDER_UNAVAILABLE")


@router.post("/api/bonus-console/wallet/credit")
def s2s_credit_win(
    req: SingleWalletCreditRequest,
    db: Session = Depends(get_db)
):
    raise AppException(status=503, message="Provider wallet callbacks are disabled until signed provider credentials are configured", message_code="ERR_PROVIDER_UNAVAILABLE")
