from app.config import Settings, settings
from app.api.v1.auth import _cookie_options
from pydantic import ValidationError


def test_production_ws_origins_default_to_exact_api_cors_origins():
    config = Settings(
        _env_file=None,
        ENVIRONMENT="production",
        DATABASE_URL="postgresql+psycopg://sat@db.example.net:5432/sat?sslmode=verify-full&gssencmode=disable",
        SECRET_KEY="strong-secret-key-for-production-tests-123456",
        MONITORING_TOKEN="phase-six-test-monitoring-token-1234567890",
        TURNSTILE_SECRET_KEY="configured-test-turnstile-secret",
        REDIS_URL="rediss://redis.example.net:6379/0",
        DATA_ENCRYPTION_KEYS={"primary": "dedicated-data-encryption-test-material-123456"},
        DATA_ENCRYPTION_ACTIVE_KEY_ID="primary",
        BACKEND_CORS_ORIGINS=["https://app.example.com"],
    )
    assert config.WS_ALLOWED_ORIGINS == ["https://app.example.com"]
    assert config.AUTH_COOKIE_SAMESITE == "lax"

    rollback_config = Settings(
        _env_file=None,
        ENVIRONMENT="production",
        DATABASE_URL="postgresql+psycopg://sat@db.example.net:5432/sat?sslmode=verify-full&gssencmode=disable",
        SECRET_KEY="strong-secret-key-for-production-tests-123456",
        MONITORING_TOKEN="phase-six-test-monitoring-token-1234567890",
        TURNSTILE_SECRET_KEY="configured-test-turnstile-secret",
        REDIS_URL="rediss://redis.example.net:6379/0",
        DATA_ENCRYPTION_KEYS={"primary": "dedicated-data-encryption-test-material-123456"},
        DATA_ENCRYPTION_ACTIVE_KEY_ID="primary",
        BACKEND_CORS_ORIGINS=["https://app.example.com"],
        AUTH_COOKIE_SAMESITE="none",
    )
    assert rollback_config.AUTH_COOKIE_SAMESITE == "none"


def test_production_rejects_different_ws_and_api_origin_lists():
    try:
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            DATABASE_URL="postgresql+psycopg://sat@db.example.net:5432/sat?sslmode=verify-full&gssencmode=disable",
            SECRET_KEY="strong-secret-key-for-production-tests-123456",
            MONITORING_TOKEN="phase-six-test-monitoring-token-1234567890",
            TURNSTILE_SECRET_KEY="configured-test-turnstile-secret",
            REDIS_URL="rediss://redis.example.net:6379/0",
            DATA_ENCRYPTION_KEYS={"primary": "dedicated-data-encryption-test-material-123456"},
            DATA_ENCRYPTION_ACTIVE_KEY_ID="primary",
            BACKEND_CORS_ORIGINS=["https://app.example.com"],
            WS_ALLOWED_ORIGINS=["https://other.example.com"],
        )
    except ValidationError:
        return
    raise AssertionError("mismatched WS/API origin allowlists must be rejected")


def test_production_auth_cookies_are_secure_host_only_and_same_site(monkeypatch):
    monkeypatch.setattr(settings, "TESTING", False)
    monkeypatch.setattr(settings, "AUTH_COOKIE_SECURE", True)
    monkeypatch.setattr(settings, "AUTH_COOKIE_SAMESITE", "lax")
    access = _cookie_options("/")
    refresh = _cookie_options("/api/auth/refresh")
    for options in (access, refresh):
        assert options["httponly"] is True
        assert options["secure"] is True
        assert options["samesite"] == "lax"
        assert "domain" not in options
    assert refresh["path"] == "/api/auth/refresh"


def test_credentialed_origin_lists_reject_wildcards_and_paths():
    for origin in ("*", "https://app.example.com/path"):
        try:
            Settings(
                _env_file=None,
                DATABASE_URL="postgresql+psycopg://sat@db.example.net:5432/sat?sslmode=verify-full&gssencmode=disable",
                SECRET_KEY="test-secret",
                BACKEND_CORS_ORIGINS=[origin],
            )
        except ValidationError:
            continue
        raise AssertionError(f"non-origin CORS value was accepted: {origin}")


def test_cookie_authenticated_unsafe_requests_require_an_allowed_origin(client, monkeypatch):
    monkeypatch.setattr(settings, "TESTING", False)
    allowed_origin = settings.BACKEND_CORS_ORIGINS[0]
    denied = client.post("/api/account/info", headers={"Origin": "https://attacker.example", "Cookie": "sat_access_token=bad"})
    assert denied.status_code == 403

    allowed = client.post("/api/account/info", headers={"Origin": allowed_origin, "Cookie": "sat_access_token=bad"})
    assert allowed.status_code == 401
    assert allowed.headers.get("access-control-allow-origin") == allowed_origin

    preflight = client.options("/api/account/info", headers={
        "Origin": allowed_origin,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type,idempotency-key",
    })
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == allowed_origin

    denied_preflight = client.options("/api/account/info", headers={
        "Origin": "https://attacker.example",
        "Access-Control-Request-Method": "POST",
    })
    assert denied_preflight.status_code == 400
