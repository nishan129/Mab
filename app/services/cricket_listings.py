"""Serve the Cricket tabs from matches persisted by the worker."""
import re
from datetime import datetime, timedelta, timezone

from app.config import settings
from app.models.cricket import CricketProviderSyncState
from app.services.cricket_service import CRICKET_LOCAL_TZ, PROVIDER_MATCH_PREFIX, CricketService


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _innings(sides):
    """Recover the provider's score fields from persisted innings strings."""
    for team in sides:
        for n, innings in enumerate((team["score"] or "").split(" & "), 1):
            parsed = re.fullmatch(r"(\d+)/(\d+)(?: \((\d+(?:\.\d+)?) ov\))?", innings)
            if parsed:
                runs, wickets, overs = parsed.groups()
                yield dict(inning=f"{team['name']} Inning {n}", r=int(runs), w=int(wickets),
                           o=float(overs) if overs else None)


def _scoreboard_listing(row, start, day):
    category = ("COMPLETED" if row["matchEnded"] else "LIVE" if row["matchStarted"]
                else {0: "TODAY", 1: "TOMORROW"}.get(day, "UPCOMING"))
    sides = [row["home"], row["away"]]
    return dict(
        **row,
        localId=PROVIDER_MATCH_PREFIX + row["id"],
        venue="",
        dateTimeIST=start.isoformat(),
        startTime=start.strftime("%d %b %Y, %H:%M IST"),
        teams=[side["name"] for side in sides],
        teamInfo=[dict(name=side["name"], shortname=side["code"], img=side["logo"]) for side in sides],
        score=list(_innings(sides)),
        category=category,
        fixtureOnly=True,
    )


def stored_listings(db, tab: str) -> dict:
    """Reuse worker data across processes without spending provider hits per visitor."""
    now = now_utc()
    today = now.astimezone(CRICKET_LOCAL_TZ).date()
    listings = {}
    fresh_at = {}
    error = None
    rows = CricketService.get_matches(db, include_outside_window=tab == "all")
    state = db.get(CricketProviderSyncState, 1)
    if state and state.last_error:
        error = "CricketData refresh delayed. Showing the last stored fixtures."
    elif not rows and (state is None or not (state.last_discovery_at or state.scoreboard_synced_at)):
        error = "Waiting for the first CricketData fixture sync."
    for row in rows:
        start = datetime.fromisoformat(row["scheduledAt"]) if row["scheduledAt"] else None
        live = row["isLive"]
        ended = row["category"] == "COMPLETED"
        sides = [row["home"], row["away"]]
        match_id = row["id"].removeprefix(PROVIDER_MATCH_PREFIX)
        fresh_at[match_id] = datetime.fromisoformat(row["lastUpdatedAt"]) if row["lastUpdatedAt"] else None
        listings[match_id] = dict(
            id=match_id, localId=row["id"],
            name=row["tournament"], venue=row["stadium"], status=row["statusText"],
            dateTimeGMT=row["scheduledAt"], dateTimeIST=start.astimezone(CRICKET_LOCAL_TZ).isoformat() if start else None,
            teams=[s["name"] for s in sides],
            teamInfo=[dict(name=s["name"], shortname=s["code"], img=s["logo"]) for s in sides],
            score=list(_innings(sides)),
            matchStarted=live or ended, matchEnded=ended,
            **{k: row[k] for k in ("matchType", "home", "away", "category", "startTime")}
        )

    if state and state.scoreboard_synced_at:
        scoreboard_time = state.scoreboard_synced_at.replace(tzinfo=timezone.utc)
        for row in state.scoreboard_fixtures or []:
            match_id = row["id"]
            start = datetime.fromisoformat(row["dateTimeGMT"]).astimezone(CRICKET_LOCAL_TZ)
            day = (start.date() - today).days
            live = row["matchStarted"] and not row["matchEnded"]
            if tab != "all" and not live and day not in (-1, 0, 1):
                continue
            detail = listings.get(match_id)
            compact = _scoreboard_listing(row, start, day)
            if detail is None:
                listings[match_id] = compact
                fresh_at[match_id] = scoreboard_time
            elif (not detail["matchEnded"] and row["matchStarted"]
                  and (fresh_at[match_id] is None or scoreboard_time > fresh_at[match_id])):
                scores = {side["name"].casefold(): side["score"] for side in (row["home"], row["away"])}
                if scores.keys() == {detail[side]["name"].casefold() for side in ("home", "away")}:
                    for side in ("home", "away"):
                        team = detail[side]
                        team["score"] = scores[team["name"].casefold()] or team["score"]
                detail.update(status=compact["status"], category=compact["category"],
                              matchStarted=True, matchEnded=compact["matchEnded"],
                              score=list(_innings([detail["home"], detail["away"]])), fixtureOnly=True)
                fresh_at[match_id] = scoreboard_time

    matches = []
    for row in listings.values():
        start = datetime.fromisoformat(row["dateTimeIST"]) if row["dateTimeIST"] else None
        day = (start.date() - today).days if start else None
        ended = row["matchEnded"]
        live = row["matchStarted"] and not ended
        if not (tab == "all" or (tab == "live" and live) or (tab == "completed" and ended)
                or (tab == "today" and day == 0) or (tab == "tomorrow" and day == 1)):
            continue
        last_updated = fresh_at[row["id"]]
        if live and (not last_updated or now - last_updated >= timedelta(seconds=2 * settings.cricket_fetch_interval_seconds)):
            error = "Live scores delayed. Showing the last recorded scores."
        matches.append(row)
    if tab == "all":
        def all_order(item):
            start = item["dateTimeGMT"]
            timestamp = datetime.fromisoformat(start).timestamp() if start else float("inf")
            if item["matchEnded"]:
                return 2, -timestamp if start else float("inf")
            return (0 if item["matchStarted"] else 1), timestamp

        matches.sort(key=all_order)
    else:
        matches.sort(key=lambda item: item["dateTimeGMT"] or "~")
    return dict(matches=matches, total=len(matches), stale=bool(error), error=error)
