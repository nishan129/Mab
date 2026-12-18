import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.responses import JSONResponse
from starlette.testclient import TestClient

from app import main, ws_main
from app.config import settings


class ReachableRedis:
    async def ping(self):
        return True

    async def mget(self, keys):
        return ["1" for _ in keys]


@pytest.mark.asyncio
async def test_health_remains_a_liveness_check():
    response = await main.health_check()
    assert response["status"] == "HEALTHY"
    assert (await ws_main.health())["status"] == "HEALTHY"


@pytest.mark.asyncio
async def test_readyz_checks_schema_and_redis(monkeypatch):
    monkeypatch.setattr(settings, "READINESS_REQUIRED_WORKERS", ["aviator", "cricket"])
    monkeypatch.setattr(main, "verify_database_ready", lambda: None)
    monkeypatch.setattr(main.ws_manager, "_redis", ReachableRedis())

    response = await main.readiness_check()
    assert response["status"] == "READY"
    assert response["checks"]["postgres"] == "ok"
    assert response["checks"]["alembic"] == "head"
    assert response["checks"]["redis"] == "ok"
    assert response["checks"]["workers"] == {"aviator": "ok", "cricket": "ok"}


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


@pytest.mark.parametrize("application", [main.app, ws_main.app])
def test_both_services_mount_ready_and_keep_health(application):
    paths = {route.path for route in application.routes if hasattr(route, "path")}
    assert {"/health", "/ready", "/readyz"}.issubset(paths)


@pytest.mark.parametrize("module", [main, ws_main])
def test_http_health_is_light_and_ready_reports_worker_failure(monkeypatch, module):
    class MissingWorker(ReachableRedis):
        async def mget(self, keys):
            return [None]

    database_calls = []
    monkeypatch.setattr(settings, "READINESS_REQUIRED_WORKERS", ["aviator"])
    monkeypatch.setattr(module, "verify_database_ready", lambda: database_calls.append(True))
    monkeypatch.setattr(module.ws_manager, "_redis", MissingWorker())
    client = TestClient(module.app)
    try:
        assert client.get("/health").status_code == 200
        assert database_calls == []
        for path in ("/ready", "/readyz"):
            response = client.get(path)
            assert response.status_code == 503
            assert response.json()["missing_workers"] == ["aviator"]
        assert len(database_calls) == 2
    finally:
        client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("module,handler", [(main, "readiness_check"), (ws_main, "ready")])
async def test_missing_worker_heartbeat_blocks_readiness(monkeypatch, module, handler):
    class MissingWorker(ReachableRedis):
        async def mget(self, keys):
            assert len(keys) == 2
            return ["1", None]

    monkeypatch.setattr(settings, "READINESS_REQUIRED_WORKERS", ["aviator", "cricket"], raising=False)
    monkeypatch.setattr(module, "verify_database_ready", lambda: None, raising=False)
    monkeypatch.setattr(module.ws_manager, "_redis", MissingWorker())
    response = await getattr(module, handler)()
    assert isinstance(response, JSONResponse)
    assert response.status_code == 503
    assert b'"missing_workers":["cricket"]' in response.body


@pytest.mark.asyncio
async def test_gateway_checks_migration_and_db(monkeypatch):
    def fail_database_check():
        raise RuntimeError("migration head mismatch")

    monkeypatch.setattr(ws_main, "verify_database_ready", fail_database_check, raising=False)
    monkeypatch.setattr(ws_main.ws_manager, "_redis", ReachableRedis())
    response = await ws_main.ready()
    assert isinstance(response, JSONResponse)
    assert response.status_code == 503
    assert b'"dependency":"postgres"' in response.body


@pytest.mark.asyncio
async def test_worker_heartbeat_uses_independent_expiring_key(monkeypatch):
    from pydantic import SecretStr
    from redis.asyncio import Redis
    from app.workers import runtime, metrics

    stopping = asyncio.Event()
    fake = SimpleNamespace(set=AsyncMock(), aclose=AsyncMock())
    monkeypatch.setattr(settings, "REDIS_URL", SecretStr("redis://localhost:6379/15"))
    monkeypatch.setattr(Redis, "from_url", lambda *args, **kwargs: fake)
    loop = asyncio.get_running_loop()
    def publish_metrics(worker, values):
        loop.call_soon_threadsafe(stopping.set)

    monkeypatch.setattr(metrics, "publish", publish_metrics)
    await runtime.heartbeat("cricket", stopping)
    fake.set.assert_awaited_once_with("sat:testing:worker:heartbeat:cricket", "1", ex=90)
    fake.aclose.assert_awaited_once()


@pytest.mark.asyncio
async def test_real_redis_heartbeat_expiry_blocks_readiness(monkeypatch):
    from redis.asyncio import Redis
    from app.core.readiness import readiness_response
    from app.workers.runtime import worker_heartbeat_key

    if not settings.REDIS_URL:
        pytest.skip("Local Redis DB 15 is required for the heartbeat expiry test")
    redis = Redis.from_url(settings.REDIS_URL.get_secret_value(), decode_responses=True)
    role = f"readiness_test_{uuid4().hex}"
    key = worker_heartbeat_key(role)
    monkeypatch.setattr(settings, "READINESS_REQUIRED_WORKERS", [role])
    try:
        await redis.set(key, "1", ex=90)
        assert await redis.ttl(key) > 0
        response = await readiness_response(redis, lambda: None)
        assert response["checks"]["workers"] == {role: "ok"}
        await redis.pexpire(key, 1)
        await asyncio.sleep(0.05)
        response = await readiness_response(redis, lambda: None)
        assert response.status_code == 503
        assert role.encode() in response.body
    finally:
        await redis.delete(key)
        await redis.aclose()
