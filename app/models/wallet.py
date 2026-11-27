from datetime import datetime
from sqlalchemy import Column, BigInteger, Numeric, Integer, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import relationship
from app.database import Base


class Wallet(Base):
    __tablename__ = "wallets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), unique=True, nullable=False, index=True)
    
    # Balance segregation
    cash_balance = Column(Numeric(15, 2), default=0.00, nullable=False)        # Liquid withdrawable funds
    deposit_balance = Column(Numeric(15, 2), default=0.00, nullable=False)     # Active deposit capital
    withdrawable_balance = Column(Numeric(15, 2), default=0.00, nullable=False)# Computed withdrawable balance
    bonus_balance = Column(Numeric(15, 2), default=0.00, nullable=False)       # Promotional bonus balance
    wager_requirement = Column(Numeric(15, 2), default=0.00, nullable=False)   # Mandatory turnover remaining (wagerReq)
    gullak_balance = Column(Numeric(15, 2), default=0.00, nullable=False)      # Accumulated piggy-bank cash
    frozen_withdrawal = Column(Numeric(15, 2), default=0.00, nullable=False)   # In-flight withdrawal reserve (withdrawFreeze)
    
    # Financial statistics
    total_deposited = Column(Numeric(15, 2), default=0.00, nullable=False)     # totalPay
    deposit_count = Column(Integer, default=0, nullable=False)                 # totalPayCnt
    total_withdrawn = Column(Numeric(15, 2), default=0.00, nullable=False)     # totalWithdraw
    withdrawal_count = Column(Integer, default=0, nullable=False)              # totalWithdrawalCnt
    
    # Gaming statistics
    lifetime_bet = Column(Numeric(15, 2), default=0.00, nullable=False)        # totalBet
    lifetime_win = Column(Numeric(15, 2), default=0.00, nullable=False)        # totalWin
    best_multiplier = Column(Numeric(10, 2), default=0.00)                     # bmulti
    best_win = Column(Numeric(15, 2), default=0.00)                            # bwin
    
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User", back_populates="wallet")

    @property
    def total_balance(self) -> float:
        """Returns the consolidated balance as shown in the frontend balance pill."""
        return float(self.cash_balance + self.bonus_balance)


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
