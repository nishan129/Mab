import time
import uuid
import math
import re
import hashlib
import base64
from cryptography.fernet import Fernet, InvalidToken
from decimal import Decimal
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from pathlib import Path
from sqlalchemy.orm import Session
from sqlalchemy import select, func, update
from sqlalchemy.exc import IntegrityError

from app.models.user import User
from app.models.wallet import Wallet, WalletEntryType
from app.models.payment import PaymentOrder, PaymentMethod, DepositUtrClaim, PayoutMethod, WithdrawalOrder, WithdrawalLedger
from app.schemas.wallet import (
    PayChannelInfo,
    DepositInfoResponse,
    CreateScrRequest,
    CreateScrResponse,
    AddUtrRequest,
    WithdrawalInfoResponse,
    PayoutMethodItem,
    AddPayoutMethodRequest,
    WithdrawalApplyRequest
)
from app.core.exceptions import AppException, BadRequestException
from app.core.websocket_manager import ws_manager
from app.core.compliance_guard import compliance_guard
from app.config import settings
from app.services.idempotency_service import execute_wallet_command
from app.services.wallet_ledger_service import WalletLedgerService, money
from app.services import data_encryption

QR_CODES_DIR = Path(__file__).resolve().parents[2] / "Qr Codes"


def available_qr_codes() -> List[Path]:
    if not QR_CODES_DIR.is_dir():
        return []
    return sorted(
        path for path in QR_CODES_DIR.iterdir()
        if path.is_file() and path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
    )


