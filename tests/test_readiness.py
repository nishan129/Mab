from types import SimpleNamespace

import pytest
from fastapi.responses import JSONResponse

from app import main


class ReachableRedis:
    async def ping(self):
        return True


@pytest.mark.asyncio
async def test_health_remains_a_liveness_check():
    response = await main.health_check()
    assert response["status"] == "HEALTHY"


@pytest.mark.asyncio
async def test_readyz_checks_schema_and_redis(monkeypatch):
    monkeypatch.setattr(main, "verify_database_ready", lambda: None)
    monkeypatch.setattr(main.ws_manager, "_redis", ReachableRedis())

    response = await main.readiness_check()
    assert response == {"status": "READY", "checks": {"postgres": "ok", "alembic": "head", "redis": "ok"}}


@pytest.mark.asyncio
async def test_readyz_returns_503_when_database_schema_is_not_ready(monkeypatch):
    def fail_database_check():
        raise RuntimeError("database not ready")

    monkeypatch.setattr(main, "verify_database_ready", fail_database_check)
    monkeypatch.setattr(main.ws_manager, "_redis", ReachableRedis())

    response = await main.readiness_check()
    assert isinstance(response, JSONResponse)
    assert response.status_code == 503
    assert response.body == b'{"status":"NOT_READY","dependency":"postgres"}'


@pytest.mark.asyncio
async def test_readyz_returns_503_when_redis_is_unavailable(monkeypatch):
    monkeypatch.setattr(main, "verify_database_ready", lambda: None)
    monkeypatch.setattr(main.ws_manager, "_redis", None)

    response = await main.readiness_check()
    assert isinstance(response, JSONResponse)
    assert response.status_code == 503
    assert response.body == b'{"status":"NOT_READY","dependency":"redis"}'
