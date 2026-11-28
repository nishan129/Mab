from app.engines.base import BetError, GameEngine
from app.engines.fived import FiveD
from app.engines.k3 import K3
from app.engines.moto import MotoRace
from app.engines.wingo import WinGo

_ENGINES = {"wingo": WinGo(), "5d": FiveD(), "k3": K3(), "moto": MotoRace()}


def engine_for(game_id: str) -> GameEngine:
    """Same prefix convention as your catalog: wingo_*, 5d_*, k3_*, everything else = MotoRace."""
    for prefix, engine in _ENGINES.items():
        if game_id.startswith(prefix + "_"):
            return engine
    return _ENGINES["moto"]


__all__ = ["BetError", "GameEngine", "engine_for"]
