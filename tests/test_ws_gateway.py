import asyncio
from datetime import datetime, timedelta, timezone

from jose import jwt
from starlette.websockets import WebSocketDisconnect

from app.config import settings
from app.core.websocket_manager import ws_manager
from app.core.websocket_manager import WebSocketManager
from app.websocket import endpoint


def _ticket(*, audience=endpoint.GENERIC_WS_AUDIENCE, expires=None, jti="ticket-id"):
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": "1084920", "aud": audience, "purpose": "ws_ticket",
        "family_id": None, "iat": now, "exp": expires or now + timedelta(seconds=60),
        "jti": jti}, settings.SECRET_KEY.get_secret_value(), algorithm=settings.ALGORITHM)


def _drive_immediate(coroutine):
    try:
        coroutine.send(None)
    except StopIteration as done:
        return done.value
    raise AssertionError("Coroutine performed unexpected asynchronous I/O")


def test_ticket_rejects_expiration_and_wrong_audience():
    assert endpoint.decode_generic_ws_ticket(_ticket()) is not None
    assert endpoint.decode_generic_ws_ticket(_ticket(
        expires=datetime.now(timezone.utc) - timedelta(seconds=1))) is None
    assert endpoint.decode_generic_ws_ticket(_ticket(audience="aviator_ws")) is None


def test_ticket_nonce_is_single_use(monkeypatch):
    class TicketRedis:
        def __init__(self):
            self.values = {f"{endpoint.GENERIC_WS_TICKET_PREFIX}ticket-id": "1084920"}

        async def getdel(self, key):
            return self.values.pop(key, None)

    async def valid_user(_func):
        return True

    monkeypatch.setattr(endpoint, "run_in_threadpool", valid_user)
    redis = TicketRedis()
    ticket = _ticket()
    assert _drive_immediate(endpoint.consume_generic_ws_ticket(ticket, redis)) == 1084920
    assert _drive_immediate(endpoint.consume_generic_ws_ticket(ticket, redis)) is None


def test_gateway_requires_allowed_origin(monkeypatch):
    monkeypatch.setattr(settings, "WS_ALLOWED_ORIGINS", ["https://front.example"])
    assert endpoint.allowed_ws_origin("https://front.example")
    assert not endpoint.allowed_ws_origin("https://attacker.example")
    assert not endpoint.allowed_ws_origin(None)


def test_gateway_only_mounts_ticket_websocket_and_health_routes():
    from app.ws_main import app

    gateway_paths = {route.path for route in endpoint.gateway_router.routes}
    http_paths = {route.path for route in app.routes if hasattr(route, "path")}
    assert gateway_paths == {"/ws"}
    assert {"/health", "/readyz"}.issubset(http_paths)
    assert "/api/ws-ticket" not in gateway_paths


def test_api_websocket_route_uses_only_short_lived_tickets():
    paths = {route.path for route in endpoint.router.routes}
    assert settings.API_WEBSOCKET_ROUTES_ENABLED is True
    assert paths == {"/ws"}
    import inspect
    assert "token" not in inspect.signature(endpoint.websocket_endpoint).parameters


def test_api_can_disable_websockets_without_disabling_health():
    from fastapi import FastAPI
    from app.main import mount_api_websocket_routes

    test_app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    test_app.get("/health")(lambda: {"status": "HEALTHY"})
    mount_api_websocket_routes(test_app, enabled=False)
    paths = {route.path for route in test_app.routes if hasattr(route, "path")}
    assert paths == {"/health"}


def test_valid_ticket_reaches_gateway_socket(monkeypatch):
    monkeypatch.setattr(settings, "WS_ALLOWED_ORIGINS", ["http://testserver"])
    async def valid_ticket(_ticket, _redis):
        return 1084920
    monkeypatch.setattr(endpoint, "consume_generic_ws_ticket", valid_ticket)
    monkeypatch.setattr(ws_manager, "_redis", object())
    sent = []
    socket_state = {}
    async def connect(_user_id, _websocket):
        socket_state["accepted"] = True
        return True
    async def send_json(_websocket, value):
        sent.append(value)
    monkeypatch.setattr(ws_manager, "connect", connect)
    monkeypatch.setattr(ws_manager, "send_connection_json", send_json)
    monkeypatch.setattr(ws_manager, "send_connection_text", send_json)
    async def send_init(_websocket):
        sent.append({"code": "INIT"})
    monkeypatch.setattr(ws_manager, "send_init_event", send_init)
    monkeypatch.setattr(ws_manager, "disconnect", lambda *_: None)
    monkeypatch.setattr(endpoint.asyncio, "wait_for", lambda awaitable, timeout: awaitable)
    monkeypatch.setattr(endpoint.asyncio, "get_running_loop", lambda: type("Loop", (), {"time": lambda _self: 1.0})())

    class Socket:
        headers = {"origin": "http://testserver"}
        cookies = {}
        scope = {}
        async def accept(self): self.accepted = True
        async def close(self, **kwargs): self.closed = kwargs
        async def receive_text(self):
            if not hasattr(self, "received"):
                self.received = True
                return '{"code":"INIT"}'
            raise WebSocketDisconnect(code=1000)

    socket = Socket()
    _drive_immediate(endpoint.dedicated_gateway_endpoint(socket, _ticket()))
    assert socket_state["accepted"]
    assert sent and sent[0]["code"] == "INIT"


