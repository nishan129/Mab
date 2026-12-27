import logging
import sys
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app.core import observability


def test_sentry_initializes_with_environment_release_and_privacy(monkeypatch):
    calls = []
    fake_sdk = SimpleNamespace(init=lambda **kwargs: calls.append(kwargs))
    monkeypatch.setitem(sys.modules, "sentry_sdk", fake_sdk)
    monkeypatch.setattr(observability, "settings", SimpleNamespace(
        SENTRY_DSN=SecretStr("https://public@example.ingest.sentry.io/1"),
        ENVIRONMENT="testing", SENTRY_RELEASE=None, VERSION="test-release",
    ))

    assert observability.initialize_sentry() is True
    assert len(calls) == 1
    assert calls[0]["environment"] == "testing"
    assert calls[0]["release"] == "test-release"
    assert calls[0]["send_default_pii"] is False
    assert calls[0]["max_request_body_size"] == "never"
    assert calls[0]["include_local_variables"] is False
    assert callable(calls[0]["before_send"])


@pytest.mark.parametrize("dsn", [None, SecretStr("")])
def test_sentry_is_not_imported_or_initialized_without_dsn(monkeypatch, dsn):
    fake_sdk = SimpleNamespace(init=lambda **_kwargs: (_ for _ in ()).throw(AssertionError("unexpected init")))
    monkeypatch.setitem(sys.modules, "sentry_sdk", fake_sdk)
    monkeypatch.setattr(observability, "settings", SimpleNamespace(SENTRY_DSN=dsn))

    assert observability.initialize_sentry() is False


def test_sentry_event_scrubber_removes_request_credentials():
    event = {
        "request": {
            "url": "https://app.example.com/path?ticket=secret-value",
            "headers": {"Authorization": "Bearer private-token", "Cookie": "session=private"},
            "cookies": {"session": "private"},
            "data": {"password": "private"},
        },
        "extra": {
            "authorization": "Bearer private-token",
            "message": "token=private-token SECRET_KEY=private Cookie: session=private",
        },
    }

    sanitized = observability._sanitize_event(event)
    assert sanitized["request"] == {"url": "https://app.example.com/path"}
    assert sanitized["extra"] == {
        "message": "token=[Filtered] SECRET_KEY=[Filtered] Cookie: [Filtered]"
    }


def test_uvicorn_websocket_handshake_log_omits_ticket(caplog):
    observability.configure_server_logging()
    logger = logging.getLogger("uvicorn.error")
    with caplog.at_level(logging.INFO, logger=logger.name):
        logger.info('%s - "WebSocket %s" %d', "test-client", "/ws?ticket=local-marker", 403)
    assert '"WebSocket /ws" 403' in caplog.text
    assert "local-marker" not in caplog.text
