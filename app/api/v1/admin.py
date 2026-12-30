from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import select
from decimal import Decimal
from datetime import datetime, timezone
from uuid import UUID
from starlette.concurrency import run_in_threadpool

from app.core.rate_limits import account_budget
from app.database import get_db
from app.models.user import User
from app.models.wallet import Wallet
from app.models.inventory import MailMessage
from app.schemas.common import success_response
from app.schemas.admin import (
    AdminPaymentMethodRequest,
    AdminPaymentMethodStatusRequest,
    AdminUserUpdate,
    VerifyUtrRequest,
    ReviewWithdrawalRequest,
    WithdrawalFailureRequest,
    WithdrawalRejectRequest,
    WalletAdjustmentRequest,
)
from app.services.admin_service import AdminService
from app.services.market_analysis_service import MarketAnalysisService
from app.core.dependencies import require_admin
from app.core.websocket_manager import ws_manager

router = APIRouter(prefix="/admin", tags=["Operator Backoffice & Administration"])


@router.get("/market-analysis")
def get_market_analysis(
    start: datetime | None = Query(None, alias="from"),
    end: datetime | None = Query(None, alias="to"),
    current_admin: User = Depends(require_admin("reports.read")),
    db: Session = Depends(get_db),
):
    if start and start.tzinfo:
        start = start.astimezone(timezone.utc).replace(tzinfo=None)
    if end and end.tzinfo:
        end = end.astimezone(timezone.utc).replace(tzinfo=None)
    if start and end and start >= end:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail="The start of the report period must be before its end")
    return success_response(data=MarketAnalysisService.get_report(db, start, end))


@router.get("/payment-methods")
def list_payment_methods(current_admin: User = Depends(require_admin("payments.read")), db: Session = Depends(get_db)):
    return success_response(data=AdminService.list_payment_methods(db))


@router.post("/payment-methods", dependencies=[account_budget("admin-finance")])
def create_payment_method(req: AdminPaymentMethodRequest,
                          current_admin: User = Depends(require_admin("payments.methods.write")), db: Session = Depends(get_db)):
    return success_response(data=AdminService.create_payment_method(db, current_admin.id, req),
                            message="Payment method created")


@router.put("/payment-methods/{method_id}", dependencies=[account_budget("admin-finance")])
def update_payment_method(method_id: int, req: AdminPaymentMethodRequest,
                          current_admin: User = Depends(require_admin("payments.methods.write")), db: Session = Depends(get_db)):
    return success_response(data=AdminService.update_payment_method(db, current_admin.id, method_id, req),
                            message="Payment method updated")


@router.patch("/payment-methods/{method_id}/status", dependencies=[account_budget("admin-finance")])
def set_payment_method_status(method_id: int, req: AdminPaymentMethodStatusRequest,
                              current_admin: User = Depends(require_admin("payments.methods.write")), db: Session = Depends(get_db)):
    return success_response(data=AdminService.set_payment_method_status(db, current_admin.id, method_id, req.isActive),
                            message="Payment method status updated")


@router.delete("/payment-methods/{method_id}", dependencies=[account_budget("admin-finance")])
def delete_payment_method(method_id: int,
                          current_admin: User = Depends(require_admin("payments.methods.write")), db: Session = Depends(get_db)):
    return success_response(data=AdminService.delete_payment_method(db, current_admin.id, method_id),
                            message="Payment method deleted")


@router.get("/users")
def list_users(
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=100),
    search: str | None = Query(None, max_length=100),
    status: str | None = Query(None),
    current_admin: User = Depends(require_admin("users.read")),
    db: Session = Depends(get_db)
):
    result = AdminService.list_users(db, page=page, page_size=pageSize, search=search, status=status)
    return success_response(data=result)


@router.get("/users/{user_id}")
def get_user(user_id: int | UUID, current_admin: User = Depends(require_admin("users.read")), db: Session = Depends(get_db)):
    return success_response(data=AdminService.get_user_detail(db, user_id))


@router.get("/deposits")
def list_deposits(
    status: str = Query("ALL"), page: int = Query(1, ge=1), pageSize: int = Query(50, ge=1, le=100),
    current_admin: User = Depends(require_admin("payments.read")), db: Session = Depends(get_db),
):
    return success_response(data=AdminService.list_deposits(db, status=status, page=page, page_size=pageSize))


@router.get("/transactions")
def list_transactions(
    userId: int | None = Query(None, ge=1), page: int = Query(1, ge=1), pageSize: int = Query(50, ge=1, le=200),
    current_admin: User = Depends(require_admin("payments.read")), db: Session = Depends(get_db),
):
    return success_response(data=AdminService.list_transactions(db, user_id=userId, page=page, page_size=pageSize))


