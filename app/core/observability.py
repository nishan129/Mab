"""Privacy-conscious optional Sentry initialization shared by API and workers."""
from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from urllib.parse import urlsplit, urlunsplit

from app.config import settings


_SENSITIVE_KEYS = {
    "authorization", "proxy_authorization", "cookie", "cookies", "set_cookie",
    "headers", "access_token", "refresh_token", "firebaseidtoken", "firebase_id_token", "token", "ticket", "secret",
    "password", "api_key", "x_api_key", "apikey", "secret_key", "client_secret",
    "private_key", "database_url", "redis_url", "sentry_dsn",
}
_BEARER_PATTERN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*")
_QUERY_SECRET_PATTERN = re.compile(
    r"(?i)\b(access_token|refresh_token|token|ticket|secret(?:[_-]?key)?|client[_-]?secret|private[_-]?key|"
    r"api_key|x-api-key|password|authorization|proxy-authorization|database_url|redis_url|sentry_dsn)"
    r"\s*[:=]\s*([^&#\s,;]+)"
)
_COOKIE_HEADER_PATTERN = re.compile(r"(?im)\b(cookie|set-cookie)\s*:\s*[^\r\n]+")


class _WebSocketLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if '"WebSocket %s"' in str(record.msg) and isinstance(args, tuple) and len(args) >= 2:
            record.args = (args[0], str(args[1]).split("?", 1)[0], *args[2:])
        return True


_websocket_log_filter = _WebSocketLogFilter()


def configure_server_logging() -> None:
    # Uvicorn logs WebSocket handshakes through uvicorn.error even with --no-access-log.
    logging.getLogger("uvicorn.error").addFilter(_websocket_log_filter)


def _scrub(value):
    if isinstance(value, dict):
        for key in list(value):
            if str(key).lower().replace("-", "_") in _SENSITIVE_KEYS:
                value.pop(key, None)
            else:
                value[key] = _scrub(value[key])
        return value
    if isinstance(value, list):
        return [_scrub(item) for item in value]
    if isinstance(value, str):
        value = _BEARER_PATTERN.sub("Bearer [Filtered]", value)
        value = _COOKIE_HEADER_PATTERN.sub(r"\1: [Filtered]", value)
        return _QUERY_SECRET_PATTERN.sub(r"\1=[Filtered]", value)
    return value


def _sanitize_event(event, _hint=None):
    """Remove request credentials and scrub token-like values before transport."""
    request = event.get("request")
    if isinstance(request, dict):
        for key in ("headers", "cookies", "data", "query_string", "env"):
            request.pop(key, None)
        raw_url = request.get("url")
        if isinstance(raw_url, str):
            parsed = urlsplit(raw_url)
            host = parsed.hostname or ""
            if parsed.port:
                host = f"{host}:{parsed.port}"
            request["url"] = urlunsplit((parsed.scheme, host, parsed.path, "", ""))
    return _scrub(event)


def _sanitize_breadcrumb(crumb, _hint=None):
    return _scrub(crumb)


def initialize_sentry() -> bool:
    """Initialize Sentry when configured; return whether it was enabled."""
    if not settings.SENTRY_DSN or not settings.SENTRY_DSN.get_secret_value().strip():
        return False

    import sentry_sdk

    sentry_sdk.init(
        dsn=settings.SENTRY_DSN.get_secret_value(),
        environment=settings.ENVIRONMENT,
        release=settings.SENTRY_RELEASE or settings.VERSION,
        send_default_pii=False,
        max_request_body_size="never",
        include_local_variables=False,
        before_send=_sanitize_event,
        before_send_transaction=_sanitize_event,
        before_breadcrumb=_sanitize_breadcrumb,
    )
    return True
