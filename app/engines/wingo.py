from app.engines.base import BetError, GameEngine


def colors_of(n: int) -> list:
    if n == 0:
        return ["red", "violet"]
    if n == 5:
        return ["green", "violet"]
    return ["green"] if n % 2 == 1 else ["red"]


class WinGo(GameEngine):
    """One digit 0-9. Colour: odd=green, even=red, 0=red+violet, 5=green+violet. Size: 5-9 big."""
    family = "wingo"
    title = "Win Go"
    bet_types = ("color", "number", "size")

    def generate(self, rng) -> dict:
        n = rng.randbelow(10)
        return {"number": n, "colors": colors_of(n), "size": "big" if n >= 5 else "small"}

    def selections(self, bet_type):
        if bet_type == "color":
            return ["green", "red", "violet"]
        if bet_type == "number":
            return [str(i) for i in range(10)]
        if bet_type == "size":
            return ["big", "small"]
        raise BetError(f"Unknown bet type '{bet_type}'")

    def quote_bps(self, bet_type, selection):
        if bet_type == "number":
            return 90_000                         # P=1/10 -> RTP 90%
        if bet_type == "color":
            return 45_000 if selection == "violet" else 20_000
        return 19_600                             # size: P=1/2 -> RTP 98%

    def payout_bps(self, bet_type, selection, result):
        if bet_type == "number":
            return self.quote_bps(bet_type, selection) if int(selection) == result["number"] else 0
        if bet_type == "size":
            return self.quote_bps(bet_type, selection) if selection == result["size"] else 0
        if selection not in result["colors"]:
            return 0
        if selection != "violet" and "violet" in result["colors"]:
            return 15_000                         # half-win when 0 or 5 shows violet too
        return self.quote_bps(bet_type, selection)
