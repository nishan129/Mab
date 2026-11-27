import json
import logging
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from app.core.security import decode_token
from app.core.websocket_manager import ws_manager
from app.database import SessionLocal
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="", tags=["Real-Time WebSocket Gateway"])


@router.websocket("/ws/og/ws/{acv}")
async def websocket_gateway_endpoint(websocket: WebSocket, acv: str):
    # 1. Validate session token <acv>
    try:
        with SessionLocal() as session:
            payload = decode_token(acv, session)
    except SQLAlchemyError:
        logger.error("WebSocket token validation could not reach PostgreSQL")
        await websocket.close(code=1011)
        return
    if not payload:
        logger.warning("WebSocket handshake rejected: invalid token")
        await websocket.close(code=1008)
        return

    try:
        user_id = int(payload.get("sub"))
    except (ValueError, TypeError):
        await websocket.close(code=1008)
        return

    # 2. Register connection
    await ws_manager.connect(user_id, websocket)

    try:
        while True:
            text_data = await websocket.receive_text()
            
            # 3. Heartbeat processing
            if text_data.strip().lower() == "ping":
                await websocket.send_text("pong")
                continue

            try:
                msg = json.loads(text_data)
                code = msg.get("code")
                if code == "PING":
                    await websocket.send_text(json.dumps({"code": "PONG"}))
                elif code == "INIT":
                    # Send INIT response sync
                    await ws_manager.send_init_event(websocket)
            except json.JSONDecodeError:
                pass

    except WebSocketDisconnect:
        ws_manager.disconnect(user_id, websocket)
    except Exception as e:
        logger.error(f"WebSocket error for user {user_id}: {e}")
        ws_manager.disconnect(user_id, websocket)
