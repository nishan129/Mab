import hashlib
import hmac
import json
import logging
import uuid
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import desc, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.core.exceptions import AppException, BadRequestException
from app.models.lottery import LotteryBet, LotteryPeriod
from app.models.game import Game
from app.models.promotion import AffiliateCommission
from app.models.user import User
from app.models.vip import UserVipProgress
from app.models.wallet import Wallet, WalletEntryType
from app.schemas.lottery import (
    ChangLongItem,
    LotteryBetRequest,
    LotteryBetResponse,
    LotteryHistoryItem,
    LotteryMyBetItem,
    LotteryPeriodResponse,
)
from app.services.lottery_rng import SeededStream, uniform_int, new_seed, commitment
from app.services.runtime_cache import delete_prefix
from app.services.wallet_ledger_service import WalletLedgerService
from app.repositories.outbox import add_outbox_event

logger = logging.getLogger(__name__)

CENT = Decimal("0.01")
BET_FEE_RATE = Decimal("0.02")
PERIOD_SEAL_WINDOW_SECONDS = 5


def _log_timing(step: str, game_type: str, issue_number: str) -> None:
    at_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    logger.info("lottery.timing step=%s game_type=%s issue_number=%s at_ms=%d",
        step, game_type, issue_number, at_ms)

GAME_DURATIONS = {
    "wingo_30s": 30,
    "wingo_1min": 60,
    "wingo_3min": 180,
    "wingo_5min": 300,
    "5d_1min": 60,
    "5d_3min": 180,
    "5d_5min": 300,
    "5d_10min": 600,
    "k3_1min": 60,
    "k3_3min": 180,
    "k3_5min": 300,
    "k3_10min": 600,
}

# TRX Win Go is intentionally excluded until an actual chain data source and the
# provider's result-mapping contract are configured. A generated hash must not
# be presented as a public-chain result.
LIVE_GAME_TYPES = tuple(GAME_DURATIONS)
K3_TOTAL_MULTIPLIERS = {
    3: Decimal("207.36"), 4: Decimal("69.12"), 5: Decimal("34.56"),
    6: Decimal("20.74"), 7: Decimal("13.83"), 8: Decimal("9.88"),
    9: Decimal("8.30"), 10: Decimal("7.68"), 11: Decimal("7.68"),
    12: Decimal("8.30"), 13: Decimal("9.88"), 14: Decimal("13.83"),
    15: Decimal("20.74"), 16: Decimal("34.56"), 17: Decimal("69.12"),
    18: Decimal("207.36"),
}
K3_MARKET_MULTIPLIERS = {
    "SIZE": Decimal("2.00"),
    "PARITY": Decimal("2.00"),
    # Return rates are calibrated near the K3 total markets' 96% target.
    # Exactly one pair has 90/216 outcomes: 2.304x at 96%, rounded down to 2.30x.
    "TWO_SAME": Decimal("2.30"),
    # Any triple has 6/216 outcomes: 36x * 96% = 34.56x.
    "THREE_SAME": Decimal("34.56"),
    # Three distinct dice have 120/216 outcomes: 1.8x * 96% = 1.728x, rounded to 1.73x.
    "DIFFERENT": Decimal("1.73"),
}


def _money(value: Decimal) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def _utc_epoch_ms(value: datetime) -> int:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return int(value.astimezone(timezone.utc).timestamp() * 1000)


