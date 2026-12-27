import pytest
from pydantic import SecretStr
from starlette.testclient import TestClient

from app import ws_main
from app.api.v1 import lottery
from app.config import settings
from app.core.monitoring import validate_monitoring_settings
from app.main import app as api_app


MONITORING_TOKEN = "local-test-monitoring-token-with-32-byte-strength-123"


@pytest.mark.parametrize("token", [None, "too-short", "x" * 48])
def test_production_metrics_services_reject_missing_or_weak_token(token, monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "MONITORING_TOKEN", SecretStr(token) if token is not None else None)

    with pytest.raises(RuntimeError, match="MONITORING_TOKEN"):
        validate_monitoring_settings()


def test_production_metrics_services_accept_strong_token(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "MONITORING_TOKEN", SecretStr(MONITORING_TOKEN))

    validate_monitoring_settings()


def _stub_metrics(monkeypatch):
    monkeypatch.setattr(lottery, "prometheus_text", lambda: "sat_test_metric 1")
    monkeypatch.setattr(lottery, "database_pool_values", lambda _engine: {})
    monkeypatch.setattr(lottery.ws_manager, "connection_count", lambda: 0)
    monkeypatch.setattr(ws_main, "prometheus_text", lambda: "sat_test_metric 1")
    monkeypatch.setattr(ws_main, "database_pool_values", lambda _engine: {})
    monkeypatch.setattr(ws_main.ws_manager, "connection_count", lambda: 0)


def _client(route: str) -> TestClient:
    return TestClient(api_app if route == "api" else ws_main.app)


def _path(route: str) -> str:
    return "/api/v1/lottery/metrics" if route == "api" else "/metrics"


@pytest.mark.parametrize("route", ["api", "gateway"])
def test_metrics_routes_reject_missing_and_wrong_tokens(route, monkeypatch):
    monkeypatch.setattr(settings, "MONITORING_TOKEN", SecretStr(MONITORING_TOKEN))
    _stub_metrics(monkeypatch)
    client = _client(route)

    assert client.get(_path(route)).status_code == 401
    assert client.get(_path(route), headers={"X-Monitoring-Token": "wrong-token"}).status_code == 401


@pytest.mark.parametrize("route", ["api", "gateway"])
def test_metrics_routes_accept_valid_token(route, monkeypatch):
    monkeypatch.setattr(settings, "MONITORING_TOKEN", SecretStr(MONITORING_TOKEN))
    _stub_metrics(monkeypatch)
    response = _client(route).get(_path(route), headers={"X-Monitoring-Token": MONITORING_TOKEN})

    assert response.status_code == 200
    assert "sat_test_metric 1" in response.text


@pytest.mark.parametrize("route", ["api", "gateway"])
def test_metrics_routes_fail_closed_when_unconfigured(route, monkeypatch):
    monkeypatch.setattr(settings, "MONITORING_TOKEN", None)
    _stub_metrics(monkeypatch)

    assert _client(route).get(_path(route)).status_code == 503


@pytest.mark.parametrize("route", ["api", "gateway"])
def test_health_routes_remain_unauthenticated(route):
    assert _client(route).get("/health").status_code == 200
