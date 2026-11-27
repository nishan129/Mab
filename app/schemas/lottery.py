from decimal import Decimal
from typing import Optional
from pydantic import BaseModel, Field, field_validator


class LotteryPeriodResponse(BaseModel):
    id: int
    gameType: str
    issueNumber: str
    remainingSeconds: int
    totalSeconds: int
    status: str  # OPEN, SEALED, SETTLED
    serverTime: int
    seedCommitment: Optional[str] = None
    lastResult: Optional[dict] = None


class LotteryBetRequest(BaseModel):
    gameType: str = Field(..., example="wingo_1min")
    issueNumber: str = Field(..., example="20261122001")
    betType: str = Field(..., example="COLOR")  # COLOR, NUMBER, SIZE, SUM
    betSelect: str = Field(..., example="green")  # green, red, violet, 0..9, big, small
    amount: Decimal = Field(..., ge=Decimal("1.00"), le=Decimal("50000.00"), max_digits=15, decimal_places=2, example=10.0)
    multiple: int = Field(default=1, ge=1, le=100, example=1)

    @field_validator("gameType")
    @classmethod
    def normalize_game_type(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("betType")
    @classmethod
    def normalize_bet_type(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("betSelect")
    @classmethod
    def normalize_bet_select(cls, value: str) -> str:
        return value.strip().upper()


class LotteryBetResponse(BaseModel):
    betId: int
    issueNumber: str
    gameType: str
    betSelect: str
    grossAmount: float
    feeAmount: float
    netAmount: float
    status: str
    balance: float


class LotteryHistoryItem(BaseModel):
    issueNumber: str
    number: int
    color: str
    size: str
    blockHash: Optional[str] = None
    extraData: Optional[str] = None
    seedCommitment: Optional[str] = None
    serverSeed: Optional[str] = None
    time: str


class ChangLongItem(BaseModel):
    gameType: str
    gameName: str
    streakType: str  # RED, GREEN, BIG, SMALL
    streakCount: int
    nextIssue: str


class LotteryMyBetItem(BaseModel):
    betId: int
    issueNumber: str
    gameType: str
    betType: str
    betSelect: str
    betAmount: float
    feeAmount: float
    netAmount: float
    winAmount: float
    status: str
    placedAt: str
    settledAt: Optional[str] = None
