"""Round lifecycle:  BETTING --(bet_close_at)--> CLOSED --(end_at)--> SETTLED   (or VOID + refunds)

A round's id/period is derived from the clock, so every server computes the same period; the
UNIQUE(game_id, period) constraint guarantees only one row exists even under concurrency."""
import hashlib
import json
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.clock import utcnow
from app.engines import engine_for
from app.exceptions import AppException
from app.models import Bet, Game, Round
from app.rng import SeededStream, commitment, new_server_seed
from app.services.wallet_service import WalletService

log = logging.getLogger("edugame.rounds")
FINAL = ("SETTLED", "VOID")


def _label(rnd: Round) -> str:
    return f"{rnd.game_id}:{rnd.period}"


def _result_hash(rnd: Round, result: dict) -> str:
    blob = json.dumps({"game": rnd.game_id, "period": rnd.period, "seed": rnd.server_seed, "result": result},
                      sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


class RoundService:
    @staticmethod
    def window(game: Game, now: datetime):
        day = datetime(now.year, now.month, now.day)
        index = int((now - day).total_seconds()) // game.duration_seconds
        start = day + timedelta(seconds=index * game.duration_seconds)
        close = start + timedelta(seconds=game.duration_seconds - game.lock_seconds)
        end = start + timedelta(seconds=game.duration_seconds)
        return f"{day:%Y%m%d}{index:05d}", start, close, end

    @classmethod
    def get_or_create_round(cls, session: Session, game: Game, now: datetime) -> Round:
        period, start, close, end = cls.window(game, now)
        q = select(Round).where(Round.game_id == game.id, Round.period == period)
        rnd = session.execute(q).scalar_one_or_none()
        if rnd is None:
            seed = new_server_seed()
            try:
                with session.begin_nested():
                    rnd = Round(game_id=game.id, period=period, status="BETTING", start_at=start,
                                bet_close_at=close, end_at=end, server_seed=seed,
                                seed_commitment=commitment(seed))
                    session.add(rnd)
                    session.flush()
            except IntegrityError:                  # someone else created this period first
                rnd = session.execute(q).scalar_one()
        return rnd

    @staticmethod
    def lock_round(session: Session, round_id: int, read_only: bool = False) -> Round:
        """Row lock (FOR UPDATE / FOR SHARE on PostgreSQL; SQLite already serializes writers).
        populate_existing forces a fresh read so we never act on a stale status."""
        q = select(Round).where(Round.id == round_id).with_for_update(read=read_only) \
            .execution_options(populate_existing=True)
        return session.execute(q).scalar_one()

    @staticmethod
    def public_view(rnd: Round, now: Optional[datetime] = None) -> Dict:
        now = now or utcnow()
        data = {
            "roundId": rnd.id, "gameId": rnd.game_id, "period": rnd.period, "status": rnd.status,
            "startAt": rnd.start_at.isoformat(), "betCloseAt": rnd.bet_close_at.isoformat(),
            "endAt": rnd.end_at.isoformat(), "seedCommitment": rnd.seed_commitment,
            "bettingOpen": rnd.status == "BETTING" and rnd.start_at <= now < rnd.bet_close_at,
            "secondsToClose": max(0, int((rnd.bet_close_at - now).total_seconds())),
            "secondsToEnd": max(0, int((rnd.end_at - now).total_seconds())),
        }
        if rnd.status == "SETTLED":                 # seed is revealed only after the result is final
            data.update(result=rnd.result, serverSeed=rnd.server_seed, resultHash=rnd.result_hash,
                        settledAt=rnd.settled_at.isoformat())
        return data

    @classmethod
    def current_round_info(cls, session: Session, game: Game, now: datetime) -> Dict:
        rnd = cls.get_or_create_round(session, game, now)
        session.commit()
        return cls.public_view(rnd, now)

    @classmethod
    def close_expired_rounds(cls, session: Session, now: datetime) -> int:
        res = session.execute(update(Round).where(Round.status == "BETTING", Round.bet_close_at <= now)
                              .values(status="CLOSED").execution_options(synchronize_session=False))
        session.commit()
        return res.rowcount or 0

    @classmethod
    def settle_round(cls, session: Session, round_id: int, now: Optional[datetime] = None,
                     force: bool = False) -> Round:
        """Generate the result, resolve every pending bet, pay winners, finalize - ONE transaction.
        If anything fails (e.g. a wallet error) everything rolls back and the round stays open to retry.
        Calling it again on a finished round is a harmless no-op (no double payout)."""
        now = now or utcnow()
        rnd = cls.lock_round(session, round_id)
        if rnd.status in FINAL:
            return rnd
        if not force and now < rnd.end_at:
            raise AppException(409, "Round has not ended yet", "ERR_ROUND_NOT_ENDED")
        engine = engine_for(rnd.game_id)
        try:
            result = engine.generate(SeededStream(rnd.server_seed, _label(rnd)))
            bets = list(session.execute(select(Bet).where(Bet.round_id == rnd.id, Bet.status == "PENDING")
                                        .order_by(Bet.id)).scalars())
            staked = paid = 0
            for bet in bets:
                bps = engine.payout_bps(bet.bet_type, bet.selection, result)
                payout = bet.amount * bps // 10_000
                staked += bet.amount
                bet.multiplier_bps, bet.payout, bet.settled_at = bps, payout, now
                bet.status = "WON" if payout > 0 else "LOST"
                if payout > 0:
                    # tx_id is derived from the bet id -> a retry can never pay the same bet twice
                    WalletService.credit(session, bet.user_id, payout, tx_id=f"credit:bet:{bet.id}",
                                         reference=f"bet:{bet.id}", description=f"Win {rnd.game_id} {rnd.period}")
                    paid += payout
            rnd.result, rnd.result_hash = result, _result_hash(rnd, result)
            rnd.total_staked, rnd.total_paid = staked, paid
            rnd.status, rnd.settled_at = "SETTLED", now
            session.commit()
        except Exception:
            session.rollback()
            log.exception("settlement failed round=%s", round_id)
            raise
        log.info("settled round=%s game=%s period=%s bets=%s staked=%s paid=%s",
                 rnd.id, rnd.game_id, rnd.period, len(bets), staked, paid)
        return rnd

    @classmethod
    def void_round(cls, session: Session, round_id: int, reason: str, now: Optional[datetime] = None) -> Round:
        """Safe escape hatch: refund every pending stake and freeze the round as VOID."""
        now = now or utcnow()
        rnd = cls.lock_round(session, round_id)
        if rnd.status in FINAL:
            raise AppException(409, "Round is already final", "ERR_ROUND_FINAL")
        try:
            bets = list(session.execute(select(Bet).where(Bet.round_id == rnd.id, Bet.status == "PENDING")).scalars())
            refunded = 0
            for bet in bets:
                WalletService.credit(session, bet.user_id, bet.amount, tx_id=f"refund:bet:{bet.id}",
                                     reference=f"bet:{bet.id}", description=f"Refund {rnd.game_id} {rnd.period}",
                                     tx_type="REFUND")
                bet.status, bet.payout, bet.settled_at = "REFUNDED", bet.amount, now
                refunded += bet.amount
            rnd.status, rnd.void_reason, rnd.settled_at = "VOID", reason[:200], now
            rnd.total_staked, rnd.total_paid = refunded, refunded
            session.commit()
        except Exception:
            session.rollback()
            log.exception("void failed round=%s", round_id)
            raise
        return rnd

    @staticmethod
    def audit(rnd: Round) -> Dict:
        """Anyone can re-run this: the revealed seed must match the earlier commitment and must
        reproduce exactly the stored result."""
        if rnd.status != "SETTLED":
            raise AppException(409, "Round is not settled yet", "ERR_ROUND_NOT_SETTLED")
        recomputed = engine_for(rnd.game_id).generate(SeededStream(rnd.server_seed, _label(rnd)))
        return {
            "commitmentValid": commitment(rnd.server_seed) == rnd.seed_commitment,
            "resultReproduced": recomputed == rnd.result,
            "hashValid": _result_hash(rnd, rnd.result) == rnd.result_hash,
        }

    @staticmethod
    def history(session: Session, game_id: str, limit: int = 20) -> List[Round]:
        limit = max(1, min(limit, 100))
        return list(session.execute(select(Round).where(Round.game_id == game_id, Round.status == "SETTLED")
                                    .order_by(Round.id.desc()).limit(limit)).scalars())
