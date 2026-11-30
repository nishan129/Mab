import asyncio
import json
import logging
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool
from app.core.security import decode_token
from app.core.websocket_manager import ws_manager
from app.database import SessionLocal
from app.config import settings
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)
router = APIRouter(prefix="", tags=["Real-Time WebSocket Gateway"])


async def _serve(websocket: WebSocket, token: str | None):
    origin = websocket.headers.get("origin")
    allowed = {str(value).rstrip("/") for value in settings.BACKEND_CORS_ORIGINS}
    if origin and origin.rstrip("/") not in allowed:
        await websocket.close(code=1008)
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

    await ws_manager.connect(user_id, websocket)
    try:
        while True:
            try:
                raw = await asyncio.wait_for(websocket.receive_text(), timeout=22)
                if raw.strip().lower() == "ping":
                    await websocket.send_text("pong")
                    continue
                try:
                    msg = json.loads(raw)
                    if msg.get("code") == "PING" or msg.get("type") == "ping":
                        await websocket.send_json({"code": "PONG", "type": "pong"})
                    elif msg.get("code") == "INIT":
                        await ws_manager.send_init_event(websocket)
                except (json.JSONDecodeError, AttributeError):
                    continue
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "ping"})
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("WebSocket connection failed for user %s", user_id)
    finally:
        ws_manager.disconnect(user_id, websocket)


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, token: str | None = None):
    await _serve(websocket, token)


# Preserve compatibility with clients still using the original route.
@router.websocket("/ws/og/ws/{acv}")
async def websocket_gateway_endpoint(websocket: WebSocket, acv: str):
    await _serve(websocket, acv)
