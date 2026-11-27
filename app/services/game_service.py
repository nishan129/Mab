from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppException
from app.models.game import Game
from app.schemas.betting import GameLaunchRequest, GameLaunchResponse, PlayGameRequest


class GameService:
    @staticmethod
    def ensure_internal_game_catalog(session: Session) -> None:
        """Materialize catalog entries for the lottery rounds with a real backend engine."""
        from app.services.lottery_service import GAME_DURATIONS

        game_types = list(GAME_DURATIONS)
        existing = set(session.execute(select(Game.id).where(Game.id.in_(game_types))).scalars().all()) if game_types else set()
        pending = []
        for game_type, duration in GAME_DURATIONS.items():
            if game_type in existing:
                continue
            minutes, seconds = divmod(duration, 60)
            cadence = f"{minutes} min" if minutes else f"{seconds} sec"
            if game_type.startswith("wingo_"):
                name = f"Win Go {cadence}"
            elif game_type.startswith("5d_"):
                name = f"5D {cadence}"
            elif game_type.startswith("k3_"):
                name = f"K3 {cadence}"
            else:
                name = f"MotoRace {cadence}"
            pending.append(Game(
                id=game_type,
                name=name,
                provider="INTERNAL",
                category="LOTTERY",
                is_hot=game_type in {"wingo_30s", "wingo_1min"},
                is_new=False,
                min_bet=1.00,
                max_bet=50000.00,
                rtp=98.00,
                status="ACTIVE",
            ))
        if not pending:
            return
        session.add_all(pending)
        try:
            session.commit()
        except IntegrityError:
            # Concurrent first requests can attempt the same insert. The unique game
            # IDs make one insert authoritative; the other request can safely reread.
            session.rollback()

    @classmethod
    def get_game_list(
        cls,
        session: Session,
        category: Optional[str] = None,
        provider: Optional[str] = None,
        search: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        cls.ensure_internal_game_catalog(session)
        query = select(Game).where(Game.status == "ACTIVE")
        if category and category.upper() != "ALL":
            query = query.where(Game.is_hot == True) if category.upper() == "HOT" else query.where(Game.category == category.upper())
        if provider:
            query = query.where(Game.provider == provider.upper())
        if search:
            query = query.where(Game.name.ilike(f"%{search}%"))

        games = session.execute(query.order_by(Game.category, Game.name, Game.id)).scalars().all()
        return [
            {
                "gameId": game.id,
                "gameName": game.name,
                "provider": game.provider,
                "category": game.category,
                "iconUrl": game.icon_url,
                "isHot": game.is_hot,
                "isNew": game.is_new,
                "minBet": float(game.min_bet),
                "maxBet": float(game.max_bet),
                "rtp": float(game.rtp),
            }
            for game in games
        ]

    @staticmethod
    def launch_game(session: Session, user_id: int, req: GameLaunchRequest) -> GameLaunchResponse:
        raise AppException(
            status=503,
            message="Game provider integration is not configured",
            message_code="ERR_PROVIDER_UNAVAILABLE",
        )

    @staticmethod
    def single_wallet_debit(session: Session, user_id: int, game_id: str, bet_amount: float, transaction_id: str) -> Dict[str, Any]:
        raise AppException(
            status=503,
            message="Provider wallet callbacks are disabled until signed provider credentials are configured",
            message_code="ERR_PROVIDER_UNAVAILABLE",
        )

    @staticmethod
    def single_wallet_credit(session: Session, user_id: int, game_id: str, win_amount: float, transaction_id: str) -> Dict[str, Any]:
        raise AppException(
            status=503,
            message="Provider wallet callbacks are disabled until signed provider credentials are configured",
            message_code="ERR_PROVIDER_UNAVAILABLE",
        )

    @staticmethod
    def play_game_simulation(session: Session, user_id: int, req: PlayGameRequest) -> Dict[str, Any]:
        raise AppException(
            status=503,
            message="No result engine is configured for this game",
            message_code="ERR_GAME_ENGINE_UNAVAILABLE",
        )
