from app.engines.base import BetError, GameEngine
from app.engines.fived import FiveD
from app.engines.k3 import K3
from app.engines.moto import MotoRace
from app.engines.wingo import WinGo

_ENGINES = {"wingo": WinGo(), "5d": FiveD(), "k3": K3()}
_ARCHIVED_MOTO_ENGINE = MotoRace()


def engine_for(game_id: str) -> GameEngine:
    """Resolve a configured internal lottery engine by its game id prefix."""
    for prefix, engine in _ENGINES.items():
        if game_id.startswith(prefix + "_"):
            return engine
    # Keep the archived engine available only for settlement of existing rounds.
    if game_id.lower().startswith(("moto_", "motorace_")):
        return _ARCHIVED_MOTO_ENGINE
    raise BetError(f"No game engine is configured for '{game_id}'")


__all__ = ["BetError", "GameEngine", "engine_for"]
