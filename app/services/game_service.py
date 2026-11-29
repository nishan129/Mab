"""Catalog + launching. Method names/return keys mirror your existing GameService."""
import logging
import threading
import time
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.clock import utcnow
from app.config import settings
from app.engines import engine_for
from app.exceptions import AppException
from app.games_config import GAME_DURATIONS, lock_seconds
from app.models import Game, GameSession
from app.money import from_cents
from app.services.round_services import RoundService

log = logging.getLogger("edugame.games")


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class GameService:
    _cache: Dict[tuple, tuple] = {}
    _cache_lock = threading.Lock()

    # ---- catalog ---------------------------------------------------------------------
    @classmethod
    def invalidate_cache(cls) -> None:
        with cls._cache_lock:
            cls._cache.clear()

    @classmethod
    def ensure_internal_game_catalog(cls, session: Session) -> int:
        """Idempotent seeding. Game.id is the primary key, so duplicates are impossible; each insert
        is in its own savepoint so a concurrent first-start race just skips the loser."""
        existing = set(session.execute(select(Game.id)).scalars())
        created = 0
        for game_id, duration in GAME_DURATIONS.items():
            if game_id in existing:
                continue
            minutes, seconds = divmod(duration, 60)
            cadence = f"{minutes} min" if minutes else f"{seconds} sec"
            engine = engine_for(game_id)
            try:
                with session.begin_nested():
                    session.add(Game(
                        id=game_id, name=f"{engine.title} {cadence}", provider="INTERNAL", category="LOTTERY",
                        is_hot=game_id in {"wingo_30s", "wingo_1min"}, is_new=False,
                        min_bet=100, max_bet=5_000_000, rtp=round(engine.nominal_rtp * 100, 2), status="ACTIVE",
                        duration_seconds=duration, lock_seconds=lock_seconds(duration)))
                    session.flush()
                created += 1
            except IntegrityError:
                pass
        session.commit()
        if created:
            cls.invalidate_cache()
            log.info("catalog seeded: %s new games", created)
        return created

    @classmethod
    def get_game_list(cls, session: Session, category: Optional[str] = None, provider: Optional[str] = None,
                      search: Optional[str] = None) -> List[Dict[str, Any]]:
        key = ((category or "").upper(), (provider or "").upper(), (search or "").strip().lower())
        now = time.monotonic()
        with cls._cache_lock:
            hit = cls._cache.get(key)
            if hit and hit[0] > now:
                return [dict(g) for g in hit[1]]

        query = select(Game).where(Game.status == "ACTIVE")
        if category and category.upper() != "ALL":
            query = query.where(Game.is_hot.is_(True)) if category.upper() == "HOT" \
                else query.where(Game.category == category.upper())
        if provider:
            query = query.where(Game.provider == provider.upper())
        if search and search.strip():
            query = query.where(Game.name.ilike(f"%{_like_escape(search.strip())}%", escape="\\"))
        games = session.execute(query.order_by(Game.category, Game.name, Game.id)).scalars().all()
        games = [g for g in games if not g.id.lower().startswith(("moto_", "motorace_"))]
        data = [{
            "gameId": g.id, "gameName": g.name, "provider": g.provider, "category": g.category,
            "iconUrl": g.icon_url, "isHot": g.is_hot, "isNew": g.is_new,
            "minBet": from_cents(g.min_bet), "maxBet": from_cents(g.max_bet), "rtp": float(g.rtp),
        } for g in games]
        with cls._cache_lock:
            cls._cache[key] = (now + settings.catalog_cache_seconds, data)
        return [dict(g) for g in data]

    # ---- launching ---------------------------------------------------------------------
    @staticmethod
    def game_config(session: Session, game: Game, now: datetime) -> Dict[str, Any]:
        try:
            rules = engine_for(game.id).describe()
        except ValueError:
            rules = None
        return {
            "gameName": game.name, "minBet": from_cents(game.min_bet), "maxBet": from_cents(game.max_bet),
            "durationSeconds": game.duration_seconds, "lockSeconds": game.lock_seconds,
            "rules": rules,
            "currentRound": RoundService.current_round_info(session, game, now),
        }

    @classmethod
    def launch_game(cls, session: Session, user_id: int, game_id: str, now: Optional[datetime] = None) -> Dict:
        """user_id comes from the authenticated token (never from the request body)."""
        now = now or utcnow()
        if game_id.lower().startswith(("moto_", "motorace_")):
            raise AppException(404, "Game not found", "ERR_GAME_NOT_FOUND")
        game = session.get(Game, game_id)
        if game is None:
            raise AppException(404, "Game not found", "ERR_GAME_NOT_FOUND")
        if game.status != "ACTIVE":
            raise AppException(409, "Game is not available", "ERR_GAME_UNAVAILABLE")

        find = select(GameSession).where(GameSession.user_id == user_id, GameSession.game_id == game_id,
                                         GameSession.status == "ACTIVE")
        active = session.execute(find).scalar_one_or_none()
        launch_status = "RESUMED"
        if active is not None and active.expires_at <= now:
            active.status, active.ended_at = "ENDED", now
            session.flush()                           # free the unique "one active session" slot first
            active = None
        if active is None:
            launch_status = "LAUNCHED"
            try:
                with session.begin_nested():
                    active = GameSession(id=str(uuid.uuid4()), user_id=user_id, game_id=game_id, status="ACTIVE",
                                         created_at=now, expires_at=now + timedelta(minutes=settings.session_ttl_minutes))
                    session.add(active)
                    session.flush()
            except IntegrityError:                    # concurrent launch won: reuse its session
                active = session.execute(find).scalar_one()
                launch_status = "RESUMED"
        session.commit()
        log.info("game %s user=%s game=%s session=%s", launch_status, user_id, game_id, active.id)
        return {"gameId": game_id, "sessionId": active.id, "status": launch_status,
                "expiresAt": active.expires_at.isoformat(), "config": cls.game_config(session, game, now)}

    @staticmethod
    def end_session(session: Session, user_id: int, session_id: str) -> None:
        gs = session.get(GameSession, session_id)
        if gs is None or gs.user_id != user_id:
            raise AppException(404, "Session not found", "ERR_SESSION_NOT_FOUND")
        if gs.status == "ACTIVE":
            gs.status, gs.ended_at = "ENDED", utcnow()
            session.commit()

    # ---- compatibility wrappers for your existing method names ------------------------------
    @staticmethod
    def single_wallet_debit(session: Session, user_id: int, game_id: str, bet_amount: int, transaction_id: str):
        """Internal 'provider' wallet call. Prefer bet_service.place_bet (bet + debit in one transaction)."""
        from app.services.wallet_service import WalletService
        tx, replayed = WalletService.debit(session, user_id, bet_amount, transaction_id, reference=f"game:{game_id}")
        session.commit()
        return {"transactionId": tx.tx_id, "balance": from_cents(tx.balance_after), "duplicate": replayed}

    @staticmethod
    def single_wallet_credit(session: Session, user_id: int, game_id: str, win_amount: int, transaction_id: str):
        """Credits are only allowed for a bet that is WON, belongs to this user/game, and whose payout
        equals win_amount - i.e. the result is validated before any money moves. `transaction_id` is the bet id."""
        from app.models import Bet
        from app.services.wallet_service import WalletService
        try:
            bet = session.get(Bet, int(transaction_id))
        except ValueError:
            bet = None
        if bet is None or bet.user_id != user_id or bet.game_id != game_id or bet.status != "WON" \
                or bet.payout != win_amount:
            raise AppException(422, "No verified winning bet matches this credit", "ERR_PAYOUT_NOT_VERIFIED")
        tx, replayed = WalletService.credit(session, user_id, win_amount, f"credit:bet:{bet.id}",
                                            reference=f"bet:{bet.id}")
        session.commit()
        return {"transactionId": tx.tx_id, "balance": from_cents(tx.balance_after), "duplicate": replayed}
