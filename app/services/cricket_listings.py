"""Read-only CricketData listings. The settlement worker owns persisted matches."""
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from threading import Lock
from time import sleep
from typing import Any

from app.config import settings
from app.core.exceptions import AppException
from app.services.cricket_feed import (
    CRICAPI_CURRENT_MATCHES, CRICAPI_MATCHES, PAGE_SIZE, CricketFeed, number,
)
from app.services.cricket_results import score_for
from app.services.cricket_service import CRICKET_LOCAL_TZ, PROVIDER_MATCH_PREFIX, CricketService

logger = logging.getLogger("cricket_service")
Row = dict[str, Any]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Snapshot:
    rows: dict[str, Row] = field(default_factory=dict)
    refresh_at: datetime = datetime.min
    error: str | None = None
    offset: int = 0


def _page(feed: CricketFeed, url: str, offset: int) -> tuple[list[Row], Row]:
    for attempt in range(2):
        if feed.blocked:
            raise AppException(503, "CricketData quota unavailable.", "ERR_CRICKET_PROVIDER_QUOTA")
        try:
            payload, info = feed._request(url, offset=offset)
            if "data" not in payload or number(info.get("offsetRows", offset)) != offset:
                raise AppException(503, "Invalid CricketData page.", "ERR_CRICKET_PROVIDER_RESPONSE")
            return CricketService._current_match_list(payload), info
        except AppException as exc:
            if attempt or exc.message_code not in {
                "ERR_CRICKET_PROVIDER_UNAVAILABLE", "ERR_CRICKET_PROVIDER_FAILURE",
                "ERR_CRICKET_PROVIDER_RESPONSE",
            }:
                raise
            sleep(0.2)
    raise AssertionError("unreachable")


def _refresh(feed: CricketFeed, url: str, cache: Snapshot, ttl: int) -> None:
    if feed.now < cache.refresh_at:
        return
    offset = cache.offset
    rows: dict[str, Row] = {}
    pages = 0
    try:
        while True:
            page, info = _page(feed, url, offset)
            pages += 1
            total = number(info.get("totalRows"))
            if not page:
                if total is not None and offset < total:
                    raise AppException(503, "Incomplete CricketData page.", "ERR_CRICKET_PROVIDER_RESPONSE")
                break
            previous = len(rows)
            for row in page:
                if not row.get("id"):
                    raise AppException(503, "Missing CricketData ID.", "ERR_CRICKET_PROVIDER_RESPONSE")
                rows[str(row["id"])] = row.copy()
            if len(rows) == previous:
                raise AppException(503, "Repeated CricketData page.", "ERR_CRICKET_PROVIDER_RESPONSE")
            offset += len(page)
            if total is not None and offset >= total:
                break
            # Some plans cannot cover even one archive scan per day. Make progress
            # across refreshes without spending the entire live-score allowance.
            if (url == CRICAPI_MATCHES and pages >= 2 and total is not None
                    and feed.remaining is not None and total - offset > PAGE_SIZE * feed.remaining):
                cache.rows.update(rows)
                cache.offset = offset
                cache.error = "CricketData quota limits fixture coverage. Some matches may be missing."
                cache.refresh_at = feed.now + timedelta(seconds=ttl)
                logger.warning("CricketData archive partial offset=%d total=%d remaining=%d", offset, total, feed.remaining)
                return
    except AppException as exc:
        logger.warning("CricketData list=%s offset=%d error=%s", url.rsplit("/", 1)[-1], offset, exc.message_code)
        cache.error = exc.message
        cache.refresh_at = feed.retry_at or feed.now + timedelta(seconds=60)
        return
    # A scan spanning several refreshes can shift under us. Only one contiguous
    # scan can clear the partial coverage warning or retire previously seen IDs.
    cache.rows = (cache.rows | rows) if cache.offset else rows
    if not cache.offset:
        cache.error = None
    cache.offset = 0
    cache.refresh_at = feed.now + timedelta(seconds=ttl)


def _display(row: Row, start: datetime | None, category: str) -> Row:
    names = row.get("teams") or []
    details = [team for team in row.get("teamInfo") or [] if isinstance(team, dict)]
    score = row.get("score") or []
    teams, info, sides = [], [], []
    for i in range(2):
        team = details[i] if i < len(details) else {}
        name = team.get("name") or (names[i] if i < len(names) else None) or "TBD"
        code = team.get("shortname") or name
        logo = team.get("img") or ""
        teams.append(name)
        info.append({"name": name, "shortname": code, "img": logo})
        sides.append({"name": name, "code": code, "logo": logo, "score": score_for(name, score, code)})
    local = start.astimezone(CRICKET_LOCAL_TZ) if start else None
    return {
        "id": row["id"], "localId": PROVIDER_MATCH_PREFIX + str(row["id"]),
        "name": row.get("name") or " vs ".join(teams), "matchType": row.get("matchType") or "",
        "venue": row.get("venue") or "", "status": row.get("status") or "",
        "dateTimeGMT": start.isoformat().replace("+00:00", "Z") if start else None,
        "dateTimeIST": local.isoformat() if local else None,
        "teams": teams, "teamInfo": info, "score": score,
        "matchStarted": row.get("matchStarted") is True, "matchEnded": row.get("matchEnded") is True,
        "category": category, "home": sides[0], "away": sides[1],
        "startTime": local.strftime("%d %b %Y, %H:%M IST") if local else "Schedule unavailable",
    }


