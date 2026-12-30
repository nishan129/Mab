from datetime import datetime, timedelta

import httpx
import pytest

from app.config import settings
from app.core.exceptions import AppException
from app.services.cricket_feed import CRICAPI_CURRENT_MATCHES, CricketFetch


def test_provider_failure_is_sanitized_and_attempt_is_not_retried(monkeypatch, caplog):
    monkeypatch.setattr(settings, "CRICKET_API_KEY", "never-log-this-key")
    calls = 0

    def get(url, params):
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("never-log-this-key")

    fetch = CricketFetch(get, datetime(2026, 12, 27, 8))
    with pytest.raises(AppException) as error:
        fetch.request(CRICAPI_CURRENT_MATCHES, offset=0)
    assert error.value.message_code == "ERR_CRICKET_PROVIDER_UNAVAILABLE"
    assert calls == 1
    with pytest.raises(RuntimeError, match="already been used"):
        fetch.request(CRICAPI_CURRENT_MATCHES, offset=0)
    assert calls == 1
    assert "never-log-this-key" not in caplog.text
    assert "never-log-this-key" not in error.value.message


def test_provider_reported_quota_cools_down_even_for_successful_response():
    data = {"status": "success", "data": [], "info": {"hitsToday": 50, "hitsLimit": 50}}
    now = datetime(2026, 12, 27, 8)
    fetch = CricketFetch(lambda *_: data, now)
    assert fetch.request(CRICAPI_CURRENT_MATCHES) == (data, data["info"])
    assert fetch.retry_at == now + timedelta(hours=16)
