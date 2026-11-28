"""A game engine is PURE logic: no database, no clock, no wallet. That makes it easy to test.

  generate(rng)                      -> result dict (what happened this round)
  selections(bet_type)               -> valid selection strings for a bet type
  quote_bps(bet_type, selection)     -> advertised win multiplier (basis points)
  payout_bps(bet_type, sel, result)  -> actual multiplier for this result (0 = lost)
"""
from typing import Dict, List


class BetError(ValueError):
    pass


class GameEngine:
    family = ""
    title = ""
    nominal_rtp = 0.95          # typical return-to-player; exact per-bet figures are in odds
    bet_types: tuple = ()

    def generate(self, rng) -> dict:
        raise NotImplementedError

    def selections(self, bet_type: str) -> List[str]:
        raise NotImplementedError

    def quote_bps(self, bet_type: str, selection: str) -> int:
        raise NotImplementedError

    def payout_bps(self, bet_type: str, selection: str, result: dict) -> int:
        raise NotImplementedError

    def validate(self, bet_type: str, selection: str) -> None:
        if bet_type not in self.bet_types:
            raise BetError(f"Unknown bet type '{bet_type}' for {self.title}")
        if str(selection) not in self.selections(bet_type):
            raise BetError(f"Invalid selection '{selection}' for bet type '{bet_type}'")

    def describe(self) -> Dict:
        return {
            "family": self.family,
            "title": self.title,
            "betTypes": [
                {
                    "betType": bt,
                    "odds": [{"selection": s, "multiplier": self.quote_bps(bt, s) / 10_000}
                             for s in self.selections(bt)],
                }
                for bt in self.bet_types
            ],
        }
