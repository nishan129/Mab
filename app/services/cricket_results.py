"""Pure helpers: map provider payloads to scores / winners / void decisions."""
from __future__ import annotations

import re
from typing import Any, Optional

_VOID = re.compile(r"\b(no result|abandoned|abandon|tied|tie|draw|drawn|cancelled|canceled|"
                   r"called off|washed out)\b", re.I)
_WON = re.compile(r"^(?P<team>.+?)\s+won\b", re.I)
_INNING_SUFFIX = re.compile(r"\s+inning\s*\d*$", re.I)


def score_for(team_name: str, score_items: Any, team_code: str = "") -> str:
    """'245/10 (80 ov) & 120/3 (30 ov)'. Matches the team EXACTLY ('India' != 'India Women')."""
    if not isinstance(score_items, list):
        return "Yet to bat"
    name, code = team_name.strip().casefold(), team_code.strip().casefold()
    parts = []
    for item in score_items:
        if not isinstance(item, dict):
            continue
        who = _INNING_SUFFIX.sub("", str(item.get("inning") or "").strip().casefold())
        if who != name and not (code and who == code):
            continue
        runs, wkts, overs = item.get("r"), item.get("w"), item.get("o")
        if runs is None and wkts is None:
            continue
        s = f"{runs or 0}/{wkts or 0}"
        parts.append(f"{s} ({overs} ov)" if overs is not None else s)
    return " & ".join(parts) if parts else "Yet to bat"


def find_winner(value: Any, home_code: str, home_name: str, away_code: str, away_name: str) -> Optional[str]:
    """Exact code/name first; substring only if exactly one team matches (avoids India vs India A)."""
    text = str(value or "").strip().casefold()
    if not text:
        return None
    if text in (home_code.casefold(), home_name.casefold()):
        return home_code
    if text in (away_code.casefold(), away_name.casefold()):
        return away_code
    in_home, in_away = home_name.casefold() in text, away_name.casefold() in text
    if in_home and in_away:  # e.g. "India" and "India A" both inside "India A": prefer the longer name
        return home_code if len(home_name) > len(away_name) else away_code
    if in_home:
        return home_code
    if in_away:
        return away_code
    return None


def is_void_result(status_text: Optional[str]) -> bool:
    return bool(status_text and _VOID.search(status_text))


def winner_from_status(status_text: Optional[str], home_code, home_name, away_code, away_name) -> Optional[str]:
    """'India won by 5 wickets' -> India's code. Void-type results return None."""
    if not status_text or is_void_result(status_text):
        return None
    m = _WON.match(status_text.strip())
    return find_winner(m.group("team"), home_code, home_name, away_code, away_name) if m else None