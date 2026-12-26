from typing import List, Optional, Dict, Any, Literal
from pydantic import BaseModel, Field, field_validator, model_validator
from decimal import Decimal
import re
from urllib.parse import urlsplit


class AdminPaymentMethodRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    type: Literal["UPI", "BANK", "GATEWAY"]
    logoUrl: Optional[str] = Field(None, max_length=500)
    qrCodeUrl: Optional[str] = Field(None, max_length=255)
    instructions: Optional[str] = Field(None, max_length=2000)
    upiId: Optional[str] = Field(None, max_length=128)
    accountHolder: Optional[str] = Field(None, max_length=100)
    bankName: Optional[str] = Field(None, max_length=100)
    accountNumber: Optional[str] = Field(None, min_length=8, max_length=34)
    ifscCode: Optional[str] = Field(None, max_length=11)
    gatewayCode: Optional[Literal["STUB_GATEWAY"]] = None
    minAmount: Decimal = Field(gt=0, max_digits=15, decimal_places=2)
    maxAmount: Decimal = Field(gt=0, max_digits=15, decimal_places=2)
    isActive: bool = True

    @field_validator("name", "accountHolder", "bankName", "upiId", "accountNumber", "ifscCode", mode="before")
    @classmethod
    def trim_optional_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("instructions")
    @classmethod
    def trim_instructions(cls, value: Optional[str]) -> Optional[str]:
        value = value.strip() if value else value
        return value or None

    @field_validator("logoUrl", "qrCodeUrl")
    @classmethod
    def validate_public_image_url(cls, value: Optional[str]) -> Optional[str]:
        if value is None or not value.strip():
            return None
        value = value.strip()
        parsed = urlsplit(value)
        if value.startswith("//") or not (parsed.scheme == "https" and parsed.netloc or value.startswith("/")):
            raise ValueError("Image URL must be an HTTPS URL or a same-site path")
        return value

    @model_validator(mode="after")
    def validate_method_details(self):
        if self.maxAmount < self.minAmount:
            raise ValueError("Maximum deposit must be greater than or equal to the minimum")
        if self.type == "UPI":
            if not self.upiId or not re.fullmatch(r"[^@\s]{2,100}@[^@\s]{2,30}", self.upiId):
                raise ValueError("Enter a valid UPI ID")
        elif self.type == "BANK":
            if not self.accountHolder or not self.bankName or not self.accountNumber or not self.ifscCode:
                raise ValueError("Account holder, bank, account number, and IFSC are required")
            if not re.fullmatch(r"[0-9]{8,34}", self.accountNumber):
                raise ValueError("Bank account number must contain 8 to 34 digits")
            if not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", self.ifscCode.upper()):
                raise ValueError("Enter a valid IFSC code")
        elif self.type == "GATEWAY" and not self.gatewayCode:
            raise ValueError("Select a supported payment gateway")
        return self


class AdminPaymentMethodStatusRequest(BaseModel):
    isActive: bool


class AdminUserUpdate(BaseModel):
    userId: int
    status: Optional[str] = None  # ACTIVE, RESTRICTED, BANNED
    role: Optional[str] = None    # PLAYER, ADMIN, SUPER_ADMIN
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
            if normalized not in {"PLAYER", "CUSTOMER", "ADMIN", "SUPER_ADMIN"}:
                raise ValueError("Role must be PLAYER, ADMIN, or SUPER_ADMIN")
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
    pendingDepositsWithUtrCount: int = 0
    pendingDepositsWithoutUtrCount: int = 0
    pendingWithdrawalsCount: int
    inactiveUsers: int = 0
    pendingPaymentsCount: int = 0
    approvedPaymentsCount: int = 0
    rejectedPaymentsCount: int = 0
    totalWalletBalance: float = 0.0
