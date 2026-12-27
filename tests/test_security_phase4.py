import importlib.util
import secrets

import pytest
from pydantic import ValidationError
from starlette.testclient import TestClient

from app.config import Settings, settings


def test_validation_does_not_echo_body_or_query_values(client):
    marker = secrets.token_hex(16)
    response = client.post("/api/account/phone/login", json={"pwd": {"unexpected": marker}})
    payload = response.json()
    assert payload["status"] == 400
    assert payload["messageCode"] == "ERR_VALIDATION"
    assert {"body"} == {error["loc"][0] for error in payload["data"]}
    assert all(set(error) == {"type", "loc", "msg"} for error in payload["data"])
    assert marker not in response.text


def test_request_log_omits_body_and_raw_url(client, caplog):
    marker = secrets.token_hex(16)
    with caplog.at_level("INFO", logger="sat_gaming"):
        client.post(f"/api/account/phone/login?test={marker}", json={"pwd": {"unexpected": marker}})
        client.get(f"/unknown/{marker}")
    messages = [record.getMessage() for record in caplog.records if record.name == "sat_gaming"]
    assert any("route=/account/phone/login" in message for message in messages)
    assert all(marker not in message for message in messages)


@pytest.mark.parametrize("environment,expect_docs", [("production", False), ("testing", True)])
def test_api_headers_and_documentation(environment, expect_docs, monkeypatch):
    from app import main

    monkeypatch.setattr(settings, "ENVIRONMENT", environment)
    monkeypatch.setattr(settings, "SENTRY_DSN", None)
    # Exercise route registration at startup without invoking network-dependent lifespan hooks.
    spec = importlib.util.spec_from_file_location("phase4_api_test", main.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with_headers = TestClient(module.app)
    for path in ("/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"):
        assert with_headers.get(path).status_code == (200 if expect_docs else 404)
    root = with_headers.get("/")
    assert ("docs" in root.json()) == expect_docs
    for response in (root, with_headers.get("/missing"), with_headers.post("/api/account/register", json={})):
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"
        assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
        assert ("Strict-Transport-Security" in response.headers) == (not expect_docs)
    with_headers.close()


@pytest.fixture
def production_options():
    # Reserved example domains are only parsed, never contacted.
    return {
        "ENVIRONMENT": "production",
        "DATABASE_URL": "postgresql://db.example.test/sat?sslmode=verify-full&gssencmode=disable",
        "REDIS_URL": "rediss://cache.example.test/0",
        "SECRET_KEY": secrets.token_urlsafe(40),
        "MONITORING_TOKEN": secrets.token_urlsafe(32),
        "DATA_ENCRYPTION_KEYS": {"test": secrets.token_urlsafe(40)},
        "DATA_ENCRYPTION_ACTIVE_KEY_ID": "test",
        "TURNSTILE_SECRET_KEY": secrets.token_urlsafe(32),
        "AUTH_COOKIE_SECURE": True,
        "BACKEND_CORS_ORIGINS": ["https://app.example.test"],
        "PAYMENT_STUB_ENABLED": False,
        "DB_ECHO": False,
    }


def test_production_accepts_tls_settings(production_options):
    assert Settings(_env_file=None, **production_options).ENVIRONMENT == "production"


@pytest.mark.parametrize(("variable", "value", "error"), [
    ("DATABASE_URL", "postgresql://db.example.test/sat", "must require PostgreSQL TLS"),
    ("DATABASE_URL", "postgresql://db.example.test/sat?sslmode=prefer", "must require PostgreSQL TLS"),
    ("DATABASE_URL", "postgresql://db.example.test/sat?sslmode=require&sslmode=disable", "must require PostgreSQL TLS"),
    ("DATABASE_URL", "postgresql://db.example.test/sat?sslmode=require", "must set gssencmode=disable"),
    ("REDIS_URL", "redis://cache.example.test/0", "must use rediss"),
    ("REDIS_URL", "rediss://cache.example.test/0?ssl_cert_reqs=none", "must verify the certificate"),
    ("REDIS_URL", "rediss://cache.example.test/0?ssl_check_hostname=false", "must verify the certificate"),
    ("DB_ECHO", True, "must be false in production"),
    ("MONITORING_TOKEN", None, "MONITORING_TOKEN must be"),
    ("MONITORING_TOKEN", "too-short", "MONITORING_TOKEN must be"),
    ("MONITORING_TOKEN", "x" * 48, "MONITORING_TOKEN must be"),
])
def test_production_rejects_insecure_connections_and_logging(production_options, variable, value, error):
    production_options[variable] = value
    with pytest.raises(ValidationError, match=error):
        Settings(_env_file=None, **production_options)
