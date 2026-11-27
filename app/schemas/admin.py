from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, field_validator
from decimal import Decimal


class AdminUserUpdate(BaseModel):
    userId: int
    status: Optional[str] = None  # ACTIVE, RESTRICTED, BANNED
    role: Optional[str] = None    # PLAYER, ADMIN
    notes: Optional[str] = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and value.upper() not in {"ACTIVE", "RESTRICTED", "BANNED"}:
            raise ValueError("Status must be ACTIVE, RESTRICTED, or BANNED")
        return value.upper() if value else value

    @field_validator("role")
    @classmethod
    def validate_role(cls, value: Optional[str]) -> Optional[str]:
        if value is not None:
            normalized = value.strip().upper()
            if normalized not in {"PLAYER", "CUSTOMER", "ADMIN"}:
                raise ValueError("Role must be CUSTOMER, PLAYER, or ADMIN")
            return "PLAYER" if normalized == "CUSTOMER" else normalized
        return value


class VerifyUtrRequest(BaseModel):
    orderId: str
    approved: bool
    rejectionReason: Optional[str] = Field(None, max_length=500)
    verifiedUtr: Optional[str] = Field(None, min_length=10, max_length=30)
    verifiedAmount: Optional[Decimal] = None

    @field_validator("verifiedUtr")
    @classmethod
    def normalize_verified_utr(cls, value: Optional[str]) -> Optional[str]:
        return value.strip().upper() if value else value

    @field_validator("verifiedAmount")
    @classmethod
    def validate_verified_amount(cls, value: Optional[Decimal]) -> Optional[Decimal]:
        if value is not None and (not value.is_finite() or value != value.quantize(Decimal("0.01"))):
            raise ValueError("Verified amount must have at most two decimal places")
        return value

class WalletAdjustmentRequest(BaseModel):
    userId: int = Field(gt=0)
    requestId: str = Field(min_length=16, max_length=64)
    amount: Decimal
    reason: str = Field(min_length=5, max_length=500)

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, value: Decimal) -> Decimal:
        if not value.is_finite() or value == 0 or value != value.quantize(Decimal("0.01")):
            raise ValueError("Adjustment must be a non-zero amount with at most two decimals")
        if abs(value) > Decimal("100000"):
            raise ValueError("Adjustment cannot exceed ₹100,000")
        return value

    @field_validator("reason")
    @classmethod
    def trim_reason(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 5:
            raise ValueError("A reason of at least five characters is required")
        return value


class ReviewWithdrawalRequest(BaseModel):
    orderId: str
    action: str  # "APPROVE" or "REJECT"
    rejectionReason: Optional[str] = None

    @field_validator("action")
    @classmethod
    def validate_action(cls, value: str) -> str:
        value = value.strip().upper()
        if value not in {"APPROVE", "REJECT"}:
            raise ValueError("Action must be APPROVE or REJECT")
        return value


class WithdrawalFailureRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=500)

    @field_validator("reason")
    @classmethod
    def trim_failure_reason(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 5:
            raise ValueError("A payment failure reason of at least five characters is required")
        return value


class WithdrawalRejectRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=500)

    @field_validator("reason")
    @classmethod
    def trim_rejection_reason(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 5:
            raise ValueError("A rejection reason of at least five characters is required")
        return value


class SystemStatsResponse(BaseModel):
    totalUsers: int
    activeUsers: int
    totalDepositsAmount: float
    totalWithdrawalsAmount: float
    totalBetsAmount: float
    totalWinsAmount: float
    grossGamingRevenue: float
    pendingDepositsCount: int
    pendingWithdrawalsCount: int
    inactiveUsers: int = 0
    pendingPaymentsCount: int = 0
    approvedPaymentsCount: int = 0
    rejectedPaymentsCount: int = 0
    totalWalletBalance: float = 0.0
