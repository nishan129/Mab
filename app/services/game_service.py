"""Catalog access and seeding for the configured games."""
import logging
import threading
import time
from typing import Any, Dict, List, Optional

from sqlalchemy import select, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Game
from app.config import settings
from app.services.lottery_service import GAME_DURATIONS

log = logging.getLogger("edugame.games")


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class GameService:
    CATALOG_CACHE_SECONDS = 30
    _cache: Dict[tuple, tuple] = {}
    _cache_lock = threading.Lock()

    # ---- catalog ---------------------------------------------------------------------
    @classmethod
    def invalidate_cache(cls) -> None:
        with cls._cache_lock:
            cls._cache.clear()

    @staticmethod
    def ensure_road_crossing_game(session: Session) -> tuple[Game, bool]:
        """Ensure the catalog entry exists without overriding an operator pause."""
        desired = {"name": "Road Crossing", "provider": "INTERNAL", "category": "CRASH",
            "is_hot": False, "is_new": True, "min_bet": 10, "max_bet": 1000,
            "rtp": 95.5}
        game = session.get(Game, "road_crossing")
        created = False
        if game is None:
            game = Game(id="road_crossing", icon_url="/images/games/road-crossing.svg",
                status="PAUSED", **desired)
            try:
                with session.begin_nested():
                    session.add(game)
                    session.flush()
                created = True
            except IntegrityError:
                game = session.get(Game, "road_crossing")
                if game is None:
                    raise
        for field, value in desired.items():
            setattr(game, field, value)
        if not game.icon_url:
            game.icon_url = "/images/games/road-crossing.svg"
        return game, created

    @classmethod
    def ensure_internal_game_catalog(cls, session: Session) -> int:
        """Upsert the complete internal lottery catalog without deleting existing rows."""
        created = 0
        catalog = dict(GAME_DURATIONS)
        catalog["aviator"] = 0
        catalog["mini_roulette"] = 0
        catalog["road_crossing"] = 0
        for game_id, duration in catalog.items():
            if game_id == "aviator":
                desired = {"name": "Aviator", "provider": "INTERNAL", "category": "CRASH",
                           "is_hot": True, "is_new": True, "min_bet": 1, "max_bet": 5000,
                           "rtp": 97.0, "status": "ACTIVE"}
                game = session.get(Game, game_id)
                if game is None:
                    game = Game(id=game_id, icon_url="/images/games/Aviator.webp", **desired)
                    try:
                        with session.begin_nested():
                            session.add(game)
                            session.flush()
                        created += 1
                    except IntegrityError:
                        game = session.get(Game, game_id)
                        if game is None:
                            raise
                for field, value in desired.items(): setattr(game, field, value)
                if not game.icon_url: game.icon_url = "/images/games/Aviator.webp"
                continue
            if game_id == "mini_roulette":
                desired = {"name": "Mini Roulette", "provider": "INTERNAL", "category": "TABLE",
                    "is_hot": False, "is_new": True, "min_bet": 1, "max_bet": 10000,
                    "rtp": 97.0, "status": "ACTIVE"}
                game = session.get(Game, game_id)
                if game is None:
                    game = Game(id=game_id, icon_url="/images/games/mini-roulette.svg", **desired)
                    try:
                        with session.begin_nested():
                            session.add(game)
                            session.flush()
                        created += 1
                    except IntegrityError:
                        game = session.get(Game, game_id)
                        if game is None:
                            raise
                for field, value in desired.items(): setattr(game, field, value)
                if not game.icon_url or game.icon_url.endswith("/mini-roulette.webp"):
                    game.icon_url = "/images/games/mini-roulette.svg"
                continue
            if game_id == "road_crossing":
                _, added = cls.ensure_road_crossing_game(session)
                created += int(added)
                continue
            minutes, seconds = divmod(duration, 60)
            cadence = f"{seconds} sec" if seconds else f"{minutes} min"
            family = game_id.split("_")[0]
            title = {"wingo": "Win Go", "5d": "5D", "k3": "K3"}.get(family, family.upper())
            desired = {
                "name": f"{title} {cadence}",
                "provider": "INTERNAL",
                "category": "LOTTERY",
                "is_hot": game_id in {"wingo_30s", "wingo_1min"},
                "is_new": False,
                "min_bet": 1,
                "max_bet": 50000,
                "rtp": 96.5,
                "status": "ACTIVE",
            }
            game = session.get(Game, game_id)
            if game is None:
                game = Game(id=game_id, icon_url=f"/images/games/{family}.webp", **desired)
                try:
                    with session.begin_nested():
                        session.add(game)
                        session.flush()
                    created += 1
                except IntegrityError:
                    # Another worker inserted this primary key first; load and upsert it.
                    game = session.get(Game, game_id)
                    if game is None:
                        raise
            for field, value in desired.items():
                setattr(game, field, value)
            if not game.icon_url:
                game.icon_url = f"/images/games/{family}.webp"
        session.commit()
        cls.invalidate_cache()
        if created:
            log.info("catalog seeded: %s new games", created)
        return created

    @classmethod
    def get_game_list(cls, session: Session, category: Optional[str] = None, provider: Optional[str] = None,
                      search: Optional[str] = None) -> List[Dict[str, Any]]:
        free_play = settings.ROAD_CROSSING_FREE_PLAY_ENABLED
        production = settings.ENVIRONMENT.lower() == "production"
        key = ((category or "").upper(), (provider or "").upper(), (search or "").strip().lower(), free_play, production)
        now = time.monotonic()
        with cls._cache_lock:
            hit = cls._cache.get(key)
            if hit and hit[0] > now:
                return [dict(g) for g in hit[1]]

        visible = Game.status == "ACTIVE"
        if free_play:
            visible = or_(visible, Game.id == "road_crossing")
        elif production:
            visible = visible & (Game.id != "road_crossing")
        query = select(Game).where(visible)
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
            "minBet": float(g.min_bet), "maxBet": float(g.max_bet), "rtp": float(g.rtp),
        } for g in games]
        if free_play:
            for item in data:
                if item["gameId"] == "road_crossing":
                    item.update(gameName="Road Crossing · Free Play", playMode="FREE_PLAY", minBet=0, maxBet=0, rtp=0)
        with cls._cache_lock:
            cls._cache[key] = (now + cls.CATALOG_CACHE_SECONDS, data)
        return [dict(g) for g in data]

