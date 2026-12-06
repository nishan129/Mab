from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field, field_validator, model_validator
from decimal import Decimal
import math
import re


class PayChannelInfo(BaseModel):
    id: str
    name: str
    min: float
    max: float
    bonusPercent: float = 0.0
    type: str = "UPI"
    logoUrl: Optional[str] = None
    qrCodeUrl: Optional[str] = None
    instructions: Optional[str] = None
    upiId: Optional[str] = None
    accountHolder: Optional[str] = None
    bankName: Optional[str] = None
    accountNumber: Optional[str] = None
    ifscCode: Optional[str] = None


class DepositInfoResponse(BaseModel):
    channels: List[PayChannelInfo]
    presetAmounts: List[int] = [100, 300, 500, 1000, 2000, 5000, 10000]
    firstRechargeReward: Dict[str, Any] = {"cashback": 0.0, "minDeposit": 0}


class CreateScrRequest(BaseModel):
    amount: float = Field(gt=0, le=100000)
    payChannel: str = Field(min_length=1, max_length=50)
    currency: Optional[str] = "INR"
    activityId: Optional[int] = None

    @field_validator("amount")
    @classmethod
    def validate_amount_precision(cls, value: float) -> float:
        if not math.isfinite(value) or Decimal(str(value)) != Decimal(str(value)).quantize(Decimal("0.01")):
            raise ValueError("Amount must be a finite value with at most two decimal places")
        return value

    @field_validator("payChannel")
    @classmethod
    def normalize_channel(cls, value: str) -> str:
        return value.strip().upper()


class CreateScrResponse(BaseModel):
    orderId: str
    payUrl: str
    qrCodeData: str
    expireTime: int


class AddUtrRequest(BaseModel):
    orderId: str = Field(min_length=1, max_length=64)
    utr: str = Field(min_length=10, max_length=30)

    @field_validator("utr")
    @classmethod
    def validate_utr(cls, value: str) -> str:
        value = value.strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{10,30}", value):
            raise ValueError("UTR must contain 10 to 30 letters or digits")
        return value


class PayoutMethodItem(BaseModel):
    id: int
    type: str  # BANK or UPI
    accountHolder: str
    bankName: Optional[str] = None
    accountNumber: Optional[str] = None
    ifsc: Optional[str] = None
    upiId: Optional[str] = None
    phone: Optional[str] = None


class WithdrawalInfoResponse(BaseModel):
    withdrawableBalance: float
    wagerRequirementRemaining: float
    dailyLimit: float = 100000.00
    dailyUsed: float = 0.00
    minWithdrawal: float = 200.00
    maxWithdrawal: float = 50000.00
    feePercent: float = 0.0
    payTypes: List[PayoutMethodItem] = []


class AddPayoutMethodRequest(BaseModel):
    type: str = Field(min_length=3, max_length=4)  # BANK or UPI
    accountHolder: str = Field(min_length=2, max_length=100)
    bankName: Optional[str] = Field(None, max_length=100)
    accountNumber: Optional[str] = Field(None, max_length=20)
    confirmAccountNumber: Optional[str] = Field(None, max_length=20)
    ifsc: Optional[str] = Field(None, max_length=11)
    upiId: Optional[str] = Field(None, max_length=100)
    phone: Optional[str] = None

    @model_validator(mode="after")
    def validate_destination(self):
        if not self.accountHolder.strip():
            raise ValueError("Account holder name is required")
        if self.type == "BANK" and (not self.bankName or not self.bankName.strip() or not self.accountNumber or not self.ifsc):
            raise ValueError("Bank name, account number, and IFSC are required")
        if self.type == "BANK" and self.confirmAccountNumber != self.accountNumber:
            raise ValueError("Account number and confirmation do not match")
        if self.type == "UPI" and not self.upiId:
            raise ValueError("UPI ID is required")
        return self

    @field_validator("type")
    @classmethod
    def validate_type(cls, value: str) -> str:
        value = value.strip().upper()
        if value not in {"BANK", "UPI"}:
            raise ValueError("Type must be BANK or UPI")
        return value

    @field_validator("upiId")
    @classmethod
    def validate_upi(cls, value: Optional[str]) -> Optional[str]:
        if value is not None:
            value = value.strip().lower()
            if not re.fullmatch(r"[a-z0-9._-]{2,256}@[a-z][a-z0-9.-]{1,63}", value):
                raise ValueError("Enter a valid UPI ID")
        return value

    @field_validator("ifsc")
    @classmethod
    def validate_ifsc(cls, value: Optional[str]) -> Optional[str]:
        if value is not None:
            value = value.strip().upper()
            if not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", value):
                raise ValueError("Enter a valid IFSC code")
        return value

    @field_validator("accountNumber")
    @classmethod
    def normalize_account(cls, value: Optional[str]) -> Optional[str]:
        if value is not None:
            value = value.strip().replace(" ", "")
            if not re.fullmatch(r"[0-9]{8,20}", value):
                raise ValueError("Account number must contain 8 to 20 digits")
        return value

    @field_validator("confirmAccountNumber")
    @classmethod
    def normalize_confirm_account(cls, value: Optional[str]) -> Optional[str]:
        if value is not None:
            value = value.strip().replace(" ", "")
        return value


class DeletePayoutMethodRequest(BaseModel):
    id: int


class WithdrawalApplyRequest(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=15, decimal_places=2)
    payTypeId: int
    pwd: Optional[str] = None

    @field_validator("amount")
    @classmethod
    def amount_precision(cls, value: Decimal) -> Decimal:
        if not value.is_finite() or value != value.quantize(Decimal("0.01")):
            raise ValueError("Amount must have at most two decimal places")
        return value


class OrderActionRequest(BaseModel):
    orderId: str
