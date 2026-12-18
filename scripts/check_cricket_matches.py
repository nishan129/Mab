"""Run python -m scripts.check_cricket_matches with CRICKETDATA_API_KEY.

Compare the tab IDs against the same direct provider pages, spending no extra
quota on a second scan. Exit 2 means coverage is incomplete, 1 means mismatch.
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.services.cricket_listings import MatchListings, Row
from app.services.cricket_service import CricketService


def main() -> int:
    raw: dict[str, dict[str, Row]] = {"matches": {}, "currentMatches": {}}

    def fetch(url: str, params: Row) -> Row:
        payload = CricketService._provider_get(url, params)
        endpoint = url.rsplit("/", 1)[-1]
        info = payload.get("info") or {}
        page = CricketService._current_match_list(payload)
        print(endpoint, "offset", params["offset"], "rows", len(page), "total", info.get("totalRows"))
        raw[endpoint].update({item["id"]: item for item in page})
        return payload

    source = MatchListings(fetch)
    tabs = {tab: source.get(tab) for tab in ("live", "today", "tomorrow")}
    zone = ZoneInfo("Asia/Kolkata")
    today = datetime.now(zone).date()
    expected = {tab: set() for tab in tabs}
    for key, row in (raw["matches"] | raw["currentMatches"]).items():
        if row.get("matchStarted") is True and row.get("matchEnded") is False:
            expected["live"].add(key)
        if not row.get("dateTimeGMT"):
            continue
        start = datetime.fromisoformat(row["dateTimeGMT"].replace("Z", "+00:00"))
        date = (start if start.tzinfo else start.replace(tzinfo=timezone.utc)).astimezone(zone).date()
        if date == today:
            expected["today"].add(key)
        if date == today + timedelta(days=1):
            expected["tomorrow"].add(key)
    print("IST date", today)
    mismatch = False
    for tab, data in tabs.items():
        actual = {row["id"] for row in data["matches"]}
        print(tab, "direct", len(expected[tab]), "listing", len(actual),
              "ID differences", len(actual ^ expected[tab]), "stale", data["stale"])
        mismatch |= actual != expected[tab]
    if mismatch:
        return 1
    if any(data["stale"] for data in tabs.values()):
        print("Incomplete coverage:", tabs["live"]["error"])
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
