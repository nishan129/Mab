from typing import Optional, List, Dict, Any
from pydantic import BaseModel


class TeamInfo(BaseModel):
    shortName: str
    logoUrl: Optional[str] = None


class MatchInfo(BaseModel):
    matchId: str
    displayName: str
    competitionName: str
    startAt: int
    isLineup: bool = False
    home: TeamInfo
    away: TeamInfo


class CurrencyAmount(BaseModel):
    amount: str
    currencyCode: str = "INR"


class MegaPoolInfo(BaseModel):
    megaPoolId: str
    currentPrizePool: CurrencyAmount
    maxPrizePool: CurrencyAmount
    entryFee: CurrencyAmount
    firstPlacePrize: CurrencyAmount
    filledSpots: int
    currentCapacity: int
    maxSpots: int
    capacitys: List[int] = [5000, 10000, 20000, 50000]


class TickerItem(BaseModel):
    text: str
    amount: CurrencyAmount


class MatchCardData(BaseModel):
    variant: str = "UPCOMING"
    match: MatchInfo
    mega: MegaPoolInfo
    registrationClosesAt: int
    viewer: Dict[str, Any] = {"freePassAvailable": True}
    spin: Dict[str, Any] = {"isSpin": True, "slots": [1, 2, 3]}
    ticker: List[TickerItem] = []


class FantasyLobbyResponse(BaseModel):
    contentVersion: str
    serverTime: int
    refreshAfterMs: int = 30000
    data: List[MatchCardData]


class JoinContestRequest(BaseModel):
    contestId: str
    team: Optional[List[str]] = None
    captain: Optional[str] = None
    viceCaptain: Optional[str] = None
