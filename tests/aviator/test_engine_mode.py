import pytest

from app.services import aviator_engine
from app.services.aviator_engine import engine_mode
from app.config import Settings


def _settings(**overrides):
    values = {"SECRET_KEY": "unit-test-secret",
        "DATABASE_URL": "postgresql+psycopg://unit:unit@localhost/sat_test",
        "ENVIRONMENT": "development", "AVIATOR_WALLET_MODE": "legacy"}
    values.update(overrides)
    return Settings(**values)


def test_worker_mode_is_the_default(monkeypatch):
    assert _settings().AVIATOR_ENGINE_MODE == "worker"
    monkeypatch.setattr(aviator_engine.settings, "AVIATOR_ENGINE_MODE", "worker")
    assert engine_mode() == "worker"


@pytest.mark.parametrize("mode", ["api", "worker", "off"])
def test_supported_modes_initialize_correctly(mode, monkeypatch):
    configured = _settings(AVIATOR_ENGINE_MODE=mode)
    assert configured.AVIATOR_ENGINE_MODE == mode
    monkeypatch.setattr(aviator_engine.settings, "AVIATOR_ENGINE_MODE", mode)
    assert engine_mode() == mode


@pytest.mark.parametrize("mode", ["main", "both", "", None])
def test_unknown_engine_mode_fails_settings_initialization_with_value_and_allowed_values(mode):
    with pytest.raises(ValueError, match="AVIATOR_ENGINE_MODE") as error:
        _settings(AVIATOR_ENGINE_MODE=mode)
    message = str(error.value)
    assert repr(mode) in message
    assert "api, worker, off" in message


@pytest.mark.parametrize(("value", "expected"), [("legacy", "legacy"), ("main", "main"), (" MAIN ", "main")])
def test_aviator_wallet_mode_validation_accepts_only_supported_values(value, expected):
    assert Settings.validate_aviator_wallet_mode(value) == expected


@pytest.mark.parametrize("value", ["both", "off", "", None])
def test_aviator_wallet_mode_validation_rejects_unknown_values(value):
    with pytest.raises(ValueError, match="AVIATOR_WALLET_MODE") as error:
        Settings.validate_aviator_wallet_mode(value)
    assert repr(value) in str(error.value)
    assert "legacy, main" in str(error.value)


@pytest.mark.parametrize("mode", ["legacy", "main"])
def test_wallet_modes_initialize_correctly(mode):
    environment = "staging" if mode == "main" else "development"
    configured = Settings(SECRET_KEY="unit-test-secret",
        DATABASE_URL="postgresql+psycopg://unit:unit@localhost/sat_test",
        AVIATOR_ENGINE_MODE="api", AVIATOR_WALLET_MODE=mode, ENVIRONMENT=environment)
    assert configured.AVIATOR_WALLET_MODE == mode


def test_worker_leader_status_is_exposed_and_missing_leader_gauge_is_zero(monkeypatch):
    monkeypatch.setattr(aviator_engine.settings, "AVIATOR_ENGINE_MODE", "worker")
    monkeypatch.setattr(aviator_engine.settings, "AVIATOR_WALLET_MODE", "legacy")
    monkeypatch.setattr(aviator_engine, "_worker_leader_state", "missing")
    assert aviator_engine.engine_status() == {
        "engine_mode": "worker", "wallet_mode": "legacy", "worker_leader": "missing"}
    assert aviator_engine.worker_leader_gauges("missing") == {
        "aviator_engine_worker_leader_active": 0.0,
        "aviator_engine_redis_reachable": 1.0,
    }
    assert aviator_engine.worker_leader_gauges("redis_unreachable") == {
        "aviator_engine_worker_leader_active": 0.0,
        "aviator_engine_redis_reachable": 0.0,
    }


@pytest.mark.parametrize("mode", ["api", "worker", "off"])
def test_api_lifespan_never_starts_the_round_engine(mode, monkeypatch):
    import inspect
    from app import main

    monkeypatch.setattr(aviator_engine.settings, "AVIATOR_ENGINE_MODE", mode)
    source = inspect.getsource(main.lifespan)
    assert "start_game_loop" not in source
    assert "start_event_fanout()" in source
    assert not hasattr(main, "start_game_loop")


def test_main_bet_availability_reasons_are_distinct():
    from app.services import aviator_games

    assert aviator_games._main_bet_unavailable_reason("off", "active") == "engine_mode_off"
    assert aviator_games._main_bet_unavailable_reason("worker", "missing") == "no_active_leader"
    assert aviator_games._main_bet_unavailable_reason("worker", "redis_unreachable") == "redis_unreachable"
    assert aviator_games._main_bet_unavailable_reason("api", "active") is None


@pytest.mark.parametrize(("error", "reason"), [
    ("Main-wallet event history is unavailable", "event_history_unavailable"),
    ("Aviator round changed; the bet was not registered", "round_changed"),
    ("stale_epoch", "stale_epoch"),
    ("Aviator projection is delayed; actions are paused", "projection_delayed"),
    ("Betting is not open", "round_not_open"),
])
def test_main_bet_registration_errors_have_distinct_safe_reasons(error, reason):
    from app.services import aviator_games

    assert aviator_games._main_bet_registration_reason(error) == reason


def test_main_wallet_mode_is_allowed_outside_staging():
    # These deliberately non-routable .invalid endpoints satisfy production
    # validation without connecting to any external database or Redis service.
    production = Settings(SECRET_KEY="local-only-test-secret-not-for-production-000000",
        MONITORING_TOKEN="aviator-test-monitoring-token-1234567890",
        DATABASE_URL="postgresql+psycopg://unit@database.invalid/sat_test?sslmode=verify-full&gssencmode=disable",
        REDIS_URL="rediss://redis.invalid:6379/15",
        DATA_ENCRYPTION_KEYS={"primary": "dedicated-data-encryption-test-material-123456"},
        DATA_ENCRYPTION_ACTIVE_KEY_ID="primary",
        TURNSTILE_SECRET_KEY="local-only-test-turnstile-value",
        AVIATOR_WALLET_MODE="main", ENVIRONMENT="production",
        BACKEND_CORS_ORIGINS=["https://aviator-test.invalid"],
        WS_ALLOWED_ORIGINS=["https://aviator-test.invalid"])
    assert production.validate_production_settings().AVIATOR_WALLET_MODE == "main"


def test_main_wallet_mode_does_not_queue_legacy_auto_bets(monkeypatch):
    from datetime import datetime
    from types import SimpleNamespace
    from app.services import aviator_games

    monkeypatch.setattr(aviator_games.settings, "AVIATOR_WALLET_MODE", "main")
    db = SimpleNamespace()
    setting = SimpleNamespace(enabled=True, rounds_remaining=None)
    assert aviator_games._queue_one_auto_bet(db, setting, 12, datetime.utcnow()) is None
