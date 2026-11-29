import logging
import uuid
from datetime import datetime
from typing import Optional, Tuple

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.clock import utcnow
from app.config import settings
from app.engines import BetError, engine_for
from app.exceptions import AppException
from app.models import Bet, Game, GameSession
from app.services.round_service import RoundService
from app.services.wallet_service import WalletService

log = logging.getLogger("edugame.bets")


def _find(session: Session, user_id: int, key: str) -> Optional[Bet]:
    return session.execute(select(Bet).where(Bet.user_id == user_id, Bet.idempotency_key == key)).scalar_one_or_none()


def _replay(bet: Bet, game_id: str, bet_type: str, selection: str, amount: int) -> Tuple[Bet, bool]:
    if (bet.game_id, bet.bet_type, bet.selection, bet.amount) != (game_id, bet_type, selection, amount):
        raise AppException(409, "Idempotency key reused with a different bet", "ERR_IDEMPOTENCY_CONFLICT")
    return bet, True


def place_bet(session: Session, user_id: int, session_id: str, game_id: str, bet_type: str, selection: str,
              amount: int, idempotency_key: str, now: Optional[datetime] = None) -> Tuple[Bet, bool]:
    """Validate -> lock round -> insert bet -> debit wallet -> commit. All-or-nothing: if the debit
    fails (insufficient balance) the bet row is rolled back too. Returns (bet, replayed)."""
    now = now or utcnow()
    selection = str(selection)

    if game_id.lower().startswith(("moto_", "motorace_")):
        raise AppException(404, "Game not found", "ERR_GAME_NOT_FOUND")

    existing = _find(session, user_id, idempotency_key)               # double-click / network retry
    if existing is not None:
        return _replay(existing, game_id, bet_type, selection, amount)

    gs = session.get(GameSession, session_id)                          # must own an active session
    if gs is None or gs.user_id != user_id or gs.game_id != game_id or gs.status != "ACTIVE" or gs.expires_at <= now:
        raise AppException(403, "Invalid or expired game session", "ERR_SESSION_INVALID")
    game = session.get(Game, game_id)
    if game is None or game.status != "ACTIVE":
        raise AppException(409, "Game is not available", "ERR_GAME_UNAVAILABLE")
    if not (game.min_bet <= amount <= game.max_bet):
        raise AppException(422, f"Bet must be between {game.min_bet / 100:.2f} and {game.max_bet / 100:.2f}",
                           "ERR_BET_LIMITS")
    try:
        engine_for(game_id).validate(bet_type, selection)
    except BetError as exc:
        raise AppException(422, str(exc), "ERR_INVALID_BET")

    rnd = RoundService.get_or_create_round(session, game, now)
    rnd = RoundService.lock_round(session, rnd.id, read_only=True)    # settlement waits for in-flight bets
    if rnd.status != "BETTING" or not (rnd.start_at <= now < rnd.bet_close_at):
        raise AppException(409, "Betting is closed for this round", "ERR_BETTING_CLOSED")

    bet = Bet(user_id=user_id, round_id=rnd.id, game_id=game_id, session_id=session_id, bet_type=bet_type,
              selection=selection, amount=amount, status="PENDING", idempotency_key=idempotency_key, created_at=now)
    try:
        try:
            with session.begin_nested():
                session.add(bet)
                session.flush()
        except IntegrityError:                                         # same key raced in from another request
            existing = _find(session, user_id, idempotency_key)
            if existing is not None:
                return _replay(existing, game_id, bet_type, selection, amount)
            raise
        WalletService.debit(session, user_id, amount, tx_id=f"debit:bet:{bet.id}", reference=f"bet:{bet.id}",
                            description=f"Bet {game_id} {rnd.period} {bet_type}:{selection}")
        session.commit()
    except Exception:
        session.rollback()
        raise
    log.info("bet placed id=%s user=%s round=%s %s:%s amount=%s", bet.id, user_id, rnd.id, bet_type, selection, amount)
    return bet, False


def play_instant(session: Session, user_id: int, session_id: str, game_id: str, bet_type: str, selection: str,
                 amount: int, now: Optional[datetime] = None) -> Bet:
    """Classroom helper: place a bet and settle its round immediately. Replaces your old
    play_game_simulation(); disabled unless EDU_SIMULATION_MODE=1 (it skips the real timer)."""
    if not settings.simulation_mode:
        raise AppException(404, "Simulation mode is disabled", "ERR_SIMULATION_DISABLED")
    bet, _ = place_bet(session, user_id, session_id, game_id, bet_type, selection, amount, uuid.uuid4().hex, now)
    RoundService.settle_round(session, bet.round_id, now=now, force=True)
    return bet


def user_bets(session: Session, user_id: int, limit: int = 50):
    limit = max(1, min(limit, 200))
    return list(session.execute(select(Bet).where(Bet.user_id == user_id).order_by(Bet.id.desc()).limit(limit)).scalars())
