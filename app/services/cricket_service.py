import logging
import json
import math
from re import match
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal
from typing import Any, Dict, List, Optional

from alembic.command import history
import httpx
from sqlalchemy import and_, desc, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.core.compliance_guard import ComplianceGuard
from app.core.exceptions import AppException, BadRequestException
from app.models.betting import Bet
from app.models.cricket import CricketBet, CricketMatch, CricketFantasySnapshot
from app.models.user import User
from app.models.vip import UserVipProgress
from app.models.wallet import Wallet, WalletEntryType
from app.services.wallet_ledger_service import WalletLedgerService
from app.services.cricket_exchange import calculate as calculate_exchange_bet, predict_match, prices as exchange_prices
# Live-score engine: _score_for, _to_match_dict, sync_live_matches and their helpers live here.
from app.services.cricket_live_mixin import CricketLiveMixin 

from app.services.cricket_exchange import (calculate as calculate_exchange_bet, calculate_exact,
    predict_match, prices as exchange_prices, cached_ratings_map, lay_from_back, settle as settle_bet, void_refund)
from app.services.cricket_live_mixin import (CricketLiveMixin, PROVIDER_MATCH_PREFIX,
    CRICAPI_CURRENT_MATCHES, CRICAPI_MATCH_INFO)
MAX_LAY_LIABILITY = Decimal(str(getattr(settings, "CRICKET_MAX_LIABILITY", 100000)))

logger = logging.getLogger("cricket_service")
PROVIDER_MATCH_PREFIX = "cric_api_"
CRICAPI_CURRENT_MATCHES = "https://api.cricapi.com/v1/currentMatches"
CRICAPI_MATCH_INFO = "https://api.cricapi.com/v1/match_info"
CRICAPI_FANTASY_ENDPOINTS = {
    "squad": "https://api.cricapi.com/v1/match_squad",
    "scorecard": "https://api.cricapi.com/v1/match_scorecard",
    "points": "https://api.cricapi.com/v1/match_points",
}
CRICKET_LOCAL_TZ = ZoneInfo("Asia/Kolkata")
MODEL_PRICE_TOLERANCE = 0.0011  # Model quotes are displayed to three decimal places.


