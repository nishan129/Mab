"""Bounded CricketData requests for one claimed worker tick. No database access."""
import logging
import math
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import httpx

from app.config import settings
from app.core.exceptions import AppException


logger = logging.getLogger("cricket_service")
CRICAPI_CURRENT_MATCHES = "https://api.cricapi.com/v1/currentMatches"
CRICAPI_MATCHES = "https://api.cricapi.com/v1/matches"
CRICAPI_MATCH_INFO = "https://api.cricapi.com/v1/match_info"
PAGE_SIZE = 25


def _redact_feed_url(record):
    # HTTPX logs request.url at INFO. Keep the status and endpoint, remove the query key.
    if isinstance(record.args, tuple):
        record.args = tuple(
            arg.copy_remove_param("apikey")
            if isinstance(arg, httpx.URL) and arg.host == "api.cricapi.com"
            and arg.path in ("/v1/currentMatches", "/v1/matches", "/v1/match_info") else arg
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
    def __init__(self, get, now: datetime, hits_today, hits_limit):
        self.get = get
        self.now = now
        self.reset = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        self.used = hits_today
        self.limit = hits_limit
        self.calls = 0
        self.pages = 0
        self.details_left = settings.CRICKET_MAX_DETAIL_LOOKUPS
        self.info = {}
        self.retry_at = None

    @property
    def remaining(self):
        if self.limit is None or self.used is None:
            return None
        return max(0, self.limit - self.used - settings.CRICKET_QUOTA_RESERVE)

    @property
    def blocked(self):
        return self.retry_at is not None or self.remaining == 0

    def next_allowed(self, normal: datetime) -> datetime:
        if self.remaining == 0:
            return max(self.reset, self.retry_at or self.reset)
        if self.retry_at:
            return self.retry_at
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
        endpoint = url.rsplit("/", 1)[-1]
        self.calls += 1
        if self.used is not None:
            self.used += 1  # Count the request even if the counters lag or a response is lost.
        try:
            payload = self.get(url, {"apikey": settings.CRICKET_API_KEY.strip(), **params})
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
        for key in ("hitsToday", "hitsLimit", "credits"):
            value = number(info.get(key))
            if value is not None:
                self.info[key] = value
        self.limit = self.info.get("hitsLimit", self.limit)
        if "hitsToday" in self.info:
            self.used = max(self.used or 0, self.info["hitsToday"])
        logger.info("CricketData endpoint=%s offset=%s totalRows=%s hitsToday=%s hitsLimit=%s credits=%s",
                    endpoint, params.get("offset"), number(info.get("totalRows")),
                    self.used, self.limit, self.info.get("credits"))
        try:
            validate_response(payload)
        except AppException as exc:
            logger.warning("CricketData endpoint=%s error=%s", endpoint, exc.message_code)
            if exc.message_code == "ERR_CRICKET_PROVIDER_QUOTA":
                self.retry_at = self.reset
            raise
        return payload, info

    def discover(self, parse_list):
        """Return usable rows and whether absence is meaningful across the entire feed."""
        rows = {}
        total = None
        offset = 0
        reason = "page_cap"
        for _ in range(settings.CRICKET_MAX_DISCOVERY_PAGES):
            if self.blocked:
                reason = "quota"
                break
            try:
                payload, info = self._request(CRICAPI_CURRENT_MATCHES, offset=offset)
                page = parse_list(payload)
            except AppException as exc:
                reason = exc.message_code
                if not self.pages and not self.blocked:
                    raise
                break
            self.pages += 1
            if "offsetRows" in info and number(info["offsetRows"]) != offset:
                reason = "offset_mismatch"
                break
            count = number(info.get("totalRows"))
            if self.pages == 1:
                total = count
            for row in page:
                key = str(row.get("id") or "").strip()
                if key:
                    rows.setdefault(key, row)
            offset += len(page)
            if len(rows) != offset or count != total or (total is not None and offset > total):
                reason = "duplicate_missing_id_or_changed_total"
                break
            if total is not None and offset == total and "data" in payload:
                return list(rows.values()), True
            if not page or (total is None and len(page) < PAGE_SIZE):
                reason = "short_page_or_unknown_total"
                break
        logger.warning("CricketData discovery incomplete reason=%s pages=%s received=%s totalRows=%s",
                       reason, self.pages, len(rows), total)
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
