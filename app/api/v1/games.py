from fastapi import APIRouter, Depends, Body, HTTPException
from typing import Dict, Any
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.common import success_response
from app.schemas.betting import (
    SingleWalletDebitRequest,
    SingleWalletCreditRequest
)
from app.services.game_service import GameService

router = APIRouter(prefix="", tags=["Merchant & Game Aggregation"])


@router.post("/api/get/game/list")
def get_game_list_legacy(
    payload: Dict[str, Any] = Body(default={}),
    db: Session = Depends(get_db)
):
    return get_game_list(db, payload.get("category"), payload.get("provider"), payload.get("search"))


@router.get("/api/get/game/list")
def get_game_list(
    db: Session = Depends(get_db),
    category: str | None = None,
    provider: str | None = None,
    search: str | None = None,
):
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
def launch_game():
    raise HTTPException(status_code=501, detail="Game provider launch is not available yet")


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
):
    raise HTTPException(status_code=501, detail="Game provider launch is not available yet")


@router.post("/api/bonus-console/wallet/balance")
def s2s_get_balance(
    payload: Dict[str, Any] = Body(...),
    db: Session = Depends(get_db)
):
    raise HTTPException(status_code=503, detail="Provider wallet callbacks are disabled until signed provider credentials are configured")


@router.post("/api/bonus-console/wallet/debit")
def s2s_debit_wager(
    req: SingleWalletDebitRequest,
    db: Session = Depends(get_db)
):
    raise HTTPException(status_code=503, detail="Provider wallet callbacks are disabled until signed provider credentials are configured")


@router.post("/api/bonus-console/wallet/credit")
def s2s_credit_win(
    req: SingleWalletCreditRequest,
    db: Session = Depends(get_db)
):
    raise HTTPException(status_code=503, detail="Provider wallet callbacks are disabled until signed provider credentials are configured")
