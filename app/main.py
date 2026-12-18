import logging
import time
import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.core.observability import initialize_sentry

initialize_sentry()

from app.database import engine, verify_database_ready, SessionLocal
from app.core.exceptions import AppException, app_exception_handler, validation_exception_handler, http_exception_handler, unhandled_exception_handler
from starlette.exceptions import HTTPException as StarletteHTTPException

# Import Routers
from app.api.v1.auth import router as auth_router, session_router as auth_session_router
from app.api.v1.account import router as account_router
from app.api.v1.cashier import router as cashier_router
from app.api.v1.games import router as games_router
from app.api.v1.bets import router as bets_router
from app.api.v1.fantasy import router as fantasy_router
from app.api.v1.vip import router as vip_router
from app.api.v1.mail import router as mail_router
from app.api.v1.festivals import router as festivals_router
from app.api.v1.telemetry import router as telemetry_router
from app.api.v1.compliance import router as compliance_router
from app.api.v1.admin import router as admin_router
from app.api.v1.cricket import router as cricket_router
from app.api.v1.lottery import router as lottery_router
from app.api.v1.activity import router as activity_router
from app.api.v1.promotion import router as promotion_router
from app.api.v1.live_wins import router as live_wins_router
from app.websocket.endpoint import router as ws_router, ticket_router as ws_ticket_router
from app.services.lottery_service import LotteryService
from app.services.cricket_service import CricketService
from app.services.cricket_live_stream import (exchange_router as cricket_exchange_stream_router,
    start_exchange_redis_fanout, stop_exchange_redis_fanout)
from app.services.game_service import GameService
from app.services.aviator_games import (router as aviator_router, ws_router as aviator_ws_router,
    start_game_loop, stop_game_loop, start_event_fanout, stop_event_fanout)
from app.services.aviator_engine import (engine_mode as aviator_engine_mode,
    engine_status as aviator_engine_status, git_commit_hash, monitor_worker_leader)
from app.core.websocket_manager import ws_manager

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("sat_gaming")


def mount_api_websocket_routes(target: FastAPI, enabled: bool | None = None) -> None:
    """Mount compatibility API sockets when enabled; REST and health routes are independent."""
    active = settings.API_WEBSOCKET_ROUTES_ENABLED if enabled is None else enabled
    if active:
        target.include_router(aviator_ws_router)
        target.include_router(ws_router)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.ENABLE_BACKGROUND_CLOCK and settings.ENVIRONMENT.lower() == "production":
        raise RuntimeError("ENABLE_BACKGROUND_CLOCK is development-only; run the dedicated workers in production")
    if settings.ENVIRONMENT.lower() == "production" and not settings.REDIS_URL:
        raise RuntimeError("REDIS_URL is required for WebSocket fan-out in production")
    if not settings.TESTING:
        startup_started = time.perf_counter()
        verify_database_ready()
        logger.info("startup.database_ready duration_ms=%.1f", (time.perf_counter() - startup_started) * 1000)
        seed_started = time.perf_counter()
        with SessionLocal() as db:
            GameService.ensure_internal_game_catalog(db)
        logger.info("startup.catalog_seed duration_ms=%.1f", (time.perf_counter() - seed_started) * 1000)
    await ws_manager.start()
    await start_exchange_redis_fanout()
    async def lottery_clock():
        while True:
            db = SessionLocal()
            try:
                for event in LotteryService.tick(db):
                    if event.get("code") == "UPD_BALANCE":
                        data = event["data"]
                        await ws_manager.push_balance_update(data["userId"], data["cash"], data["deposit"], data["bonus"], data["wagerReq"], data["balance"])
                    elif event.get("code") == "LOTTERY_BET_SETTLED":
                        await ws_manager.send_personal_json(event["userId"], {"code": event["code"], "data": event["data"]})
                    else:
                        await ws_manager.broadcast_json(event)
            except Exception:
                logger.exception("Lottery clock tick failed")
                db.rollback()
            finally:
                db.close()
            await asyncio.sleep(1)

    clock_task = None if (settings.TESTING or not settings.ENABLE_BACKGROUND_CLOCK
                          or settings.LOTTERY_TICK_OWNER != "worker") else asyncio.create_task(lottery_clock())

    def sync_cricket_once():
        with SessionLocal() as db:
            # One provider request per database cluster even when multiple app workers run.
            acquired = db.execute(text("SELECT pg_try_advisory_xact_lock(:lock_key)"), {"lock_key": 2026112301}).scalar()
            if not acquired:
                return None
            return CricketService.sync_live_matches(db)

    async def cricket_clock():
        interval = max(30, settings.CRICKET_SYNC_INTERVAL_SECONDS)
        while True:
            delay = interval
            if settings.CRICKET_API_KEY.strip():
                try:
                    result = await asyncio.to_thread(sync_cricket_once)
                    if result is None:
                        await asyncio.sleep(interval)
                        continue
                    delay = max(1, result.get("nextSyncInSeconds", interval))
                    for match in result.get("matches", []):
                        await ws_manager.broadcast_json({"code": "CRICKET_MATCH_UPDATED", "data": {"match": match}})
                    for settlement in result.get("settlements", []):
                        await ws_manager.push_balance_update(
                            settlement["userId"], settlement["cash"], settlement["deposit"],
                            settlement["bonus"], settlement["wagerReq"], settlement["balance"],
                        )
                except AppException as exc:
                    logger.warning("Cricket provider sync unavailable (%s): %s", exc.message_code or "provider_error", exc.message)
                except Exception:
                    logger.exception("Cricket provider sync failed")
            await asyncio.sleep(delay)

    cricket_task = None if settings.TESTING or not settings.ENABLE_BACKGROUND_CLOCK or not settings.CRICKET_API_KEY.strip() else asyncio.create_task(cricket_clock())
    aviator_mode = aviator_engine_mode()
    aviator_task = None
    aviator_fanout_task = None
    aviator_leader_monitor_task = None
    logger.info("startup.aviator_runtime commit=%s engine_mode=%s wallet_mode=%s projector_started=%s",
        git_commit_hash(), aviator_mode, settings.AVIATOR_WALLET_MODE,
        False)
    if not settings.TESTING:
        if aviator_mode == "api":
            aviator_task = start_game_loop()
        elif aviator_mode == "worker":
            aviator_fanout_task = start_event_fanout()
            aviator_leader_monitor_task = asyncio.create_task(
                monitor_worker_leader(lambda: ws_manager._redis),
                name="aviator-worker-leader-monitor")
    try:
        yield
    finally:
        await stop_exchange_redis_fanout()
        if clock_task:
            clock_task.cancel()
            try:
                await clock_task
            except asyncio.CancelledError:
                pass
        if cricket_task:
            cricket_task.cancel()
            try:
                await cricket_task
            except asyncio.CancelledError:
                pass
        if aviator_task:
            await stop_game_loop(aviator_task)
        if aviator_fanout_task:
            await stop_event_fanout(aviator_fanout_task)
        if aviator_leader_monitor_task:
            aviator_leader_monitor_task.cancel()
            try:
                await aviator_leader_monitor_task
            except asyncio.CancelledError:
                pass
        await ws_manager.stop()
        engine.dispose()


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Enterprise REST & WebSocket backend recreated from 7E.GAME / 7E.plus REA reverse-engineering analysis.",
    lifespan=lifespan
)

