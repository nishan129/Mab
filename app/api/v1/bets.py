from typing import Dict, Any
from fastapi import APIRouter, Depends, Body
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.database import get_db
from app.models.user import User
from app.models.payment import PaymentOrder, WithdrawalOrder
from app.schemas.common import success_response
from app.schemas.betting import PlayGameRequest
from app.services.bet_history_service import get_user_bet_history
from app.services.game_service import GameService
from app.core.dependencies import get_current_user

router = APIRouter(prefix="", tags=["Betting & Order Ledger"])


@router.post("/api/account/bets/hist")
@router.post("/api/account/bets/hist2")
def get_bet_history(
    payload: Dict[str, Any] = Body(default={}),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    status = str(payload.get("status", "ALL")).upper()
    if status not in {"ALL", "WIN", "LOSS", "PENDING", "REFUNDED"}:
        status = "ALL"
    try:
        page = max(1, min(int(payload.get("page", 1)), 100000))
        page_size = max(1, min(int(payload.get("pageSize", 20)), 100))
        time_range = payload.get("timeRange")
        time_range = int(time_range) if time_range is not None else None
    except (TypeError, ValueError):
        page, page_size, time_range = 1, 20, None

    history = get_user_bet_history(
        db,
        current_user.id,
        status=status,
        page=page,
        page_size=page_size,
        time_range=time_range,
    )
    return success_response(data=history)


@router.post("/api/account/my/orders")
def get_my_financial_orders(
    payload: Dict[str, Any] = Body(default={}),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    order_type = payload.get("type", "ALL")
    page = payload.get("page", 1)
    page_size = payload.get("pageSize", 20)

    orders = []
    if order_type in ["ALL", "DEPOSIT"]:
        dep_stmt = select(PaymentOrder).where(PaymentOrder.user_id == current_user.id).order_by(PaymentOrder.created_at.desc()).limit(page_size)
        deposits = db.execute(dep_stmt).scalars().all()
        for d in deposits:
            orders.append({
                "orderId": d.order_id,
                "type": "DEPOSIT",
                "amount": float(d.amount),
                "channel": d.pay_channel,
                "status": d.status,
                "utr": d.utr_number,
                "transactionId": d.utr_number or d.gateway_reference,
                "confirmedAt": d.confirmed_at.strftime("%Y-%m-%d %H:%M:%S") if d.confirmed_at else None,
                "utrSubmittedAt": d.utr_submitted_at.strftime("%Y-%m-%d %H:%M:%S") if d.utr_submitted_at else None,
                "createdAt": d.created_at.strftime("%Y-%m-%d %H:%M:%S")
            })

    if order_type in ["ALL", "WITHDRAWAL"]:
        wth_stmt = select(WithdrawalOrder).where(WithdrawalOrder.user_id == current_user.id).order_by(WithdrawalOrder.created_at.desc()).limit(page_size)
        withdrawals = db.execute(wth_stmt).scalars().all()
        for w in withdrawals:
            orders.append({
                "orderId": w.order_id,
                "type": "WITHDRAWAL",
                "amount": float(w.amount),
                "status": w.status,
                "speedup": w.speedup_requested,
                "createdAt": w.created_at.strftime("%Y-%m-%d %H:%M:%S")
            })

    orders.sort(key=lambda x: x["createdAt"], reverse=True)
    return success_response(data={"orders": orders[:page_size]})


@router.post("/api/account/show/order")
def show_order_detail(
    payload: Dict[str, Any] = Body(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    order_id = payload.get("orderId")
    if str(order_id).startswith("ORD"):
        stmt = select(PaymentOrder).where(PaymentOrder.order_id == order_id, PaymentOrder.user_id == current_user.id)
        order = db.execute(stmt).scalars().first()
        if order:
            return success_response(data={
                "orderId": order.order_id,
                "type": "DEPOSIT",
                "amount": float(order.amount),
                "status": order.status,
                "channel": order.pay_channel,
                "utr": order.utr_number,
                "transactionId": order.utr_number or order.gateway_reference,
                "confirmedAt": order.confirmed_at.strftime("%Y-%m-%d %H:%M:%S") if order.confirmed_at else None,
                "utrSubmittedAt": order.utr_submitted_at.strftime("%Y-%m-%d %H:%M:%S") if order.utr_submitted_at else None,
                "createdAt": order.created_at.strftime("%Y-%m-%d %H:%M:%S")
            })
    elif str(order_id).startswith("WTH"):
        stmt = select(WithdrawalOrder).where(WithdrawalOrder.order_id == order_id, WithdrawalOrder.user_id == current_user.id)
        order = db.execute(stmt).scalars().first()
        if order:
            return success_response(data={
                "orderId": order.order_id,
                "type": "WITHDRAWAL",
                "amount": float(order.amount),
                "status": order.status,
                "speedup": order.speedup_requested,
                "createdAt": order.created_at.strftime("%Y-%m-%d %H:%M:%S")
            })

    return success_response(data=None, message="Order not found")


@router.post("/api/games/play")
def play_game(
    req: PlayGameRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    result = GameService.play_game_simulation(db, current_user.id, req)
    return success_response(data=result)
