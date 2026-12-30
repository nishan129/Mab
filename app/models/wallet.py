from datetime import datetime, timedelta
from enum import StrEnum
from sqlalchemy import Column, BigInteger, Numeric, Integer, DateTime, ForeignKey, Index, String, Text, UniqueConstraint, CheckConstraint, text
from sqlalchemy.orm import relationship
from app.model_base import Base


class Wallet(Base):
    __tablename__ = "wallets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), unique=True, nullable=False, index=True)
    
    # Balance segregation
    cash_balance = Column(Numeric(18, 2), default=0.00, nullable=False)
    deposit_balance = Column(Numeric(18, 2), default=0.00, nullable=False)
    withdrawable_balance = Column(Numeric(18, 2), default=0.00, nullable=False)
    bonus_balance = Column(Numeric(18, 2), default=0.00, nullable=False)
    wager_requirement = Column(Numeric(18, 2), default=0.00, nullable=False)
    gullak_balance = Column(Numeric(18, 2), default=0.00, nullable=False)
    frozen_withdrawal = Column(Numeric(18, 2), default=0.00, nullable=False)
    frozen_game = Column(Numeric(18, 2), default=0.00, nullable=False)
    
    # Financial statistics
    total_deposited = Column(Numeric(18, 2), default=0.00, nullable=False)
    deposit_count = Column(Integer, default=0, nullable=False)                 # totalPayCnt
    total_withdrawn = Column(Numeric(18, 2), default=0.00, nullable=False)
    withdrawal_count = Column(Integer, default=0, nullable=False)              # totalWithdrawalCnt
    
    # Gaming statistics
    lifetime_bet = Column(Numeric(18, 2), default=0.00, nullable=False)
    lifetime_win = Column(Numeric(18, 2), default=0.00, nullable=False)
    best_multiplier = Column(Numeric(18, 2), default=0.00)
    best_win = Column(Numeric(18, 2), default=0.00)
    
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User", back_populates="wallet")

    @property
    def balance_version(self) -> int:
        """UTC microseconds from the wallet row, safe as a JavaScript integer."""
        if self.updated_at is None:
            return 0
        return (self.updated_at - datetime(1970, 1, 1)) // timedelta(microseconds=1)

    @property
    def total_balance(self) -> float:
        """Returns the consolidated balance as shown in the frontend balance pill."""
        return float(self.cash_balance + self.bonus_balance)


class WalletEntryType(StrEnum):
    BET_DEBIT = "BET_DEBIT"
    BET_PAYOUT = "BET_PAYOUT"
    BET_REFUND = "BET_REFUND"
    WITHDRAW_RESERVE = "WITHDRAW_RESERVE"
    WITHDRAW_RELEASE = "WITHDRAW_RELEASE"
    CONTEST_ENTRY = "CONTEST_ENTRY"
    DEPOSIT = "DEPOSIT"
    ADMIN_ADJUST = "ADMIN_ADJUST"
    BONUS_CREDIT = "BONUS_CREDIT"
    PROMOTION_CREDIT = "PROMOTION_CREDIT"
    GULLAK_DEPOSIT = "GULLAK_DEPOSIT"
    GULLAK_RELEASE = "GULLAK_RELEASE"
    WITHDRAW_FINALIZE = "WITHDRAW_FINALIZE"
    OPENING_BALANCE = "OPENING_BALANCE"
    EXCHANGE_ORDER_RESERVE = "EXCHANGE_ORDER_RESERVE"
    EXCHANGE_ORDER_RELEASE = "EXCHANGE_ORDER_RELEASE"
    EXCHANGE_MATCH_REFUND = "EXCHANGE_MATCH_REFUND"
    EXCHANGE_SETTLEMENT_WIN = "EXCHANGE_SETTLEMENT_WIN"
    EXCHANGE_SETTLEMENT_LOSS = "EXCHANGE_SETTLEMENT_LOSS"
    EXCHANGE_VOID_REFUND = "EXCHANGE_VOID_REFUND"
    EXCHANGE_COMMISSION = "EXCHANGE_COMMISSION"
    AVIATOR_BET_DEBIT = "AVIATOR_BET_DEBIT"
    AVIATOR_BET_REFUND = "AVIATOR_BET_REFUND"
    AVIATOR_BET_PAYOUT = "AVIATOR_BET_PAYOUT"
    MINI_ROULETTE_RESERVE = "MINI_ROULETTE_RESERVE"
    MINI_ROULETTE_SETTLE = "MINI_ROULETTE_SETTLE"
    MINI_ROULETTE_RELEASE = "MINI_ROULETTE_RELEASE"
    ROAD_RESERVE = "ROAD_RESERVE"
    ROAD_SETTLE = "ROAD_SETTLE"
    ROAD_RELEASE = "ROAD_RELEASE"
    FANTASY_PRIZE = "FANTASY_PRIZE"


