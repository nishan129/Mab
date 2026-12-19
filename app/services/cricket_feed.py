"""Bounded CricketData requests for one claimed worker tick. No database access."""
import logging
import math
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
PAGE_SIZE = 25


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


class CricketFeed:
    def __init__(self, get, now: datetime, hits_today, hits_limit, *, budget=None):
        self.budget = budget
        self.get = get
        self.now = now
        self.reset = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        self.used = hits_today or 0
        self.limit = hits_limit if hits_limit is not None else (100 if settings.CRICKET_LOW_QUOTA_MODE else None)
        self.calls = 0
        self.pages = 0
        self.live_pages = 0
        self.details_left = 0 if settings.CRICKET_LOW_QUOTA_MODE else settings.CRICKET_MAX_DETAIL_LOOKUPS
        self.info = {}
        self.retry_at = None

    @property
    def remaining(self):
        if self.budget is not None:
            return self.budget.remaining
        if self.limit is None or self.used is None:
            return None
        return max(0, self.limit - self.used - settings.CRICKET_QUOTA_RESERVE)

    @property
    def blocked(self):
        return self.retry_at is not None or self.remaining == 0

    def next_allowed(self, normal: datetime, *, live: bool = False) -> datetime:
        if self.remaining == 0:
            return max(self.reset, self.retry_at or self.reset)
        if self.retry_at:
            return self.retry_at
        # Daily smoothing can defer a 15-second live refresh for hours. Spend
        # only the unreserved allowance while live exchange markets need it.
        if live:
            return normal
        if self.remaining and self.calls:
            # Pace the whole batch, including pagination and detail lookups.
            seconds = (self.reset - self.now).total_seconds()
            delay = math.ceil(seconds * self.calls / (self.remaining + self.calls))
            return max(normal, self.now + timedelta(seconds=delay))
        return normal

    def _retry_after(self, header):
        seconds = number(header)
        if seconds is not None:
            return self.now + timedelta(seconds=max(1, seconds))
        if header:
            try:
                when = parsedate_to_datetime(header).astimezone(timezone.utc).replace(tzinfo=None)
                if when > self.now:
                    return when
            except (ValueError, TypeError, OverflowError):
                pass
        return self.reset

    def _request(self, url, **params):
        if self.budget is None:
            return self._send(url, settings.CRICKET_API_KEY.strip(), params)
        while True:
            reservation = self.budget.reserve()
            self.used = self.budget.used
            self.limit = self.used + self.budget.remaining
            if reservation is None:
                self.retry_at = self.reset
                raise AppException(503, "Daily CricketData allowance used.", "ERR_CRICKET_PROVIDER_QUOTA")
            try:
                return self._send(url, reservation[2], params, reservation)
            except AppException as exc:
                # A 429 applies to the worker. Never switch keys on transport,
                # authentication, or rate-limit errors.
                if (exc.message_code != "ERR_CRICKET_PROVIDER_QUOTA"
                        or self.retry_at or not self.budget.remaining):
                    raise

    def _send(self, url, key, params, reservation=None):
        endpoint = url.rsplit("/", 1)[-1]
        self.calls += 1
        if reservation is None:
            self.used += 1
        try:
            payload = self.get(url, {**params, "apikey": key})
        except (httpx.HTTPError, ValueError) as exc:
            response = getattr(exc, "response", None)
            status = response.status_code if response is not None else None
            # HTTP exception strings contain the full URL including the API key.
            logger.warning("CricketData endpoint=%s offset=%s http=%s error=%s",
                           endpoint, params.get("offset"), status, type(exc).__name__)
            if status == 429:
                self.retry_at = self._retry_after(response.headers.get("Retry-After"))
                raise AppException(503, "CricketData rate limit reached.", "ERR_CRICKET_PROVIDER_QUOTA") from None
            raise AppException(503, "Live cricket provider is temporarily unavailable.",
                               "ERR_CRICKET_PROVIDER_UNAVAILABLE") from None

        info = payload.get("info") if isinstance(payload, dict) else None
        info = info if isinstance(info, dict) else {}
        self.info = {}
        for field in ("hitsToday", "hitsLimit", "credits"):
            value = number(info.get(field))
            if value is not None:
                self.info[field] = value
        if reservation is None:
            self.limit = self.info.get("hitsLimit", self.limit)
            self.used = max(self.used, self.info.get("hitsToday", 0))
        else:
            self.budget.reconcile(reservation, self.info.get("hitsToday"), self.info.get("hitsLimit"))
            self.used = self.budget.used
            self.limit = self.used + self.budget.remaining
        logger.info("CricketData endpoint=%s offset=%s totalRows=%s hitsToday=%s hitsLimit=%s credits=%s",
                    endpoint, params.get("offset"), number(info.get("totalRows")),
                    self.used, self.limit, self.info.get("credits"))
        try:
            validate_response(payload)
        except AppException as exc:
            logger.warning("CricketData endpoint=%s error=%s", endpoint, exc.message_code)
            if exc.message_code == "ERR_CRICKET_PROVIDER_QUOTA":
                reason = " ".join(str(payload.get(k) or "") for k in ("reason", "message", "error")).lower()
                if reservation and ("daily" in reason or self.info.get("hitsToday", 0) >= 100):
                    self.budget.reconcile(reservation, None, None, exhausted=True)
                    self.limit = self.used + self.budget.remaining
                else:
                    self.retry_at = self.reset
            raise
        return payload, info

    def scoreboard(self):
        """One compact response for every watched match. Missing rows never renew freshness."""
        if self.blocked:
            return {}
        payload, _ = self._request(CRICAPI_SCORE)
        rows = payload.get("data")
        if not isinstance(rows, list):
            raise AppException(503, "Invalid CricketData scoreboard.", "ERR_CRICKET_PROVIDER_RESPONSE")
        self.live_pages += 1
        return {r["id"]: r for r in rows if isinstance(r, dict) and isinstance(r.get("id"), str)}

    @staticmethod
    def score_detail(row, match):
        """Bind scores to stored teams, even when the provider reverses batting order."""
        if not row or row.get("ms") not in ("live", "result") or not isinstance(row.get("status"), str):
            return None
        if not row["status"].strip():
            return None
        teams = {name.strip().casefold(): name for name in (match.home_name, match.away_name)}
        scores = []
        for key in ("t1", "t2"):
            name = re.sub(r"\s*\[[^]]+\]$", "", str(row.get(key) or "").strip())
            team = teams.pop(name.casefold(), None)
            if not team:
                return None
            score = str(row.get(key + "s") or "").strip()
            if not score:
                continue
            parsed = re.fullmatch(r"(\d+)/(\d+)(?:\s*\((\d+(?:\.\d+)?)\))?", score)
            if not parsed:
                return None
            runs, wickets, overs = parsed.groups()
            scores.append(dict(inning=team, r=runs, w=wickets, o=overs))
        if not scores and row["ms"] == "live":
            return None
        return dict(matchStarted=True, matchEnded=row["ms"] == "result",
                    status=row["status"], score=scores)

    def live_scores(self, wanted: set[str], parse_list):
        """Refresh known fixtures in bulk. Absence here never counts as a miss."""
        rows, _ = self.discover(parse_list, wanted=wanted)
        return {str(row["id"]): row for row in rows if str(row["id"]) in wanted
                and isinstance(row.get("matchStarted"), bool)
                and isinstance(row.get("matchEnded"), bool)}

    def discover(self, parse_list, *, wanted=None):
        """Return usable rows and whether absence is meaningful across the entire feed."""
        rows = {}
        total = None
        offset = 0
        reason = "page_cap"
        for page_index in range(settings.CRICKET_MAX_DISCOVERY_PAGES):
            if self.blocked:
                reason = "quota"
                break
            try:
                payload, info = self._request(CRICAPI_CURRENT_MATCHES, offset=offset)
                page = parse_list(payload)
            except AppException as exc:
                reason = exc.message_code
                if not page_index and not self.blocked:
                    raise
                break
            if wanted is None:
                self.pages += 1
            else:
                self.live_pages += 1
            if "offsetRows" in info and number(info["offsetRows"]) != offset:
                reason = "offset_mismatch"
                break
            count = number(info.get("totalRows"))
            if page_index == 0:
                total = count
            for row in page:
                key = str(row.get("id") or "").strip()
                if key:
                    rows.setdefault(key, row)
            offset += len(page)
            if len(rows) != offset or count != total or (total is not None and offset > total):
                reason = "duplicate_missing_id_or_changed_total"
                break
            if wanted is not None and wanted.issubset(rows):
                return list(rows.values()), False
            if total is not None and offset == total and "data" in payload:
                return list(rows.values()), True
            if not page or (total is None and len(page) < PAGE_SIZE):
                reason = "short_page_or_unknown_total"
                break
        logger.warning("CricketData %s incomplete reason=%s pages=%s received=%s totalRows=%s",
                       "discovery" if wanted is None else "live refresh", reason,
                       self.pages if wanted is None else self.live_pages, len(rows), total)
        return list(rows.values()), False

    def detail(self, external_id):
        if not external_id or not self.details_left or self.blocked:
            return None
        self.details_left -= 1
        try:
            payload, _ = self._request(CRICAPI_MATCH_INFO, id=external_id)
        except AppException as exc:
            logger.warning("CricketData match_info failed match=%s error=%s", external_id, exc.message_code)
            return None
        detail = payload.get("data")
        if not isinstance(detail, dict) or str(detail.get("id") or "") != external_id:
            logger.warning("CricketData match_info invalid response match=%s", external_id)
            return None
        return detail