@router.post("/wallet/adjust", dependencies=[account_budget("admin-finance")])
def adjust_wallet(req: WalletAdjustmentRequest, current_admin: User = Depends(require_admin("wallet.adjust", verify=True)), db: Session = Depends(get_db)):
    result = AdminService.adjust_wallet(db, current_admin.id, req.userId, req.amount, req.reason, req.requestId)
    return success_response(data=result, message="Wallet adjustment recorded")


@router.post("/users/status", dependencies=[account_budget("step-up")])
def update_user_status(
    req: AdminUserUpdate,
    current_admin: User = Depends(require_admin("users.status", verify=True)),
    db: Session = Depends(get_db)
):
    result = AdminService.update_user(db, admin_id=current_admin.id, req=req)
    return success_response(data=result, message="User status updated")


@router.get("/deposits/pending")
def get_pending_deposits(
    current_admin: User = Depends(require_admin("payments.read")),
    db: Session = Depends(get_db)
):
    orders = AdminService.list_pending_deposits(db)
    return success_response(data=orders)


@router.post("/deposits/verify-utr", dependencies=[account_budget("admin-finance")])
async def verify_deposit_utr(
    req: VerifyUtrRequest,
    current_admin: User = Depends(require_admin("deposits.review", verify=True)),
    db: Session = Depends(get_db)
):
    result = await run_in_threadpool(AdminService.verify_deposit_utr,
        session=db,
        admin_id=current_admin.id,
        order_id=req.orderId,
        approved=req.approved,
        rejection_reason=req.rejectionReason,
        verified_utr=req.verifiedUtr,
        verified_amount=req.verifiedAmount,
    )
    if result["status"] == "APPROVED" and result.get("wallet"):
        balance = result["wallet"]
        await ws_manager.push_balance_update(
            result["userId"], balance["cash"], balance["deposit"], balance["bonus"],
            balance["wagerReq"], balance["balance"],
        )
    await ws_manager.push_free_notice(
        result["userId"],
        "Deposit approved" if result["status"] == "APPROVED" else "Deposit not approved",
        "Your deposit was approved and added to your wallet." if result["status"] == "APPROVED" else f"Your deposit was rejected. {result.get('remark', '')}".strip(),
    )
    return success_response(data=result)


@router.get("/withdrawals")
@router.get("/withdrawals/pending")
def get_pending_withdrawals(
    status: str = Query("ALL"),
    search: str | None = Query(None, max_length=100),
    method: str = Query("ALL"),
    date_from: str | None = Query(None, alias="dateFrom"),
    date_to: str | None = Query(None, alias="dateTo"),
    current_admin: User = Depends(require_admin("payments.read")),
    db: Session = Depends(get_db)
):
    withdrawals = AdminService.list_pending_withdrawals(db)
    if status.upper() != "ALL":
        wanted = "IN_REVIEW" if status.upper() == "PENDING" else status.upper()
        withdrawals = [w for w in withdrawals if w["status"] == wanted]
    if search:
        withdrawals = [w for w in withdrawals if search.lower() in w["orderId"].lower() or search in str(w["userId"])]
    if method.upper() != "ALL":
        withdrawals = [w for w in withdrawals if (w.get("payoutDestination") or {}).get("type", "").upper() == method.upper()]
    try:
        from_dt = datetime.fromisoformat(date_from) if date_from else None
        to_dt = datetime.fromisoformat(date_to) if date_to else None
    except ValueError:
        from app.core.exceptions import BadRequestException
        raise BadRequestException("Invalid withdrawal date filter")
    if from_dt:
        withdrawals = [w for w in withdrawals if datetime.fromisoformat(w["createdAt"]) >= from_dt]
    if to_dt:
        to_dt = to_dt.replace(hour=23, minute=59, second=59) if len(date_to) == 10 else to_dt
        withdrawals = [w for w in withdrawals if datetime.fromisoformat(w["createdAt"]) <= to_dt]
    return success_response(data=withdrawals)


@router.get("/withdrawals/{order_id}")
def get_withdrawal_detail(order_id: str, current_admin: User = Depends(require_admin("payments.read")), db: Session = Depends(get_db)):
    return success_response(data=AdminService.get_withdrawal_detail(db, order_id))


@router.post("/withdrawals/review", dependencies=[account_budget("admin-finance")])
async def review_withdrawal(
    req: ReviewWithdrawalRequest,
    current_admin: User = Depends(require_admin("withdrawals.review", verify=True)),
    db: Session = Depends(get_db)
):
    result = await run_in_threadpool(AdminService.review_withdrawal,
        session=db,
        admin_id=current_admin.id,
        order_id=req.orderId,
        action=req.action,
        rejection_reason=req.rejectionReason
    )
    await _notify_withdrawal_review(db, result)
    return success_response(data=result)


