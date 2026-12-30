from datetime import datetime
from sqlalchemy import Column, Integer, BigInteger, String, Numeric, Boolean, DateTime, ForeignKey, Index, Text
from sqlalchemy.orm import relationship
from app.model_base import Base


class PaymentOrder(Base):
    __tablename__ = "payment_orders"

    order_id = Column(String(64), primary_key=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    amount = Column(Numeric(15, 2), nullable=False)
    currency = Column(String(10), default="INR", nullable=False)
    pay_channel = Column(String(50), nullable=False)  # UPI_PAYTM, UPI_PHONEPE, QR_CODE
    payment_method_id = Column(Integer, ForeignKey("payment_methods.id", ondelete="SET NULL"), nullable=True, index=True)
    payment_method_name = Column(String(100), nullable=True)
    status = Column(String(20), default="PENDING", nullable=False)  # PENDING, APPROVED, REJECTED
    utr_number = Column(String(30), nullable=True, index=True)      # 12-digit Indian bank UTR
    utr_submitted_at = Column(DateTime, nullable=True)
    review_remark = Column(String(500), nullable=True)
    qr_code = Column(String(255), nullable=True)
    idempotency_key = Column(String(128), unique=True, nullable=True)
    gateway_reference = Column(String(128), nullable=True)
    pay_url = Column(String(500), nullable=True)
    expire_time = Column(DateTime, nullable=False)
    confirmed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="payment_orders")


class PaymentMethod(Base):
    """Admin-managed public deposit instructions; bank account numbers are encrypted at rest."""
    __tablename__ = "payment_methods"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(50), unique=True, nullable=False, index=True)
    name = Column(String(100), nullable=False)
    type = Column(String(20), nullable=False)  # UPI, BANK, GATEWAY
    logo_url = Column(String(500), nullable=True)
    qr_code_url = Column(String(500), nullable=True)
    instructions = Column(Text, nullable=True)
    upi_id = Column(String(128), nullable=True)
    account_holder = Column(String(100), nullable=True)
    bank_name = Column(String(100), nullable=True)
    account_number = Column(String(255), nullable=True)
    ifsc_code = Column(String(11), nullable=True)
    gateway_code = Column(String(50), nullable=True)
    min_amount = Column(Numeric(15, 2), nullable=False)
    max_amount = Column(Numeric(15, 2), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class DepositUtrClaim(Base):
    """Unique claim keys prevent one bank reference from being used on multiple deposits."""
    __tablename__ = "deposit_utr_claims"

    utr_normalized = Column(String(30), primary_key=True)
    claimed_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class PayoutMethod(Base):
    __tablename__ = "payout_methods"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    type = Column(String(20), nullable=False)  # BANK, UPI
    account_holder = Column(String(100), nullable=False)
    account_number = Column(String(255), nullable=True)
    bank_name = Column(String(100), nullable=True)
    ifsc_code = Column(String(20), nullable=True)
    upi_id = Column(String(100), nullable=True)
    phone = Column(String(20), nullable=True)
    is_deleted = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="payout_methods")
    withdrawals = relationship("WithdrawalOrder", back_populates="payout_method")


class WithdrawalOrder(Base):
    __tablename__ = "withdrawal_orders"

    order_id = Column(String(64), primary_key=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    payout_method_id = Column(BigInteger, ForeignKey("payout_methods.id"), nullable=False)
    amount = Column(Numeric(15, 2), nullable=False)
    available_balance = Column(Numeric(15, 2), nullable=True)
    cash_reserved_amount = Column(Numeric(15, 2), nullable=True)
    bonus_reserved_amount = Column(Numeric(15, 2), nullable=True)
    fee_amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    status = Column(String(20), default="IN_REVIEW", nullable=False, index=True)  # IN_REVIEW, PROCESSING, SUCCESS, REJECTED, CANCELLED
    idempotency_key = Column(String(128), nullable=True, unique=True)
    reviewed_at = Column(DateTime, nullable=True)
    paid_at = Column(DateTime, nullable=True)
    speedup_requested = Column(Boolean, default=False)
    reviewed_by = Column(BigInteger, nullable=True)
    rejection_reason = Column(String(255), nullable=True)
    settled_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="withdrawal_orders")
    payout_method = relationship("PayoutMethod", back_populates="withdrawals")


class WithdrawalLedger(Base):
    """Append-only wallet movements associated with withdrawal reservation/refund."""
    __tablename__ = "withdrawal_ledger"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    withdrawal_id = Column(String(64), ForeignKey("withdrawal_orders.order_id", ondelete="RESTRICT"), nullable=False, index=True)
    transaction_type = Column(String(20), nullable=False)  # WITHDRAWAL, REFUND
    amount = Column(Numeric(15, 2), nullable=False)  # signed cash delta
    balance_after = Column(Numeric(15, 2), nullable=False)
    description = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    user = relationship("User")
