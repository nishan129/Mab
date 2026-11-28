from collections import Counter
from itertools import product

from app.engines.base import BetError, GameEngine

_SUM_COUNTS = Counter(sum(d) for d in product(range(1, 7), repeat=3))   # ways to roll each sum


class K3(GameEngine):
    """Three dice. Sum bets pay by exact probability (96% RTP). Triples lose size/parity bets."""
    family = "k3"
    title = "K3"
    bet_types = ("sum", "size", "parity", "triple")

    def generate(self, rng) -> dict:
        dice = [rng.randbelow(6) + 1 for _ in range(3)]
        total = sum(dice)
        return {
            "dice": dice, "sum": total,
            "triple": dice[0] == dice[1] == dice[2],
            "size": "big" if total >= 11 else "small",
            "parity": "odd" if total % 2 else "even",
        }

    def selections(self, bet_type):
        if bet_type == "sum":
            return [str(s) for s in range(3, 19)]
        if bet_type == "size":
            return ["big", "small"]
        if bet_type == "parity":
            return ["odd", "even"]
        if bet_type == "triple":
            return ["any"]
        raise BetError(f"Unknown bet type '{bet_type}'")

    def quote_bps(self, bet_type, selection):
        if bet_type == "sum":
            return 9_600 * 216 // _SUM_COUNTS[int(selection)]
        if bet_type == "triple":
            return 340_000                        # P=6/216 -> 94.4%
        return 19_600                             # 105/216 chances (triples excluded) -> 95.3%

    def payout_bps(self, bet_type, selection, result):
        if bet_type == "sum":
            win = int(selection) == result["sum"]
        elif bet_type == "triple":
            win = result["triple"]
        else:
            win = (not result["triple"]) and selection == result[bet_type]
        return self.quote_bps(bet_type, selection) if win else 0