async def _notify_withdrawal_review(db: Session, result: dict) -> None:
    if not result.get("userId"):
        return
    title = "Withdrawal approved" if result["status"] == "APPROVED" else "Withdrawal rejected and refunded"
    message = (f"Your withdrawal request of ₹{result['amount']:.2f} has been approved for payment. Funds have not yet been marked paid." if result["status"] == "APPROVED"
               else f"Your withdrawal request of ₹{result['amount']:.2f} was rejected. Reason: {result.get('rejectionReason')}. ₹{result['amount']:.2f} has been refunded to your wallet balance.")
    balance_values = await run_in_threadpool(_persist_withdrawal_notice, db, result, title, message)
    if balance_values:
        await ws_manager.push_balance_update(result["userId"], *balance_values)
    await ws_manager.push_free_notice(result["userId"], title, message)


def _persist_withdrawal_notice(db: Session, result: dict, title: str, message: str) -> tuple[float, ...] | None:
    balance_values = None
    if result["status"] == "REJECTED":
        balance = db.execute(select(Wallet).where(Wallet.user_id == result["userId"])).scalars().first()
        if balance:
            balance_values = (float(balance.cash_balance), float(balance.deposit_balance),
                float(balance.bonus_balance), float(balance.wager_requirement), float(balance.total_balance))
    db.add(MailMessage(user_id=result["userId"], title=title, content=message))
    db.commit()
    return balance_values


@router.post("/withdrawals/{order_id}/approve", dependencies=[account_budget("admin-finance")])
async def approve_withdrawal(order_id: str, current_admin: User = Depends(require_admin("withdrawals.review", verify=True)), db: Session = Depends(get_db)):
    result = await run_in_threadpool(AdminService.review_withdrawal, db, current_admin.id, order_id, "APPROVE")
    await _notify_withdrawal_review(db, result)
    return success_response(data=result)


@router.post("/withdrawals/{order_id}/reject", dependencies=[account_budget("admin-finance")])
async def reject_withdrawal(order_id: str, req: WithdrawalRejectRequest, current_admin: User = Depends(require_admin("withdrawals.review", verify=True)), db: Session = Depends(get_db)):
    result = await run_in_threadpool(AdminService.review_withdrawal, db, current_admin.id, order_id, "REJECT", req.reason)
    await _notify_withdrawal_review(db, result)
    return success_response(data=result)


@router.post("/withdrawals/{order_id}/mark-paid", dependencies=[account_budget("admin-finance")])
async def mark_withdrawal_paid(order_id: str, current_admin: User = Depends(require_admin("withdrawals.pay", verify=True)), db: Session = Depends(get_db)):
    result = await run_in_threadpool(AdminService.mark_withdrawal_paid, db, current_admin.id, order_id)
    message = f"Your withdrawal request of ₹{result['amount']:.2f} has been marked paid after transfer verification."
    await run_in_threadpool(_persist_admin_notice, db, result["userId"], "Withdrawal paid", message)
    await ws_manager.push_free_notice(result["userId"], "Withdrawal paid", message)
    return success_response(data=result)


def _persist_admin_notice(db: Session, user_id: int, title: str, message: str) -> None:
    db.add(MailMessage(user_id=user_id, title=title, content=message))
    db.commit()


@router.post("/withdrawals/{order_id}/processing", dependencies=[account_budget("admin-finance")])
async def process_withdrawal(order_id: str, current_admin: User = Depends(require_admin("withdrawals.process", verify=True)), db: Session = Depends(get_db)):
    result = await run_in_threadpool(AdminService.mark_withdrawal_processing, db, current_admin.id, order_id)
    message = f"Your withdrawal request of ₹{result['amount']:.2f} is being processed for transfer."
    await run_in_threadpool(_persist_admin_notice, db, result["userId"], "Withdrawal processing", message)
    await ws_manager.push_free_notice(result["userId"], "Withdrawal processing", message)
    return success_response(data=result)


@router.post("/withdrawals/{order_id}/failed", dependencies=[account_budget("admin-finance")])
async def fail_withdrawal(order_id: str, req: WithdrawalFailureRequest, current_admin: User = Depends(require_admin("withdrawals.review", verify=True)), db: Session = Depends(get_db)):
    result = await run_in_threadpool(AdminService.fail_withdrawal, db, current_admin.id, order_id, req.reason)
    message = f"Your withdrawal transfer of ₹{result['amount']:.2f} failed. Reason: {result['rejectionReason']}. The amount has been refunded to your wallet."
    balance_values = await run_in_threadpool(_persist_withdrawal_notice, db, result,
        "Withdrawal transfer failed", message)
    if balance_values:
        await ws_manager.push_balance_update(result["userId"], *balance_values)
    await ws_manager.push_free_notice(result["userId"], "Withdrawal transfer failed", message)
    return success_response(data=result)


@router.get("/stats")
def get_system_stats(
    current_admin: User = Depends(require_admin("reports.read")),
    db: Session = Depends(get_db)
):
    stats = AdminService.get_system_stats(db)
    return success_response(data=stats.model_dump())
