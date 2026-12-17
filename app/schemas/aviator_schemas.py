"""Validated WebSocket messages for the Aviator-only realtime protocol."""
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class AviatorSocketMessage(BaseModel):
    t: Literal["ping", "bet", "cancel", "cashout", "auto_bet"]
    slot: Literal[1, 2] | None = None
    round_id: int | None = Field(default=None, strict=True)
    rid: int | None = Field(default=None, ge=1)
    amount: Decimal | None = Field(default=None, ge=Decimal("1.00"), le=Decimal("5000.00"), max_digits=18, decimal_places=2)
    auto_cashout: Decimal | None = Field(default=None, ge=Decimal("1.01"), le=Decimal("5000.00"), max_digits=10, decimal_places=2)
    enabled: bool | None = None
    stop_on_win: Decimal | None = None
    stop_on_loss: Decimal | None = None
    rounds: int | None = Field(default=None, ge=1, le=1000)
    c: int | float | str | None = None
    idempotency_key: str | None = Field(default=None, min_length=16, max_length=80)
    request_id: str | None = Field(default=None, min_length=16, max_length=80)

    @field_validator("amount", "auto_cashout", "stop_on_win", "stop_on_loss")
    @classmethod
    def finite_values(cls, value):
        if value is not None and not value.is_finite():
            raise ValueError("Values must be finite")
        return value

    @model_validator(mode="after")
    def action_fields(self):
        if self.t in {"bet", "cancel", "cashout", "auto_bet"} and self.slot is None:
            raise ValueError("slot is required for this Aviator message")
        if self.t == "bet" and self.amount is None:
            raise ValueError("amount is required for a bet")
        if self.t == "cashout" and self.rid is None:
            raise ValueError("rid is required for cashout")
        return self

