"""Provider response validation and HTTP helpers for the Cricket worker."""
import logging
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import httpx

from app.config import settings
from app.core.exceptions import AppException


logger = logging.getLogger("cricket_service")
CRICAPI_CURRENT_MATCHES = "https://api.cricapi.com/v1/currentMatches"
CRICAPI_MATCHES = "https://api.cricapi.com/v1/matches"
CRICAPI_MATCH_INFO = "https://api.cricapi.com/v1/match_info"
CRICAPI_SCORE = "https://api.cricapi.com/v1/cricScore"
CRICAPI_FANTASY_ENDPOINTS = {
    "squad": "https://api.cricapi.com/v1/match_squad",
    "scorecard": "https://api.cricapi.com/v1/match_scorecard",
    "points": "https://api.cricapi.com/v1/match_points",
}
PAGE_SIZE = 25


def normalize_scoreboard(payload):
    """Map the compact CricketData feed into the stored listing format."""
    data = payload.get("data")
    if not isinstance(data, list):
        raise AppException(503, "CricketData returned an invalid scoreboard.", "ERR_CRICKET_PROVIDER_RESPONSE")

    def team(row, key):
        name = str(row.get(key) or "").strip()
        if not name:
            return None
        suffix = re.search(r"\s*\[([^]]+)\]$", name)
        code = suffix[1].strip() if suffix else name
        if suffix:
            name = name[:suffix.start()].strip()
        score = str(row.get(f"{key}s") or "").strip()
        # Keep the worker's persisted innings format where compact scores provide overs.
        score = re.sub(r"\((\d+(?:\.\d+)?)\)", r"(\1 ov)", score)
        return {"name": name[:100], "code": code[:20], "logo": str(row.get(f"{key}img") or "")[:255], "score": score[:100]}

    fixtures = {}
    for row in data:
        if not isinstance(row, dict):
            continue
        match_id = row.get("id")
        lifecycle = str(row.get("ms") or "").strip().lower()
        if not isinstance(match_id, str) or not match_id.strip() or len(match_id) > 55:
            continue
        if lifecycle not in {"fixture", "live", "result"}:
            continue
        try:
            start = datetime.fromisoformat(str(row.get("dateTimeGMT") or ""))
        except ValueError:
            continue
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        home, away = team(row, "t1"), team(row, "t2")
        if not home or not away or not home["name"] or not away["name"]:
            continue
        fixtures.setdefault(match_id, {
            "id": match_id,
            "name": str(row.get("name") or f"{home['name']} vs {away['name']}")[:150],
            "status": str(row.get("status") or {"fixture": "Scheduled", "live": "Live", "result": "Completed"}[lifecycle])[:100],
            "matchType": str(row.get("matchType") or "")[:20].upper(),
            "dateTimeGMT": start.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            "home": home,
            "away": away,
            "matchStarted": lifecycle in {"live", "result"},
            "matchEnded": lifecycle == "result",
        })
    if data and not fixtures:
        raise AppException(503, "CricketData returned no usable scoreboard fixtures.", "ERR_CRICKET_PROVIDER_RESPONSE")
    return list(fixtures.values())


def freshness_seconds():
    return 60 if settings.CRICKET_LOW_QUOTA_MODE else max(60, settings.CRICKET_LIVE_SYNC_INTERVAL_SECONDS * 4)


def _redact_feed_url(record):
    # HTTPX logs request.url at INFO. Keep the status and endpoint, remove the query key.
    if isinstance(record.args, tuple):
        record.args = tuple(
            arg.copy_remove_param("apikey")
            if isinstance(arg, httpx.URL) and arg.host == "api.cricapi.com"
            else arg
            for arg in record.args
        )
    return True


logging.getLogger("httpx").addFilter(_redact_feed_url)


def number(value):
    """Only allow non-negative integer fields from provider metadata into logs and counters."""
    if isinstance(value, str) and value.isdecimal() and len(value) <= 10:
        value = int(value)
    if type(value) is int and 0 <= value <= 2_147_483_647:
        return value
    return None


def validate_response(payload):
    if not isinstance(payload, dict):
        raise AppException(503, "CricAPI returned an invalid response envelope.", "ERR_CRICKET_PROVIDER_RESPONSE")
    if str(payload.get("status", "")).strip().lower() == "success":
        return
    reason = " ".join(str(payload.get(k) or "") for k in ("reason", "message", "error")).lower()
    if any(word in reason for word in ("quota", "limit", "credit", "hits")):
        raise AppException(503, "CricAPI request quota is exhausted.", "ERR_CRICKET_PROVIDER_QUOTA")
    if any(word in reason for word in ("api key", "apikey", "unauthor", "not authorized")):
        raise AppException(503, "CricAPI rejected CRICKET_API_KEY. Check the key and subscription.",
                           "ERR_CRICKET_PROVIDER_AUTH")
    raise AppException(503, "CricAPI reported a provider failure.", "ERR_CRICKET_PROVIDER_FAILURE")


def retry_after(header, now):
    seconds = number(header)
    if seconds is not None:
        return now + timedelta(seconds=max(1, seconds))
    if header:
        try:
            when = parsedate_to_datetime(header).astimezone(timezone.utc).replace(tzinfo=None)
            if when > now:
                return when
        except (ValueError, TypeError, OverflowError):
            pass
    return (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)


class CricketFetch:
    """One HTTP attempt for a slot already reserved in PostgreSQL."""

    def __init__(self, get, now):
        self.get = get
        self.now = now
        self.retry_at = None
        self.attempted = False

    def request(self, url, **params):
        if self.attempted:
            raise RuntimeError("Cricket provider slot has already been used")
        self.attempted = True
        endpoint = url.rsplit("/", 1)[-1]
        try:
            payload = self.get(url, {**params, "apikey": settings.CRICKET_API_KEY.strip()})
        except (httpx.HTTPError, ValueError) as exc:
            response = getattr(exc, "response", None)
            status = response.status_code if response is not None else None
            logger.warning("CricketData endpoint=%s http=%s error=%s", endpoint, status, type(exc).__name__)
            if status == 429:
                self.retry_at = retry_after(response.headers.get("Retry-After"), self.now)
                raise AppException(503, "CricketData rate limit reached.", "ERR_CRICKET_PROVIDER_QUOTA") from None
            raise AppException(503, "CricketData request failed.", "ERR_CRICKET_PROVIDER_UNAVAILABLE") from None

        try:
            validate_response(payload)
        except AppException as exc:
            if exc.message_code == "ERR_CRICKET_PROVIDER_QUOTA":
                self.retry_at = retry_after(None, self.now)
            raise

        info = payload.get("info")
        info = info if isinstance(info, dict) else {}
        used, limit = number(info.get("hitsToday")), number(info.get("hitsLimit"))
        if used is not None and limit and used >= limit:
            self.retry_at = retry_after(None, self.now)
        logger.info("CricketData endpoint=%s offset=%s hitsToday=%s hitsLimit=%s",
                    endpoint, params.get("offset"), used, limit)
        return payload, info
