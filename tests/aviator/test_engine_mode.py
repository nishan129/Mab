import pytest

from app.services.aviator_engine import engine_mode
from app.config import Settings


def test_api_mode_is_the_compatibility_default(monkeypatch):
    monkeypatch.delenv("AVIATOR_ENGINE_MODE", raising=False)
    assert engine_mode() == "api"


@pytest.mark.parametrize("mode", ["api", "worker", "off"])
def test_supported_modes(mode, monkeypatch):
    monkeypatch.setenv("AVIATOR_ENGINE_MODE", mode)
    assert engine_mode() == mode


def test_unknown_mode_fails_fast(monkeypatch):
    monkeypatch.setenv("AVIATOR_ENGINE_MODE", "both")
    with pytest.raises(RuntimeError, match="AVIATOR_ENGINE_MODE"):
        engine_mode()


@pytest.mark.parametrize(("value", "expected"), [("legacy", "legacy"), ("main", "main"), (" MAIN ", "main")])
def test_aviator_wallet_mode_validation_accepts_only_supported_values(value, expected):
    assert Settings.validate_aviator_wallet_mode(value) == expected


@pytest.mark.parametrize("value", ["both", "off", "", None])
def test_aviator_wallet_mode_validation_rejects_unknown_values(value):
    with pytest.raises(ValueError, match="AVIATOR_WALLET_MODE"):
        Settings.validate_aviator_wallet_mode(value)


def test_main_wallet_mode_is_staging_only():
    production = Settings.model_construct(AVIATOR_WALLET_MODE="main", ENVIRONMENT="production",
        WS_ALLOWED_ORIGINS=[], BACKEND_CORS_ORIGINS=[])
    with pytest.raises(ValueError, match="only when ENVIRONMENT=staging"):
        production.validate_production_settings()
    staging = Settings.model_construct(AVIATOR_WALLET_MODE="main", ENVIRONMENT="staging",
        WS_ALLOWED_ORIGINS=[], BACKEND_CORS_ORIGINS=[])
    assert staging.validate_production_settings().AVIATOR_WALLET_MODE == "main"


def test_main_wallet_mode_does_not_queue_legacy_auto_bets(monkeypatch):
    from datetime import datetime
    from types import SimpleNamespace
    from app.services import aviator_games

    monkeypatch.setattr(aviator_games.settings, "AVIATOR_WALLET_MODE", "main")
    db = SimpleNamespace()
    setting = SimpleNamespace(enabled=True, rounds_remaining=None)
    assert aviator_games._queue_one_auto_bet(db, setting, 12, datetime.utcnow()) is None
