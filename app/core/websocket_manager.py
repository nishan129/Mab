import json
import logging
import asyncio
import uuid
import time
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
        self._outbound_queues: Dict[WebSocket, asyncio.Queue] = {}
        self._sender_tasks: Dict[WebSocket, asyncio.Task] = {}

    async def start(self):
        """Connect to Redis pub/sub when configured; otherwise remain process-local."""
        self._instance_id = uuid.uuid4().hex
        redis_url = settings.REDIS_URL.get_secret_value() if settings.REDIS_URL else None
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
        sender_tasks = list(self._sender_tasks.values())
        for user_id, connections in list(self.active_connections.items()):
            for websocket in list(connections):
                self.disconnect(user_id, websocket)
                try:
                    await websocket.close(code=1001, reason="server_shutdown")
                except Exception:
                    pass
        if sender_tasks:
            await asyncio.gather(*sender_tasks, return_exceptions=True)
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
                    await self._handle_pubsub_message(item["data"])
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

    async def _handle_pubsub_message(self, raw: str) -> bool:
        envelope = json.loads(raw)
        published_at_ms = envelope.get("published_at_ms")
        if published_at_ms is not None:
            try:
                from app.workers.metrics import observe_websocket_fanout_lag
                observe_websocket_fanout_lag(time.time() * 1000 - float(published_at_ms))
            except Exception:
                logger.exception("Could not record WebSocket fan-out lag")
        if envelope.get("origin") == self._instance_id:
            return False
        user_id = envelope.get("userId")
        message = envelope["message"]
        if user_id is None:
            await self._broadcast_local(message)
        else:
            await self._send_personal_local(int(user_id), message)
        return True

    async def _publish(self, user_id, message) -> bool:
        if not self._redis_ready or not self._redis:
            return False
        try:
            data = json.dumps({"origin": self._instance_id, "userId": user_id,
                "published_at_ms": time.time() * 1000, "message": message})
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
        from app.workers.metrics import increment_process_counter
        user_connections = self.active_connections.get(user_id, ())
        if (self.connection_count() >= settings.WS_MAX_CONNECTIONS_PER_PROCESS
                or len(user_connections) >= settings.WS_MAX_CONNECTIONS_PER_USER):
            increment_process_counter("websocket_connection_limit_rejections_total")
            await websocket.close(code=1013, reason="connection_limit")
            return False
        increment_process_counter("websocket_connections_total")
        await websocket.accept()
        if user_id not in self.active_connections:
            self.active_connections[user_id] = []
        self.active_connections[user_id].append(websocket)
        queue = asyncio.Queue(maxsize=max(1, settings.WS_OUTBOUND_QUEUE_SIZE))
        self._outbound_queues[websocket] = queue
        self._sender_tasks[websocket] = asyncio.create_task(
            self._drain_outbound(user_id, websocket, queue),
            name=f"websocket-send-{user_id}")
        logger.info(f"WebSocket connected for user {user_id}. Total sessions for user: {len(self.active_connections[user_id])}")
        return True

    def connection_count(self) -> int:
        return sum(len(connections) for connections in self.active_connections.values())

    def disconnect(self, user_id: int, websocket: WebSocket):
        removed = False
        if user_id in self.active_connections:
            if websocket in self.active_connections[user_id]:
                self.active_connections[user_id].remove(websocket)
                removed = True
            if not self.active_connections[user_id]:
                del self.active_connections[user_id]
        self._outbound_queues.pop(websocket, None)
        task = self._sender_tasks.pop(websocket, None)
        if task is not None and task is not asyncio.current_task() and not task.done():
            task.cancel()
        if removed:
            from app.workers.metrics import increment_process_counter
            increment_process_counter("websocket_disconnections_total")
        logger.info(f"WebSocket disconnected for user {user_id}")

    async def _drop_slow_connection(self, websocket: WebSocket, reason: str):
        from app.workers.metrics import increment_process_counter
        increment_process_counter("websocket_slow_client_disconnects_total")
        for user_id, connections in list(self.active_connections.items()):
            if websocket in connections:
                self.disconnect(user_id, websocket)
                break
        try:
            await websocket.close(code=1013, reason=reason)
        except Exception:
            pass

    async def send_connection_text(self, websocket: WebSocket, text: str):
        if len(text.encode("utf-8")) > settings.WS_MAX_MESSAGE_BYTES:
            await self._drop_slow_connection(websocket, "message_too_large")
            return False
        queue = self._outbound_queues.get(websocket)
        if queue is None:
            try:
                await asyncio.wait_for(websocket.send_text(text), timeout=5)
                return True
            except Exception:
                logger.warning("Error sending WebSocket message", exc_info=True)
                return False
        try:
            queue.put_nowait(text)
            return True
        except asyncio.QueueFull:
            await self._drop_slow_connection(websocket, "slow_client")
            return False

    async def send_connection_json(self, websocket: WebSocket, message: Dict[str, Any]):
        try:
            payload = json.dumps(message)
        except (TypeError, ValueError):
            logger.exception("Unserializable WebSocket message dropped")
            return False
        return await self.send_connection_text(websocket, payload)

    async def _drain_outbound(self, user_id: int, websocket: WebSocket, queue: asyncio.Queue):
        try:
            while True:
                payload = await queue.get()
                await asyncio.wait_for(websocket.send_text(payload), timeout=5)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("WebSocket sender failed for user %s", user_id, exc_info=True)
            self.disconnect(user_id, websocket)
            try:
                await websocket.close(code=1011, reason="send_failed")
            except Exception:
                pass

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

        for connection in connections:
            await self.send_connection_text(connection, text)


    async def broadcast_json(self, message: Dict[str, Any]):
        started = time.time() * 1000
        if await self._publish(None, message):
            await self._broadcast_local(message)
            from app.workers.metrics import observe_websocket_fanout_lag
            observe_websocket_fanout_lag(time.time() * 1000 - started)
            return
        await self._broadcast_local(message)
        from app.workers.metrics import observe_websocket_fanout_lag
        observe_websocket_fanout_lag(time.time() * 1000 - started)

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
        await self.send_connection_json(websocket, init_payload)

    async def push_balance_update(
        self,
        user_id: int,
        cash: float,
        deposit: float,
        bonus: float,
        wager_req: float,
        balance: float,
        version: int | None = None,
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
        if version is not None:
            event["data"]["version"] = int(version)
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
