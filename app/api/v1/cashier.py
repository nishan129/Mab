from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse
from typing import Optional
import mimetypes
import logging
import json
from decimal import Decimal, InvalidOperation
from sqlalchemy.orm import Session
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool
from app.core.rate_limits import account_budget, ip_budget
from app.models.wallet import Wallet
from app.models.payment import PaymentOrder, WithdrawalOrder, PayoutMethod
from app.models.inventory import MailMessage

from app.database import get_db
from app.models.user import User
from app.schemas.common import success_response
from app.schemas.wallet import (
    CreateScrRequest,
    AddUtrRequest,
    AddPayoutMethodRequest,
    DeletePayoutMethodRequest,
    WithdrawalApplyRequest,
    OrderActionRequest
)
from app.services.wallet_service import WalletService, available_qr_codes
from app.services.payment_providers import STUB_GATEWAY_PROVIDER
from app.config import settings
from app.core.dependencies import get_current_user, ADMIN_ROLES
from app.core.websocket_manager import ws_manager
from app.services.auth_service import AuthService
from app.core.exceptions import AppException
from app.services.idempotency_service import execute_idempotent

router = APIRouter(prefix="", tags=["Cashier & Payment Gateway"])
logger = logging.getLogger("cashier_api")


@router.post("/api/payments/stub/webhook", include_in_schema=False, dependencies=[ip_budget("payment-webhook")])
async def stub_payment_webhook(request: Request, x_gateway_signature: str = Header("", alias="X-Gateway-Signature"),
                              db: Session = Depends(get_db)):
    secret = settings.PAYMENT_WEBHOOK_SECRET.get_secret_value() if settings.PAYMENT_WEBHOOK_SECRET else ""
    if not secret:
        raise HTTPException(status_code=503, detail="Payment webhook secret is not configured")
    raw_body = await request.body()
    if not STUB_GATEWAY_PROVIDER.verify_webhook(raw_body, x_gateway_signature, secret):
        raise HTTPException(status_code=401, detail="Invalid payment webhook signature")
    try:
        payload = json.loads(raw_body)
        amount = Decimal(str(payload["amount"]))
        order_id = str(payload["orderId"])
        reference = str(payload["gatewayReference"])
        currency = str(payload.get("currency", "INR"))
        status = str(payload["status"]).upper()
    except (KeyError, TypeError, ValueError, InvalidOperation, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="Malformed payment webhook payload") from None
    if status != "PAID":
        raise HTTPException(status_code=400, detail="Only paid events can settle a deposit")
    settled = await run_in_threadpool(
        WalletService.settle_gateway_deposit, db, order_id, reference, amount, currency
    )
    if not settled:
        raise HTTPException(status_code=409, detail="Payment event does not match a pending gateway order")
    return success_response(data={"orderId": order_id, "status": "APPROVED"})