def _as_utc(value: datetime) -> datetime:
    """Interpret legacy timezone-naive period columns as UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class LotteryService:
    @staticmethod
    def get_duration(game_type: str) -> int:
        normalized = game_type.strip().lower()
        if normalized == "trx_1min":
            raise AppException(status=503, message="TRX results require a configured public-chain provider", message_code="ERR_TRX_PROVIDER_UNAVAILABLE")
        try:
            return GAME_DURATIONS[normalized]
        except KeyError:
            raise BadRequestException("Unsupported lottery game type") from None

    @classmethod
    def _period_window(cls, game_type: str, now_ts: Optional[int] = None):
        duration = cls.get_duration(game_type)
        now_ts = int(datetime.now(timezone.utc).timestamp()) if now_ts is None else now_ts
        start_ts = (now_ts // duration) * duration
        end_ts = start_ts + duration
        start_time = datetime.fromtimestamp(start_ts, timezone.utc)
        end_time = datetime.fromtimestamp(end_ts, timezone.utc)
        slot_index = (start_ts % 86400) // duration + 1
        issue_number = f"{start_time:%Y%m%d}{slot_index:04d}"
        return duration, start_time, end_time, issue_number

    @staticmethod
    def _seed_commitment(seed: str) -> str:
        return commitment(seed)

    @classmethod
    def _ensure_period_seed(cls, session: Session, period: LotteryPeriod) -> bool:
        """Repair rows created before seed fields existed, and reject malformed seed data."""
        seed = period.server_seed
        valid_seed = isinstance(seed, str) and len(seed) == 64
        if valid_seed:
            try:
                bytes.fromhex(seed)
            except ValueError:
                valid_seed = False
        if not valid_seed:
            seed = new_seed()          # was: secrets.token_hex(32)
            period.server_seed = seed
            period.seed_commitment = cls._seed_commitment(seed)
            session.flush()
            return True
        elif not period.seed_commitment:
            period.seed_commitment = cls._seed_commitment(seed)
            session.flush()
            return True
        return False

    @staticmethod
    def _draw_int(seed: str, game_type: str, issue_number: str, label: str, upper: int) -> int:
        return uniform_int(SeededStream(seed, game_type, issue_number, label), upper)

    @classmethod
    def _draw_result(cls, period: LotteryPeriod) -> Dict[str, Any]:
        game_type = period.game_type
        if game_type.startswith("wingo_"):
            number = cls._draw_int(period.server_seed, game_type, period.issue_number, "number", 10)
            if number in (1, 3, 7, 9):
                color = "green"
            elif number in (2, 4, 6, 8):
                color = "red"
            elif number == 0:
                color = "red_violet"
            else:
                color = "green_violet"
            return {"number": number, "color": color, "size": "small" if number <= 4 else "big", "extra": None}

        if game_type.startswith("5d_"):
            digits = [cls._draw_int(period.server_seed, game_type, period.issue_number, f"digit-{i}", 10) for i in range(5)]
            total = sum(digits)
            return {"number": total, "color": "odd" if total % 2 else "even", "size": "small" if total <= 22 else "big", "extra": json.dumps({"digits": digits, "sum": total}, separators=(",", ":"))}

        if game_type.startswith("k3_"):
            dice = [cls._draw_int(period.server_seed, game_type, period.issue_number, f"die-{i}", 6) + 1 for i in range(3)]
            total = sum(dice)
            return {"number": total, "color": "odd" if total % 2 else "even", "size": "small" if total <= 10 else "big", "extra": json.dumps({"dice": dice, "sum": total}, separators=(",", ":"))}

        raise AppException(status=503, message="No result engine is configured for this game", message_code="ERR_GAME_ENGINE_UNAVAILABLE")

    @classmethod
    def _new_period(cls, session: Session, game_type: str, now_ts: Optional[int] = None) -> LotteryPeriod:
        _, start_time, end_time, issue_number = cls._period_window(game_type, now_ts)
        seed = new_seed()
        period = LotteryPeriod(
            game_type=game_type,
            issue_number=issue_number,
            status="OPEN",
            # These legacy columns are timestamp-without-time-zone, stored as UTC.
            start_time=start_time.replace(tzinfo=None),
            end_time=end_time.replace(tzinfo=None),
            server_seed=seed,
            seed_commitment=cls._seed_commitment(seed),
        )
        session.add(period)
        try:
            session.commit()
            session.refresh(period)
            return period
        except IntegrityError:
            session.rollback()
            existing = session.execute(select(LotteryPeriod).where(
                LotteryPeriod.game_type == game_type,
                LotteryPeriod.issue_number == issue_number,
            )).scalars().first()
            if existing:
                return existing
            raise

    @classmethod
    def get_or_create_current_period(cls, session: Session, game_type: str) -> LotteryPeriod:
        game_type = game_type.strip().lower()
        cls.get_duration(game_type)
        _, _, _, issue_number = cls._period_window(game_type)
        period = session.execute(select(LotteryPeriod).where(
            LotteryPeriod.game_type == game_type,
            LotteryPeriod.issue_number == issue_number,
        ).with_for_update()).scalars().first()
        if period is None:
            period = cls._new_period(session, game_type)
        if cls._ensure_period_seed(session, period):
            session.commit()
            session.refresh(period)

        now = datetime.now(timezone.utc)
        remaining = max(0, int((_as_utc(period.end_time) - now).total_seconds()))
        if remaining <= PERIOD_SEAL_WINDOW_SECONDS and period.status == "OPEN":
            period.status = "SEALED"
            session.commit()
            session.refresh(period)
        return period

    @classmethod
    def settle_expired_periods(cls, session: Session, game_type: Optional[str] = None,
                              leadership=None) -> List[Dict[str, Any]]:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        query = select(LotteryPeriod.id).where(
            LotteryPeriod.status.in_(("OPEN", "SEALED")),
            LotteryPeriod.end_time <= now,
        ).order_by(LotteryPeriod.end_time)
        if game_type:
            query = query.where(LotteryPeriod.game_type == game_type)
        period_ids = session.execute(query).scalars().all()
        results = []
        for period_id in period_ids:
            try:
                period = session.get(LotteryPeriod, period_id)
                if period:
                    _log_timing("expiry", period.game_type, period.issue_number)
                result = (cls._settle_period(session, period, leadership=leadership)
                          if period and leadership is not None else
                          cls._settle_period(session, period) if period else None)
                if result:
                    results.append(result)
            except Exception as exc:
                from app.workers.leadership import StaleLeadershipEpochError
                if isinstance(exc, StaleLeadershipEpochError):
                    session.rollback()
                    raise
                session.rollback()
                logger.exception("Lottery settlement failed for period_id=%s (%s)", period_id, type(exc).__name__)
        return results

    @classmethod
    def _settle_period(cls, session: Session, period: LotteryPeriod, leadership=None) -> Optional[Dict[str, Any]]:
        # A competing settler may have committed while this session cached OPEN.
        locked = session.scalar(
            select(LotteryPeriod).where(LotteryPeriod.id == period.id)
            .with_for_update().execution_options(populate_existing=True)
        )
        if not locked or locked.status == "SETTLED":
            return None
        if _as_utc(locked.end_time) > datetime.now(timezone.utc):
            return None
        _log_timing("settlement_start", locked.game_type, locked.issue_number)
        if locked.game_type == "trx_1min":
            return None

        from app.workers.leadership import verify_leadership_epoch
        verify_leadership_epoch(session, leadership)
        cls._ensure_period_seed(session, locked)
        draw = cls._draw_result(locked)
        locked.result_number = draw["number"]
        locked.result_color = draw["color"]
        locked.result_size = draw["size"]
        locked.extra_data = draw["extra"]
        locked.status = "SETTLED"
        bets = session.execute(select(LotteryBet).where(
            LotteryBet.period_id == locked.id,
            LotteryBet.status == "PENDING",
        ).with_for_update()).scalars().all()

        wallet_updates = {}
        bet_updates = []
        for bet in bets:
            payout = cls._calculate_bet_payout(bet, locked)
            bet.status = "WON" if payout > 0 else "LOST"
            bet.win_amount = payout
            bet.settled_at = datetime.now(timezone.utc).replace(tzinfo=None)
            bet_updates.append({
                "userId": bet.user_id,
                "bet": {
                    "betId": bet.id,
                    "issueNumber": bet.issue_number,
                    "gameType": bet.game_type,
                    "betType": bet.bet_type,
                    "betSelect": bet.bet_select,
                    "betAmount": float(bet.bet_amount),
                    "feeAmount": float(bet.fee_amount or 0),
                    "netAmount": float(bet.net_amount),
                    "winAmount": float(payout),
                    "status": bet.status,
                    "placedAt": bet.placed_at.strftime("%Y-%m-%d %H:%M:%S"),
                    "settledAt": bet.settled_at.strftime("%Y-%m-%d %H:%M:%S"),
                },
            })
            if payout > 0:
                wallet = session.execute(select(Wallet).where(Wallet.user_id == bet.user_id).with_for_update()).scalars().first()
                if wallet:
                    WalletLedgerService.post(
                        session, wallet.id, "cash_balance", payout, WalletEntryType.BET_PAYOUT.value,
                        transaction_id=f"lottery-payout-{bet.id}", reference_type="LOTTERY_BET",
                        reference_id=str(bet.id), idempotency_key=f"lottery-payout-{bet.id}",
                    )
                    wallet.lifetime_win = _money(Decimal(wallet.lifetime_win) + payout)
                    if payout > Decimal(wallet.best_win or 0):
                        wallet.best_win = payout
                    wallet_updates[bet.user_id] = wallet

        result = {
            "gameType": locked.game_type,
            "issueNumber": locked.issue_number,
            "number": locked.result_number,
            "color": locked.result_color,
            "size": locked.result_size,
            "extraData": locked.extra_data,
            "seedCommitment": locked.seed_commitment,
            "serverSeed": locked.server_seed,
            "time": locked.end_time.strftime("%H:%M:%S"),
            "betUpdates": bet_updates,
            "walletUpdates": [
                {
                    "userId": user_id,
                    "cash": float(wallet.cash_balance),
                    "deposit": float(wallet.deposit_balance),
                    "bonus": float(wallet.bonus_balance),
                    "wagerReq": float(wallet.wager_requirement),
                    "balance": float(wallet.total_balance),
                }
                for user_id, wallet in wallet_updates.items()
            ],
        }
        from app.repositories.outbox import producer_enabled
        lottery_outbox_enabled = producer_enabled("LOTTERY_RESULT")
        if lottery_outbox_enabled:
            public_result = {key: value for key, value in result.items()
                             if key not in {"betUpdates", "walletUpdates"}}
            add_outbox_event(
                session,
                aggregate_type="lottery_period",
                aggregate_id=locked.id,
                event_type="LOTTERY_RESULT",
                payload={"code": "LOTTERY_RESULT", "data": public_result},
                dedup_key=f"lottery-result:{locked.game_type}:{locked.issue_number}",
            )
        settled_game_type, settled_issue_number = locked.game_type, locked.issue_number
        session.commit()
        _log_timing("commit", settled_game_type, settled_issue_number)
        if lottery_outbox_enabled:
            result["_result_via_outbox"] = True
        delete_prefix(f"lottery:current:{locked.game_type}")
        delete_prefix(f"lottery:history:{locked.game_type}:")
        return result

    @staticmethod
    def _matches_selection(bet_type: str, bet_select: str, period: LotteryPeriod) -> bool:
        data = json.loads(period.extra_data) if period.extra_data else {}
        selection = bet_select.upper()

        if period.game_type.startswith("wingo_"):
            if bet_type == "COLOR":
                return (selection == "GREEN" and period.result_color in ("green", "green_violet")) or (selection == "RED" and period.result_color in ("red", "red_violet")) or (selection == "VIOLET" and period.result_color in ("green_violet", "red_violet"))
            if bet_type == "NUMBER":
                return selection == str(period.result_number)
            if bet_type == "SIZE":
                return selection.lower() == period.result_size

        if period.game_type.startswith("5d_"):
            digits = data.get("digits", [])
            if bet_type == "POSITION_NUMBER":
                position, number = selection.split(":", 1)
                return digits["ABCDE".index(position)] == int(number)
            if bet_type == "POSITION_SIZE":
                position, size = selection.split(":", 1)
                value = digits["ABCDE".index(position)]
                return (size == "LOW" and value <= 4) or (size == "HIGH" and value >= 5)
            if bet_type == "POSITION_PARITY":
                position, parity = selection.split(":", 1)
                value = digits["ABCDE".index(position)]
                return (parity == "ODD" and value % 2 == 1) or (parity == "EVEN" and value % 2 == 0)
            if bet_type == "SUM_SIZE":
                return (selection == "BIG" and period.result_number >= 23) or (selection == "SMALL" and period.result_number <= 22)
            if bet_type == "SUM_PARITY":
                return selection == ("ODD" if period.result_number % 2 else "EVEN")

        if period.game_type.startswith("k3_"):
            dice = data.get("dice", [])
            if len(dice) != 3:
                return False
            distinct_count = len(set(dice))
            is_triple = distinct_count == 1
            if bet_type == "TOTAL":
                return selection == str(period.result_number)
            if bet_type == "SIZE":
                # K3 triples (1-1-1 and 6-6-6) lose on Big/Small markets.
                return not is_triple and selection == ("SMALL" if 4 <= period.result_number <= 10 else "BIG")
            if bet_type == "PARITY":
                # A triple loses on Odd/Even as well, even when its sum has a parity.
                return not is_triple and selection == ("ODD" if period.result_number % 2 else "EVEN")
            if bet_type == "TWO_SAME":
                return selection == "ANY" and distinct_count == 2
            if bet_type == "THREE_SAME":
                return selection == "ANY" and is_triple
            if bet_type == "DIFFERENT":
                return selection == "ANY" and distinct_count == 3

        # Resolve wagers from old MotoRace periods while keeping new wagers blocked.
        if period.game_type == "motorace_1min":
            ranks = data.get("ranks", [])
            if len(ranks) != 3:
                return False
            rank, sep, value = selection.partition(":")
            if not sep or rank not in {"1", "2", "3"}:
                return False
            result = ranks[int(rank) - 1]
            if bet_type == "RANK_NUMBER":
                return result == int(value)
            if bet_type == "RANK_SIZE":
                return (value == "BIG" and result >= 6) or (value == "SMALL" and result < 6)
            if bet_type == "RANK_PARITY":
                return (value == "ODD" and result % 2 == 1) or (value == "EVEN" and result % 2 == 0)

        return False

    @classmethod
    def _calculate_bet_payout(cls, bet: LotteryBet, period: LotteryPeriod) -> Decimal:
        if not cls._matches_selection(bet.bet_type, bet.bet_select, period):
            return Decimal("0.00")
        net = Decimal(bet.net_amount)
        multiplier = Decimal("0")
        if period.game_type.startswith("wingo_"):
            if bet.bet_type == "COLOR":
                multiplier = Decimal("1.5") if (period.result_number == 5 and bet.bet_select.lower() == "green") or (period.result_number == 0 and bet.bet_select.lower() == "red") else Decimal("2")
                if bet.bet_select.lower() == "violet":
                    multiplier = Decimal("4.5")
            elif bet.bet_type == "NUMBER":
                multiplier = Decimal("9")
            elif bet.bet_type == "SIZE":
                multiplier = Decimal("2")
        elif period.game_type.startswith("5d_"):
            multiplier = Decimal("9") if bet.bet_type == "POSITION_NUMBER" else Decimal("2")
        elif period.game_type.startswith("k3_"):
            multiplier = K3_TOTAL_MULTIPLIERS.get(period.result_number, Decimal("0")) if bet.bet_type == "TOTAL" else K3_MARKET_MULTIPLIERS.get(bet.bet_type, Decimal("0"))
        elif period.game_type == "motorace_1min":
            multiplier = Decimal("9.8") if bet.bet_type == "RANK_NUMBER" else Decimal("2")
        return _money(net * multiplier)

    @staticmethod
    def _validate_selection(game_type: str, bet_type: str, bet_select: str) -> None:
        game_type = game_type.lower()
        bet_type = bet_type.upper()
        selection = bet_select.upper()
        if game_type.startswith("wingo_"):
            valid = (bet_type == "COLOR" and selection in {"GREEN", "RED", "VIOLET"}) or (bet_type == "NUMBER" and selection in {str(n) for n in range(10)}) or (bet_type == "SIZE" and selection in {"BIG", "SMALL"})
        elif game_type.startswith("5d_"):
            pos, sep, value = selection.partition(":")
            valid_position = pos in set("ABCDE") and bool(sep)
            valid = (
                (bet_type == "POSITION_NUMBER" and valid_position and value in {str(n) for n in range(10)})
                or (bet_type == "POSITION_SIZE" and valid_position and value in {"LOW", "HIGH"})
                or (bet_type == "POSITION_PARITY" and valid_position and value in {"ODD", "EVEN"})
                or (bet_type == "SUM_SIZE" and selection in {"BIG", "SMALL"})
                or (bet_type == "SUM_PARITY" and selection in {"ODD", "EVEN"})
            )
        elif game_type.startswith("k3_"):
            valid = (
                (bet_type == "TOTAL" and selection.isdigit() and 3 <= int(selection) <= 18)
                or (bet_type == "SIZE" and selection in {"BIG", "SMALL"})
                or (bet_type == "PARITY" and selection in {"ODD", "EVEN"})
                or (bet_type in {"TWO_SAME", "THREE_SAME", "DIFFERENT"} and selection == "ANY")
            )
        else:
            valid = False
        if not valid:
            raise BadRequestException("Selection is not valid for this game and market")

    @classmethod
    def place_bet(cls, session: Session, user_id: int, req: LotteryBetRequest, idempotency_key: Optional[str] = None, commit: bool = True) -> LotteryBetResponse:
        game_type = req.gameType.strip().lower()
        cls.get_duration(game_type)
        bet_type = req.betType.upper()
        bet_select = req.betSelect.upper()
        cls._validate_selection(game_type, bet_type, bet_select)
        request_hash = hashlib.sha256(json.dumps({
            "gameType": game_type, "issueNumber": req.issueNumber,
            "betType": bet_type, "betSelect": bet_select,
            "amount": str(req.amount), "multiple": req.multiple,
        }, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

        if idempotency_key:
            existing = session.execute(select(LotteryBet).where(
                LotteryBet.user_id == user_id,
                LotteryBet.idempotency_key == idempotency_key,
            )).scalars().first()
            if existing:
                if existing.request_hash != request_hash:
                    raise BadRequestException("Idempotency key was already used for a different wager")
                wallet = session.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().first()
                return cls._bet_response(existing, wallet)

        period = session.execute(select(LotteryPeriod).where(
            LotteryPeriod.game_type == game_type,
            LotteryPeriod.issue_number == req.issueNumber,
        ).with_for_update()).scalars().first()
        if not period:
            raise BadRequestException("The requested game issue does not exist")
        if period.status != "OPEN" or (_as_utc(period.end_time) - datetime.now(timezone.utc)).total_seconds() <= PERIOD_SEAL_WINDOW_SECONDS:
            raise BadRequestException("Current issue is sealed. Please wait for the next round.")

        gross = _money(req.amount * req.multiple)
        max_bet = session.execute(select(Game.max_bet).where(
            Game.id == game_type,
            Game.status == "ACTIVE",
        )).scalar_one_or_none()
        if max_bet is None:
            raise AppException(status=503, message="Game betting limit is not configured", message_code="ERR_GAME_CONFIG")
        if gross > Decimal(max_bet):
            raise BadRequestException("Total wager exceeds this game's maximum bet")
        fee = _money(gross * BET_FEE_RATE)
        net = gross - fee
        wallet = session.execute(select(Wallet).where(Wallet.user_id == user_id).with_for_update()).scalars().first()
        if not wallet:
            raise BadRequestException("User wallet not found")
        # The balance shown in the game UI is cash + bonus. Spend cash first,
        # then eligible bonus funds, so the server validates the same balance
        # the player sees instead of rejecting a wager backed by bonus funds.
        cash_balance = Decimal(wallet.cash_balance)
        bonus_balance = Decimal(wallet.bonus_balance)
        if cash_balance + bonus_balance < gross:
            raise BadRequestException("Insufficient balance to place this wager")

        cash_stake = min(cash_balance, gross)
        bonus_stake = gross - cash_stake
        ledger_key = idempotency_key or f"lottery-bet-{uuid.uuid4().hex}"
        ledger_id = f"lottery-bet-{hashlib.sha256(ledger_key.encode()).hexdigest()[:32]}"
        if cash_stake:
            WalletLedgerService.post(
                session, wallet.id, "cash_balance", -cash_stake, WalletEntryType.BET_DEBIT.value,
                transaction_id=ledger_id, reference_type="LOTTERY_BET",
                reference_id=ledger_id, idempotency_key=ledger_id,
            )
        if bonus_stake:
            WalletLedgerService.post(
                session, wallet.id, "bonus_balance", -bonus_stake, WalletEntryType.BET_DEBIT.value,
                transaction_id=ledger_id, reference_type="LOTTERY_BET",
                reference_id=ledger_id, idempotency_key=ledger_id,
            )
        wallet.lifetime_bet = Decimal(wallet.lifetime_bet) + gross
        if Decimal(wallet.wager_requirement) > 0:
            wallet.wager_requirement = max(Decimal("0.00"), Decimal(wallet.wager_requirement) - gross)

        bet = LotteryBet(
            user_id=user_id,
            period_id=period.id,
            game_type=game_type,
            issue_number=period.issue_number,
            bet_type=bet_type,
            bet_select=bet_select,
            bet_amount=gross,
            multiple=req.multiple,
            fee_amount=fee,
            net_amount=net,
            status="PENDING",
            idempotency_key=idempotency_key,
            request_hash=request_hash if idempotency_key else None,
        )
        session.add(bet)

        user = session.execute(select(User).where(User.id == user_id)).scalars().first()
        if user and user.agent_id:
            session.add(AffiliateCommission(
                user_id=user.agent_id,
                from_user_id=user.id,
                tier=1,
                turnover_amount=gross,
                commission_rate=Decimal("0.0060"),
                commission_amount=_money(gross * Decimal("0.006")),
                status="UNCLAIMED",
            ))
        vip = session.execute(select(UserVipProgress).where(UserVipProgress.user_id == user_id).with_for_update()).scalars().first()
        if vip:
            vip.current_experience += int(gross * 100)

        try:
            if commit:
                session.commit()
            else:
                session.flush()
            session.refresh(bet)
        except IntegrityError:
            session.rollback()
            if idempotency_key:
                existing = session.execute(select(LotteryBet).where(
                    LotteryBet.user_id == user_id,
                    LotteryBet.idempotency_key == idempotency_key,
                )).scalars().first()
                if existing and existing.request_hash == request_hash:
                    current_wallet = session.execute(select(Wallet).where(Wallet.user_id == user_id)).scalars().first()
                    return cls._bet_response(existing, current_wallet)
            raise BadRequestException("Wager could not be committed; please refresh the issue and retry") from None
        return cls._bet_response(bet, wallet)

    @staticmethod
    def _bet_response(bet: LotteryBet, wallet: Optional[Wallet]) -> LotteryBetResponse:
        return LotteryBetResponse(
            betId=bet.id,
            issueNumber=bet.issue_number,
            gameType=bet.game_type,
            betSelect=bet.bet_select,
            grossAmount=float(bet.bet_amount),
            feeAmount=float(bet.fee_amount),
            netAmount=float(bet.net_amount),
            status=bet.status,
            balance=float(wallet.total_balance) if wallet else 0.0,
        )

    @classmethod
    def get_period_response(cls, session: Session, game_type: str) -> LotteryPeriodResponse | None:
        game_type = game_type.strip().lower()
        cls.get_duration(game_type)
        _, _, _, issue_number = cls._period_window(game_type)
        period = session.execute(select(LotteryPeriod).where(
            LotteryPeriod.game_type == game_type,
            LotteryPeriod.issue_number == issue_number,
        )).scalars().first()
        if period is None:
            return None
        now = datetime.now(timezone.utc)
        period_end = _as_utc(period.end_time)
        server_now = datetime.now(timezone.utc)
        history = cls.get_history(session, game_type, limit=1)
        return LotteryPeriodResponse(
            id=period.id,
            gameType=period.game_type,
            issueNumber=period.issue_number,
            remainingSeconds=max(0, int((period_end - now).total_seconds())),
            totalSeconds=cls.get_duration(game_type),
            status=("SETTLING" if period.status in {"OPEN", "SEALED"} and period_end <= now
                    else period.status),
            serverTime=_utc_epoch_ms(server_now),
            periodEnd=_utc_epoch_ms(period_end),
            seedCommitment=period.seed_commitment,
            lastResult=history[0].model_dump() if history else None,
            markets=cls.get_market_config(game_type),
        )

    @staticmethod
    def get_market_config(game_type: str) -> List[Dict[str, Any]]:
        """Display-ready K3 markets. Multipliers here are also used for settlement."""
        if not game_type.strip().lower().startswith("k3_"):
            return []

        def choices(items):
            return [
                {"value": value, "label": label, "multiplier": format(multiplier.normalize(), "f")}
                for value, label, multiplier in items
            ]

        return [
            {"betType": "TOTAL", "label": "Total", "choices": choices(
                (str(total), str(total), multiplier) for total, multiplier in K3_TOTAL_MULTIPLIERS.items()
            )},
            {"betType": "SIZE", "label": "Size", "choices": choices(
                (("SMALL", "Small", K3_MARKET_MULTIPLIERS["SIZE"]), ("BIG", "Big", K3_MARKET_MULTIPLIERS["SIZE"]))
            )},
            {"betType": "PARITY", "label": "Parity", "choices": choices(
                (("EVEN", "Even", K3_MARKET_MULTIPLIERS["PARITY"]), ("ODD", "Odd", K3_MARKET_MULTIPLIERS["PARITY"]))
            )},
            {"betType": "TWO_SAME", "label": "2 Same", "choices": choices(
                (("ANY", "2 Same", K3_MARKET_MULTIPLIERS["TWO_SAME"]),)
            )},
            {"betType": "THREE_SAME", "label": "3 Same", "choices": choices(
                (("ANY", "3 Same", K3_MARKET_MULTIPLIERS["THREE_SAME"]),)
            )},
            {"betType": "DIFFERENT", "label": "Different", "choices": choices(
                (("ANY", "Different", K3_MARKET_MULTIPLIERS["DIFFERENT"]),)
            )},
        ]

    @classmethod
    def get_history(cls, session: Session, game_type: str, limit: int = 20) -> List[LotteryHistoryItem]:
        game_type = game_type.strip().lower()
        cls.get_duration(game_type)
        def load():
            periods = session.execute(select(LotteryPeriod).where(
                LotteryPeriod.game_type == game_type,
                LotteryPeriod.status == "SETTLED",
            ).order_by(desc(LotteryPeriod.end_time)).limit(limit)).scalars().all()
            return [LotteryHistoryItem(
                issueNumber=p.issue_number,
                number=p.result_number if p.result_number is not None else 0,
                color=p.result_color or "",
                size=p.result_size or "",
                blockHash=p.block_hash,
                extraData=p.extra_data,
                seedCommitment=p.seed_commitment,
                serverSeed=p.server_seed,
                time=p.end_time.strftime("%H:%M:%S"),
            ).model_dump() for p in periods]
        # History is read by clients immediately after settlement. A short process
        # cache can hide newly settled periods, especially when another worker or
        # administrative task performed the write.
        rows = load()
        return [LotteryHistoryItem.model_validate(row) for row in rows]

    @classmethod
    def tick(cls, session: Session, leadership=None) -> List[Dict[str, Any]]:
        """Advance all local game periods and return events for WebSocket fanout."""
        events = []
        for result in cls.settle_expired_periods(session, leadership=leadership):
            result_via_outbox = result.pop("_result_via_outbox", False)
            bet_updates = result.pop("betUpdates", [])
            wallet_updates = result.pop("walletUpdates", [])
            events.extend(
                {"code": "LOTTERY_BET_SETTLED", "userId": update["userId"],
                 "data": {"result": result, "bet": update["bet"]}}
                for update in bet_updates
            )
            if not result_via_outbox:
                events.append({"code": "LOTTERY_RESULT", "data": result})
            events.extend({"code": "UPD_BALANCE", "data": update} for update in wallet_updates)

        for game_type in LIVE_GAME_TYPES:
            _, _, _, issue_number = cls._period_window(game_type)
            period = session.execute(select(LotteryPeriod).where(
                LotteryPeriod.game_type == game_type,
                LotteryPeriod.issue_number == issue_number,
            ).with_for_update()).scalars().first()
            if period is None:
                from app.workers.leadership import verify_leadership_epoch
                verify_leadership_epoch(session, leadership)
                period = cls._new_period(session, game_type)
                events.append({"code": "LOTTERY_PERIOD", "data": {
                    "gameType": game_type,
                    "issueNumber": period.issue_number,
                    "remainingSeconds": cls.get_duration(game_type),
                    "totalSeconds": cls.get_duration(game_type),
                    "status": period.status,
                    "serverTime": _utc_epoch_ms(datetime.now(timezone.utc)),
                    "seedCommitment": period.seed_commitment,
                }})
            remaining = int((_as_utc(period.end_time) - datetime.now(timezone.utc)).total_seconds())
            if period.status == "OPEN" and remaining <= PERIOD_SEAL_WINDOW_SECONDS:
                from app.workers.leadership import verify_leadership_epoch
                verify_leadership_epoch(session, leadership)
                period.status = "SEALED"
                session.commit()
                events.append({"code": "LOTTERY_PERIOD", "data": {
                    "gameType": game_type,
                    "issueNumber": period.issue_number,
                    "remainingSeconds": max(0, remaining),
                    "totalSeconds": cls.get_duration(game_type),
                    "status": "SEALED",
                    "serverTime": _utc_epoch_ms(datetime.now(timezone.utc)),
                    "seedCommitment": period.seed_commitment,
                }})
        for game_type in {event.get("data", {}).get("gameType") for event in events} - {None}:
            delete_prefix(f"lottery:current:{game_type}")
            delete_prefix(f"lottery:history:{game_type}:")
        return events

    @classmethod
    def get_trend(cls, session: Session, game_type: str) -> Dict[str, Any]:
        history = cls.get_history(session, game_type, limit=50)
        normalized = game_type.strip().lower()
        if normalized.startswith("k3_"):
            number_range = range(3, 19)
            parity = {"odd": 0, "even": 0}
        elif normalized.startswith("5d_"):
            number_range = range(0, 46)
            parity = {"odd": 0, "even": 0}
        else:
            number_range = range(10)
            parity = None
        numbers = {str(i): 0 for i in number_range}
        sizes = {"big": 0, "small": 0}
        colors = {"green": 0, "red": 0, "violet": 0}
        for item in history:
            if str(item.number) in numbers:
                numbers[str(item.number)] += 1
            if item.size in sizes:
                sizes[item.size] += 1
            if parity is not None and item.color in parity:
                parity[item.color] += 1
            elif parity is None:
                for color in colors:
                    if color in item.color:
                        colors[color] += 1
        trend = {"gameType": game_type, "totalRounds": len(history), "numbers": numbers,
                 "sizes": sizes, "history": [item.model_dump() for item in history]}
        trend["parity" if parity is not None else "colors"] = parity if parity is not None else colors
        return trend

    @classmethod
    def get_changlong(cls, session: Session) -> List[ChangLongItem]:
        streaks = []
        for game_type in ("wingo_30s", "wingo_1min", "wingo_3min", "trx_1min"):
            if game_type == "trx_1min":
                continue
            history = cls.get_history(session, game_type, limit=15)
            if len(history) < 2:
                continue
            _, _, _, issue_number = cls._period_window(game_type)
            current = session.execute(select(LotteryPeriod).where(
                LotteryPeriod.game_type == game_type,
                LotteryPeriod.issue_number == issue_number,
            )).scalars().first()
            if current is None:
                continue
            for attr, label in (("color", None), ("size", None)):
                first = history[0].color if attr == "color" else history[0].size
                if attr == "color" and first not in ("red", "green", "red_violet", "green_violet"):
                    continue
                normalized = "red" if first.startswith("red") else "green" if first.startswith("green") else first
                count = 0
                for row in history:
                    value = row.color if attr == "color" else row.size
                    value = "red" if value.startswith("red") else "green" if value.startswith("green") else value
                    if value != normalized:
                        break
                    count += 1
                if count >= 2:
                    streaks.append(ChangLongItem(gameType=game_type, gameName=game_type.replace("_", " ").upper(), streakType=normalized.upper(), streakCount=count, nextIssue=current.issue_number))
        return streaks

    @classmethod
    def get_my_bets(cls, session: Session, user_id: int, game_type: Optional[str] = None, limit: int = 20) -> List[LotteryMyBetItem]:
        query = select(LotteryBet).where(LotteryBet.user_id == user_id)
        if game_type:
            query = query.where(LotteryBet.game_type == game_type.strip().lower())
        bets = session.execute(query.order_by(desc(LotteryBet.placed_at)).limit(limit)).scalars().all()
        return [LotteryMyBetItem(
            betId=b.id,
            issueNumber=b.issue_number,
            gameType=b.game_type,
            betType=b.bet_type,
            betSelect=b.bet_select,
            betAmount=float(b.bet_amount),
            feeAmount=float(b.fee_amount),
            netAmount=float(b.net_amount),
            winAmount=float(b.win_amount),
            status=b.status,
            placedAt=b.placed_at.strftime("%Y-%m-%d %H:%M:%S"),
            settledAt=b.settled_at.strftime("%Y-%m-%d %H:%M:%S") if b.settled_at else None,
        ) for b in bets]