class MatchListings:
    def __init__(self, fetch: Callable[[str, Row], Any] | None = None) -> None:
        self.fetch = fetch
        self.current = Snapshot()
        self.archive = Snapshot()
        self.lock = Lock()
        self.retry_at = datetime.min
        self.views: dict[str, list[Row]] = {}
        self.day: date | None = None

    def _load(self, now: datetime) -> None:
        if not settings.CRICKET_API_KEY.strip():
            self.archive.error = self.current.error = "CricketData is not configured."
            return
        if now < self.retry_at:
            if now >= min(self.current.refresh_at, self.archive.refresh_at):
                self.current.error = "CricketData quota unavailable. Showing cached matches."
            return
        if now < min(self.current.refresh_at, self.archive.refresh_at):
            return
        feed = CricketFeed(self.fetch or CricketService._provider_get, now, None, None)
        _refresh(feed, CRICAPI_CURRENT_MATCHES, self.current, 60)
        _refresh(feed, CRICAPI_MATCHES, self.archive, 600)
        self.views.clear()
        if feed.blocked:
            self.retry_at = feed.retry_at or feed.reset

    def _index(self, today: date) -> None:
        rows = self.archive.rows.copy()
        for key, row in self.current.rows.items():
            rows[key] = {**rows.get(key, {}), **{k: v for k, v in row.items() if v is not None}}
        views: dict[str, list[Row]] = {k: [] for k in ("all", "live", "today", "tomorrow", "completed")}
        for row in rows.values():
            start = CricketService._parse_datetime(row.get("dateTimeGMT"))
            start = start.replace(tzinfo=timezone.utc) if start else None
            day = (start.astimezone(CRICKET_LOCAL_TZ).date() - today).days if start else None
            ended = row.get("matchEnded") is True
            live = row.get("matchStarted") is True and row.get("matchEnded") is False
            if not live and day not in (-1, 0, 1):
                continue
            category = "LIVE" if live else "COMPLETED" if ended else {0: "TODAY", 1: "TOMORROW"}.get(day, "UPCOMING")
            item = _display(row, start, category)
            views["all"].append(item)
            if live or ended:
                views[category.lower()].append(item)
            if day in (0, 1):
                views["today" if day == 0 else "tomorrow"].append(item)
        for matches in views.values():
            matches.sort(key=lambda item: item["dateTimeGMT"] or "~")
        self.views, self.day = views, today

    def get(self, tab: str) -> Row:
        with self.lock:
            self._load(now_utc().replace(tzinfo=None))
            today = now_utc().astimezone(CRICKET_LOCAL_TZ).date()
            if not self.views or self.day != today:
                self._index(today)
            error = self.current.error or self.archive.error
            matches = self.views[tab]
            return {"matches": matches, "total": len(matches), "stale": bool(error), "error": error}


def _innings(sides):
    """Recover the provider's score fields from persisted innings strings."""
    for team in sides:
        for n, innings in enumerate((team["score"] or "").split(" & "), 1):
            parsed = re.fullmatch(r"(\d+)/(\d+)(?: \((\d+(?:\.\d+)?) ov\))?", innings)
            if parsed:
                runs, wickets, overs = parsed.groups()
                yield dict(inning=f"{team['name']} Inning {n}", r=int(runs), w=int(wickets),
                           o=float(overs) if overs else None)


def stored_listings(db, tab: str) -> Row:
    """Reuse worker data across processes without spending provider hits per visitor."""
    now = now_utc()
    today = now.astimezone(CRICKET_LOCAL_TZ).date()
    matches = []
    error = None
    rows = CricketService.get_matches(db)
    if not rows:
        error = "Waiting for the first CricketData fixture sync."
    for row in rows:
        start = datetime.fromisoformat(row["scheduledAt"]) if row["scheduledAt"] else None
        day = (start.astimezone(CRICKET_LOCAL_TZ).date() - today).days if start else None
        live = row["isLive"]
        ended = row["category"] == "COMPLETED"
        if not (tab == "all" or (tab == "live" and live) or (tab == "completed" and ended)
                or (tab == "today" and day == 0) or (tab == "tomorrow" and day == 1)):
            continue
        if live and (not row["lastUpdatedAt"] or now - datetime.fromisoformat(row["lastUpdatedAt"])
                     >= timedelta(seconds=60) or row["statusText"].startswith("Live provider update delayed")):
            error = "Live scores delayed. Showing the last recorded scores."
        sides = [row["home"], row["away"]]
        matches.append(dict(
            id=row["id"].removeprefix(PROVIDER_MATCH_PREFIX), localId=row["id"],
            name=row["tournament"], venue=row["stadium"], status=row["statusText"],
            dateTimeGMT=row["scheduledAt"], dateTimeIST=start.astimezone(CRICKET_LOCAL_TZ).isoformat() if start else None,
            teams=[s["name"] for s in sides],
            teamInfo=[dict(name=s["name"], shortname=s["code"], img=s["logo"]) for s in sides],
            score=list(_innings(sides)),
            matchStarted=live or ended, matchEnded=ended,
            **{k: row[k] for k in ("matchType", "home", "away", "category", "startTime")}
        ))
    matches.sort(key=lambda item: item["dateTimeGMT"] or "~")
    return dict(matches=matches, total=len(matches), stale=bool(error), error=error)


listings = MatchListings()
