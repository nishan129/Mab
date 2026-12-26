from datetime import datetime
from typing import List, Dict, Any, Optional
import secrets
from uuid import UUID
from sqlalchemy.orm import Session, selectinload
from sqlalchemy import select, func, or_, text, update, delete
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from decimal import Decimal

from app.models.user import User, UserCredential
from app.models.auth_state import AdminAuthenticator, RefreshToken
from app.core.dependencies import ADMIN_ROLES, ROLE_CHANGE_LOCK
from app.models.wallet import Wallet, WalletTransaction, WalletEntryType
from app.models.payment import PaymentOrder, PaymentMethod, WithdrawalOrder, WithdrawalLedger, PayoutMethod
from app.models.betting import Bet
from app.models.compliance import AuditLog
from app.models.inventory import MailMessage
from app.schemas.admin import AdminPaymentMethodRequest, AdminUserUpdate, SystemStatsResponse
from app.services.wallet_service import WalletService
from app.services.wallet_ledger_service import WalletLedgerService
from app.core.exceptions import BadRequestException
from app.config import settings


class AdminService:
    @classmethod
    def log_action(
        cls,
        session: Session,
        admin_id: Optional[int],
        action: str,
        target_type: str,
        target_id: str,
        details: Optional[str] = None,
        ip_address: Optional[str] = None
    ):
        log = AuditLog(
            admin_id=admin_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=details,
            ip_address=ip_address or session.info.get("admin_ip")
        )
        session.add(log)
        session.flush()

    @staticmethod
    def _payment_method_data(method: PaymentMethod) -> Dict[str, Any]:
        return {
            "id": method.id, "code": method.code, "name": method.name, "type": method.type,
            "logoUrl": method.logo_url, "qrCodeUrl": method.qr_code_url,
            "instructions": method.instructions, "upiId": method.upi_id,
            "accountHolder": method.account_holder, "bankName": method.bank_name,
            "accountNumber": WalletService.decrypt_account(method.account_number) if method.account_number else None,
            "ifscCode": method.ifsc_code, "gatewayCode": method.gateway_code,
            "minAmount": float(method.min_amount), "maxAmount": float(method.max_amount),
            "isActive": method.is_active, "createdAt": method.created_at.isoformat() if method.created_at else None,
            "updatedAt": method.updated_at.isoformat() if method.updated_at else None,
        }

    @classmethod
    def list_payment_methods(cls, session: Session) -> List[Dict[str, Any]]:
        methods = session.execute(select(PaymentMethod).order_by(PaymentMethod.created_at.desc(), PaymentMethod.id.desc())).scalars().all()
        return [cls._payment_method_data(method) for method in methods]

    @staticmethod
    def _validate_gateway(request: AdminPaymentMethodRequest) -> None:
        if request.type == "GATEWAY":
            if request.gatewayCode != "STUB_GATEWAY":
                raise BadRequestException("Only the existing stub gateway adapter is supported")
            if not settings.PAYMENT_STUB_ENABLED:
                raise BadRequestException("Enable the existing stub gateway before configuring it")
            if request.minAmount < Decimal("100") or request.maxAmount > Decimal("50000"):
                raise BadRequestException("The configured stub gateway supports deposits from INR 100 to INR 50000")

    @classmethod
    def create_payment_method(cls, session: Session, admin_id: int, request: AdminPaymentMethodRequest) -> Dict[str, Any]:
        cls._validate_gateway(request)
        method = PaymentMethod(
            code=f"PM{secrets.token_hex(24).upper()}", name=request.name.strip(), type=request.type,
            logo_url=request.logoUrl, qr_code_url=request.qrCodeUrl, instructions=request.instructions,
            upi_id=request.upiId, account_holder=request.accountHolder, bank_name=request.bankName,
            account_number=WalletService._encrypt_account(request.accountNumber) if request.accountNumber else None,
            ifsc_code=request.ifscCode.upper() if request.ifscCode else None, gateway_code=request.gatewayCode,
            min_amount=request.minAmount, max_amount=request.maxAmount, is_active=request.isActive,
        )
        session.add(method)
        session.flush()
        cls.log_action(session, admin_id, "PAYMENT_METHOD_CREATED", "PAYMENT_METHOD", str(method.id),
                       f"Created {method.type} payment method {method.name}")
        session.commit()
        return cls._payment_method_data(method)

    @classmethod
    def update_payment_method(cls, session: Session, admin_id: int, method_id: int,
                              request: AdminPaymentMethodRequest) -> Dict[str, Any]:
        cls._validate_gateway(request)
        method = session.execute(select(PaymentMethod).where(PaymentMethod.id == method_id).with_for_update()).scalars().first()
        if not method:
            raise BadRequestException("Payment method not found")
        method.name, method.type = request.name.strip(), request.type
        method.logo_url, method.qr_code_url = request.logoUrl, request.qrCodeUrl
        method.instructions, method.upi_id = request.instructions, request.upiId
        method.account_holder, method.bank_name = request.accountHolder, request.bankName
        if request.accountNumber:
            method.account_number = WalletService._encrypt_account(request.accountNumber)
        elif request.type != "BANK":
            method.account_number = None
        method.ifsc_code = request.ifscCode.upper() if request.ifscCode else None
        method.gateway_code = request.gatewayCode
        method.min_amount, method.max_amount, method.is_active = request.minAmount, request.maxAmount, request.isActive
        method.updated_at = datetime.utcnow()
        cls.log_action(session, admin_id, "PAYMENT_METHOD_UPDATED", "PAYMENT_METHOD", str(method.id),
                       f"Updated {method.type} payment method {method.name}")
        session.commit()
        return cls._payment_method_data(method)

    @classmethod
    def set_payment_method_status(cls, session: Session, admin_id: int, method_id: int,
                                  is_active: bool) -> Dict[str, Any]:
        method = session.execute(select(PaymentMethod).where(PaymentMethod.id == method_id).with_for_update()).scalars().first()
        if not method:
            raise BadRequestException("Payment method not found")
        if is_active and method.type == "GATEWAY" and (
            method.gateway_code != "STUB_GATEWAY" or not settings.PAYMENT_STUB_ENABLED
        ):
            raise BadRequestException("The configured payment gateway is not enabled")
        method.is_active = is_active
        method.updated_at = datetime.utcnow()
        cls.log_action(session, admin_id, "PAYMENT_METHOD_ENABLED" if is_active else "PAYMENT_METHOD_DISABLED",
                       "PAYMENT_METHOD", str(method.id), f"Changed active status for {method.name}")
        session.commit()
        return cls._payment_method_data(method)

    @classmethod
    def delete_payment_method(cls, session: Session, admin_id: int, method_id: int) -> Dict[str, Any]:
        method = session.execute(select(PaymentMethod).where(PaymentMethod.id == method_id).with_for_update()).scalars().first()
        if not method:
            raise BadRequestException("Payment method not found")
        details = f"Deleted {method.type} payment method {method.name}"
        method_id_value = method.id
        session.delete(method)
        cls.log_action(session, admin_id, "PAYMENT_METHOD_DELETED", "PAYMENT_METHOD", str(method_id_value), details)
        session.commit()
        return {"id": method_id_value, "deleted": True}

    @classmethod
    def list_users(cls, session: Session, page: int = 1, page_size: int = 20, search: Optional[str] = None, status: Optional[str] = None) -> Dict[str, Any]:
        offset = (page - 1) * page_size
        filters = []
        if search:
            term = search.strip()
            if term:
                clauses = [User.mobile.ilike(f"%{term}%"), User.nickname.ilike(f"%{term}%")]
                if term.isdigit():
                    clauses.append(User.id == int(term))
                else:
                    try:
                        clauses.append(User.user_id == UUID(term))
                    except ValueError:
                        pass
                filters.append(or_(*clauses))
        if status and status.upper() in {"ACTIVE", "RESTRICTED", "BANNED"}:
            filters.append(User.status == status.upper())
        stmt = (
            select(User)
            .options(selectinload(User.wallet), selectinload(User.vip_progress))
            .where(*filters)
            .order_by(User.id.desc())
            .offset(offset)
            .limit(page_size)
        )
        users = session.execute(stmt).scalars().all()
        total_stmt = select(func.count(User.id)).where(*filters)
        total_count = session.execute(total_stmt).scalar() or 0

        user_list = [
            {
                "id": u.id,
                "userId": u.id,
                "user_id": str(u.user_id),
                "mobile": u.mobile,
                "email": u.email,
                "nickname": u.nickname,
                "nickName": u.nickname,
                "status": u.status,
                "role": u.role,
                "channel": u.channel,
                "balance": float(u.wallet.cash_balance + u.wallet.bonus_balance) if u.wallet else 0.0,
                "cash": float(u.wallet.cash_balance) if u.wallet else 0.0,
                "bonus": float(u.wallet.bonus_balance) if u.wallet else 0.0,
                "wallet": {
                    "cashBalance": float(u.wallet.cash_balance),
                    "bonusBalance": float(u.wallet.bonus_balance),
                    "totalDeposited": float(u.wallet.total_deposited),
                    "totalWithdrawn": float(u.wallet.total_withdrawn),
                    "wageringRequirement": float(u.wallet.wager_requirement),
                } if u.wallet else {"cashBalance": 0, "bonusBalance": 0, "totalDeposited": 0, "totalWithdrawn": 0, "wageringRequirement": 0},
                "vipLevel": u.vip_progress.current_level if u.vip_progress else 1,
                "createdAt": u.created_at.strftime("%Y-%m-%d %H:%M:%S") if u.created_at else None
            }
            for u in users
        ]
        return {"users": user_list, "totalCount": total_count, "page": page, "pageSize": page_size}

    @classmethod
    def get_user_detail(cls, session: Session, user_id: int | UUID) -> Dict[str, Any]:
        identifier = User.user_id if isinstance(user_id, UUID) else User.id
        user = session.execute(select(User).options(selectinload(User.wallet), selectinload(User.vip_progress)).where(identifier == user_id)).scalars().first()
        if not user:
            raise BadRequestException("User not found")
        wallet = user.wallet
        transactions = cls.list_transactions(session, user_id=user.id, page=1, page_size=25)["transactions"]
        return {
            "userId": user.id, "user_id": str(user.user_id), "mobile": user.mobile, "email": user.email, "nickname": user.nickname,
            "role": user.role, "status": user.status, "channel": user.channel,
            "createdAt": user.created_at.isoformat() if user.created_at else None,
            "wallet": {"cashBalance": float(wallet.cash_balance), "bonusBalance": float(wallet.bonus_balance),
                       "depositBalance": float(wallet.deposit_balance), "withdrawableBalance": float(wallet.withdrawable_balance),
                       "frozenWithdrawal": float(wallet.frozen_withdrawal), "totalDeposited": float(wallet.total_deposited),
                       "totalWithdrawn": float(wallet.total_withdrawn), "wagerRequirement": float(wallet.wager_requirement)} if wallet else None,
            "transactions": transactions,
        }

    @classmethod
    def update_user(cls, session: Session, admin_id: int, req: AdminUserUpdate) -> Dict[str, Any]:
        session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": ROLE_CHANGE_LOCK})
        actor = session.get(User, admin_id, populate_existing=True)
        if not actor or actor.role not in ADMIN_ROLES or actor.status != "ACTIVE":
            raise HTTPException(403, "Administrative permissions required")
        if req.role is not None and actor.role != "SUPER_ADMIN":
            raise HTTPException(403, "Only a Super Admin can change roles")
        stmt = select(User).where(User.id == req.userId).with_for_update()
        user = session.execute(stmt).scalars().first()
        if not user:
            raise BadRequestException("User not found")
        if req.role and user.id == admin_id and req.role != user.role:
            raise BadRequestException("You cannot change your own administrator role")
        if req.role in ADMIN_ROLES and req.role != user.role:
            password_credential = session.scalar(select(UserCredential.id).where(
                UserCredential.user_id == user.id, UserCredential.identity_type == "PHONE_PASSWORD",
                UserCredential.credential_hash.is_not(None),
            ).limit(1))
            if user.is_guest or password_credential is None:
                raise BadRequestException("An operator must have an account password")
        if user.role in ADMIN_ROLES and actor.role != "SUPER_ADMIN":
            raise HTTPException(403, "Only a Super Admin can manage privileged accounts")
        if (user.role == "SUPER_ADMIN" and user.status == "ACTIVE"
                and ((req.role and req.role != user.role) or (req.status and req.status != "ACTIVE"))):
            other = session.scalar(select(User.id).where(
                User.id != user.id, User.role == "SUPER_ADMIN", User.status == "ACTIVE",
            ).limit(1))
            if other is None:
                raise BadRequestException("The last active Super Admin must remain active")
        if user.id == admin_id and req.status and req.status.upper() != user.status:
            raise BadRequestException("You cannot change your own administrator account status")

        old_status = user.status
        old_role = user.role
        if req.status:
            user.status = req.status.upper()
        if req.role:
            user.role = req.role
        if user.role != old_role or user.status != old_status:
            session.execute(update(RefreshToken).where(
                RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None),
            ).values(revoked_at=datetime.utcnow()))
        if old_role in ADMIN_ROLES and user.role not in ADMIN_ROLES:
            session.execute(delete(AdminAuthenticator).where(AdminAuthenticator.user_id == user.id))

        cls.log_action(
            session=session,
            admin_id=admin_id,
            action="UPDATE_USER_ROLE" if old_role != user.role else "UPDATE_USER_STATUS",
            target_type="USER",
            target_id=str(user.id),
            details=f"Role changed from {old_role} to {user.role}; status changed from {old_status} to {user.status}. Notes: {req.notes or 'None'}"
        )
        session.commit()
        return {"userId": user.id, "status": user.status, "role": user.role}

    @classmethod
    def list_pending_deposits(cls, session: Session) -> List[Dict[str, Any]]:
        WalletService.expire_stale_deposits(session)
        stmt = (
            select(PaymentOrder)
            .options(selectinload(PaymentOrder.user))
            .where(PaymentOrder.status == "PENDING", PaymentOrder.utr_number.is_not(None))
            .order_by(PaymentOrder.created_at.desc())
        )
        orders = session.execute(stmt).scalars().all()
        return [
            {
                "orderId": o.order_id,
                "userId": o.user_id,
                "userPhone": o.user.mobile if o.user else None,
                "amount": float(o.amount),
                "payChannel": o.payment_method_name or o.pay_channel,
                "utrNumber": o.utr_number,
                "status": o.status,
                "createdAt": (o.utr_submitted_at or o.created_at).strftime("%Y-%m-%d %H:%M:%S") if (o.utr_submitted_at or o.created_at) else ""
            }
            for o in orders
        ]

    @classmethod
    def list_deposits(cls, session: Session, status: Optional[str] = None, page: int = 1, page_size: int = 50) -> Dict[str, Any]:
        WalletService.expire_stale_deposits(session)
        stmt = select(PaymentOrder).options(selectinload(PaymentOrder.user)).order_by(
            PaymentOrder.utr_number.is_(None), PaymentOrder.created_at.desc())
        count_stmt = select(func.count(PaymentOrder.order_id))
        if status and status.upper() != "ALL":
            stmt = stmt.where(PaymentOrder.status == status.upper())
            count_stmt = count_stmt.where(PaymentOrder.status == status.upper())
        total = session.execute(count_stmt).scalar() or 0
        orders = session.execute(stmt.offset((page - 1) * page_size).limit(page_size)).scalars().all()
        rows = [{"orderId": o.order_id, "userId": o.user_id, "username": o.user.nickname if o.user else None,
                 "userPhone": o.user.mobile if o.user else None, "amount": float(o.amount), "currency": o.currency, "payChannel": o.payment_method_name or o.pay_channel,
                 "utrNumber": o.utr_number, "status": o.status, "createdAt": o.created_at.isoformat() if o.created_at else None,
                 "utrSubmittedAt": o.utr_submitted_at.isoformat() if o.utr_submitted_at else None,
                 "gatewayReference": o.gateway_reference, "qrCode": o.qr_code,
                 "expireTime": o.expire_time.isoformat() if o.expire_time else None,
                 "confirmedAt": o.confirmed_at.isoformat() if o.confirmed_at else None,
                 "reviewRemark": o.review_remark} for o in orders]
        return {"deposits": rows, "totalCount": total, "page": page, "pageSize": page_size}

    @classmethod
    def list_transactions(cls, session: Session, user_id: Optional[int] = None, page: int = 1, page_size: int = 50) -> Dict[str, Any]:
        offset = (page - 1) * page_size
        result: List[Dict[str, Any]] = []
        ledger_stmt = select(WalletTransaction).options(selectinload(WalletTransaction.user)).order_by(WalletTransaction.created_at.desc())
        if user_id:
            ledger_stmt = ledger_stmt.where(WalletTransaction.user_id == user_id)
        for row in session.execute(ledger_stmt.limit(500)).scalars():
            result.append({"id": f"adjustment-{row.id}", "userId": row.user_id, "username": row.user.nickname if row.user else None,
                           "type": row.transaction_type, "amount": float(row.amount), "status": "COMPLETED", "reference": row.reason,
                           "createdAt": row.created_at.isoformat(), "balanceAfter": float(row.balance_after)})
        withdrawal_ledger_stmt = select(WithdrawalLedger).options(selectinload(WithdrawalLedger.user)).where(WithdrawalLedger.transaction_type == "WITHDRAWAL_REFUND").order_by(WithdrawalLedger.created_at.desc())
        if user_id:
            withdrawal_ledger_stmt = withdrawal_ledger_stmt.where(WithdrawalLedger.user_id == user_id)
        for row in session.execute(withdrawal_ledger_stmt.limit(500)).scalars():
            result.append({"id": f"withdrawal-ledger-{row.id}", "userId": row.user_id, "username": row.user.nickname if row.user else None,
                           "type": row.transaction_type, "amount": float(row.amount), "status": "COMPLETED", "reference": row.description,
                           "createdAt": row.created_at.isoformat(), "balanceAfter": float(row.balance_after)})
        deposits_stmt = select(PaymentOrder).options(selectinload(PaymentOrder.user)).where(PaymentOrder.status.in_(["APPROVED", "SUCCESS"]))
        if user_id:
            deposits_stmt = deposits_stmt.where(PaymentOrder.user_id == user_id)
        for row in session.execute(deposits_stmt.order_by(PaymentOrder.created_at.desc()).limit(500)).scalars():
            result.append({"id": f"deposit-{row.order_id}", "userId": row.user_id, "username": row.user.nickname if row.user else None,
                           "type": "DEPOSIT", "amount": float(row.amount), "status": row.status, "reference": row.utr_number or row.order_id,
                           "createdAt": (row.confirmed_at or row.utr_submitted_at or row.created_at).isoformat()})
        withdrawals_stmt = select(WithdrawalOrder).options(selectinload(WithdrawalOrder.user)).where(WithdrawalOrder.status.in_(["SUCCESS", "PAID", "APPROVED", "REJECTED", "IN_REVIEW", "PROCESSING"]))
        if user_id:
            withdrawals_stmt = withdrawals_stmt.where(WithdrawalOrder.user_id == user_id)
        for row in session.execute(withdrawals_stmt.order_by(WithdrawalOrder.created_at.desc()).limit(500)).scalars():
            result.append({"id": f"withdrawal-{row.order_id}", "userId": row.user_id, "username": row.user.nickname if row.user else None,
                           "type": "WITHDRAWAL", "amount": -float(row.amount), "status": row.status,
                           "reference": row.order_id, "createdAt": (row.settled_at or row.created_at).isoformat()})
        bets_stmt = select(Bet).options(selectinload(Bet.user)).where(Bet.status.in_(["SETTLED", "CANCELLED"]))
        if user_id:
            bets_stmt = bets_stmt.where(Bet.user_id == user_id)
        for row in session.execute(bets_stmt.order_by(Bet.placed_at.desc()).limit(500)).scalars():
            result.append({"id": f"bet-{row.id}", "userId": row.user_id, "username": row.user.nickname if row.user else None,
                           "type": "GAME_BET", "amount": float(row.win_amount) - float(row.bet_amount) + float(row.refund_amount),
                           "status": row.status, "reference": row.game_name, "createdAt": (row.settled_at or row.placed_at).isoformat()})
        result.sort(key=lambda item: item.get("createdAt") or "", reverse=True)
        total = len(result)
        return {"transactions": result[offset:offset + page_size], "totalCount": total, "page": page, "pageSize": page_size}

    @classmethod
    def _record_wallet_transaction(cls, session: Session, user_id: int, admin_id: int, amount: Decimal, transaction_type: str, reason: str) -> WalletTransaction:
        wallet = session.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().first()
        row = WalletTransaction(user_id=user_id, admin_id=admin_id, amount=amount, balance_after=Decimal(wallet.cash_balance), transaction_type=transaction_type, reason=reason)
        session.add(row)
        session.flush()
        return row

    @classmethod
    def adjust_wallet(cls, session: Session, admin_id: int, user_id: int, amount: Decimal, reason: str, request_key: str) -> Dict[str, Any]:
        if admin_id == user_id:
            raise HTTPException(403, "Administrators cannot adjust their own wallet")
        wallet = WalletLedgerService.lock_for_user(session, user_id)
        prior = session.execute(select(WalletTransaction).where(WalletTransaction.request_key == request_key)).scalars().first()
        if prior:
            if prior.user_id != user_id or Decimal(prior.amount) != amount or prior.reason != reason.strip() or prior.admin_id != admin_id:
                raise BadRequestException("Adjustment request key was already used for a different request")
            session.commit()
            return {"userId": user_id, "cashBalance": float(prior.balance_after), "adjustment": float(prior.amount), "duplicate": True}
        if Decimal(wallet.cash_balance) + amount < 0:
            raise BadRequestException("Adjustment would make the cash wallet negative")
        movement = WalletLedgerService.post(session, wallet.id, "cash_balance", amount,
            WalletEntryType.ADMIN_ADJUST, f"adj:{request_key}", "ADMIN_ADJUSTMENT", request_key, f"adj:{request_key}")
        new_balance = movement.balance_after
        ledger = cls._record_wallet_transaction(session, user_id, admin_id, amount, "ADMIN_CREDIT" if amount > 0 else "ADMIN_DEBIT", reason.strip())
        ledger.request_key = request_key
        cls.log_action(session, admin_id, "WALLET_ADJUSTMENT", "USER", str(user_id), f"Cash balance adjusted by {amount:+.2f}; reason: {reason.strip()}")
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            prior = session.execute(select(WalletTransaction).where(WalletTransaction.request_key == request_key)).scalars().first()
            if prior and prior.user_id == user_id and Decimal(prior.amount) == amount and prior.reason == reason.strip() and prior.admin_id == admin_id:
                return {"userId": user_id, "cashBalance": float(prior.balance_after), "adjustment": float(prior.amount), "duplicate": True}
            raise BadRequestException("Adjustment request was already processed")
        return {"userId": user_id, "cashBalance": float(new_balance), "adjustment": float(amount)}

    @classmethod
    def verify_deposit_utr(
        cls,
        session: Session,
        admin_id: int,
        order_id: str,
        approved: bool,
        rejection_reason: Optional[str] = None,
        verified_utr: Optional[str] = None,
        verified_amount: Optional[Decimal] = None,
    ) -> Dict[str, Any]:
        stmt = select(PaymentOrder).where(PaymentOrder.order_id == order_id).with_for_update()
        order = session.execute(stmt).scalars().first()
        if not order:
            raise BadRequestException("Payment order not found")
        if order.user_id == admin_id:
            raise HTTPException(403, "Administrators cannot review their own payments")
        if order.status != "PENDING":
            raise BadRequestException("Only pending deposits can be reviewed")

        if approved:
            if not order.utr_number:
                raise BadRequestException("A submitted UTR is required before approval")
            if not verified_utr or verified_utr.strip().upper() != order.utr_number.strip().upper():
                raise BadRequestException("Confirm the submitted UTR against the payment proof before approval")
            if verified_amount is None or verified_amount != Decimal(order.amount):
                raise BadRequestException("Verified payment amount must exactly match the deposit order amount")
            settled = WalletService.settle_deposit(session, order_id)
            if not settled:
                raise BadRequestException("Failed to settle deposit order")
            cls.log_action(
                session=session,
                admin_id=admin_id,
                action="APPROVE_DEPOSIT_UTR",
                target_type="PAYMENT_ORDER",
                target_id=order_id,
                details=f"Approved deposit of ₹{order.amount} for UTR/transaction ID {order.utr_number}; verified amount ₹{verified_amount}"
            )
            session.add(MailMessage(user_id=order.user_id, title="Deposit approved", content=f"Your deposit of ₹{order.amount} has been approved and added to your wallet."))
            cls._record_wallet_transaction(session, order.user_id, admin_id, Decimal(order.amount), "DEPOSIT_APPROVAL", f"Approved deposit {order_id}; UTR {order.utr_number}")
            credited_wallet = session.execute(select(Wallet).where(Wallet.user_id == order.user_id)).scalars().first()
            if not credited_wallet:
                raise BadRequestException("Wallet missing after deposit settlement")
            balance_update = {
                "cash": float(credited_wallet.cash_balance), "deposit": float(credited_wallet.deposit_balance),
                "bonus": float(credited_wallet.bonus_balance), "wagerReq": float(credited_wallet.wager_requirement),
                "balance": float(credited_wallet.cash_balance + credited_wallet.bonus_balance),
            }
            session.commit()
            return {"orderId": order_id, "userId": order.user_id, "status": "APPROVED", "amount": float(order.amount),
                    "utrNumber": order.utr_number, "transactionId": order.utr_number, "approvedAt": order.confirmed_at.isoformat(),
                    "wallet": balance_update, "message": "Deposit approved and credited to wallet"}
        else:
            if not rejection_reason or len(rejection_reason.strip()) < 5:
                raise BadRequestException("A rejection remark of at least five characters is required")
            order.status = "REJECTED"
            from app.repositories.outbox import queue_wallet_status_event
            queue_wallet_status_event(session, user_id=order.user_id, aggregate_id=order.order_id, status=order.status)
            order.review_remark = rejection_reason.strip()
            cls.log_action(
                session=session,
                admin_id=admin_id,
                action="REJECT_DEPOSIT_UTR",
                target_type="PAYMENT_ORDER",
                target_id=order_id,
                details=f"Rejected deposit: {rejection_reason.strip()}"
            )
            session.add(MailMessage(user_id=order.user_id, title="Deposit not approved", content=f"Your deposit of ₹{order.amount} was not approved. Remark: {rejection_reason.strip()}"))
            session.commit()
            return {"orderId": order_id, "userId": order.user_id, "status": "REJECTED", "message": "Deposit rejected", "remark": rejection_reason.strip()}

    @classmethod
    def list_pending_withdrawals(cls, session: Session) -> List[Dict[str, Any]]:
        stmt = (
            select(WithdrawalOrder)
            .options(selectinload(WithdrawalOrder.payout_method), selectinload(WithdrawalOrder.user))
            .where(WithdrawalOrder.status.in_(["IN_REVIEW", "APPROVED", "PROCESSING", "SUCCESS", "PAID", "REJECTED"]))
            .order_by(WithdrawalOrder.speedup_requested.desc(), WithdrawalOrder.created_at.asc())
        )
        orders = session.execute(stmt).scalars().all()
        return [
            {
                "orderId": o.order_id,
                "userId": o.user_id,
                "username": o.user.nickname if o.user else None,
                "userPhone": o.user.mobile if o.user else None,
                "amount": float(o.amount),
                "speedupRequested": o.speedup_requested,
                "status": o.status,
                "rejectionReason": o.rejection_reason,
                "reviewedAt": o.reviewed_at.isoformat() if o.reviewed_at else None,
                "paidAt": o.paid_at.isoformat() if o.paid_at else None,
                "payoutDestination": {
                    "type": o.payout_method.type,
                    "holder": o.payout_method.account_holder,
                    "accountNumber": ("••••" + (WalletService.decrypt_account(o.payout_method.account_number) or "")[-4:]) if o.payout_method.type == "BANK" else None,
                    "ifsc": o.payout_method.ifsc_code,
                    "upiId": cls._mask_upi(o.payout_method.upi_id),
                    "bankName": o.payout_method.bank_name,
                } if o.payout_method else None,
                "createdAt": o.created_at.strftime("%Y-%m-%d %H:%M:%S")
            }
            for o in orders
        ]

    @classmethod
    def review_withdrawal(
        cls,
        session: Session,
        admin_id: int,
        order_id: str,
        action: str,
        rejection_reason: Optional[str] = None
    ) -> Dict[str, Any]:
        stmt = select(WithdrawalOrder).where(WithdrawalOrder.order_id == order_id).with_for_update()
        order = session.execute(stmt).scalars().first()
        if not order:
            raise BadRequestException("Withdrawal order not found")
        if order.user_id == admin_id:
            raise HTTPException(403, "Administrators cannot review their own payments")
        if order.status != "IN_REVIEW":
            raise BadRequestException("Withdrawal is not in review")

        wallet_stmt = select(Wallet).where(Wallet.user_id == order.user_id).with_for_update()
        wallet = session.execute(wallet_stmt).scalars().first()
        if not wallet:
            raise BadRequestException("User wallet not found")

        amount = Decimal(order.amount)
        if action.upper() == "APPROVE":
            order.status = "APPROVED"
            from app.repositories.outbox import queue_wallet_status_event
            queue_wallet_status_event(session, user_id=order.user_id, aggregate_id=order.order_id, status=order.status)
            order.reviewed_at = datetime.utcnow()
            order.reviewed_by = admin_id
            cls.log_action(
                session=session,
                admin_id=admin_id,
                action="APPROVE_WITHDRAWAL",
                target_type="WITHDRAWAL_ORDER",
                target_id=order_id,
                details=f"Approved withdrawal request for ₹{amount:.2f}; transfer not yet verified"
            )
        elif action.upper() == "REJECT":
            order.status = "REJECTED"
            from app.repositories.outbox import queue_wallet_status_event
            queue_wallet_status_event(session, user_id=order.user_id, aggregate_id=order.order_id, status=order.status)
            if not rejection_reason or len(rejection_reason.strip()) < 5:
                raise BadRequestException("A rejection reason of at least five characters is required")
            order.rejection_reason = rejection_reason.strip()
            order.reviewed_by = admin_id
            order.reviewed_at = datetime.utcnow()
            cash_refund = Decimal(order.cash_reserved_amount if order.cash_reserved_amount is not None else order.amount)
            bonus_refund = Decimal(order.bonus_reserved_amount or 0)
            ledger_id = f"withdrawal-{order_id}-reject"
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
            session.refresh(wallet)
            session.add(WithdrawalLedger(user_id=order.user_id, withdrawal_id=order_id, transaction_type="WITHDRAWAL_REFUND",
                amount=amount, balance_after=Decimal(wallet.cash_balance) + Decimal(wallet.bonus_balance), description=f"Withdrawal refunded: {order.rejection_reason}"))
            cls.log_action(
                session=session,
                admin_id=admin_id,
                action="REJECT_WITHDRAWAL",
                target_type="WITHDRAWAL_ORDER",
                target_id=order_id,
                details=f"Rejected withdrawal of ₹{amount:.2f}: {order.rejection_reason}"
            )
        else:
            raise BadRequestException("Action must be APPROVE or REJECT")

        session.commit()
        return {"orderId": order_id, "userId": order.user_id, "amount": float(amount), "status": order.status,
                "rejectionReason": order.rejection_reason, "message": f"Withdrawal {order.status}"}

    @classmethod
    def mark_withdrawal_paid(cls, session: Session, admin_id: int, order_id: str) -> Dict[str, Any]:
        order = session.scalar(select(WithdrawalOrder).where(WithdrawalOrder.order_id == order_id)
            .with_for_update().execution_options(populate_existing=True))
        if not order:
            raise BadRequestException("Withdrawal order not found")
        if order.user_id == admin_id:
            raise HTTPException(403, "Administrators cannot review their own payments")
        if order.status not in {"APPROVED", "PROCESSING"}:
            raise BadRequestException("Only approved or processing withdrawals can be marked paid")
        wallet = WalletLedgerService.lock_for_user(session, order.user_id)
        amount = Decimal(order.amount)
        key = f"withdraw:{order_id}:paid"
        WalletLedgerService.post(session, wallet.id, "frozen_withdrawal", -amount,
            WalletEntryType.WITHDRAW_FINALIZE, key, "WITHDRAWAL", order_id, key)
        order.status = "PAID"
        order.paid_at = datetime.utcnow()
        order.settled_at = order.paid_at
        wallet.total_withdrawn = Decimal(wallet.total_withdrawn) + amount
        wallet.withdrawal_count += 1
        cls.log_action(session=session, admin_id=admin_id, action="MARK_WITHDRAWAL_PAID", target_type="WITHDRAWAL_ORDER",
            target_id=order_id, details=f"Recorded verified transfer of ₹{amount:.2f}")
        session.commit()
        return {"orderId": order_id, "userId": order.user_id, "amount": float(amount), "status": "PAID"}

    @classmethod
    def mark_withdrawal_processing(cls, session: Session, admin_id: int, order_id: str) -> Dict[str, Any]:
        order = session.execute(select(WithdrawalOrder).where(WithdrawalOrder.order_id == order_id).with_for_update()).scalars().first()
        if not order:
            raise BadRequestException("Withdrawal order not found")
        if order.user_id == admin_id:
            raise HTTPException(403, "Administrators cannot review their own payments")
        if order.status != "APPROVED":
            raise BadRequestException("Only approved withdrawals can enter processing")
        order.status = "PROCESSING"
        cls.log_action(session=session, admin_id=admin_id, action="PROCESS_WITHDRAWAL", target_type="WITHDRAWAL_ORDER",
            target_id=order_id, details=f"Started transfer processing for ₹{Decimal(order.amount):.2f}")
        session.commit()
        return {"orderId": order_id, "userId": order.user_id, "amount": float(order.amount), "status": "PROCESSING"}

    @classmethod
    def fail_withdrawal(cls, session: Session, admin_id: int, order_id: str, reason: str) -> Dict[str, Any]:
        order = session.scalar(select(WithdrawalOrder).where(WithdrawalOrder.order_id == order_id)
            .with_for_update().execution_options(populate_existing=True))
        if not order:
            raise BadRequestException("Withdrawal order not found")
        if order.user_id == admin_id:
            raise HTTPException(403, "Administrators cannot review their own payments")
        if order.status not in {"APPROVED", "PROCESSING"}:
            raise BadRequestException("Only approved or processing withdrawals can be failed")
        if not reason or len(reason.strip()) < 5:
            raise BadRequestException("A payment failure reason of at least five characters is required")
        wallet = WalletLedgerService.lock_for_user(session, order.user_id)
        amount = Decimal(order.amount)
        cash_refund = Decimal(order.cash_reserved_amount if order.cash_reserved_amount is not None else order.amount)
        bonus_refund = Decimal(order.bonus_reserved_amount or 0)
        if min(cash_refund, bonus_refund) < 0 or cash_refund + bonus_refund != amount:
            raise BadRequestException("Withdrawal reserve does not match the order amount")
        key = f"withdraw:{order_id}:failed"
        WalletLedgerService.post(session, wallet.id, "frozen_withdrawal", -amount,
            WalletEntryType.WITHDRAW_RELEASE, key, "WITHDRAWAL", order_id, key)
        for field, refund in (("cash_balance", cash_refund), ("bonus_balance", bonus_refund)):
            if refund:
                WalletLedgerService.post(session, wallet.id, field, refund,
                    WalletEntryType.WITHDRAW_RELEASE, key, "WITHDRAWAL", order_id, key)
        order.status = "FAILED"
        order.rejection_reason = reason.strip()
        order.reviewed_at = datetime.utcnow()
        order.reviewed_by = admin_id
        session.add(WithdrawalLedger(user_id=order.user_id, withdrawal_id=order_id, transaction_type="REFUND",
            amount=amount, balance_after=Decimal(wallet.cash_balance) + Decimal(wallet.bonus_balance), description=f"Failed withdrawal transfer refunded: {reason.strip()}"))
        cls.log_action(session=session, admin_id=admin_id, action="FAIL_WITHDRAWAL", target_type="WITHDRAWAL_ORDER",
            target_id=order_id, details=f"Failed and refunded withdrawal ₹{amount:.2f}: {reason.strip()}")
        session.commit()
        return {"orderId": order_id, "userId": order.user_id, "amount": float(amount), "status": "FAILED", "rejectionReason": reason.strip()}

    @classmethod
    def get_withdrawal_detail(cls, session: Session, order_id: str) -> Dict[str, Any]:
        order = session.execute(select(WithdrawalOrder).options(selectinload(WithdrawalOrder.user), selectinload(WithdrawalOrder.payout_method)).where(WithdrawalOrder.order_id == order_id)).scalars().first()
        if not order:
            raise BadRequestException("Withdrawal order not found")
        method = order.payout_method
        wallet = session.execute(select(Wallet).where(Wallet.user_id == order.user_id)).scalars().first()
        return {"orderId": order.order_id, "userId": order.user_id,
            "username": order.user.nickname if order.user else None, "userPhone": order.user.mobile if order.user else None,
            "userEmail": order.user.email if order.user else None, "userRole": order.user.role if order.user else None,
            "userCreatedAt": order.user.created_at.isoformat() if order.user and order.user.created_at else None,
            "amount": float(order.amount), "availableBalance": float(order.available_balance if order.available_balance is not None else (wallet.cash_balance if wallet else 0)),
            "status": order.status, "createdAt": order.created_at.isoformat() if order.created_at else None,
            "reviewedAt": order.reviewed_at.isoformat() if order.reviewed_at else None, "paidAt": order.paid_at.isoformat() if order.paid_at else None,
            "rejectionReason": order.rejection_reason,
            "payoutDestination": {"type": method.type, "holder": method.account_holder, "bankName": method.bank_name,
                "accountNumber": cls._full_account(method.account_number), "ifsc": method.ifsc_code, "upiId": method.upi_id} if method else None}

    @staticmethod
    def _full_account(value: Optional[str]) -> Optional[str]:
        return WalletService.decrypt_account(value)

    @staticmethod
    def _mask_upi(value: Optional[str]) -> Optional[str]:
        if not value or "@" not in value:
            return value
        local, handle = value.split("@", 1)
        return f"{local[:2]}{'*' * max(2, len(local) - 2)}@{handle}"

    @classmethod
    def get_system_stats(cls, session: Session) -> SystemStatsResponse:
        WalletService.expire_stale_deposits(session)
        total_users = session.execute(select(func.count(User.id))).scalar() or 0
        active_users = session.execute(select(func.count(User.id)).where(User.status == "ACTIVE")).scalar() or 0
        inactive_users = total_users - active_users
        
        total_deposits = session.execute(select(func.sum(PaymentOrder.amount)).where(PaymentOrder.status.in_(("APPROVED", "SUCCESS")))).scalar() or 0.0
        total_withdrawals = session.execute(select(func.sum(WithdrawalOrder.amount)).where(WithdrawalOrder.status.in_(["SUCCESS", "PAID"]))).scalar() or 0.0
        
        total_bets = session.execute(select(func.sum(Bet.bet_amount)).where(Bet.status == "SETTLED")).scalar() or 0.0
        total_wins = session.execute(select(func.sum(Bet.win_amount)).where(Bet.status == "SETTLED")).scalar() or 0.0
        
        pending_deposits_with_utr = session.execute(select(func.count(PaymentOrder.order_id)).where(
            PaymentOrder.status == "PENDING", PaymentOrder.utr_number.is_not(None))).scalar() or 0
        pending_deposits_without_utr = session.execute(select(func.count(PaymentOrder.order_id)).where(
            PaymentOrder.status == "PENDING", PaymentOrder.utr_number.is_(None))).scalar() or 0
        pending_withdrawals = session.execute(select(func.count(WithdrawalOrder.order_id)).where(WithdrawalOrder.status == "IN_REVIEW")).scalar() or 0
        pending_payments = session.execute(select(func.count(PaymentOrder.order_id)).where(PaymentOrder.status == "PENDING")).scalar() or 0
        approved_payments = session.execute(select(func.count(PaymentOrder.order_id)).where(PaymentOrder.status == "APPROVED")).scalar() or 0
        rejected_payments = session.execute(select(func.count(PaymentOrder.order_id)).where(PaymentOrder.status == "REJECTED")).scalar() or 0
        total_wallet_balance = session.execute(select(func.sum(Wallet.cash_balance + Wallet.bonus_balance))).scalar() or 0

        ggr = float(total_bets) - float(total_wins)

        return SystemStatsResponse(
            totalUsers=total_users,
            activeUsers=active_users,
            totalDepositsAmount=float(total_deposits),
            totalWithdrawalsAmount=float(total_withdrawals),
            totalBetsAmount=float(total_bets),
            totalWinsAmount=float(total_wins),
            grossGamingRevenue=round(ggr, 2),
            pendingDepositsCount=pending_deposits_with_utr,
            pendingDepositsWithUtrCount=pending_deposits_with_utr,
            pendingDepositsWithoutUtrCount=pending_deposits_without_utr,
            pendingWithdrawalsCount=pending_withdrawals,
            inactiveUsers=inactive_users,
            pendingPaymentsCount=pending_payments,
            approvedPaymentsCount=approved_payments,
            rejectedPaymentsCount=rejected_payments,
            totalWalletBalance=float(total_wallet_balance)
        )
