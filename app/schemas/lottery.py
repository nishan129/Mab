from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, Field, field_validator


class LotteryMarketChoice(BaseModel):
    value: str
    label: str
    multiplier: str


class LotteryMarket(BaseModel):
    betType: str
    label: str
    choices: List[LotteryMarketChoice]


class LotteryPeriodResponse(BaseModel):
    id: int
    gameType: str
    issueNumber: str
    remainingSeconds: int
    totalSeconds: int
    status: str  # OPEN, SEALED, SETTLING (expired, awaiting worker), SETTLED
    serverTime: int
    periodEnd: Optional[int] = None
    seedCommitment: Optional[str] = None
    lastResult: Optional[dict] = None
    markets: List[LotteryMarket] = Field(default_factory=list)


class LotteryBetRequest(BaseModel):
    gameType: str = Field(..., example="wingo_1min")
    issueNumber: str = Field(..., example="20261122001")
    betType: str = Field(..., example="COLOR")  # Includes K3: TOTAL, SIZE, PARITY, TWO_SAME, THREE_SAME, DIFFERENT
    betSelect: str = Field(..., example="green")  # K3 pair/triple/different markets use ANY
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
