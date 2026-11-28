import json
import logging
from typing import Dict, List, Any
from fastapi import WebSocket
from app.config import settings

logger = logging.getLogger(__name__)


class WebSocketManager:
    def __init__(self):
        # Maps user_id -> List of active WebSocket connections
        self.active_connections: Dict[int, List[WebSocket]] = {}

    async def connect(self, user_id: int, websocket: WebSocket):
        await websocket.accept()
        if user_id not in self.active_connections:
            self.active_connections[user_id] = []
        self.active_connections[user_id].append(websocket)
        logger.info(f"WebSocket connected for user {user_id}. Total sessions for user: {len(self.active_connections[user_id])}")

    def disconnect(self, user_id: int, websocket: WebSocket):
        if user_id in self.active_connections:
            if websocket in self.active_connections[user_id]:
                self.active_connections[user_id].remove(websocket)
            if not self.active_connections[user_id]:
                del self.active_connections[user_id]
        logger.info(f"WebSocket disconnected for user {user_id}")

    async def send_personal_json(self, user_id: int, message: Dict[str, Any]):
        if user_id in self.active_connections:
            dead_sockets = []
            for connection in self.active_connections[user_id]:
                try:
                    payload = dict(message)
                    if "code" in payload and "type" not in payload:
                        payload["type"] = payload["code"].lower()
                    await connection.send_text(json.dumps(payload))
                except Exception as e:
                    logger.warning(f"Error sending message to user {user_id}: {e}")
                    dead_sockets.append(connection)
            for dead in dead_sockets:
                self.disconnect(user_id, dead)

    async def broadcast_json(self, message: Dict[str, Any]):
        for user_id in list(self.active_connections.keys()):
            await self.send_personal_json(user_id, message)

    async def send_init_event(self, websocket: WebSocket):
        init_payload = {
            "code": "INIT",
            "data": {
                "version": settings.VERSION,
                "homeGameDataMd5": settings.HOME_GAME_DATA_MD5,
                "bannerDataMd5": settings.BANNER_DATA_MD5,
                "sportsBattleMd5": settings.SPORTS_BATTLE_MD5,
                "showGoldRush": True,
                "pwaCash": settings.PWA_CASH_REWARD,
                "hasPushEndpoint": True
            }
        }
        await websocket.send_text(json.dumps(init_payload))

    async def push_balance_update(
        self,
        user_id: int,
        cash: float,
        deposit: float,
        bonus: float,
        wager_req: float,
        balance: float
    ):
        event = {
            "code": "UPD_BALANCE",
            "data": {
                "cash": round(cash, 2),
                "deposit": round(deposit, 2),
                "bonus": round(bonus, 2),
                "wagerReq": round(wager_req, 2),
                "balance": round(balance, 2)
            }
        }
        await self.send_personal_json(user_id, event)

    async def push_bag_update(self, user_id: int, bag_count: int, new_items: List[Any] = None):
        event = {
            "code": "UPD_BAG",
            "data": {
                "bagCount": bag_count,
                "newItems": new_items or []
            }
        }
        await self.send_personal_json(user_id, event)

    async def push_vip_level_up(self, user_id: int, vip_level: int, reward_amount: float):
        event = {
            "code": "VIP_LEVEL_UP",
            "data": {
                "vipLevel": vip_level,
                "rewardAmount": round(reward_amount, 2)
            }
        }
        await self.send_personal_json(user_id, event)

    async def push_free_notice(self, user_id: int, title: str, message: str, gift_amount: float = 0.0):
        event = {
            "code": "FREE_NOTICE",
            "data": {
                "title": title,
                "message": message,
                "giftAmount": round(gift_amount, 2)
            }
        }
        await self.send_personal_json(user_id, event)

    async def push_account_freeze(self, user_id: int):
        event = {"code": "bhl"}
        await self.send_personal_json(user_id, event)


ws_manager = WebSocketManager()