class WalletLedger(Base):
    """Append-only movements for each independently stored wallet balance bucket."""
    __tablename__ = "wallet_ledger"

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    wallet_id = Column(Integer, ForeignKey("wallets.id", ondelete="RESTRICT"), nullable=False, index=True)
    transaction_id = Column(String(100), nullable=False, index=True)
    field = Column(String(40), nullable=False)
    entry_type = Column(String(40), nullable=False)
    amount = Column(Numeric(18, 2), nullable=False)
    balance_before = Column(Numeric(18, 2), nullable=False)
    balance_after = Column(Numeric(18, 2), nullable=False)
    reference_type = Column(String(50), nullable=True)
    reference_id = Column(String(100), nullable=True)
    idempotency_key = Column(String(160), nullable=True)
    request_hash = Column(String(64), nullable=True)
    txn_uuid = Column(String(64), nullable=True, unique=True, index=True)
    txn_type = Column(String(40), nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    __table_args__ = (
        UniqueConstraint("wallet_id", "idempotency_key", "field", name="uq_wallet_ledger_idempotency_field"),
        UniqueConstraint("transaction_id", "field", name="uq_wallet_ledger_transaction_field"),
        Index("uq_cricket_ledger_movement", "reference_type", "reference_id", "entry_type", unique=True,
              postgresql_where=text("reference_type='CRICKET_BET' AND "
                  "reference_id ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'")),
        Index("uq_wallet_ledger_reference_entry_kind", "reference_type", "reference_id", "entry_type", "field",
            unique=True,
            postgresql_where=text("reference_type IS NOT NULL AND reference_id IS NOT NULL"),
            sqlite_where=text("reference_type IS NOT NULL AND reference_id IS NOT NULL")),
        CheckConstraint("entry_type IN (" + ",".join(repr(item.value) for item in WalletEntryType) + ")", name="ck_wallet_ledger_entry_type"),
    )


class WalletHold(Base):
    __tablename__ = "wallet_holds"
    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    wallet_id = Column(Integer, ForeignKey("wallets.id", ondelete="RESTRICT"), nullable=False, index=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    amount = Column(Numeric(18, 2), nullable=False)
    field = Column(String(40), nullable=False)
    status = Column(String(12), nullable=False, default="ACTIVE")
    idempotency_key = Column(String(160), nullable=False)
    request_hash = Column(String(64), nullable=False)
    reference_type = Column(String(50), nullable=True)
    reference_id = Column(String(100), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    __table_args__ = (
        UniqueConstraint("wallet_id", "idempotency_key", name="uq_wallet_holds_idempotency"),
        CheckConstraint("amount > 0", name="ck_wallet_holds_positive_amount"),
        CheckConstraint("status IN ('ACTIVE','SETTLED','RELEASED')", name="ck_wallet_holds_status"),
    )


class WalletReconciliationProgress(Base):
    """Single checkpoint shared by scheduled and restarted reconciliation workers."""
    __tablename__ = "wallet_reconciliation_progress"

    id = Column(Integer, primary_key=True, autoincrement=False)
    cursor_wallet_id = Column(Integer, nullable=False, server_default="0")
    pass_max_id = Column(Integer, nullable=True)
    pass_total = Column(BigInteger, nullable=False, server_default="0")
    pass_checked = Column(BigInteger, nullable=False, server_default="0")
    last_full_pass_at = Column(DateTime(timezone=True), nullable=True)
    __table_args__ = (CheckConstraint("id = 1", name="ck_wallet_reconciliation_singleton"),)


class WalletTransaction(Base):
    """Append-only audit ledger for admin-created wallet adjustments."""
    __tablename__ = "wallet_transactions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    request_key = Column(String(64), unique=True, nullable=True, index=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    admin_id = Column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    amount = Column(Numeric(15, 2), nullable=False)  # Signed cash balance delta
    balance_after = Column(Numeric(15, 2), nullable=False)
    transaction_type = Column(String(40), nullable=False)
    reason = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    user = relationship("User", foreign_keys=[user_id])
    admin = relationship("User", foreign_keys=[admin_id])
