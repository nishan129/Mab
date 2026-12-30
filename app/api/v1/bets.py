from typing import Dict, Any, Literal
from fastapi import APIRouter, Depends, Body
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import select, union_all, literal, null

from app.core.rate_limits import account_budget
from app.database import get_db
from app.models.user import User
from app.models.payment import PaymentOrder, WithdrawalOrder, PayoutMethod
from app.schemas.common import success_response
from app.services.bet_history_service import get_user_bet_history
from app.services.wallet_service import WalletService
from app.core.dependencies import get_current_user

router = APIRouter(prefix="", tags=["Betting & Order Ledger"])


class FinancialOrdersRequest(BaseModel):
    type: Literal["ALL", "DEPOSIT", "WITHDRAWAL"] = "ALL"
    page: int = Field(default=1, ge=1, le=10000)
    pageSize: int = Field(default=20, ge=1, le=100)


@router.post("/api/account/bets/hist", dependencies=[account_budget("financial-read")])
@router.post("/api/account/bets/hist2", dependencies=[account_budget("financial-read")])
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


@router.post("/api/account/my/orders", dependencies=[account_budget("financial-read")])
def get_my_financial_orders(
    payload: FinancialOrdersRequest = Body(default=FinancialOrdersRequest()),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    WalletService.expire_stale_deposits(db)
    order_type = payload.type
    page_size = payload.pageSize
    offset = (payload.page - 1) * page_size
    branches = []
    if order_type in ("ALL", "DEPOSIT"):
        branches.append(select(
            PaymentOrder.order_id.label("order_id"), literal("DEPOSIT").label("type"),
            PaymentOrder.created_at.label("created_at"),
            PaymentOrder.amount.label("amount"), PaymentOrder.status.label("status"),
            PaymentOrder.payment_method_name.label("channel"), PaymentOrder.pay_channel.label("pay_channel"),
            PaymentOrder.utr_number.label("utr"), PaymentOrder.gateway_reference.label("gateway_reference"),
            PaymentOrder.confirmed_at.label("confirmed_at"), PaymentOrder.utr_submitted_at.label("utr_submitted_at"),
            PaymentOrder.pay_url.label("payment_url"),
            null().label("speedup"),
            ).where(PaymentOrder.user_id == current_user.id))
    if order_type in ("ALL", "WITHDRAWAL"):
        branches.append(select(
            WithdrawalOrder.order_id.label("order_id"), literal("WITHDRAWAL").label("type"),
            WithdrawalOrder.created_at.label("created_at"),
            WithdrawalOrder.amount.label("amount"), WithdrawalOrder.status.label("status"),
            PayoutMethod.type.label("channel"), literal(None).label("pay_channel"),
            null().label("utr"), null().label("gateway_reference"),
            WithdrawalOrder.reviewed_at.label("confirmed_at"), null().label("utr_submitted_at"),
            null().label("payment_url"),
            WithdrawalOrder.speedup_requested.label("speedup"),
            ).join(PayoutMethod, PayoutMethod.id == WithdrawalOrder.payout_method_id)
            .where(WithdrawalOrder.user_id == current_user.id))

    combined = union_all(*branches).subquery()
    rows = db.execute(select(combined).order_by(combined.c.created_at.desc(), combined.c.order_id.desc())
        .offset(offset).limit(page_size)).mappings().all()
    orders = []
    for row in rows:
        is_deposit = row["type"] == "DEPOSIT"
        created_at = row["created_at"].strftime("%Y-%m-%d %H:%M:%S")
        item = {"orderId": row["order_id"], "type": row["type"],
            "amount": float(row["amount"]), "status": row["status"], "createdAt": created_at}
        if is_deposit:
            item.update({"channel": row["channel"] or row["pay_channel"], "utr": row["utr"],
                "requiresReference": not bool(row["payment_url"]),
                "transactionId": row["utr"] or row["gateway_reference"],
                "confirmedAt": row["confirmed_at"].strftime("%Y-%m-%d %H:%M:%S") if row["confirmed_at"] else None,
                "utrSubmittedAt": row["utr_submitted_at"].strftime("%Y-%m-%d %H:%M:%S") if row["utr_submitted_at"] else None})
        else:
            item["speedup"] = row["speedup"]
        orders.append(item)
    return success_response(data={"orders": orders, "page": payload.page, "pageSize": page_size})


@router.post("/api/account/show/order", dependencies=[account_budget("financial-read")])
def show_order_detail(
    payload: Dict[str, Any] = Body(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    WalletService.expire_stale_deposits(db)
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
                "channel": order.payment_method_name or order.pay_channel,
                "requiresReference": not bool(order.pay_url),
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
                "reviewedAt": order.reviewed_at.isoformat() if order.reviewed_at else None,
                "paidAt": order.paid_at.isoformat() if order.paid_at else None,
                "rejectionReason": order.rejection_reason,
                "createdAt": order.created_at.strftime("%Y-%m-%d %H:%M:%S")
            })

    return success_response(data=None, message="Order not found")


