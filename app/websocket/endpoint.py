import asyncio
import json
import logging
import secrets
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi import Depends, HTTPException
from jose import jwt
from starlette.concurrency import run_in_threadpool
from app.core.security import SOCKET_TICKET_PURPOSE, credential_is_revoked, decode_credential, decode_token
from app.core.dependencies import get_current_user
from app.core.websocket_manager import ws_manager
from app.database import SessionLocal
from app.config import settings
from app.models.user import User
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import select
from app.schemas.common import success_response

logger = logging.getLogger(__name__)
router = APIRouter(prefix="", tags=["Real-Time WebSocket Gateway"])
ticket_router = APIRouter(tags=["WebSocket Tickets"])
gateway_router = APIRouter(tags=["WebSocket Gateway"])
GENERIC_WS_AUDIENCE = "generic_ws"
GENERIC_WS_TICKET_TTL_SECONDS = 60
GENERIC_WS_TICKET_PREFIX = "sat:ws:ticket:"


def allowed_ws_origin(origin: str | None) -> bool:
    allowed = settings.WS_ALLOWED_ORIGINS or settings.BACKEND_CORS_ORIGINS
    return bool(origin) and origin.rstrip("/") in {str(value).rstrip("/") for value in allowed}


@ticket_router.get("/api/ws-ticket")
async def issue_generic_ws_ticket(user: User = Depends(get_current_user)):
    """Issue a one-use, 60-second gateway credential using the existing signing key."""
    if user.status != "ACTIVE":
        raise HTTPException(status_code=403, detail="Account is not active")
    redis = ws_manager._redis
    if redis is None or not ws_manager._redis_ready:
        raise HTTPException(status_code=503, detail="WebSocket ticket service is unavailable")
    now = datetime.now(timezone.utc)
    jti = secrets.token_urlsafe(24)
    ticket = jwt.encode({
        "sub": str(user.id),
        "aud": GENERIC_WS_AUDIENCE,
        "purpose": SOCKET_TICKET_PURPOSE,
        "family_id": user.auth_family_id,
        "session_exp": user.auth_session_exp,
        "iat": now,
        "exp": now + timedelta(seconds=GENERIC_WS_TICKET_TTL_SECONDS),
        "jti": jti,
    }, settings.SECRET_KEY.get_secret_value(), algorithm=settings.ALGORITHM)
    created = await redis.set(f"{GENERIC_WS_TICKET_PREFIX}{jti}", str(user.id),
        ex=GENERIC_WS_TICKET_TTL_SECONDS, nx=True)
    if not created:
        raise HTTPException(status_code=503, detail="Could not issue a WebSocket ticket")
    return success_response({"ticket": ticket})


def decode_generic_ws_ticket(ticket: str) -> dict | None:
    payload = decode_credential(ticket, purpose=SOCKET_TICKET_PURPOSE, audience=GENERIC_WS_AUDIENCE)
    if not payload or not payload.get("jti") or not payload.get("sub"):
        return None
    return payload


async def consume_generic_ws_ticket(ticket: str, redis) -> int | None:
    """Validate then atomically consume the Redis-issued nonce and check current account state."""
    payload = decode_generic_ws_ticket(ticket)
    if payload is None:
        return None
    try:
        user_id = int(payload["sub"])
    except (TypeError, ValueError):
        return None
    issued_user = await redis.getdel(f"{GENERIC_WS_TICKET_PREFIX}{payload['jti']}")
    if issued_user is None or str(issued_user) != str(user_id):
        return None

    def validate_user():
        with SessionLocal() as session:
            if credential_is_revoked(ticket, payload, session):
                return False
            user = session.execute(select(User).where(User.id == user_id)).scalars().first()
            return bool(user and user.status == "ACTIVE")
    try:
        return user_id if await run_in_threadpool(validate_user) else None
    except SQLAlchemyError:
        logger.exception("WebSocket ticket account validation failed")
        return None