def cricket_market_bettability(
    match: CricketMatch,
    market_type: str,
    odds_home: Optional[float],
    odds_away: Optional[float],
    price_source: Optional[str],
    *,
    winner: Optional[str] = None,
    market_status: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Single server-side rule for market availability and display status."""
    market_type = market_type.upper()
    state = (market_status or "").upper()
    if (match.is_completed or match.category == "COMPLETED" or winner
            or state in {"SETTLED", "VOID", "CLOSED"}):
        status = "VOID" if state == "VOID" or (match.is_completed and not winner) else "SETTLED"
        return {"status": status, "bettable": False, "reason": "MARKET_CLOSED",
                "message": "This market is closed."}

    current_time = now or datetime.utcnow()
    scheduled = match.scheduled_at
    if scheduled and scheduled.tzinfo is not None:
        scheduled = scheduled.astimezone(timezone.utc).replace(tzinfo=None)
    has_started = bool(scheduled and scheduled <= current_time)
    if match.is_live or match.category == "LIVE" or has_started:
        return {"status": "SUSPENDED", "bettable": False, "reason": "MATCH_LIVE",
                "message": "This match has started; pre-match betting is suspended."}

    if market_type == "TOSS_WINNER":
        return {"status": "SUSPENDED", "bettable": False, "reason": "ODDS_NOT_SUPPLIED",
                "message": "Toss Winner odds are not supplied; this market is unavailable."}
    if market_type != "MATCH_WINNER":
        return {"status": "SUSPENDED", "bettable": False, "reason": "MARKET_CLOSED",
                "message": "This market is closed."}

    source = (price_source or "").casefold()
    if source not in {"model", "exchange"}:
        return {"status": "SUSPENDED", "bettable": False, "reason": "ODDS_UNAVAILABLE",
                "message": "Model odds are unavailable for this match."}
    valid_prices = all(
        value is not None and math.isfinite(float(value)) and float(value) > 1.0
        for value in (odds_home, odds_away)
    )
    if not valid_prices:
        return {"status": "SUSPENDED", "bettable": False, "reason": "ODDS_UNAVAILABLE",
                "message": "Model odds are unavailable for this match."}
    return {"status": "OPEN", "bettable": True, "reason": None, "message": None}


def _raise_market_unavailable(availability: Dict[str, Any]) -> None:
    codes = {
        "MATCH_LIVE": "ERR_CRICKET_MATCH_LIVE",
        "ODDS_NOT_SUPPLIED": "ERR_CRICKET_ODDS_NOT_SUPPLIED",
        "MARKET_CLOSED": "ERR_CRICKET_MARKET_CLOSED",
        "ODDS_UNAVAILABLE": "ERR_CRICKET_ODDS_UNAVAILABLE",
    }
    raise AppException(status=409, message=availability["message"],
                       message_code=codes.get(availability["reason"], "ERR_CRICKET_ODDS_UNAVAILABLE"))


class CricketService(CricketLiveMixin):
    """CricAPI-backed cricket state and result settlement.

    Fixtures, scores, and results are provider-backed. Pre-match prices come from the
    local format-specific Elo estimate; in-play markets remain suspended because the
    feed does not expose enough structured innings state for safe live pricing.

    Live syncing (adaptive polling, quota guard, match_info refresh) is implemented in
    CricketLiveMixin; the SSE push layer in cricket_live_stream.py calls
    CricketService.sync_live_matches / _to_match_dict.
    """

    @staticmethod
    def _team_code(team: Dict[str, Any]) -> str:
        return str(team.get("shortname") or team.get("name") or "")[:20].strip()

    @classmethod
    def get_prediction(cls, session: Session, match_id: str) -> Dict[str, Any]:
        match = session.get(CricketMatch, match_id)
        if not match or not match.id.startswith(PROVIDER_MATCH_PREFIX):
            raise BadRequestException("Match not found in the verified cricket feed")
        prediction = predict_match([], match, cached_ratings_map(session))
        prediction["prices"] = {
            team: exchange_prices(probability)
            for team, probability in prediction["probabilities"].items()
        }
        prediction["dataNote"] = "Uses completed provider-backed results stored locally; no scorecard or player data is available in this model."
        return prediction

    @staticmethod
    def calculate_bet(bet_type: str, stake: float, odds: float) -> Dict[str, Any]:
        try:
            result = calculate_exchange_bet(bet_type.upper(), stake, odds)
        except (ValueError, AttributeError) as exc:
            raise BadRequestException(str(exc)) from exc
        result.update({"betType": bet_type.upper(), "stake": round(stake, 2), "odds": round(odds, 3)})
        return result

    @staticmethod
    def get_exposure(session: Session, user_id: int, match_id: str, market_type: str) -> Dict[str, Any]:
        market_type = market_type.upper()
        if market_type not in {"MATCH_WINNER", "TOSS_WINNER"}:
            raise BadRequestException("marketType must be MATCH_WINNER or TOSS_WINNER")
        match = session.get(CricketMatch, match_id)
        if not match:
            raise BadRequestException("Match not found")
        bets = session.query(CricketBet).filter(
            CricketBet.user_id == user_id, CricketBet.match_id == match_id,
            CricketBet.market_type == market_type, CricketBet.status == "PENDING",
        ).all()
        pnl = {match.home_code.upper(): Decimal("0.00"), match.away_code.upper(): Decimal("0.00")}
        for bet in bets:
            stake, odds, liability = Decimal(bet.bet_amount), Decimal(str(bet.odds)), Decimal(bet.liability)
            for outcome in pnl:
                wins = bet.selected_team.upper() == outcome
                if bet.bet_type == "BACK":
                    pnl[outcome] += (stake * (odds - 1)) if wins else -stake
                else:
                    pnl[outcome] += -liability if wins else stake
        return {"matchId": match_id, "marketType": market_type, "pendingBets": len(bets),
                "potentialProfitLossByWinner": {team: round(float(value), 2) for team, value in pnl.items()},
                "maximumLiability": round(sum(float(b.liability) for b in bets), 2)}


    @staticmethod
    def _parse_datetime(value: Any) -> Optional[datetime]:
        if not value:
            return None
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
            return parsed
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _current_match_list(payload: Any) -> List[Dict[str, Any]]:
        """Validate CricAPI's envelope and normalize its documented list variants."""
        if not isinstance(payload, dict):
            raise AppException(status=503, message="CricAPI returned an invalid response envelope.", message_code="ERR_CRICKET_PROVIDER_RESPONSE")

        provider_status = str(payload.get("status") or "").strip().casefold()
        if provider_status != "success":
            # CricAPI uses status=failure for invalid keys, exhausted credits, and
            # unavailable endpoints. Report the actionable class without echoing
            # arbitrary provider content or credentials to logs/clients.
            reason = " ".join(str(payload.get(key) or "") for key in ("reason", "message", "error")).casefold()
            if any(term in reason for term in ("api key", "apikey", "unauthor", "invalid key", "not authorized")):
                message = "CricAPI rejected CRICKET_API_KEY. Check that the key is active and permitted to call currentMatches."
                code = "ERR_CRICKET_PROVIDER_AUTH"
            elif any(term in reason for term in ("limit", "quota", "credit", "hits")):
                message = "CricAPI request quota is exhausted. Check the provider account limits and retry after they reset."
                code = "ERR_CRICKET_PROVIDER_QUOTA"
            else:
                message = "CricAPI reported a provider failure. Check the provider account and currentMatches endpoint availability."
                code = "ERR_CRICKET_PROVIDER_FAILURE"
            logger.warning("CricAPI currentMatches rejected request (status=%s, response_keys=%s)",
                           provider_status or "missing", sorted(str(key) for key in payload.keys()))
            raise AppException(status=503, message=message, message_code=code)

        data = payload.get("data")
        # A successful no-fixtures response may be null or an empty list. Some
        # CricAPI deployments wrap the list under one of these documented names.
        if data is None:
            return []
        if isinstance(data, list):
            return [match for match in data if isinstance(match, dict)]
        if isinstance(data, dict):
            for key in ("matches", "matchList", "currentMatches"):
                match_list = data.get(key)
                if isinstance(match_list, list):
                    return [match for match in match_list if isinstance(match, dict)]

        logger.warning("CricAPI currentMatches response shape changed (data_type=%s, data_keys=%s)",
                       type(data).__name__, sorted(str(key) for key in data.keys()) if isinstance(data, dict) else [])
        raise AppException(status=503, message="CricAPI returned an unsupported currentMatches data format.", message_code="ERR_CRICKET_PROVIDER_RESPONSE")

    # NOTE: _score_for now comes from CricketLiveMixin (multi-innings aware).

    @classmethod
    def _map_provider_match(cls, item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        external_id = str(item.get("id") or "").strip()
        teams = item.get("teamInfo")
        if not external_id or not isinstance(teams, list) or len(teams) < 2:
            return None
        first, second = teams[0], teams[1]
        if not isinstance(first, dict) or not isinstance(second, dict):
            return None
        home_code, away_code = cls._team_code(first), cls._team_code(second)
        home_name = str(first.get("name") or home_code)[:100]
        away_name = str(second.get("name") or away_code)[:100]
        if not home_code or not away_code:
            return None

        started = bool(item.get("matchStarted"))
        ended = bool(item.get("matchEnded"))
        scheduled = cls._parse_datetime(item.get("dateTimeGMT") or item.get("date"))
        # CricAPI supplies GMT timestamps; fixture-day labels follow the product's
        # Indian match-day timezone, independent of the server's local timezone.
        category = "COMPLETED" if ended else "LIVE" if started else "TODAY"
        if not started and scheduled:
            local_today = datetime.now(timezone.utc).astimezone(CRICKET_LOCAL_TZ).date()
            local_match_day = scheduled.replace(tzinfo=timezone.utc).astimezone(CRICKET_LOCAL_TZ).date()
            days_until = (local_match_day - local_today).days
            if days_until == 1:
                category = "TOMORROW"
            elif days_until > 1:
                category = "UPCOMING"
        status = str(item.get("status") or ("Completed" if ended else "Live" if started else "Scheduled"))[:100]
        toss_winner = cls._find_winner(item.get("tossWinner"), home_code, home_name, away_code, away_name)
        match_winner = cls._find_winner(item.get("matchWinner"), home_code, home_name, away_code, away_name)
        return {
            "id": PROVIDER_MATCH_PREFIX + external_id,
            "external_id": external_id,
            "category": category,
            "tournament": str(item.get("series") or item.get("name") or "Cricket")[:150],
            "match_type": str(item.get("matchType") or "Unknown")[:20].upper(),
            "stadium": str(item.get("venue") or "Venue unavailable")[:150],
            "stadium_image": "",
            "start_time": scheduled.strftime("%d %b %Y, %H:%M UTC") if scheduled else "Schedule unavailable",
            "scheduled_at": scheduled,
            "status_text": status,
            "live_summary": status if started and not ended else None,
            "home_code": home_code,
            "home_name": home_name,
            "home_logo": str(first.get("img") or "")[:255],
            "home_flag": "🏏",
            "home_score": cls._score_for(home_name, item.get("score"), home_code),
            "away_code": away_code,
            "away_name": away_name,
            "away_logo": str(second.get("img") or "")[:255],
            "away_flag": "🏏",
            "away_score": cls._score_for(away_name, item.get("score"), away_code),
            "toss_winner": toss_winner,
            "match_winner": match_winner,
            "is_live": started and not ended,
            "is_completed": ended,
            "fantasy_enabled": bool(item.get("fantasyEnabled")),
        }

    @classmethod
    def _market(cls, market_id: str, title: str, odds_home: Optional[float], odds_away: Optional[float], winner: Optional[str], result_status: str, match: CricketMatch, market_type: str) -> Dict[str, Any]:
        price_source = "model" if market_type == "MATCH_WINNER" else None
        availability = cricket_market_bettability(
            match, market_type, odds_home, odds_away, price_source,
            winner=winner, market_status=result_status,
        )
        return {
            "marketId": market_id,
            "title": title,
            "homeOdds": odds_home,
            "awayOdds": odds_away,
            "isSettled": availability["status"] in {"SETTLED", "VOID"},
            "winningTeam": winner,
            "status": availability["status"],
            # Keep the legacy field for client compatibility. These are model
            # prices, not an external exchange order book or liquidity feed.
            "exchangeEnabled": availability["bettable"],
            "orderPlacementEnabled": availability["bettable"],
            "availabilityReason": availability["reason"],
            "exchangeQuotes": {
                "home": cls._quote_from_back(odds_home),
                "away": cls._quote_from_back(odds_away),
            },
            "liquidity": None,
            "priceSource": price_source if availability["bettable"] else None,
        }

    @staticmethod
    def _quote_from_back(back):
        if back is None:
            return {"back": None, "lay": None}
        return {"back": float(back), "lay": lay_from_back(back)}

    @staticmethod
    def _apply_prediction_prices(session: Session, match: CricketMatch, ratings_map=None) -> Optional[Dict[str, Any]]:
        initial = cricket_market_bettability(
            match, "MATCH_WINNER", None, None, None,
            winner=match.match_winner, market_status=match.match_status,
        )
        if initial["reason"] in {"MARKET_CLOSED", "MATCH_LIVE"}:
            match.match_home_odds = match.match_away_odds = None
            if match.match_status not in {"SETTLED", "VOID"}:
                match.match_status = "SUSPENDED"
            return None
        if ratings_map is None:
            ratings_map = cached_ratings_map(session)
        prediction = predict_match([], match, ratings_map)
        try:
            home = exchange_prices(prediction["probabilities"][match.home_code.upper()])
            away = exchange_prices(prediction["probabilities"][match.away_code.upper()])
        except (KeyError, TypeError, ValueError):
            match.match_home_odds = match.match_away_odds = None
            if match.match_status not in {"SETTLED", "VOID"}:
                match.match_status = "SUSPENDED"
            return prediction
        availability = cricket_market_bettability(
            match, "MATCH_WINNER", home["back"], away["back"], "model",
            winner=match.match_winner, market_status=match.match_status,
        )
        if availability["bettable"]:
            match.match_home_odds, match.match_away_odds = home["back"], away["back"]
            match.match_status = "OPEN"
        else:
            match.match_home_odds = match.match_away_odds = None
            if match.match_status not in {"SETTLED", "VOID"}:
                match.match_status = "SUSPENDED"
        return prediction

    # NOTE: _to_match_dict now comes from CricketLiveMixin (live-interval-aware staleness).

    @classmethod
    def get_matches(cls, session: Session, category: Optional[str] = None) -> List[Dict[str, Any]]:
        query = session.query(CricketMatch).filter(CricketMatch.id.like(f"{PROVIDER_MATCH_PREFIX}%"))
        if category and category.upper() == "LIVE":
            # Only authoritative, currently running provider matches belong in-play.
            query = query.filter(CricketMatch.is_live.is_(True), CricketMatch.is_completed.is_(False), CricketMatch.category == "LIVE")
        elif category and category.upper() != "ALL":
            query = query.filter(CricketMatch.category == category.upper())
        # Only today's and yesterday's matches (plus anything currently live).
        window_start, window_end = cls._display_window_utc()
        query = query.filter(or_(
            CricketMatch.is_live.is_(True),
            and_(CricketMatch.scheduled_at >= window_start, CricketMatch.scheduled_at < window_end),
        ))
        matches = query.all()
        ratings_map = cached_ratings_map(session)
        for match in matches:
            cls._apply_prediction_prices(session, match, ratings_map)
        # Keep live/today first, then upcoming (nearest first), then historical
        # results newest first. The timestamp is stored in UTC-naive form.
        today = datetime.now(timezone.utc).astimezone(CRICKET_LOCAL_TZ).date()
        def ordering(match: CricketMatch):
            ts = match.scheduled_at.replace(tzinfo=timezone.utc).timestamp() if match.scheduled_at else 0
            is_in_play = bool(match.is_live and not match.is_completed)
            return (0 if is_in_play else 1, -ts)
        matches.sort(key=ordering)
        response = [cls._to_match_dict(match) for match in matches]
        session.rollback()          
        return response

    @classmethod
    def get_match_by_id(cls, session: Session, match_id: str) -> Optional[Dict[str, Any]]:
        match = session.query(CricketMatch).filter(
            CricketMatch.id == match_id,
            CricketMatch.id.like(f"{PROVIDER_MATCH_PREFIX}%"),
        ).with_for_update().first()
        if match:
            cls._apply_prediction_prices(session, match)
        if not match:
            return None
        response = cls._to_match_dict(match)
        if session.is_modified(match, include_collections=False):
            session.commit()
        return response

    @classmethod
    def _settle_market(cls, session, match, market_type, winning_team, void=False):
        events = []
        if not void and not winning_team:
            return events                      # never settle without a verified result
        bets = session.execute(select(CricketBet).where(
            CricketBet.match_id == match.id, CricketBet.market_type == market_type,
            CricketBet.status == "PENDING").order_by(CricketBet.user_id, CricketBet.id).with_for_update()).scalars().all()
        master_ids = [bet.master_bet_id for bet in bets if bet.master_bet_id]
        masters = session.scalars(select(Bet).where(Bet.id.in_(master_ids))
            .order_by(Bet.id).with_for_update()).all() if master_ids else []
        masters_by_id = {master.id: master for master in masters}
        wallet_users = sorted({bet.user_id for bet in bets})
        wallets = session.execute(select(Wallet).where(Wallet.user_id.in_(wallet_users))
            .order_by(Wallet.user_id).with_for_update()
            .execution_options(populate_existing=True)).scalars().all() if wallet_users else []
        wallets_by_user = {wallet.user_id: wallet for wallet in wallets}
        for bet in bets:
            wallet = wallets_by_user.get(bet.user_id)
            if not wallet:
                logger.error("Cannot settle cricket bet %s: wallet missing", bet.bet_uuid)
                continue
            now, stake = datetime.utcnow(), Decimal(bet.bet_amount)
            if void:
                refund = void_refund(bet.cash_stake, bet.bonus_stake)      # exactly what was debited (LAY: liability!)
                for field, amount in (("cash_balance", bet.cash_stake), ("bonus_balance", bet.bonus_stake)):
                    if amount:
                        WalletLedgerService.refund(session, wallet.id, field, amount, WalletEntryType.BET_REFUND,
                            f"cricket:{bet.id}:refund", "CRICKET_BET", str(bet.id))
                wallet.wager_requirement = Decimal(wallet.wager_requirement) + stake
                wallet.lifetime_bet = max(Decimal("0.00"), Decimal(wallet.lifetime_bet) - stake)
                bet.refund_amount, bet.win_amount, bet.multiplier = refund, Decimal("0.00"), 0
                bet.status, bet.winning_team, pnl, master_status = "REFUNDED", None, Decimal("0.00"), "CANCELLED"
            else:
                selection_won = bet.selected_team.casefold() == str(winning_team).casefold()
                pnl, payout = settle_bet(bet.bet_type, stake, Decimal(str(bet.odds)), Decimal(bet.liability), selection_won)
                if payout:
                    WalletLedgerService.credit(session, wallet.id, "cash_balance", payout, WalletEntryType.BET_PAYOUT,
                        f"cricket:{bet.id}:payout", "CRICKET_BET", str(bet.id))
                if pnl > 0:
                    wallet.lifetime_win = Decimal(wallet.lifetime_win) + pnl
                    wallet.best_win = max(Decimal(wallet.best_win), pnl)
                    wallet.best_multiplier = max(Decimal(wallet.best_multiplier), Decimal(str(bet.odds)))
                bet.actual_profit_loss, bet.win_amount, bet.refund_amount = pnl, payout, Decimal("0.00")
                bet.multiplier = Decimal(str(bet.odds)) if pnl > 0 else Decimal("0.00")
                bet.status, bet.winning_team, master_status = ("WON" if pnl > 0 else "LOST"), winning_team, "SETTLED"
            bet.settled_at = now
            if bet.master_bet_id:
                master = masters_by_id.get(bet.master_bet_id)
                if master:
                    master.status, master.win_amount, master.refund_amount = master_status, bet.win_amount, bet.refund_amount
                    master.actual_profit_loss, master.multiplier, master.settled_at = pnl, bet.multiplier, now
                    master.result = "VOID" if void else str(winning_team)
            events.append({"userId": bet.user_id, "betId": bet.id, "status": bet.status,
                            "cash": float(wallet.cash_balance), "deposit": float(wallet.deposit_balance),
                            "bonus": float(wallet.bonus_balance), "wagerReq": float(wallet.wager_requirement),
                            "balance": float(wallet.cash_balance + wallet.bonus_balance)})
            from app.repositories.outbox import producer_enabled, add_outbox_event
            if producer_enabled("CRICKET_SETTLEMENT"):
                add_outbox_event(session, aggregate_type="cricket_bet", aggregate_id=bet.id,
                    event_type="CRICKET_SETTLEMENT", dedup_key=f"cricket-settlement:{bet.id}",
                    payload={"userId": bet.user_id, "message": {"code": "UPD_BALANCE",
                        "data": {"cash": round(float(wallet.cash_balance), 2),
                                 "deposit": round(float(wallet.deposit_balance), 2),
                                 "bonus": round(float(wallet.bonus_balance), 2),
                                 "wagerReq": round(float(wallet.wager_requirement), 2),
                                 "balance": round(float(wallet.cash_balance + wallet.bonus_balance), 2)}}})
        # The caller can settle again before committing with autoflush disabled.
        # Persist the final statuses alongside the ledger rows within its transaction.
        if events:
            session.flush()
        return events

    @classmethod
    def place_bet(cls, session: Session, user_id: int, match_id: str, market_type: str, selected_team: str,
                  odds: float, bet_amount: float, idempotency_key: Optional[str] = None,
                  ip_address: Optional[str] = None, bet_type: str = "BACK", commit: bool = True) -> Dict[str, Any]:
        if not math.isfinite(bet_amount) or not math.isfinite(odds):
            raise BadRequestException("Invalid bet amount or odds")
        if bet_amount < 50 or bet_amount > 50000 or odds <= 1:
            raise BadRequestException("Bet amount or odds are outside the allowed range")
        market_type = market_type.upper()
        bet_type = bet_type.upper()
        if bet_type not in {"BACK", "LAY"}:
            raise BadRequestException("betType must be BACK or LAY")
        if market_type not in {"TOSS_WINNER", "MATCH_WINNER"}:
            raise BadRequestException("marketType must be TOSS_WINNER or MATCH_WINNER")

        if idempotency_key:
            existing = session.execute(select(CricketBet).where(CricketBet.user_id == user_id, CricketBet.idempotency_key == idempotency_key)).scalars().first()
            if existing:
                if existing.match_id != match_id or existing.market_type != market_type or existing.selected_team.casefold() != selected_team.casefold() or Decimal(existing.bet_amount) != Decimal(str(bet_amount)) or existing.bet_type != bet_type or not math.isclose(existing.odds, odds, rel_tol=0, abs_tol=0.0001):
                    raise BadRequestException("Idempotency key has already been used for a different request")
                wallet = session.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().first()
                return cls._bet_response(existing, wallet, "Returning the original cricket bet.")

        user = session.execute(select(User).where(User.id == user_id)).scalars().first()
        if not user:
            raise BadRequestException("User profile not found")
        if user.status != "ACTIVE":
            raise AppException(status=403, message="Account is restricted or inactive", message_code="ERR_USER_NOT_ACTIVE")
        if not user.age_verified:
            raise AppException(status=403, message="Strictly 18+ only. Please complete age verification before placing cricket predictions.", message_code="ERR_AGE_RESTRICTION")
        ComplianceGuard.verify_jurisdiction(user.state)
        ComplianceGuard.check_self_exclusion(session, user_id)

        match = session.execute(select(CricketMatch).where(CricketMatch.id == match_id, CricketMatch.id.like(f"{PROVIDER_MATCH_PREFIX}%")).with_for_update()).scalars().first()
        if not match:
            raise BadRequestException("Match not found in the verified live data feed")
        team = selected_team.strip().upper()
        if team not in {match.home_code.upper(), match.away_code.upper()}:
            raise BadRequestException("Selected team is not participating in this match")
        if market_type == "TOSS_WINNER":
            availability = cricket_market_bettability(
                match, market_type, match.toss_home_odds, match.toss_away_odds, None,
                winner=match.toss_winner, market_status=match.toss_status,
            )
            if not availability["bettable"]:
                _raise_market_unavailable(availability)

        model_quotes = None
        try:
            prediction = predict_match([], match, cached_ratings_map(session))
            model_quotes = {
                team_code: exchange_prices(prediction["probabilities"][team_code])
                for team_code in (match.home_code.upper(), match.away_code.upper())
            }
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            model_quotes = None

        home_price = model_quotes[match.home_code.upper()]["back"] if model_quotes else None
        away_price = model_quotes[match.away_code.upper()]["back"] if model_quotes else None
        availability = cricket_market_bettability(
            match, market_type, home_price, away_price, "model",
            winner=match.match_winner, market_status=match.match_status,
        )
        if not availability["bettable"]:
            _raise_market_unavailable(availability)

        # Use the same three-decimal model quote construction as the response
        # serializer and persist its effective status under the match lock.
        match.match_home_odds, match.match_away_odds = home_price, away_price
        match.match_status = availability["status"]
        market_odds = model_quotes[team][bet_type.casefold()]
        if not math.isclose(float(market_odds), odds, rel_tol=0, abs_tol=MODEL_PRICE_TOLERANCE):
            raise BadRequestException(
                "Market price changed. Refresh the match before placing a bet.",
                message_code="ERR_CRICKET_PRICE_CHANGED",
            )

        wallet = WalletLedgerService.lock_for_user(session, user_id)
        amount = Decimal(str(bet_amount)).quantize(Decimal("0.01"))
        # calculation = calculate_exchange_bet(bet_type, float(amount), float(market_odds))
        calculation = calculate_exact(bet_type, amount, Decimal(str(market_odds)))
        reserved = calculation["liability"]
        if reserved > MAX_LAY_LIABILITY:
            raise BadRequestException("Maximum liability per bet exceeded")
        # reserved = Decimal(str(calculation["liability"])).quantize(Decimal("0.01"))
        cash_stake = min(Decimal(wallet.cash_balance), reserved)
        bonus_stake = reserved - cash_stake
        if cash_stake + Decimal(wallet.bonus_balance) < reserved:
            raise BadRequestException("Insufficient wallet funds")
        wallet.wager_requirement = max(Decimal("0.00"), Decimal(wallet.wager_requirement) - amount)
        wallet.lifetime_bet = Decimal(wallet.lifetime_bet) + amount
        vip = session.execute(select(UserVipProgress).where(UserVipProgress.user_id == user_id).with_for_update()).scalars().first()
        if vip:
            vip.current_experience += int(amount * 100)

        bet = CricketBet(
            bet_uuid=f"cric_{uuid.uuid4().hex}", user_id=user_id, match_id=match.id,
            market_type=market_type, selected_team=team, odds=float(market_odds),
            bet_type=bet_type, bet_amount=amount, cash_stake=cash_stake, bonus_stake=bonus_stake,
            liability=reserved, potential_profit=calculation["potentialProfit"],
            win_amount=Decimal("0.00"), refund_amount=Decimal("0.00"), multiplier=0,
            status="PENDING", winning_team=None, idempotency_key=idempotency_key,
            ip_address=ip_address, placed_at=datetime.utcnow(), settled_at=None,
        )
        session.add(bet)
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            if idempotency_key:
                existing = session.execute(select(CricketBet).where(CricketBet.user_id == user_id, CricketBet.idempotency_key == idempotency_key)).scalars().first()
                if existing:
                    wallet = session.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().first()
                    return cls._bet_response(existing, wallet, "Duplicate request ignored; returning the original bet.")
            raise BadRequestException("Bet could not be recorded safely. Please refresh and try again.")
        market_label = "Toss Winner" if market_type == "TOSS_WINNER" else "Match Winner"
        master = Bet(
            user_id=user_id, provider_id="CRICX_LIVE", game_id=f"cric_{match.id}_{market_type.lower()}",
            game_name=f"Cricket: {match.home_code} vs {match.away_code} ({market_label} - {team})",
            game_type=market_type, round_number=match.id,
            selected_option=f"{team} · {bet_type}",
            idempotency_key=idempotency_key,
            bet_amount=reserved, win_amount=Decimal("0.00"), refund_amount=Decimal("0.00"),
            multiplier=Decimal("0.00"), status="PENDING", placed_at=bet.placed_at, settled_at=None,
        )
        session.add(master)
        session.flush()
        bet.master_bet_id = master.id
        for field, stake in (("cash_balance", cash_stake), ("bonus_balance", bonus_stake)):
            if stake:
                WalletLedgerService.debit(session, wallet.id, field, stake, WalletEntryType.BET_DEBIT,
                    f"cricket:{bet.id}:stake", "CRICKET_BET", str(bet.id))
        try:
            if commit:
                session.commit()
            else:
                session.flush()
        except IntegrityError:
            session.rollback()
            if idempotency_key:
                existing = session.execute(select(CricketBet).where(CricketBet.user_id == user_id, CricketBet.idempotency_key == idempotency_key)).scalars().first()
                if existing:
                    wallet = session.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().first()
                    return cls._bet_response(existing, wallet, "Duplicate request ignored; returning the original bet.")
            raise BadRequestException("Bet could not be recorded safely. Please refresh and try again.")
        session.refresh(bet)
        return cls._bet_response(bet, wallet, "Bet accepted and pending the official provider result.")

    @staticmethod
    def _bet_response(bet: CricketBet, wallet: Optional[Wallet], message: str) -> Dict[str, Any]:
        cash = float(wallet.cash_balance) if wallet else 0.0
        bonus = float(wallet.bonus_balance) if wallet else 0.0
        return {
            "betId": bet.id, "betUuid": bet.bet_uuid, "matchId": bet.match_id,
            "marketType": bet.market_type, "selectedTeam": bet.selected_team,
            "betType": bet.bet_type, "liability": float(bet.liability),
            "potentialProfit": float(bet.potential_profit),
            "winningTeam": bet.winning_team, "odds": float(bet.odds),
            "betAmount": float(bet.bet_amount), "winAmount": float(bet.win_amount),
            "refundAmount": float(bet.refund_amount), "isWon": bet.status == "WON",
            "settled": bet.status in {"WON", "LOST", "REFUNDED"}, "status": bet.status,
            "newBalance": cash + bonus, "cashBalance": cash, "bonusBalance": bonus,
            "message": message,
        }

    @classmethod
    def get_user_bets(cls, session: Session, user_id: int, market_type: Optional[str] = None,
                      status: Optional[str] = None, limit: int = 20, offset: int = 0) -> Dict[str, Any]:
        query = session.query(CricketBet).options(selectinload(CricketBet.match)).filter(CricketBet.user_id == user_id)
        if market_type and market_type.upper() != "ALL":
            query = query.filter(CricketBet.market_type == market_type.upper())
        if status and status.upper() != "ALL":
            query = query.filter(CricketBet.status == status.upper())
        total = query.count()
        bets = query.order_by(desc(CricketBet.placed_at)).limit(limit).offset(offset).all()
        results = []
        for bet in bets:
            match = bet.match
            results.append({
                "id": bet.id, "betUuid": bet.bet_uuid, "matchId": bet.match_id,
                "marketType": bet.market_type, "selectedTeam": bet.selected_team,
                "betType": bet.bet_type, "liability": float(bet.liability),
                "winningTeam": bet.winning_team, "odds": float(bet.odds),
                "betAmount": float(bet.bet_amount), "winAmount": float(bet.win_amount),
                "refundAmount": float(bet.refund_amount), "multiplier": float(bet.multiplier),
                "status": bet.status, "placedAt": bet.placed_at.isoformat() if bet.placed_at else None,
                "settledAt": bet.settled_at.isoformat() if bet.settled_at else None,
                "match": cls._to_match_dict(match) if match and match.id.startswith(PROVIDER_MATCH_PREFIX) else None,
            })
        return {"bets": results, "total": total}

    @staticmethod
    def _fetch_fantasy_payload(endpoint: str, api_key: str, external_id: str) -> Any:
        try:
            response = httpx.get(CRICAPI_FANTASY_ENDPOINTS[endpoint],
                                 params={"apikey": api_key, "offset": 0, "id": external_id}, timeout=15.0)
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("CricAPI fantasy %s request failed: %s", endpoint, type(exc).__name__)
            raise AppException(status=503, message=f"CricketData fantasy {endpoint} is temporarily unavailable.", message_code="ERR_CRICKET_FANTASY_UNAVAILABLE") from exc
        if not isinstance(payload, dict) or payload.get("status") != "success":
            reason = " ".join(str(payload.get(k) or "") for k in ("reason", "message", "error")).casefold() if isinstance(payload, dict) else ""
            logger.warning("CricAPI fantasy %s rejected request (response_keys=%s)", endpoint,
                           sorted(str(key) for key in payload.keys()) if isinstance(payload, dict) else [])
            if any(term in reason for term in ("limit", "quota", "credit", "hits")):
                raise AppException(status=503, message="CricketData API quota is exhausted. Fantasy data is temporarily cached until quota resets.", message_code="ERR_CRICKET_PROVIDER_QUOTA")
            if any(term in reason for term in ("paid", "subscription", "plan", "access")):
                raise AppException(status=503, message="This CricketData fantasy endpoint requires an active paid fantasy subscription.", message_code="ERR_CRICKET_FANTASY_SUBSCRIPTION")
            raise AppException(status=503, message=f"CricketData rejected the fantasy {endpoint} request.", message_code="ERR_CRICKET_FANTASY_PROVIDER_FAILURE")
        data = payload.get("data")
        if not isinstance(data, (dict, list)):
            raise AppException(status=503, message=f"CricketData returned an invalid fantasy {endpoint} response.", message_code="ERR_CRICKET_FANTASY_RESPONSE")
        return data

    @classmethod
    def get_fantasy_data(cls, session: Session, match_id: str) -> Dict[str, Any]:
        match = session.execute(select(CricketMatch).where(CricketMatch.id == match_id,
            CricketMatch.id.like(f"{PROVIDER_MATCH_PREFIX}%"))).scalars().first()
        if not match:
            raise BadRequestException("Cricket match not found")
        if not match.fantasy_enabled:
            raise BadRequestException("CricketData has not enabled fantasy data for this match")
        api_key = settings.CRICKET_API_KEY.strip()
        if not api_key:
            raise AppException(status=503, message="Live fantasy cricket data is not configured. Set CRICKET_API_KEY on the backend.", message_code="ERR_CRICKET_PROVIDER_UNCONFIGURED")

        # Avoid multiple app workers spending provider quota on the same refresh.
        if session.bind is not None and session.bind.dialect.name == "postgresql":
            session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
                            {"lock_key": f"cricket-fantasy:{match.id}"})
        snapshot = session.execute(select(CricketFantasySnapshot).where(
            CricketFantasySnapshot.match_id == match.id).with_for_update()).scalars().first()
        now = datetime.utcnow()
        is_new_snapshot = snapshot is None
        if snapshot is None:
            snapshot = CricketFantasySnapshot(match_id=match.id, updated_at=now)
            session.add(snapshot)
            session.flush()

        ttl = max(300, settings.CRICKET_FANTASY_CACHE_SECONDS)
        if not is_new_snapshot and snapshot.updated_at and (now - snapshot.updated_at).total_seconds() < ttl:
            return cls._fantasy_snapshot_response(snapshot, match)
        errors: Dict[str, str] = {}
        for key, data_field, time_field in (
            ("squad", "squad_data", "squad_synced_at"),
            ("scorecard", "scorecard_data", "scorecard_synced_at"),
            ("points", "points_data", "points_synced_at"),
        ):
            synced_at = getattr(snapshot, time_field)
            if synced_at and (now - synced_at).total_seconds() < ttl:
                continue
            try:
                provider_data = cls._fetch_fantasy_payload(key, api_key, match.external_id)
            except AppException as exc:
                errors[key] = exc.message
                if exc.message_code in {"ERR_CRICKET_PROVIDER_QUOTA", "ERR_CRICKET_FANTASY_SUBSCRIPTION"}:
                    break
                continue
            # Only successful, structurally valid provider data replaces the last good snapshot.
            setattr(snapshot, data_field, json.dumps(provider_data, ensure_ascii=False, separators=(",", ":")))
            setattr(snapshot, time_field, now)
        snapshot.last_errors = json.dumps(errors, ensure_ascii=False, separators=(",", ":")) if errors else None
        snapshot.updated_at = now
        session.commit()
        session.refresh(snapshot)
        result = cls._fantasy_snapshot_response(snapshot, match)
        result["errors"] = errors
        result["nextRefreshAt"] = (now + timedelta(seconds=ttl)).isoformat()
        return result

    @staticmethod
    def _fantasy_snapshot_response(snapshot: CricketFantasySnapshot, match: CricketMatch) -> Dict[str, Any]:
        def decode(value: Optional[str]) -> Any:
            if not value:
                return None
            try:
                return json.loads(value)
            except (TypeError, ValueError):
                return None

        synced_times = [getattr(snapshot, name) for name in ("squad_synced_at", "scorecard_synced_at", "points_synced_at") if getattr(snapshot, name)]
        ttl = max(300, settings.CRICKET_FANTASY_CACHE_SECONDS)
        return {
            "matchId": match.id,
            "externalMatchId": match.external_id,
            "fantasyEnabled": True,
            "squad": decode(snapshot.squad_data),
            "scorecard": decode(snapshot.scorecard_data),
            "points": decode(snapshot.points_data),
            "syncedAt": max(synced_times).isoformat() if synced_times else None,
            "nextRefreshAt": (snapshot.updated_at + timedelta(seconds=ttl)).isoformat() if snapshot.updated_at else None,
            "errors": decode(snapshot.last_errors) or {},
        }


    @staticmethod
    def _display_window_utc() -> tuple:
        """[start, end) in UTC-naive form covering yesterday 00:00 -> tomorrow 00:00 (Asia/Kolkata)."""
        local_today = datetime.now(timezone.utc).astimezone(CRICKET_LOCAL_TZ).date()
        start_local = datetime.combine(local_today - timedelta(days=1), datetime.min.time(), tzinfo=CRICKET_LOCAL_TZ)
        end_local = start_local + timedelta(days=2)
        to_utc_naive = lambda value: value.astimezone(timezone.utc).replace(tzinfo=None)
        return to_utc_naive(start_local), to_utc_naive(end_local)

    @classmethod
    def _in_display_window(cls, scheduled_at: Optional[datetime], is_live: bool = False) -> bool:
        if is_live:
            return True                      # a running match is always relevant
        if scheduled_at is None:
            return False
        start, end = cls._display_window_utc()
        return start <= scheduled_at < end

    # NOTE: sync_live_matches now comes from CricketLiveMixin (adaptive polling, quota guard,
    # capped match_info refresh). Call it exactly as before: CricketService.sync_live_matches(session).
