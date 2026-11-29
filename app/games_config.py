"""Round durations (seconds) per game id. Every duration divides 86400 so a day is a whole
number of rounds. Betting closes `lock_seconds` before the round ends."""
GAME_DURATIONS = {
    "wingo_30s": 30, "wingo_1min": 60, "wingo_3min": 180, "wingo_5min": 300,
    "5d_30s": 30, "5d_1min": 60, "5d_3min": 180, "5d_5min": 300, "5d_10min": 600,
    "k3_30s": 30, "k3_1min": 60, "k3_3min": 180, "k3_5min": 300, "k3_10min": 600,
    "moto_30s": 30, "moto_1min": 60, "moto_3min": 180, "moto_5min": 300,
}


def lock_seconds(duration: int) -> int:
    return min(10, max(3, duration // 6))
