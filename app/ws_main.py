"""Dedicated generic WebSocket gateway ASGI application."""
from contextlib import asynccontextmanager
import time

from fastapi import Depends, FastAPI
from fastapi.responses import PlainTextResponse

from app.config import settings
from app.core.observability import configure_server_logging, initialize_sentry
from app.core.http_security import SecurityHeadersMiddleware
from app.core.readiness import readiness_response
from app.core.websocket_manager import ws_manager
from app.websocket.endpoint import gateway_router
from app.database import engine, verify_database_ready
from app.workers.metrics import database_pool_values, prometheus_text
from app.core.monitoring import require_monitoring_token, validate_monitoring_settings

validate_monitoring_settings()

configure_server_logging()
initialize_sentry()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if not settings.REDIS_URL:
        raise RuntimeError("REDIS_URL is required by the WebSocket gateway")
    verify_database_ready()
    try:
        await ws_manager.start()
        if not ws_manager._redis_ready:
            raise RuntimeError("WebSocket gateway could not connect to Redis")
        yield
    finally:
        await ws_manager.stop()


app = FastAPI(title="SAT WebSocket Gateway", lifespan=lifespan,
    docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(SecurityHeadersMiddleware, production=settings.ENVIRONMENT == "production")
app.include_router(gateway_router)


@app.get("/health")
async def health():
    return {"status": "HEALTHY", "timestamp": int(time.time() * 1000)}


@app.get("/ready")
@app.get("/readyz")
async def ready():
    return await readiness_response(ws_manager._redis, verify_database_ready)


@app.get("/metrics", response_class=PlainTextResponse,
         dependencies=[Depends(require_monitoring_token)])
async def metrics():
    pool_values = database_pool_values(engine)
    pool_text = "\n".join(f"sat_{name}{{service=\"ws_gateway\"}} {value}"
        for name, value in pool_values.items())
    return (prometheus_text().rstrip()
        + f"\nsat_websocket_connections{{service=\"ws_gateway\"}} {ws_manager.connection_count()}"
        + f"\nsat_redis_available{{service=\"ws_gateway\"}} {1 if ws_manager._redis_ready else 0}\n{pool_text}\n")
