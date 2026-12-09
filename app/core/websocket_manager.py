import json
import logging
import asyncio
import uuid
from typing import Dict, List, Any, Optional
from fastapi import WebSocket
from app.config import settings

logger = logging.getLogger(__name__)


class WebSocketManager:
    REDIS_CHANNEL = "sat:websocket:events"

    def __init__(self):
        # Maps user_id -> List of active WebSocket connections
        self.active_connections: Dict[int, List[WebSocket]] = {}
        self._instance_id = ""
        self._redis = None
        self._pubsub = None
        self._subscriber_task: Optional[asyncio.Task] = None
        self._redis_ready = False
        self._stopping = False

    async def start(self):
        """Connect to Redis pub/sub when configured; otherwise remain process-local."""
        self._instance_id = uuid.uuid4().hex
        redis_url = settings.REDIS_URL.get_secret_value() if settings.REDIS_URL else "rediss://default:gQAAAAAAA9VPAAIgcDIyMWExOTM3YzY5NmM0MTkzODRiZWNhMjJmMDVjYWU3Ng@choice-jennet-251215.upstash.io:6379"
        if not redis_url:
            if settings.ENVIRONMENT.lower() == "production":
                raise RuntimeError("REDIS_URL is required for WebSocket fan-out in production")
            logger.info("REDIS_URL is unset; WebSocket events will stay process-local")
            return
        try:
            from redis.asyncio import Redis

            self._redis = Redis.from_url(
                redis_url,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=None,
                health_check_interval=30,
            )
            await self._redis.ping()
            self._pubsub = self._redis.pubsub()
            await self._pubsub.subscribe(self.REDIS_CHANNEL)
            self._redis_ready = True
            self._stopping = False
            self._subscriber_task = asyncio.create_task(self._listen_for_events())
            logger.info("WebSocket Redis pub/sub is active")
        except Exception:
            logger.exception("Redis pub/sub unavailable; WebSocket events will stay process-local")
            await self.stop()
            if settings.ENVIRONMENT.lower() == "production":
                raise RuntimeError("Redis pub/sub could not start in production") from None

    async def stop(self):
        self._stopping = True
        self._redis_ready = False
        if self._subscriber_task:
            self._subscriber_task.cancel()
            try:
                await self._subscriber_task
            except asyncio.CancelledError:
                pass
            self._subscriber_task = None
        if self._pubsub:
            try:
                await self._pubsub.aclose()
            except Exception:
                logger.debug("Error closing Redis pub/sub", exc_info=True)
            self._pubsub = None
        if self._redis:
            try:
                await self._redis.aclose()
            except Exception:
                logger.debug("Error closing Redis client", exc_info=True)
            self._redis = None

    async def _listen_for_events(self):
        while not self._stopping and self._pubsub:
            try:
                async for item in self._pubsub.listen():
                    if item.get("type") != "message":
                        continue
                    envelope = json.loads(item["data"])
                    if envelope.get("origin") == self._instance_id:
                        continue
                    user_id = envelope.get("userId")
                    message = envelope["message"]
                    if user_id is None:
                        await self._broadcast_local(message)
                    else:
                        await self._send_personal_local(int(user_id), message)
                if not self._stopping:
                    raise ConnectionError("Redis pub/sub stream ended")
            except asyncio.CancelledError:
                raise
            except Exception:
                self._redis_ready = False
                logger.exception("WebSocket Redis subscription interrupted")
                if not self._stopping and self._redis:
                    await asyncio.sleep(1)
                    try:
                        if self._pubsub:
                            await self._pubsub.aclose()
                        self._pubsub = self._redis.pubsub()
                        await self._pubsub.subscribe(self.REDIS_CHANNEL)
                        self._redis_ready = True
                    except Exception:
                        logger.exception("Could not reconnect WebSocket Redis subscription")

    async def _publish(self, user_id, message) -> bool:
        if not self._redis_ready or not self._redis:
            return False
        try:
            data = json.dumps({"origin": self._instance_id, "userId": user_id, "message": message})
        except (TypeError, ValueError):
            logger.exception("Unserializable WebSocket event; not published")
            return False
        try:
            await self._redis.publish(self.REDIS_CHANNEL, data)
            return True
        except Exception:
            logger.warning("WebSocket publish failed", exc_info=True)
            return False 

    async def connect(self, user_id: int, websocket: WebSocket):
        await websocket.accept()
        if user_id not in self.active_connections:
            self.active_connections[user_id] = []
        self.active_connections[user_id].append(websocket)
        logger.info(f"WebSocket connected for user {user_id}. Total sessions for user: {len(self.active_connections[user_id])}")

    def connection_count(self) -> int:
        return sum(len(connections) for connections in self.active_connections.values())

    def disconnect(self, user_id: int, websocket: WebSocket):
        if user_id in self.active_connections:
            if websocket in self.active_connections[user_id]:
                self.active_connections[user_id].remove(websocket)
            if not self.active_connections[user_id]:
                del self.active_connections[user_id]
        logger.info(f"WebSocket disconnected for user {user_id}")

    async def send_personal_json(self, user_id: int, message: Dict[str, Any]):
        if await self._publish(user_id, message):
            await self._send_personal_local(user_id, message)
            return
        await self._send_personal_local(user_id, message)

    async def _send_personal_local(self, user_id, message):
        connections = list(self.active_connections.get(user_id, ()))
        if not connections:
            return
        payload = dict(message)
        code = payload.get("code")
        if isinstance(code, str) and "type" not in payload:
            payload["type"] = code.lower()
        try:
            text = json.dumps(payload)
        except (TypeError, ValueError):
            logger.exception("Unserializable WebSocket message dropped")
            return

        async def _send(conn):
            try:
                await asyncio.wait_for(conn.send_text(text), timeout=5)
            except Exception as e:
                logger.warning("Error sending to user %s: %s", user_id, e)
                return conn
            return None

        for dead in await asyncio.gather(*(_send(c) for c in connections)):
            if dead:
                self.disconnect(user_id, dead)


    async def broadcast_json(self, message: Dict[str, Any]):
        if await self._publish(None, message):
            await self._broadcast_local(message)
            return
        await self._broadcast_local(message)

    async def _broadcast_local(self, message: Dict[str, Any]):
        for user_id in list(self.active_connections.keys()):
            await self._send_personal_local(user_id, message)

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
