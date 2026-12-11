import pytest

from app.services.aviator_engine import engine_mode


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
