from app.engines.base import BetError, GameEngine

POSITIONS = "ABCDE"


class FiveD(GameEngine):
    """Five digits A-E (0-9 each). Bets on one position's digit/size/parity, or on the sum."""
    family = "5d"
    title = "5D"
    bet_types = ("digit", "position_size", "position_parity", "sum_size", "sum_parity")

    def generate(self, rng) -> dict:
        digits = [rng.randbelow(10) for _ in range(5)]
        return {"digits": digits, "sum": sum(digits)}

    def selections(self, bet_type):
        if bet_type == "digit":
            return [f"{p}:{d}" for p in POSITIONS for d in range(10)]
        if bet_type == "position_size":
            return [f"{p}:{s}" for p in POSITIONS for s in ("big", "small")]
        if bet_type == "position_parity":
            return [f"{p}:{s}" for p in POSITIONS for s in ("odd", "even")]
        if bet_type == "sum_size":
            return ["big", "small"]
        if bet_type == "sum_parity":
            return ["odd", "even"]
        raise BetError(f"Unknown bet type '{bet_type}'")

    def quote_bps(self, bet_type, selection):
        return 95_000 if bet_type == "digit" else 19_600   # 95% / 98% RTP

    def payout_bps(self, bet_type, selection, result):
        if bet_type in ("sum_size", "sum_parity"):
            total = result["sum"]
            actual = ("big" if total >= 23 else "small") if bet_type == "sum_size" \
                else ("odd" if total % 2 else "even")
            win = selection == actual
        else:
            pos, choice = selection.split(":")
            d = result["digits"][POSITIONS.index(pos)]
            if bet_type == "digit":
                win = int(choice) == d
            elif bet_type == "position_size":
                win = choice == ("big" if d >= 5 else "small")
            else:
                win = choice == ("odd" if d % 2 else "even")
        return self.quote_bps(bet_type, selection) if win else 0
