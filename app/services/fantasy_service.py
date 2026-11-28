import json
import time
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional, Tuple
from sqlalchemy.orm import Session, selectinload
from sqlalchemy import select
from decimal import Decimal
from app.models.fantasy import FantasyMatch, FantasyContest, FantasyEntry
from app.models.wallet import Wallet
from app.schemas.fantasy import (
    FantasyLobbyResponse,
    MatchCardData,
    MatchInfo,
    TeamInfo,
    MegaPoolInfo,
    CurrencyAmount,
    TickerItem,
    JoinContestRequest
)
from app.core.exceptions import BadRequestException


class FantasyService:
    CONTENT_VERSION: str = "20261122_v1"

    @classmethod
    def get_public_lobby(cls, session: Session, currency_code: str = "INR") -> Tuple[str, FantasyLobbyResponse]:
        stmt = (
            select(FantasyMatch)
            .options(selectinload(FantasyMatch.contests))
            .order_by(FantasyMatch.start_at.asc())
        )
        matches = session.execute(stmt).scalars().all()

        match_cards: List[MatchCardData] = []
        for match in matches:
            contest = match.contests[0] if match.contests else None
            if not contest:
                continue

            card = MatchCardData(
                variant="UPCOMING" if match.status == "UPCOMING" else "LIVE_SCORE",
                match=MatchInfo(
                    matchId=match.match_id,
                    displayName=match.display_name,
                    competitionName=match.competition_name,
                    startAt=int(match.start_at.timestamp() * 1000),
                    isLineup=match.is_lineup_announced,
                    home=TeamInfo(shortName=match.home_team_code, logoUrl=match.home_team_logo or "/images/teams/ind.png"),
                    away=TeamInfo(shortName=match.away_team_code, logoUrl=match.away_team_logo or "/images/teams/aus.png")
                ),
                mega=MegaPoolInfo(
                    megaPoolId=contest.contest_id,
                    currentPrizePool=CurrencyAmount(amount=str(int(contest.current_prize_pool)), currencyCode=currency_code),
                    maxPrizePool=CurrencyAmount(amount=str(int(contest.max_prize_pool)), currencyCode=currency_code),
                    entryFee=CurrencyAmount(amount=str(int(contest.entry_fee)), currencyCode=currency_code),
                    firstPlacePrize=CurrencyAmount(amount=str(int(contest.first_prize)), currencyCode=currency_code),
                    filledSpots=contest.filled_spots,
                    currentCapacity=contest.current_capacity,
                    maxSpots=contest.max_spots,
                    capacitys=[5000, 10000, 20000, 50000]
                ),
                registrationClosesAt=int(match.registration_closes_at.timestamp() * 1000),
                viewer={"freePassAvailable": True},
                spin={"isSpin": True, "slots": [1, 2, 3]},
                ticker=[
                    TickerItem(
                        text="Player 8492 won ₹5,000 in Mega Contest!",
                        amount=CurrencyAmount(amount="5000", currencyCode=currency_code)
                    ),
                    TickerItem(
                        text="Player 1042 won ₹25,000 in 1st Rank Prize!",
                        amount=CurrencyAmount(amount="25000", currencyCode=currency_code)
                    )
                ]
            )
            match_cards.append(card)

        etag = f'W/"lobby-v3-{cls.CONTENT_VERSION}"'
        response_data = FantasyLobbyResponse(
            contentVersion=cls.CONTENT_VERSION,
            serverTime=int(time.time() * 1000),
            refreshAfterMs=30000,
            data=match_cards
        )
        return etag, response_data

    @classmethod
    def join_contest(cls, session: Session, user_id: int, req: JoinContestRequest) -> Dict[str, Any]:
        stmt = select(FantasyContest).where(FantasyContest.contest_id == req.contestId)
        contest = session.execute(select(FantasyContest).where(FantasyContest.contest_id == req.contestId)
                          .with_for_update()).scalars().first()
        if not contest:
            raise BadRequestException("Fantasy contest not found")

        if contest.filled_spots >= contest.max_spots:
            raise BadRequestException("Contest spots are completely filled")

        fee = float(contest.entry_fee)

        wallet_stmt = select(Wallet).where(Wallet.user_id == user_id)
        wallet = session.execute(select(Wallet).where(Wallet.user_id == user_id).with_for_update()).scalars().first()
        fee = Decimal(str(contest.entry_fee)).quantize(Decimal("0.01"))
        cash = min(Decimal(wallet.cash_balance), fee); bonus = fee - cash
        if Decimal(wallet.bonus_balance) < bonus:
            raise BadRequestException(f"Insufficient funds for entry fee (Required: ₹{fee:.2f})")
        wallet.cash_balance = Decimal(wallet.cash_balance) - cash
        wallet.bonus_balance = Decimal(wallet.bonus_balance) - bonus
        if not wallet:
            raise BadRequestException("User wallet not found")

        total_balance = float(wallet.cash_balance + wallet.bonus_balance)
        if total_balance < fee:
            raise BadRequestException(f"Insufficient funds for entry fee (Required: ₹{fee:.2f})")

        if float(wallet.cash_balance) >= fee:
            wallet.cash_balance = float(wallet.cash_balance) - fee
        else:
            diff = fee - float(wallet.cash_balance)
            wallet.cash_balance = 0.00
            wallet.bonus_balance = float(wallet.bonus_balance) - diff

        contest.filled_spots += 1

        entry = FantasyEntry(
            contest_id=contest.contest_id,
            user_id=user_id,
            lineup_payload=json.dumps({"team": req.team or [], "captain": req.captain, "viceCaptain": req.viceCaptain}),
            total_fantasy_points=0.00
        )
        session.add(entry)
        session.commit()

        return {
            "status": 200,
            "entryId": entry.id,
            "contestId": contest.contest_id,
            "filledSpots": contest.filled_spots,
            "message": "Successfully joined contest"
        }

    @classmethod
    def spin_free_pass(cls, session: Session, user_id: int) -> Dict[str, Any]:
        import random
        prizes = [
            {"type": "FREE_PASS", "value": 5.0, "text": "₹5 Free Cricket Pass"},
            {"type": "BONUS_CASH", "value": 10.0, "text": "₹10 Bonus Cash"},
            {"type": "DISCOUNT_VOUCHER", "value": 2.0, "text": "50% Entry Discount"},
            {"type": "FREE_PASS", "value": 25.0, "text": "Mega Contest Free Pass"}
        ]
        won_prize = random.choice(prizes)

        if won_prize["type"] == "BONUS_CASH":
            wallet_stmt = select(Wallet).where(Wallet.user_id == user_id)
            wallet = session.execute(wallet_stmt).scalars().first()
            if wallet:
                wallet.bonus_balance = float(wallet.bonus_balance) + won_prize["value"]
                session.commit()

        return {
            "status": 200,
            "prize": won_prize,
            "message": f"Congratulations! You won: {won_prize['text']}"
        }
