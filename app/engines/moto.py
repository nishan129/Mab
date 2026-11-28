from app.engines.base import BetError, GameEngine

BIKES = list(range(1, 11))


class MotoRace(GameEngine):
    """Ten bikes; a fair shuffle decides the finishing order. Bet on winner, top 3, or winner size."""
    family = "moto"
    title = "MotoRace"
    bet_types = ("winner", "top3", "winner_size")

    def generate(self, rng) -> dict:
        order = list(BIKES)
        rng.shuffle(order)
        return {"order": order, "winner": order[0]}

    def selections(self, bet_type):
        if bet_type in ("winner", "top3"):
            return [str(b) for b in BIKES]
        if bet_type == "winner_size":
            return ["big", "small"]
        raise BetError(f"Unknown bet type '{bet_type}'")

    def quote_bps(self, bet_type, selection):
        return {"winner": 95_000, "top3": 31_000, "winner_size": 19_000}[bet_type]   # 95% / 93% / 95%

    def payout_bps(self, bet_type, selection, result):
        if bet_type == "winner":
            win = int(selection) == result["winner"]
        elif bet_type == "top3":
            win = int(selection) in result["order"][:3]
        else:
            win = selection == ("big" if result["winner"] >= 6 else "small")
        return self.quote_bps(bet_type, selection) if win else 0