# Exception handlers for standard 7E response contracts
app.add_exception_handler(AppException, app_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)


@app.middleware("http")
async def log_request_duration(request: Request, call_next):
    started_at = time.perf_counter()
    response = await call_next(request)
    cookie_present = settings.AUTH_COOKIE_NAME in request.cookies
    logger.info("http.request method=%s path=%s status=%s auth_cookie=%s duration_ms=%.1f",
                request.method, request.url.path, response.status_code, cookie_present,
                (time.perf_counter() - started_at) * 1000)
    return response


@app.middleware("http")
async def cookie_csrf_origin_check(request: Request, call_next):
    """Require an exact trusted Origin for unsafe requests authenticated by cookies."""
    if (not settings.TESTING and request.method in {"POST", "PUT", "PATCH", "DELETE"}
            and (settings.AUTH_COOKIE_NAME in request.cookies
                 or settings.REFRESH_COOKIE_NAME in request.cookies)):
        origin = request.headers.get("origin")
        if not origin or origin.rstrip("/") not in settings.BACKEND_CORS_ORIGINS:
            return JSONResponse(status_code=403, content={"detail": "Untrusted request origin"})
    return await call_next(request)

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "Token", "X-Cron-Secret", "X-Idempotency-Key", "X-Step-Up-Token"],
    max_age=600,
)




# Mount API Routers
app.include_router(auth_router, prefix=settings.API_V1_STR)
app.include_router(auth_session_router, prefix=settings.API_V1_STR)
app.include_router(account_router, prefix=settings.API_V1_STR)
app.include_router(cashier_router)
app.include_router(games_router)
app.include_router(bets_router)
app.include_router(fantasy_router)
app.include_router(vip_router, prefix=settings.API_V1_STR)
app.include_router(mail_router)
app.include_router(festivals_router)
app.include_router(telemetry_router)
app.include_router(compliance_router, prefix=settings.API_V1_STR)
app.include_router(admin_router, prefix=settings.API_V1_STR)
app.include_router(cricket_router, prefix=settings.API_V1_STR)
app.include_router(cricket_exchange_stream_router, prefix=settings.API_V1_STR)
app.include_router(lottery_router)
app.include_router(activity_router)
app.include_router(promotion_router)
app.include_router(live_wins_router)
app.include_router(aviator_router)
app.include_router(ws_ticket_router)
mount_api_websocket_routes(app)


@app.get("/health", tags=["Monitoring"])
async def health_check():
    return {
        "status": "HEALTHY",
        "version": settings.VERSION,
        "timestamp": int(time.time() * 1000),
        "aviator": aviator_engine_status(),
    }


@app.get("/readyz", tags=["Monitoring"])
async def readiness_check():
    """Check PostgreSQL schema readiness and Redis reachability without changing /health."""
    try:
        await run_in_threadpool(verify_database_ready)
    except Exception as exc:
        logger.warning("readiness.postgres_failed error_type=%s", type(exc).__name__)
        return JSONResponse(status_code=503, content={"status": "NOT_READY", "dependency": "postgres"})

    redis = ws_manager._redis
    if redis is None:
        return JSONResponse(status_code=503, content={"status": "NOT_READY", "dependency": "redis"})
    try:
        await redis.ping()
    except Exception as exc:
        logger.warning("readiness.redis_failed error_type=%s", type(exc).__name__)
        return JSONResponse(status_code=503, content={"status": "NOT_READY", "dependency": "redis"})

    return {"status": "READY", "checks": {"postgres": "ok", "alembic": "head", "redis": "ok"}}


@app.get("/", tags=["Root"])
async def root():
    return {
        "name": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "docs": "/docs",
        "redoc": "/redoc"
    }
