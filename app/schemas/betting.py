from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field


class BetHistoryRequest(BaseModel):
    status: str = "ALL"  # ALL, WIN, LOSS, PENDING, REFUNDED
    page: int = Field(default=1, ge=1)
    pageSize: int = Field(default=20, ge=1, le=100)
    timeRange: Optional[int] = None  # Backward-compatible optional date filter.


class BetHistoryItem(BaseModel):
    id: str
    source: str
    name: str
    gameType: str
    issueNumber: Optional[str] = None
    betType: Optional[str] = None
    selectedOption: Optional[str] = None
    bet: float
    status: str
    profitLoss: float
    win: float
    lost: float
    refund: float = 0.0
    multiplier: float = 0.0
    time: Optional[str] = None
    settledAt: Optional[str] = None
    result: Optional[str] = None


class BetHistoryResponse(BaseModel):
    historyList: List[BetHistoryItem]
    finished: bool = True
    page: int = 1
    pageSize: int = 20
    totalCount: int = 0


class GameLaunchRequest(BaseModel):
    gameId: str
    providerName: Optional[str] = None
    gameType: Optional[str] = "SLOT"
    language: Optional[str] = "en"


class GameLaunchResponse(BaseModel):
    url: str


class SingleWalletDebitRequest(BaseModel):
    userId: int
    gameId: str
    betAmount: float
    transactionId: str
    roundId: Optional[str] = None


class SingleWalletCreditRequest(BaseModel):
    userId: int
    gameId: str
    winAmount: float
    transactionId: str
    roundId: Optional[str] = None


class PlayGameRequest(BaseModel):
    gameId: str
    betAmount: float
    action: Optional[str] = "SPIN"
    targetMultiplier: Optional[float] = 2.0  # For crash/aviator or dice