class WalletService:
    @staticmethod
    def expire_stale_deposits(session: Session) -> int:
        """Expire unpaid orders after 24 hours, preserving orders with submitted UTRs."""
        cutoff = datetime.utcnow() - timedelta(hours=24)
        result = session.execute(update(PaymentOrder).where(
            PaymentOrder.status == "PENDING",
            PaymentOrder.utr_number.is_(None),
            PaymentOrder.created_at <= cutoff,
        ).values(status="EXPIRED"))
        expired_count = result.rowcount or 0
        if expired_count:
            session.commit()
        return expired_count

    @staticmethod
    def _encrypt_account(value: Optional[str]) -> Optional[str]:
        if not value:
            return value
        if value.startswith(("enc:v1:", "enc:v2:")):
            return value
        if settings.DATA_ENCRYPTION_KEYS:
            key_id = data_encryption.active_key_id()
            key = data_encryption.payout_key(key_id)
            return f"enc:v2:{key_id}:" + Fernet(key).encrypt(value.encode()).decode()
        key = WalletService._payout_encryption_key()
        return "enc:v1:" + Fernet(key).encrypt(value.encode()).decode()

    @staticmethod
    def decrypt_account(value: Optional[str]) -> Optional[str]:
        if not value or not value.startswith(("enc:v1:", "enc:v2:")):
            return value  # Legacy rows are readable and are encrypted on next edit.
        try:
            if value.startswith("enc:v2:"):
                _, _, key_id, token = value.split(":", 3)
                return Fernet(data_encryption.payout_key(key_id)).decrypt(token.encode()).decode()
            token = value[7:].encode()
            for key in data_encryption.payout_decryption_keys():
                try:
                    return Fernet(key).decrypt(token).decode()
                except InvalidToken:
                    continue
            raise ValueError("No configured key can decrypt legacy payout account")
        except Exception:
            raise AppException(status=500, message="Stored payout account could not be decrypted", message_code="ERR_PAYOUT_DATA")

    @staticmethod
    def _payout_encryption_key() -> bytes:
        configured = settings.WITHDRAWAL_ENCRYPTION_KEY
        if configured:
            key = configured.get_secret_value().encode()
            try:
                Fernet(key)
                return key
            except Exception:
                raise AppException(status=500, message="WITHDRAWAL_ENCRYPTION_KEY must be a valid Fernet key", message_code="ERR_PAYOUT_KEY")
        return base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.get_secret_value().encode()).digest())

    @staticmethod
    def get_deposit_info(session: Session) -> DepositInfoResponse:
        methods = session.execute(select(PaymentMethod).where(
            PaymentMethod.is_active.is_(True)).order_by(PaymentMethod.id)).scalars().all()
        channels = [PayChannelInfo(
            id=method.code, name=method.name, min=float(method.min_amount), max=float(method.max_amount),
            type=method.type, logoUrl=method.logo_url, qrCodeUrl=method.qr_code_url,
            instructions=method.instructions, upiId=method.upi_id, accountHolder=method.account_holder,
            bankName=method.bank_name,
            accountNumber=WalletService.decrypt_account(method.account_number) if method.account_number else None,
            ifscCode=method.ifsc_code,
        ) for method in methods if method.type != "GATEWAY" or (
            settings.PAYMENT_STUB_ENABLED and method.gateway_code == "STUB_GATEWAY")]
        return DepositInfoResponse(
            channels=channels,
            presetAmounts=[100, 300, 500, 1000, 2000, 5000, 10000],
            firstRechargeReward={"cashback": 0.0, "minDeposit": 0}
        )

    @classmethod
    def create_deposit_order(cls, session: Session, user_id: int, req: CreateScrRequest, idempotency_key: Optional[str] = None, commit: bool = True) -> CreateScrResponse:
        compliance_guard.check_self_exclusion(session, user_id)
        compliance_guard.check_deposit_limit(session, user_id, req.amount)
        method = session.execute(select(PaymentMethod).where(
            PaymentMethod.code == req.payChannel.upper(), PaymentMethod.is_active.is_(True)
        )).scalars().first()
        # Preserve the existing test gateway contract for installations that enabled
        # the stub before adding database-managed methods; it is never advertised.
        if not method and req.payChannel.upper() == "STUB_GATEWAY" and settings.PAYMENT_STUB_ENABLED:
            return cls._create_stub_gateway_order(session, user_id, req, idempotency_key, commit=commit)
        if not method:
            raise BadRequestException("Select an active payment method")
        if req.currency and req.currency.upper() != "INR":
            raise BadRequestException("Only INR deposits are supported")
        if not math.isfinite(req.amount) or req.amount < float(method.min_amount) or req.amount > float(method.max_amount):
            raise BadRequestException(
                f"Deposit amount must be between INR {float(method.min_amount):.2f} and INR {float(method.max_amount):.2f}"
            )
        if method.type == "GATEWAY":
            if method.gateway_code != "STUB_GATEWAY":
                raise AppException(status=503, message="This payment gateway is not supported", message_code="ERR_PAYMENT_PROVIDER_UNAVAILABLE")
            if not settings.PAYMENT_STUB_ENABLED:
                raise AppException(status=503, message="Payment gateway is not enabled", message_code="ERR_PAYMENT_PROVIDER_UNAVAILABLE")
            gateway_request = req.model_copy(update={"payChannel": "STUB_GATEWAY"})
            return cls._create_stub_gateway_order(session, user_id, gateway_request, idempotency_key, method, commit=commit)
        return cls._create_manual_deposit_order(session, user_id, req, idempotency_key, method, commit=commit)

    @classmethod
    def _create_manual_deposit_order(cls, session: Session, user_id: int, req: CreateScrRequest,
                                     idempotency_key: Optional[str] = None,
                                     method: Optional[PaymentMethod] = None, commit: bool = True) -> CreateScrResponse:
        if not method or method.type not in {"UPI", "BANK"}:
            raise BadRequestException("Select a valid active UPI or bank transfer method")

        if idempotency_key:
            existing = session.execute(select(PaymentOrder).where(PaymentOrder.idempotency_key == idempotency_key)).scalars().first()
            if existing:
                if (existing.user_id != user_id or Decimal(existing.amount) != Decimal(str(req.amount))
                        or existing.pay_channel != req.payChannel.upper()):
                    raise BadRequestException("Idempotency key has already been used")
                return CreateScrResponse(
                    orderId=existing.order_id,
                    payUrl=existing.pay_url or "",
                    qrCodeData=cls._qr_code_data(existing.qr_code),
                    expireTime=int(existing.expire_time.timestamp() * 1000)
                )

        order_id = f"ORD{datetime.utcnow().strftime('%Y%m%d%H%M%S')}{uuid.uuid4().hex[:6].upper()}"
        qr_code = method.qr_code_url
        expire_time = datetime.utcnow() + timedelta(minutes=15)
        order = PaymentOrder(
            order_id=order_id,
            user_id=user_id,
            amount=req.amount,
            currency=req.currency or "INR",
            pay_channel=method.code,
            payment_method_id=method.id,
            payment_method_name=method.name,
            status="PENDING",
            idempotency_key=idempotency_key,
            pay_url="",
            qr_code=qr_code,
            expire_time=expire_time
        )
        session.add(order)
        if commit: session.commit()
        else: session.flush()
        return CreateScrResponse(
            orderId=order_id,
            payUrl="",
            qrCodeData=cls._qr_code_data(qr_code),
            expireTime=int(expire_time.timestamp() * 1000)
        )

    @staticmethod
    def _qr_code_data(value: Optional[str]) -> str:
        if not value:
            return ""
        if value.startswith(("https://", "/")):
            return value
        return f"/api/pay/deposit/qr/{value}"

    @classmethod
    def _create_stub_gateway_order(cls, session: Session, user_id: int, req: CreateScrRequest,
                                   idempotency_key: Optional[str] = None,
                                   method: Optional[PaymentMethod] = None, commit: bool = True) -> CreateScrResponse:
        if not settings.PAYMENT_STUB_ENABLED:
            raise AppException(status=503, message="Test payment gateway is not enabled", message_code="ERR_PAYMENT_PROVIDER_UNAVAILABLE")
        if not math.isfinite(req.amount) or req.payChannel.upper() != "STUB_GATEWAY":
            raise BadRequestException("Select a valid payment provider and amount")
        if req.currency and req.currency.upper() != "INR":
            raise BadRequestException("Only INR deposits are supported")
        min_amount = float(method.min_amount) if method else 100.0
        max_amount = float(method.max_amount) if method else 50000.0
        if not min_amount <= req.amount <= max_amount:
            raise BadRequestException(f"Test gateway amount must be between INR {min_amount:.2f} and INR {max_amount:.2f}")
        if idempotency_key:
            existing = session.execute(select(PaymentOrder).where(
                PaymentOrder.idempotency_key == idempotency_key
            )).scalars().first()
            if existing:
                expected_channel = method.code if method else "STUB_GATEWAY"
                if existing.user_id != user_id or Decimal(existing.amount) != Decimal(str(req.amount)) or existing.pay_channel != expected_channel:
                    raise BadRequestException("Idempotency key has already been used")
                return CreateScrResponse(orderId=existing.order_id, payUrl=existing.pay_url or "",
                    qrCodeData="", expireTime=int(existing.expire_time.timestamp() * 1000))
        order_id = f"ORD{datetime.utcnow().strftime('%Y%m%d%H%M%S')}{uuid.uuid4().hex[:6].upper()}"
        gateway_reference = f"stub_{uuid.uuid4().hex}"
        expire_time = datetime.utcnow() + timedelta(minutes=15)
        order = PaymentOrder(order_id=order_id, user_id=user_id, amount=req.amount, currency="INR",
            pay_channel=method.code if method else "STUB_GATEWAY",
            payment_method_id=method.id if method else None,
            payment_method_name=method.name if method else "Test Gateway",
            status="PENDING", idempotency_key=idempotency_key,
            gateway_reference=gateway_reference, pay_url=f"stub://gateway/{gateway_reference}",
            qr_code=None, expire_time=expire_time)
        session.add(order)
        if commit: session.commit()
        else: session.flush()
        return CreateScrResponse(orderId=order_id, payUrl=order.pay_url, qrCodeData="",
            expireTime=int(expire_time.timestamp() * 1000))

    @classmethod
    def add_utr(cls, session: Session, user_id: int, req: AddUtrRequest, commit: bool = True) -> Dict[str, Any]:
        cls.expire_stale_deposits(session)
        order = session.execute(select(PaymentOrder).where(PaymentOrder.order_id == req.orderId)).scalars().first()
        if not order:
            raise BadRequestException("Payment order not found")
        if order.user_id != user_id:
            raise BadRequestException("Unauthorized access to this order")

        utr = req.utr.strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{10,30}", utr):
            raise BadRequestException("Invalid bank reference / UTR number")
        if order.status == "EXPIRED":
            raise BadRequestException("This deposit order has expired; create a new deposit")
        if order.status != "PENDING" or order.utr_number:
            raise BadRequestException("This deposit has already been submitted or reviewed")
        if session.execute(select(PaymentOrder.order_id).where(func.upper(PaymentOrder.utr_number) == utr)).first():
            raise BadRequestException("This UTR has already been used")

        session.add(DepositUtrClaim(utr_normalized=utr))
        order.utr_number = utr
        order.utr_submitted_at = datetime.utcnow()
        try:
            if commit: session.commit()
            else: session.flush()
        except IntegrityError:
            session.rollback()
            raise BadRequestException("This UTR has already been used")
        return {
            "orderId": order.order_id,
            "utr": utr,
            "status": order.status,
            "message": "UTR reference submitted successfully. Processing clearance."
        }

    @classmethod
    def settle_deposit(cls, session: Session, order_id: str) -> bool:
        order = session.execute(select(PaymentOrder).where(PaymentOrder.order_id == order_id).with_for_update()).scalars().first()
        if not order or order.status != "PENDING" or not order.utr_number:
            return False
        wallet = session.execute(select(Wallet).where(Wallet.user_id == order.user_id).with_for_update()).scalars().first()
        if not wallet:
            return False

        deposit_amt = Decimal(order.amount)
        order.status = "APPROVED"
        order.confirmed_at = datetime.utcnow()
        from app.repositories.outbox import queue_wallet_status_event
        queue_wallet_status_event(session, user_id=order.user_id, aggregate_id=order.order_id, status=order.status)
        WalletLedgerService.post(session, wallet.id, "deposit_balance", deposit_amt, WalletEntryType.DEPOSIT.value,
            transaction_id=f"deposit-{order.order_id}", reference_type="PAYMENT_ORDER", reference_id=order.order_id,
            idempotency_key=f"deposit-{order.order_id}")
        WalletLedgerService.post(session, wallet.id, "cash_balance", deposit_amt, WalletEntryType.DEPOSIT.value,
            transaction_id=f"deposit-{order.order_id}", reference_type="PAYMENT_ORDER", reference_id=order.order_id,
            idempotency_key=f"deposit-{order.order_id}")
        wallet.total_deposited = Decimal(wallet.total_deposited) + deposit_amt
        wallet.deposit_count += 1
        wallet.wager_requirement = Decimal(wallet.wager_requirement) + deposit_amt
        return True

    @classmethod
    def settle_gateway_deposit(cls, session: Session, order_id: str, gateway_reference: str,
                               amount: Decimal, currency: str) -> bool:
        order = session.execute(select(PaymentOrder).where(PaymentOrder.order_id == order_id).with_for_update()).scalars().first()
        if (not order or order.pay_channel != "STUB_GATEWAY"
                or order.gateway_reference != gateway_reference or Decimal(order.amount) != Decimal(amount)
                or order.currency.upper() != currency.upper()):
            return False
        if order.status == "APPROVED":
            return True
        if order.status != "PENDING":
            return False
        wallet = session.execute(select(Wallet).where(Wallet.user_id == order.user_id).with_for_update()).scalars().first()
        if not wallet:
            return False
        deposit_amt = Decimal(order.amount)
        WalletLedgerService.post(session, wallet.id, "deposit_balance", deposit_amt, WalletEntryType.DEPOSIT.value,
            transaction_id=f"deposit-{order.order_id}", reference_type="PAYMENT_ORDER", reference_id=order.order_id,
            idempotency_key=f"deposit-{order.order_id}")
        WalletLedgerService.post(session, wallet.id, "cash_balance", deposit_amt, WalletEntryType.DEPOSIT.value,
            transaction_id=f"deposit-{order.order_id}", reference_type="PAYMENT_ORDER", reference_id=order.order_id,
            idempotency_key=f"deposit-{order.order_id}")
        order.status = "APPROVED"
        order.confirmed_at = datetime.utcnow()
        from app.repositories.outbox import queue_wallet_status_event
        queue_wallet_status_event(session, user_id=order.user_id, aggregate_id=order.order_id, status=order.status)
        wallet.total_deposited = Decimal(wallet.total_deposited) + deposit_amt
        wallet.deposit_count += 1
        wallet.wager_requirement = Decimal(wallet.wager_requirement) + deposit_amt
        session.commit()
        return True

    @classmethod
    def get_withdrawal_info(cls, session: Session, user_id: int) -> WithdrawalInfoResponse:
        wallet_stmt = select(Wallet).where(Wallet.user_id == user_id)
        wallet = session.execute(wallet_stmt).scalars().first()

        methods_stmt = select(PayoutMethod).where(
            PayoutMethod.user_id == user_id,
            PayoutMethod.is_deleted == False
        )
        methods = session.execute(methods_stmt).scalars().all()
        day_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        daily_used = session.execute(select(func.coalesce(func.sum(WithdrawalOrder.amount), 0)).where(
            WithdrawalOrder.user_id == user_id, WithdrawalOrder.created_at >= day_start,
            WithdrawalOrder.status.not_in(["REJECTED", "CANCELLED", "FAILED"])) ).scalar_one()

        pay_types = [
            PayoutMethodItem(
                id=m.id,
                type=m.type,
                accountHolder=m.account_holder,
                accountNumber=("••••" + (WalletService.decrypt_account(m.account_number) or "")[-4:]) if m.type == "BANK" else None,
                ifsc=m.ifsc_code,
                upiId=m.upi_id,
                bankName=m.bank_name,
                phone=m.phone
            )
            for m in methods
        ]

        return WithdrawalInfoResponse(
            withdrawableBalance=float(wallet.cash_balance + wallet.bonus_balance) if wallet and Decimal(wallet.wager_requirement) <= 0 else 0.0,
            wagerRequirementRemaining=float(wallet.wager_requirement) if wallet else 0.0,
            dailyLimit=100000.0,
            dailyUsed=float(daily_used),
            minWithdrawal=200.0,
            maxWithdrawal=50000.0,
            feePercent=0.0,
            payTypes=pay_types
        )

    @classmethod
    def bind_payout_method(cls, session: Session, user_id: int, req: AddPayoutMethodRequest) -> PayoutMethodItem:
        method = PayoutMethod(
            user_id=user_id,
            type=req.type.upper(),
            account_holder=req.accountHolder.strip(),
            bank_name=req.bankName.strip() if req.bankName else None,
            account_number=cls._encrypt_account(req.accountNumber),
            ifsc_code=req.ifsc,
            upi_id=req.upiId,
            phone=req.phone
        )
        session.add(method)
        session.commit()
        session.refresh(method)

        return PayoutMethodItem(
            id=method.id,
            type=method.type,
            accountHolder=method.account_holder,
            accountNumber=("••••" + (cls.decrypt_account(method.account_number) or "")[-4:]) if method.type == "BANK" else None,
            ifsc=method.ifsc_code,
            upiId=method.upi_id,
            bankName=method.bank_name,
            phone=method.phone
        )

    @classmethod
    def delete_payout_method(cls, session: Session, user_id: int, method_id: int) -> bool:
        stmt = select(PayoutMethod).where(PayoutMethod.id == method_id, PayoutMethod.user_id == user_id)
        method = session.execute(stmt).scalars().first()
        if not method:
            raise BadRequestException("Payout method not found")
        method.is_deleted = True
        session.commit()
        return True

    @classmethod
    def apply_withdrawal(cls, session: Session, user_id: int, req: WithdrawalApplyRequest, idempotency_key: Optional[str] = None, commit: bool = True) -> Dict[str, Any]:
        amount = Decimal(req.amount).quantize(Decimal("0.01"))
        if amount < Decimal("200.00") or amount > Decimal("50000.00"):
            raise BadRequestException("Withdrawal amount must be between ₹200.00 and ₹50,000.00")

        if idempotency_key:
            existing = session.execute(select(WithdrawalOrder).where(WithdrawalOrder.idempotency_key == idempotency_key)).scalars().first()
            if existing:
                if existing.user_id != user_id or Decimal(existing.amount) != amount or existing.payout_method_id != req.payTypeId:
                    raise BadRequestException("Idempotency key has already been used")
                return {"orderId": existing.order_id, "amount": float(existing.amount), "status": existing.status,
                        "paymentMethod": existing.payout_method.type if existing.payout_method else "UNKNOWN",
                        "requestedAt": existing.created_at.isoformat() if existing.created_at else None,
                        "message": "Your withdrawal request has been submitted successfully and is awaiting admin approval.", "created": False}

        m_stmt = select(PayoutMethod).where(PayoutMethod.id == req.payTypeId, PayoutMethod.user_id == user_id, PayoutMethod.is_deleted == False)
        method = session.execute(m_stmt).scalars().first()
        if not method:
            raise BadRequestException("Selected payout destination is invalid or removed")

        wallet_stmt = select(Wallet).where(Wallet.user_id == user_id).with_for_update()
        wallet = session.execute(wallet_stmt).scalars().first()
        if not wallet:
            raise BadRequestException("Wallet not found")

        # Re-check after acquiring the wallet lock so concurrent retries with the
        # same idempotency key cannot reserve twice.
        if idempotency_key:
            existing = session.execute(select(WithdrawalOrder).where(WithdrawalOrder.idempotency_key == idempotency_key)).scalars().first()
            if existing:
                if existing.user_id != user_id or Decimal(existing.amount) != amount or existing.payout_method_id != req.payTypeId:
                    raise BadRequestException("Idempotency key has already been used")
                session.rollback()
                return {"orderId": existing.order_id, "amount": float(existing.amount), "status": existing.status,
                        "message": "Your withdrawal request has been submitted successfully and is awaiting admin approval.", "created": False}

        day_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        daily_used = Decimal(session.execute(select(func.coalesce(func.sum(WithdrawalOrder.amount), 0)).where(
            WithdrawalOrder.user_id == user_id, WithdrawalOrder.created_at >= day_start,
            WithdrawalOrder.status.not_in(["REJECTED", "CANCELLED", "FAILED"])) ).scalar_one())
        if daily_used + amount > Decimal("100000.00"):
            raise BadRequestException("Daily withdrawal limit of ₹100,000.00 exceeded")

        if Decimal(wallet.wager_requirement) > 0:
            raise AppException(
                status=400,
                message=f"Mandatory wagering requirement of ₹{wallet.wager_requirement:.2f} remaining. Please complete gameplay turnover before withdrawal.",
                message_code="ERR_WAGER_REQ_REMAINING"
            )

        available_balance = Decimal(wallet.cash_balance) + Decimal(wallet.bonus_balance)
        if available_balance < amount:
            raise BadRequestException(f"Insufficient wallet balance available for withdrawal (Available: ₹{available_balance:.2f})")

        cash_reserved = min(Decimal(wallet.cash_balance), amount)
        bonus_reserved = amount - cash_reserved
        available_before = available_balance

        order_id = f"WTH{datetime.utcnow().strftime('%Y%m%d%H%M%S')}{uuid.uuid4().hex[:6].upper()}"
        withdrawal_order = WithdrawalOrder(
            order_id=order_id,
            user_id=user_id,
            payout_method_id=method.id,
            amount=amount,
            available_balance=available_before,
            cash_reserved_amount=cash_reserved,
            bonus_reserved_amount=bonus_reserved,
            fee_amount=0.00,
            status="IN_REVIEW",
            idempotency_key=idempotency_key,
        )
        session.add(withdrawal_order)
        session.flush()
        ledger_id = f"withdrawal-{order_id}"
        if cash_reserved:
            WalletLedgerService.post(session, wallet.id, "cash_balance", -cash_reserved, WalletEntryType.WITHDRAW_RESERVE.value,
                transaction_id=ledger_id, reference_type="WITHDRAWAL", reference_id=order_id,
                idempotency_key=f"{ledger_id}-reserve")
        if bonus_reserved:
            WalletLedgerService.post(session, wallet.id, "bonus_balance", -bonus_reserved, WalletEntryType.WITHDRAW_RESERVE.value,
                transaction_id=ledger_id, reference_type="WITHDRAWAL", reference_id=order_id,
                idempotency_key=f"{ledger_id}-reserve")
        WalletLedgerService.post(session, wallet.id, "frozen_withdrawal", amount, WalletEntryType.WITHDRAW_RESERVE.value,
            transaction_id=ledger_id, reference_type="WITHDRAWAL", reference_id=order_id,
            idempotency_key=f"{ledger_id}-reserve")
        session.add(WithdrawalLedger(user_id=user_id, withdrawal_id=order_id, transaction_type="WITHDRAWAL",
            amount=-amount, balance_after=Decimal(wallet.cash_balance) + Decimal(wallet.bonus_balance), description="Withdrawal funds reserved for admin review"))
        if commit: session.commit()
        else: session.flush()

        return {
            "orderId": order_id,
            "amount": amount,
            "paymentMethod": method.type,
            "requestedAt": withdrawal_order.created_at.isoformat() if withdrawal_order.created_at else datetime.utcnow().isoformat(),
            "status": "IN_REVIEW",
            "message": "Your withdrawal request has been submitted successfully and is awaiting admin approval.", "created": True
        }

    @classmethod
    def speedup_withdrawal(cls, session: Session, user_id: int, order_id: str) -> Dict[str, Any]:
        stmt = select(WithdrawalOrder).where(WithdrawalOrder.order_id == order_id, WithdrawalOrder.user_id == user_id)
        order = session.execute(stmt).scalars().first()
        if not order:
            raise BadRequestException("Withdrawal order not found")
        order.speedup_requested = True
        session.commit()
        return {"orderId": order_id, "status": order.status, "speedup": True, "message": "Withdrawal priority expedited"}

    @classmethod
    def cancel_withdrawal(cls, session: Session, user_id: int, order_id: str, commit: bool = True) -> Dict[str, Any]:
        order_stmt = select(WithdrawalOrder).where(
            WithdrawalOrder.order_id == order_id,
            WithdrawalOrder.user_id == user_id
        ).with_for_update()
        order = session.execute(order_stmt).scalars().first()
        if not order:
            raise BadRequestException("Withdrawal order not found")
        if order.status != "IN_REVIEW":
            raise BadRequestException("Only pending unapproved withdrawals can be cancelled")

        wallet_stmt = select(Wallet).where(Wallet.user_id == user_id).with_for_update()
        wallet = session.execute(wallet_stmt).scalars().first()

        amount = Decimal(order.amount)
        cash_refund = Decimal(order.cash_reserved_amount if order.cash_reserved_amount is not None else order.amount)
        bonus_refund = Decimal(order.bonus_reserved_amount or 0)
        ledger_id = f"withdrawal-{order_id}-cancel"
        if cash_refund:
            WalletLedgerService.post(session, wallet.id, "cash_balance", cash_refund, WalletEntryType.WITHDRAW_RELEASE.value,
                transaction_id=ledger_id, reference_type="WITHDRAWAL", reference_id=order_id,
                idempotency_key=f"{ledger_id}-release")
        if bonus_refund:
            WalletLedgerService.post(session, wallet.id, "bonus_balance", bonus_refund, WalletEntryType.WITHDRAW_RELEASE.value,
                transaction_id=ledger_id, reference_type="WITHDRAWAL", reference_id=order_id,
                idempotency_key=f"{ledger_id}-release")
        WalletLedgerService.post(session, wallet.id, "frozen_withdrawal", -amount, WalletEntryType.WITHDRAW_RELEASE.value,
            transaction_id=ledger_id, reference_type="WITHDRAWAL", reference_id=order_id,
            idempotency_key=f"{ledger_id}-release")
        order.status = "CANCELLED"
        session.add(WithdrawalLedger(user_id=user_id, withdrawal_id=order_id, transaction_type="REFUND",
            amount=amount, balance_after=Decimal(wallet.cash_balance) + Decimal(wallet.bonus_balance), description="User cancelled pending withdrawal; reserved funds returned"))
        if commit: session.commit()
        else: session.flush()

        return {"orderId": order_id, "status": "CANCELLED", "message": "Withdrawal cancelled and funds restored to active balance"}

    @classmethod
    def get_vault_info(cls, session: Session, user_id: int) -> Dict[str, Any]:
        stmt = select(Wallet).where(Wallet.user_id == user_id)
        wallet = session.execute(stmt).scalars().first()
        if not wallet:
            raise BadRequestException("Wallet not found")

        vault_bal = float(wallet.gullak_balance)
        daily_est = round(vault_bal * 0.001, 2)  # 0.1% daily interest

        return {
            "vaultBalance": vault_bal,
            "cashBalance": float(wallet.cash_balance),
            "interestRate": "0.10% Daily (36.5% APR)",
            "dailyInterestEst": daily_est,
            "settlementTime": "00:00 Daily"
        }

    @classmethod
    def transfer_to_vault(cls, session: Session, user_id: int, amount: Decimal,
                          idempotency_key: str | None = None) -> Dict[str, Any]:
        return cls._move_vault(session, user_id, money(amount), idempotency_key, deposit=True)

    @classmethod
    def transfer_from_vault(cls, session: Session, user_id: int, amount: Decimal,
                            idempotency_key: str | None = None) -> Dict[str, Any]:
        return cls._move_vault(session, user_id, money(amount), idempotency_key, deposit=False)

    @classmethod
    def claim_gullak(cls, session: Session, user_id: int, idempotency_key: str | None = None):
        return cls._move_vault(session, user_id, None, idempotency_key, deposit=False)

    @staticmethod
    def _move_vault(session: Session, user_id: int, amount: Decimal | None,
                    key: str | None, *, deposit: bool) -> Dict[str, Any]:
        path = "/api/pay/vault/transfer-in" if deposit else "/api/pay/vault/transfer-out"
        if amount is None:
            path = "/api/account/get/gullak"

        def transfer(reference: str):
            wallet = WalletLedgerService.lock_for_user(session, user_id)
            value = wallet.gullak_balance if amount is None else amount
            if value == 0:
                return {"claimed": 0.0}
            source, target = ("cash_balance", "gullak_balance") if deposit else ("gullak_balance", "cash_balance")
            if getattr(wallet, source) < value:
                raise BadRequestException("Insufficient cash balance to transfer to Safe Vault"
                                          if deposit else "Insufficient funds in Safe Vault")
            entry = WalletEntryType.GULLAK_DEPOSIT if deposit else WalletEntryType.GULLAK_RELEASE
            movement = (value, entry, f"vault:{reference}", "GULLAK_TRANSFER", reference)
            WalletLedgerService.debit(session, wallet.id, source, *movement)
            WalletLedgerService.credit(session, wallet.id, target, *movement)
            if amount is None:
                return {"claimed": float(value)}
            return {
                "vaultBalance": float(wallet.gullak_balance),
                "cashBalance": float(wallet.cash_balance),
                "transferred": float(value),
                "message": (f"Successfully deposited ₹{value:.2f} into Total Savings Vault!" if deposit
                            else f"Successfully transferred ₹{value:.2f} from Safe Vault back to active balance!")
            }

        return execute_wallet_command(session, user_id, path, key, {"amount": amount}, transfer)