async def _serve(websocket: WebSocket, token: str | None, *, ticket: str | None = None,
                 require_ticket: bool = False):
    origin = websocket.headers.get("origin")
    if (require_ticket and not allowed_ws_origin(origin)) or (origin and not allowed_ws_origin(origin)):
        await websocket.close(code=1008)
        return
    if require_ticket and not ticket:
        await websocket.close(code=4401, reason="ticket_required")
        return
    if ticket:
        redis = ws_manager._redis
        if redis is None:
            await websocket.close(code=1013, reason="auth_unavailable")
            return
        try:
            user_id = await consume_generic_ws_ticket(ticket, redis)
        except Exception:
            logger.exception("WebSocket ticket validation failed")
            await websocket.close(code=1013, reason="auth_unavailable")
            return
        if user_id is None:
            await websocket.close(code=4401, reason="invalid_ticket")
            return
        claims = decode_generic_ws_ticket(ticket)
        if claims is None:
            await websocket.close(code=4401, reason="invalid_ticket")
            return
        await _serve_authenticated(websocket, user_id, claims.get("session_exp", claims["exp"]))
        return
    token = token or websocket.cookies.get(settings.AUTH_COOKIE_NAME)
    if not token:
        await websocket.close(code=1008)
        return
    def validate_token():
        # Unit tests use isolated SQLite dependency overrides; avoid touching the
        # production engine and still verify the JWT signature and expiry.
        if settings.TESTING:
            return decode_token(token)
        with SessionLocal() as session:
            return decode_token(token, session)
    try:
        payload = await run_in_threadpool(validate_token)
    except SQLAlchemyError:
        logger.exception("WebSocket authentication database check failed")
        await websocket.close(code=1011)
        return
    if not payload:
        await websocket.close(code=1008)
        return
    try:
        user_id = int(payload.get("sub"))
    except (ValueError, TypeError):
        await websocket.close(code=1008)
        return

    if not await ws_manager.connect(user_id, websocket):
        return
    last_activity = asyncio.get_running_loop().time()
    try:
        while True:
            try:
                raw = await asyncio.wait_for(websocket.receive_text(),
                    timeout=settings.WS_HEARTBEAT_INTERVAL_SECONDS)
                if len(raw.encode("utf-8")) > settings.WS_MAX_MESSAGE_BYTES:
                    await websocket.close(code=1009, reason="message_too_large")
                    return
                last_activity = asyncio.get_running_loop().time()
                if raw.strip().lower() == "ping":
                    await ws_manager.send_connection_text(websocket, "pong")
                    continue
                try:
                    msg = json.loads(raw)
                    if msg.get("code") == "PING" or msg.get("type") == "ping":
                        await ws_manager.send_connection_json(websocket, {"code": "PONG", "type": "pong"})
                    elif msg.get("code") == "INIT":
                        await ws_manager.send_init_event(websocket)
                except (json.JSONDecodeError, AttributeError):
                    continue
            except asyncio.TimeoutError:
                if asyncio.get_running_loop().time() - last_activity >= settings.WS_IDLE_TIMEOUT_SECONDS:
                    await websocket.close(code=1001, reason="idle_timeout")
                    return
                await ws_manager.send_connection_json(websocket, {"type": "ping"})
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("WebSocket connection failed for user %s", user_id)
    finally:
        ws_manager.disconnect(user_id, websocket)


async def _serve_authenticated(websocket: WebSocket, user_id: int, deadline: int):
    if not await ws_manager.connect(user_id, websocket):
        return
    last_activity = asyncio.get_running_loop().time()
    try:
        while True:
            remaining = deadline - datetime.now(timezone.utc).timestamp()
            if remaining <= 0:
                await websocket.close(code=4401, reason="session_expired")
                return
            try:
                raw = await asyncio.wait_for(websocket.receive_text(),
                    timeout=min(settings.WS_HEARTBEAT_INTERVAL_SECONDS, remaining))
                if datetime.now(timezone.utc).timestamp() >= deadline:
                    await websocket.close(code=4401, reason="session_expired")
                    return
                if len(raw.encode("utf-8")) > settings.WS_MAX_MESSAGE_BYTES:
                    await websocket.close(code=1009, reason="message_too_large")
                    return
                last_activity = asyncio.get_running_loop().time()
                if raw.strip().lower() == "ping":
                    await ws_manager.send_connection_text(websocket, "pong")
                    continue
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if isinstance(msg, dict) and (msg.get("code") == "PING" or msg.get("type") == "ping"):
                    await ws_manager.send_connection_json(websocket, {"code": "PONG", "type": "pong"})
                elif isinstance(msg, dict) and msg.get("code") == "INIT":
                    await ws_manager.send_init_event(websocket)
            except asyncio.TimeoutError:
                if datetime.now(timezone.utc).timestamp() >= deadline:
                    await websocket.close(code=4401, reason="session_expired")
                    return
                if asyncio.get_running_loop().time() - last_activity >= settings.WS_IDLE_TIMEOUT_SECONDS:
                    await websocket.close(code=1001, reason="idle_timeout")
                    return
                await ws_manager.send_connection_json(websocket, {"type": "ping"})
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("Gateway WebSocket connection failed for user %s", user_id)
    finally:
        ws_manager.disconnect(user_id, websocket)


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, ticket: str | None = None):
    # URL credentials are one-use tickets only; access JWTs are never accepted here.
    await _serve(websocket, None, ticket=ticket or websocket.query_params.get("ticket"), require_ticket=True)


@gateway_router.websocket("/ws")
async def dedicated_gateway_endpoint(websocket: WebSocket, ticket: str | None = None):
    await _serve(websocket, None, ticket=ticket, require_ticket=True)