def test_authenticated_gateway_closes_at_absolute_deadline(monkeypatch):
    async def connect(_user_id, _websocket):
        return True
    monkeypatch.setattr(ws_manager, "connect", connect)
    monkeypatch.setattr(ws_manager, "disconnect", lambda *_: None)

    class Socket:
        async def close(self, code, reason):
            self.closed = (code, reason)

    socket = Socket()
    async def serve():
        await endpoint._serve_authenticated(socket, 1, 0)
    asyncio.run(serve())
    assert socket.closed == (4401, "session_expired")


def test_gateway_rejects_wrong_origin(monkeypatch):
    monkeypatch.setattr(settings, "WS_ALLOWED_ORIGINS", ["https://front.example"])
    class Socket:
        headers = {"origin": "https://attacker.example"}
        async def close(self, code, reason=None): self.closed = (code, reason)
    socket = Socket()
    _drive_immediate(endpoint.dedicated_gateway_endpoint(socket, "short-lived-ticket"))
    assert socket.closed[0] == 1008


def test_api_socket_rejects_raw_jwt_even_when_supplied_as_token(monkeypatch):
    from app.core.security import create_access_token

    token = create_access_token(subject=1084920, role="PLAYER", mobile="919876543210")
    class Socket:
        headers = {"origin": "http://testserver"}
        query_params = {"token": token}
        cookies = {}
        async def close(self, code, reason=None): self.closed = (code, reason)

    monkeypatch.setattr(settings, "WS_ALLOWED_ORIGINS", ["http://testserver"])
    socket = Socket()
    _drive_immediate(endpoint.websocket_endpoint(socket, ticket=None))
    assert socket.closed == (4401, "ticket_required")


def test_api_or_worker_event_reaches_gateway_instance(monkeypatch):
    import json
    import asyncio

    class RedisPublisher:
        def __init__(self): self.messages = []
        async def publish(self, channel, message):
            self.messages.append((channel, message))

    class Socket:
        def __init__(self): self.messages = []
        async def send_text(self, message): self.messages.append(message)

    publisher = WebSocketManager()
    publisher._instance_id = "api-process"
    publisher._redis_ready = True
    publisher._redis = RedisPublisher()
    _drive_immediate(publisher.send_personal_json(1084920, {"code": "UPD_BALANCE"}))

    gateway = WebSocketManager()
    gateway._instance_id = "gateway-process"
    socket = Socket()
    gateway.active_connections[1084920] = [socket]
    monkeypatch.setattr(asyncio, "wait_for", lambda awaitable, timeout: awaitable)
    channel, event = publisher._redis.messages[0]
    assert channel == WebSocketManager.REDIS_CHANNEL
    assert _drive_immediate(gateway._handle_pubsub_message(event))
    assert json.loads(socket.messages[0])["code"] == "UPD_BALANCE"
    assert not _drive_immediate(publisher._handle_pubsub_message(event))


def test_connection_limit_rejects_excess_user_connections(monkeypatch):
    monkeypatch.setattr(settings, "WS_MAX_CONNECTIONS_PER_PROCESS", 10)
    monkeypatch.setattr(settings, "WS_MAX_CONNECTIONS_PER_USER", 1)
    manager = WebSocketManager()
    manager.active_connections[1084920] = [object()]

    class Socket:
        async def close(self, code, reason=None): self.closed = (code, reason)
    socket = Socket()
    assert _drive_immediate(manager.connect(1084920, socket)) is False
    assert socket.closed == (1013, "connection_limit")


def test_slow_client_is_disconnected_when_outbound_queue_fills(monkeypatch):
    import asyncio
    monkeypatch.setattr(asyncio, "current_task", lambda: None)
    monkeypatch.setattr(settings, "WS_MAX_MESSAGE_BYTES", 100)
    manager = WebSocketManager()

    class Socket:
        async def close(self, code, reason=None): self.closed = (code, reason)
    socket = Socket()
    manager.active_connections[1084920] = [socket]
    manager._outbound_queues[socket] = asyncio.Queue(maxsize=1)
    assert _drive_immediate(manager.send_connection_text(socket, "one"))
    assert not _drive_immediate(manager.send_connection_text(socket, "two"))
    assert 1084920 not in manager.active_connections
    assert socket.closed == (1013, "slow_client")
