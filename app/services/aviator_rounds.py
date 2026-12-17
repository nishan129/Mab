"""Aviator public round identity, ordered by (rid, phase_seq), and the shared bet cutoff."""

BETTING_SAFETY_MARGIN_MS = 100

_PHASES = {
    "BETTING": ("waiting", 1, "round_waiting"),
    "RUNNING": ("flying", 2, "round_start"),
    "CRASHED": ("crashed", 3, "round_crash"),
}


def round_fields(round_id: int, state: str) -> dict:
    phase, seq, event = _PHASES.get(state, ("waiting", 0, "round_waiting"))
    return {"rid": round_id, "round_id": round_id, "phase": phase, "phase_seq": seq, "event": event}


def betting_cutoff_ms(state: str, deadline_ms: int) -> int:
    return max(0, deadline_ms - BETTING_SAFETY_MARGIN_MS) if state == "BETTING" else 0