@router.get("/api/wallet/balance", dependencies=[account_budget("financial-read")])
def wallet_balance(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    wallet = db.scalar(select(Wallet).where(Wallet.user_id == current_user.id)
                       .execution_options(populate_existing=True))
    eligible_balance = (wallet.cash_balance + wallet.bonus_balance) if wallet and wallet.wager_requirement <= 0 else 0
    return success_response(data={"available": float(eligible_balance),
        "cash": float(wallet.cash_balance) if wallet else 0.0,
        "version": wallet.balance_version if wallet else 0,
        "bonus": float(wallet.bonus_balance) if wallet else 0.0,
        "frozen": float(wallet.frozen_withdrawal) if wallet else 0.0,
        "wagerRequirementRemaining": float(wallet.wager_requirement) if wallet else 0.0})


def _withdrawal_view(order: WithdrawalOrder, method: PayoutMethod | None) -> dict:
    upi = method.upi_id if method else None
    if upi and "@" in upi:
        local, handle = upi.split("@", 1)
        upi = f"{local[:2]}{'*' * max(2, len(local) - 2)}@{handle}"
    return {"withdrawalId": order.order_id, "amount": float(order.amount),
        "paymentMethod": method.type if method else "UNKNOWN", "status": "PENDING" if order.status == "IN_REVIEW" else ("PAID" if order.status == "SUCCESS" else order.status),
        "paymentDetails": ({"upiId": upi} if method and method.type == "UPI" else
            {"bankName": method.bank_name, "accountNumber": ("••••" + (WalletService.decrypt_account(method.account_number) or "")[-4:]), "ifsc": method.ifsc_code} if method else {}),
        "rejectionReason": order.rejection_reason, "createdAt": order.created_at.isoformat() if order.created_at else None,
        "speedup": order.speedup_requested,
        "reviewedAt": order.reviewed_at.isoformat() if order.reviewed_at else None, "paidAt": order.paid_at.isoformat() if order.paid_at else None,
        "refunded": order.status == "REJECTED"}


@router.get("/api/withdrawals/history", dependencies=[account_budget("financial-read")])
def withdrawal_history(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(WithdrawalOrder, PayoutMethod).join(PayoutMethod, WithdrawalOrder.payout_method_id == PayoutMethod.id)
        .where(WithdrawalOrder.user_id == current_user.id).order_by(WithdrawalOrder.created_at.desc()).limit(100)).all()
    return success_response(data={"withdrawals": [_withdrawal_view(order, method) for order, method in rows]})


@router.get("/api/withdrawals/{withdrawal_id}", dependencies=[account_budget("financial-read")])
def withdrawal_detail(withdrawal_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.execute(select(WithdrawalOrder, PayoutMethod).join(PayoutMethod, WithdrawalOrder.payout_method_id == PayoutMethod.id)
        .where(WithdrawalOrder.order_id == withdrawal_id, WithdrawalOrder.user_id == current_user.id)).first()
    if not row:
        from app.core.exceptions import BadRequestException
        raise BadRequestException("Withdrawal not found")
    return success_response(data=_withdrawal_view(row[0], row[1]))


@router.post("/api/pay/deposit/info2", dependencies=[ip_budget("financial-read")])
@router.post("/api/pay/deposit/info3", dependencies=[ip_budget("financial-read")])
def get_deposit_info(db: Session = Depends(get_db)):
    info = WalletService.get_deposit_info(db)
    return success_response(data=info.model_dump())


@router.get("/api/pay/deposit/qr/{filename}", include_in_schema=False, dependencies=[ip_budget("financial-read")])
def get_deposit_qr(filename: str):
    qr_file = next((path for path in available_qr_codes() if path.name == filename), None)
    if qr_file is None:
        raise HTTPException(status_code=404, detail="QR code not found")
    return FileResponse(qr_file, media_type=mimetypes.guess_type(qr_file.name)[0] or "application/octet-stream")


@router.post("/api/pay/scrNew/createscr", dependencies=[account_budget("payment")])
def create_deposit_order(
    req: CreateScrRequest,
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key", max_length=128),
    x_idempotency_key: Optional[str] = Header(None, alias="X-Idempotency-Key", max_length=128),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    key = idempotency_key or x_idempotency_key
    def command():
        result = WalletService.create_deposit_order(db, current_user.id, req,
            idempotency_key=None if (settings.IDEMPOTENCY_ENABLED and key) else key,
            commit=not (settings.IDEMPOTENCY_ENABLED and bool(key)))
        return success_response(data=result.model_dump())
    return execute_idempotent(db, user_id=current_user.id, command_type="cashier.deposit.create",
        key=key, body=req.model_dump(), request_path="/api/pay/scrNew/createscr", operation=command)


@router.post("/api/pay/add/utr", dependencies=[account_budget("payment")])
async def add_utr(
    req: AddUtrRequest,
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key", max_length=128),
    x_idempotency_key: Optional[str] = Header(None, alias="X-Idempotency-Key", max_length=128),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    key = idempotency_key or x_idempotency_key
    def command():
        result = WalletService.add_utr(db, current_user.id, req,
            commit=not (settings.IDEMPOTENCY_ENABLED and bool(key)))
        return success_response(data=result, message="UTR submitted successfully")
    response = await run_in_threadpool(lambda: execute_idempotent(db, user_id=current_user.id,
        command_type="cashier.deposit.utr", key=key, body=req.model_dump(),
        request_path="/api/pay/add/utr", operation=command))
    result = response.get("data", {})
    admin_ids = db.execute(select(User.id).where(User.role.in_(ADMIN_ROLES), User.status == "ACTIVE")).scalars().all()
    event = {"code": "ADMIN_UTR_SUBMITTED", "data": {
        "orderId": result["orderId"], "userId": current_user.id, "amount": float(
            db.execute(select(PaymentOrder.amount).where(PaymentOrder.order_id == result["orderId"])).scalar_one()),
        "utr": result["utr"],
    }}
    for admin_id in admin_ids:
        await ws_manager.send_personal_json(admin_id, event)
    return response


@router.post("/api/pay/withdrawal/info", dependencies=[account_budget("financial-read")])
def get_withdrawal_info(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    info = WalletService.get_withdrawal_info(db, current_user.id)
    return success_response(data=info.model_dump())


@router.post("/api/account/add/withdrawal/payType", dependencies=[account_budget("withdrawal")])
def add_withdrawal_pay_type(
    req: AddPayoutMethodRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    method = WalletService.bind_payout_method(db, current_user.id, req)
    return success_response(data=method.model_dump(), message="Payout method bound")


@router.post("/api/bonus-console/withdrawalNew/deletePayType", dependencies=[account_budget("withdrawal")])
def delete_withdrawal_pay_type(
    req: DeletePayoutMethodRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    WalletService.delete_payout_method(db, current_user.id, req.id)
    return success_response(message="Payout method removed")


@router.post("/api/withdrawals", dependencies=[account_budget("withdrawal")])
@router.post("/api/pay/withdrawal/apply/create", dependencies=[account_budget("withdrawal")])
async def apply_withdrawal(
    request: Request,
    req: WithdrawalApplyRequest,
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key", max_length=128),
    x_idempotency_key: Optional[str] = Header(None, alias="X-Idempotency-Key", max_length=128),
    step_up_token: Optional[str] = Header(None, alias="X-Step-Up-Token"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if not step_up_token:
        raise HTTPException(status_code=403, detail="Withdrawal step-up verification is required")
    try:
        await run_in_threadpool(AuthService.consume_step_up_token, db, current_user.id, step_up_token,
                                "withdrawal", request.client.host if request.client else None)
    except AppException as exc:
        if exc.status == 403:
            raise HTTPException(status_code=403, detail=exc.message) from None
        raise
    key = idempotency_key or x_idempotency_key
    def command():
        result = WalletService.apply_withdrawal(db, current_user.id, req,
            idempotency_key=(None if (settings.IDEMPOTENCY_ENABLED and key) else key),
            commit=not (settings.IDEMPOTENCY_ENABLED and bool(key)))
        return success_response(data=result, message="Withdrawal application submitted")
    response = await run_in_threadpool(lambda: execute_idempotent(db, user_id=current_user.id,
        command_type="cashier.withdrawal.create", key=key, body=req.model_dump(),
        request_path="/api/pay/withdrawal/apply/create", operation=command))
    result = response.get("data", {})
    if result.get("created"):
        # The withdrawal and reservation are committed atomically by the service.
        # Failure to persist a secondary notice must not turn a successful financial
        # operation into an apparent API failure (which could trigger unsafe retries).
        try:
            db.add(MailMessage(user_id=current_user.id, title="Withdrawal submitted", content=f"Your withdrawal request {result['orderId']} for ₹{result['amount']:.2f} was submitted and is awaiting admin approval."))
            db.commit()
            admins = db.execute(select(User.id).where(User.role.in_(ADMIN_ROLES))).scalars().all()
            event = {"code": "WITHDRAWAL_REQUEST", "data": {"orderId": result["orderId"], "userId": current_user.id,
                "username": current_user.nickname or current_user.mobile, "amount": result["amount"], "method": result["paymentMethod"],
                "requestedAt": result["requestedAt"], "status": result["status"]}}
            for admin_id in admins:
                await ws_manager.send_personal_json(admin_id, event)
            wallet = db.execute(select(Wallet).where(Wallet.user_id == current_user.id)).scalars().first()
            if wallet:
                await ws_manager.push_balance_update(current_user.id, float(wallet.cash_balance), float(wallet.deposit_balance),
                    float(wallet.bonus_balance), float(wallet.wager_requirement), float(wallet.total_balance),
                    version=wallet.balance_version)
            await ws_manager.push_free_notice(current_user.id, "Withdrawal submitted", result["message"])
        except Exception:
            db.rollback()
            logger.exception("Withdrawal %s was committed but secondary notification failed", result.get("orderId"))
    result.pop("created", None)
    return response


@router.post("/api/pay/speedup", dependencies=[account_budget("withdrawal")])
def speedup_withdrawal(
    req: OrderActionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    result = WalletService.speedup_withdrawal(db, current_user.id, req.orderId)
    return success_response(data=result)


@router.post("/api/pay/slow/cancel", dependencies=[account_budget("withdrawal")])
async def cancel_withdrawal(
    req: OrderActionRequest,
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key", max_length=128),
    x_idempotency_key: Optional[str] = Header(None, alias="X-Idempotency-Key", max_length=128),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    key = idempotency_key or x_idempotency_key
    def command():
        result = WalletService.cancel_withdrawal(db, current_user.id, req.orderId,
            commit=not (settings.IDEMPOTENCY_ENABLED and bool(key)))
        return success_response(data=result)
    response = await run_in_threadpool(lambda: execute_idempotent(db, user_id=current_user.id,
        command_type="cashier.withdrawal.cancel", key=key,
        body=req.model_dump(), request_path="/api/pay/slow/cancel", operation=command))
    result = response.get("data", {})
    wallet = await run_in_threadpool(lambda: db.execute(select(Wallet).where(Wallet.user_id == current_user.id)).scalars().first())
    if wallet:
        await ws_manager.push_balance_update(current_user.id, float(wallet.cash_balance), float(wallet.deposit_balance),
            float(wallet.bonus_balance), float(wallet.wager_requirement), float(wallet.total_balance),
            version=wallet.balance_version)
    message = f"Withdrawal {req.orderId} was cancelled and the reserved funds were returned to your wallet."
    db.add(MailMessage(user_id=current_user.id, title="Withdrawal cancelled", content=message))
    db.commit()
    await ws_manager.push_free_notice(current_user.id, "Withdrawal cancelled", message)
    return response


@router.get("/api/pay/vault/info", dependencies=[account_budget("financial-read")])
def get_vault_info(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    info = WalletService.get_vault_info(db, current_user.id)
    return success_response(data=info)


@router.post("/api/pay/vault/transfer-in", dependencies=[account_budget("wallet")])
def transfer_to_vault(
    amount: Decimal = Query(..., ge=1),
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    res = WalletService.transfer_to_vault(db, current_user.id, amount, idempotency_key)
    return success_response(data=res, message=res["message"])


@router.post("/api/pay/vault/transfer-out", dependencies=[account_budget("wallet")])
def transfer_from_vault(
    amount: Decimal = Query(..., ge=1),
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    res = WalletService.transfer_from_vault(db, current_user.id, amount, idempotency_key)
    return success_response(data=res, message=res["message"])
