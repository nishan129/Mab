from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class AviatorBetRequest(BaseModel):
    slot: Literal[1, 2]
    idempotency_key: str = Field(min_length=16, max_length=80)
    amount: Decimal = Field(ge=Decimal("1.00"), le=Decimal("5000.00"), max_digits=18, decimal_places=2)
    auto_cashout: Decimal | None = Field(default=None, ge=Decimal("1.01"), le=Decimal("5000.00"), max_digits=10, decimal_places=2)


class AviatorSlotRequest(BaseModel):
    slot: Literal[1, 2]
    idempotency_key: str = Field(min_length=16, max_length=80)


class AviatorAutoBetRequest(BaseModel):
    slot: Literal[1, 2]
    enabled: bool
    amount: Decimal = Field(ge=Decimal("1.00"), le=Decimal("5000.00"), max_digits=18, decimal_places=2)
    auto_cashout: Decimal | None = Field(default=None, ge=Decimal("1.01"), le=Decimal("5000.00"), max_digits=10, decimal_places=2)
    stop_on_win: Decimal | None = Field(default=None, ge=Decimal("0.00"), max_digits=18, decimal_places=2)
    stop_on_loss: Decimal | None = Field(default=None, ge=Decimal("0.00"), max_digits=18, decimal_places=2)
    rounds: int | None = Field(default=None, ge=1, le=1000)

    @field_validator("amount", "auto_cashout", "stop_on_win", "stop_on_loss")
    @classmethod
    def validate_finite(cls, value):
        if value is not None and not value.is_finite():
            raise ValueError("Values must be finite numbers")
        return value
