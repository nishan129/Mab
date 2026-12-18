"""
Push layer: background poller + Server-Sent Events endpoint.

Wire-up (FastAPI):

    from contextlib import asynccontextmanager
    import asyncio
    from app.database import SessionLocal                      # <- your session factory
    from app.api.cricket_live_stream import router as cricket_live_router, live_score_poller

    @asynccontextmanager
    async def lifespan(app):
        stop = asyncio.Event()
        task = asyncio.create_task(live_score_poller(SessionLocal, stop))
        yield
        stop.set()
        await task

    app = FastAPI(lifespan=lifespan)
    app.include_router(cricket_live_router, prefix="/api")

Client (browser):

    const es = new EventSource("/api/cricket/live/stream");
    es.addEventListener("snapshot", e => render(JSON.parse(e.data)));
    es.addEventListener("score",    e => update(JSON.parse(e.data)));

Every worker runs its own poller. The DB cooldown inside sync_live_matches guarantees only
one of them actually calls the provider per interval; the others just read the fresh rows.
"""
import asyncio
import json
import logging
import threading
import uuid
from collections import deque
from datetime import datetime
from typing import Any, Callable, Dict, Optional, Set

from sqlalchemy import or_ 
from datetime import timedelta

from fastapi import APIRouter, Request, Depends, Query
from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.config import settings
from app.core.exceptions import AppException
from app.models.cricket import CricketMatch
from app.models.exchange import ExchangeMatch, ExchangeMarketState, ExchangeOrder
from app.models.user import User
from app.database import get_db
from app.core.dependencies import get_current_user
from app.database import SessionLocal
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.services.cricket_service import CricketService, PROVIDER_MATCH_PREFIX

logger = logging.getLogger("cricket_live")
router = APIRouter(prefix="/cricket/live", tags=["cricket-live"])
exchange_router = APIRouter(prefix="/cricket/exchange", tags=["cricket-exchange-stream"])


def _signature(m):
    mk = m["markets"]
    def mkt(x): return (x["status"], x["homeOdds"], x["awayOdds"], x["winningTeam"], x["orderPlacementEnabled"])
    return (m["category"], m["statusText"], m["home"]["score"], m["away"]["score"], m["liveSummary"],
            m["isLive"], mkt(mk["tossWinner"]), mkt(mk["matchWinner"]))


class LiveScoreBroadcaster:
    """In-process fan-out. Slow clients drop their oldest event instead of blocking everyone."""

    def __init__(self) -> None:
        self._subscribers: Set[asyncio.Queue] = set()
        self._latest: Dict[str, Dict[str, Any]] = {}
        self._sigs: Dict[str, tuple] = {}

    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self._subscribers.discard(queue)

    def snapshot(self):
        return list(self._latest.values())

    def publish(self, match: Dict[str, Any]) -> bool:
        sig = _signature(match)
        if self._sigs.get(match["id"]) == sig:
            return False  # nothing visible changed
        self._sigs[match["id"]] = sig
        self._latest[match["id"]] = match
        for queue in list(self._subscribers):
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            queue.put_nowait(match)
        return True


broadcaster = LiveScoreBroadcaster()


class ExchangeEventBroadcaster:
    """Process-local exchange fan-out with bounded queues and replay history."""
    def __init__(self):
        self._queues = set()
        self._history = deque(maxlen=1000)
        self._lock = threading.RLock()
        self._next_id = 1

    def subscribe(self, match_id=None):
        loop = asyncio.get_running_loop()
        queue_size = max(1, settings.CRICKET_SSE_CLIENT_QUEUE_SIZE)
        queue = asyncio.Queue(maxsize=queue_size)
        with self._lock:
            if len(self._queues) >= max(1, settings.CRICKET_SSE_MAX_CONNECTIONS_PER_PROCESS):
                raise ExchangeSSECapacityError("Cricket exchange SSE connection limit reached")
            self._queues.add((loop, queue, str(match_id) if match_id else None))
        return queue

    def unsubscribe(self, queue):
        with self._lock:
            self._queues = {(loop, q, match_id) for loop, q, match_id in self._queues if q is not queue}

    def _enqueue(self, queue, value, resync=False):
        if resync and queue.full():
            while not queue.empty():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
        elif queue.full():
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        queue.put_nowait(value)

    def publish(self, event):
        with self._lock:
            item = dict(event, id=self._next_id)
            self._next_id += 1
            self._history.append(item)
            queues = list(self._queues)
        for loop, queue, _match_id in queues:
            if not loop.is_closed():
                loop.call_soon_threadsafe(self._enqueue, queue, item)
        return item

    def request_resync(self):
        with self._lock:
            queues = list(self._queues)
        marker = {"_resync": True}
        for loop, queue, _match_id in queues:
            if not loop.is_closed():
                loop.call_soon_threadsafe(self._enqueue, queue, marker, True)

    def since(self, event_id):
        with self._lock:
            items = list(self._history)
        if not items:
            return [], False
        if event_id and event_id < items[0]["id"] - 1:
            return [], True
        return [item for item in items if item["id"] > event_id], False


exchange_broadcaster = ExchangeEventBroadcaster()
class ExchangeSSECapacityError(RuntimeError):
    pass


_exchange_instance_id = uuid.uuid4().hex
_exchange_redis_task: Optional[asyncio.Task] = None
_exchange_redis_client = None
_exchange_publish_queue: Optional[asyncio.Queue] = None
_exchange_redis_loop: Optional[asyncio.AbstractEventLoop] = None
_EXCHANGE_REDIS_CHANNEL = f"sat:{settings.ENVIRONMENT}:cricket:exchange:events"


def _capture_exchange_redis_error(error: Exception, *, message: str) -> None:
    logger.exception(message, exc_info=error)
    try:
        import sentry_sdk
        sentry_sdk.capture_exception(error)
    except Exception:
        logger.exception("Could not report Cricket exchange SSE Redis failure to Sentry")


def publish_exchange_event(event: Dict[str, Any]) -> Dict[str, Any]:
    """Deliver locally, then queue Redis fan-out; origin subscribers ignore the echo."""
    item = exchange_broadcaster.publish(event)
    publish_queue, redis_loop = _exchange_publish_queue, _exchange_redis_loop
    if settings.CRICKET_SSE_REDIS_ENABLED and publish_queue is not None and redis_loop:
        def enqueue():
            try:
                publish_queue.put_nowait(dict(origin=_exchange_instance_id, event=event))
            except asyncio.QueueFull:
                logger.error("Cricket exchange SSE Redis publish queue full; requesting snapshots")
                # Pub/Sub cannot replay discarded events. Replace the backlog with a
                # resync notice for remote subscribers as well as local ones.
                while not publish_queue.empty():
                    publish_queue.get_nowait()
                publish_queue.put_nowait(dict(origin=_exchange_instance_id, resync=True))
                exchange_broadcaster.request_resync()
        if not redis_loop.is_closed():
            redis_loop.call_soon_threadsafe(enqueue)
    return item


def receive_exchange_pubsub(envelope: Dict[str, Any]) -> bool:
    """Relay a remote event once; own-origin messages were delivered locally already."""
    if envelope.get("origin") == _exchange_instance_id:
        return False
    if envelope.get("resync") is True:
        exchange_broadcaster.request_resync()
        return True
    event = envelope.get("event")
    if not isinstance(event, dict):
        return False
    exchange_broadcaster.publish(event)
    return True


async def _exchange_redis_fanout_loop() -> None:
    global _exchange_redis_client
    if not settings.REDIS_URL:
        logger.error("CRICKET_SSE_REDIS_ENABLED is true but REDIS_URL is unset; SSE stays local")
        return
    from redis.asyncio import Redis

    backoff = 1.0
    was_disconnected = False
    failure_reported = False
    while True:
        pubsub = None
        client = None
        try:
            client = Redis.from_url(settings.REDIS_URL.get_secret_value(), decode_responses=True,
                socket_connect_timeout=2, health_check_interval=30)
            _exchange_redis_client = client
            await client.ping()
            pubsub = client.pubsub()
            await pubsub.subscribe(_EXCHANGE_REDIS_CHANNEL)
            if was_disconnected:
                # Pub/Sub has no replay. Connected clients on this process receive a fresh DB book.
                while not _exchange_publish_queue.empty():
                    try:
                        _exchange_publish_queue.get_nowait()
                    except asyncio.QueueEmpty:
                        break
                exchange_broadcaster.request_resync()
                await client.publish(_EXCHANGE_REDIS_CHANNEL,
                    json.dumps({"origin": _exchange_instance_id, "resync": True}))
            was_disconnected = False
            failure_reported = False
            backoff = 1.0
            logger.info("Cricket exchange SSE Redis fan-out active channel=%s", _EXCHANGE_REDIS_CHANNEL)
            while True:
                try:
                    envelope = _exchange_publish_queue.get_nowait()
                except asyncio.QueueEmpty:
                    envelope = None
                if envelope is not None:
                    await client.publish(_EXCHANGE_REDIS_CHANNEL,
                        json.dumps(envelope, separators=(",", ":"), default=str))
                message = await pubsub.get_message(ignore_subscribe_messages=False,
                    timeout=0 if envelope is not None else 0.2)
                if message and message.get("type") == "subscribe":
                    # redis-py can reconnect and resubscribe internally. Recover updates
                    # missed by clients that were connected before subscription readiness.
                    exchange_broadcaster.request_resync()
                if message and message.get("type") == "message":
                    try:
                        envelope = json.loads(message["data"])
                        receive_exchange_pubsub(envelope)
                    except (TypeError, ValueError, AttributeError):
                        logger.exception("Invalid Cricket exchange SSE Redis envelope")
                if message is None and _exchange_publish_queue.empty():
                    await asyncio.sleep(0)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            was_disconnected = True
            if not failure_reported:
                _capture_exchange_redis_error(exc, message="Cricket exchange SSE Redis subscription interrupted")
                failure_reported = True
            else:
                logger.warning("Cricket exchange SSE Redis remains unavailable", exc_info=True)
            exchange_broadcaster.request_resync()
            await asyncio.sleep(backoff)
            backoff = min(30.0, backoff * 2)
        finally:
            _exchange_redis_client = None
            if pubsub is not None:
                try:
                    await pubsub.aclose()
                except Exception:
                    logger.debug("Error closing Cricket exchange SSE pubsub", exc_info=True)
            if client is not None:
                try:
                    await client.aclose()
                except Exception:
                    logger.debug("Error closing Cricket exchange SSE Redis client", exc_info=True)


async def start_exchange_redis_fanout() -> None:
    global _exchange_redis_task, _exchange_publish_queue, _exchange_redis_loop
    if not settings.CRICKET_SSE_REDIS_ENABLED:
        return
    _exchange_redis_loop = asyncio.get_running_loop()
    _exchange_publish_queue = asyncio.Queue(maxsize=max(1, settings.CRICKET_SSE_PUBLISH_QUEUE_SIZE))
    _exchange_redis_task = asyncio.create_task(_exchange_redis_fanout_loop(),
        name="cricket-exchange-redis-fanout")


async def stop_exchange_redis_fanout() -> None:
    global _exchange_redis_task, _exchange_publish_queue, _exchange_redis_loop
    task = _exchange_redis_task
    _exchange_redis_task = None
    if task is not None:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    _exchange_publish_queue = None
    _exchange_redis_loop = None


def exchange_event_visible_to(event, user_id):
    """Public events reach all clients; private events reach only their owner."""
    return event.get("userId") is None or event.get("userId") == user_id


def queue_exchange_event(session, event_type, match_id, version, payload, user_id=None):
    """Queue for emission only on commit; rollback discards queued exchange events."""
    session.info.setdefault("exchange_after_commit_events", []).append({
        "event": event_type, "matchId": str(match_id), "version": int(version),
        "data": payload, "userId": user_id,
    })


from sqlalchemy import event as sqlalchemy_event


@sqlalchemy_event.listens_for(Session, "after_commit")
def _publish_after_commit(session):
    for pending in session.info.pop("exchange_after_commit_events", []):
        publish_exchange_event(pending)


@sqlalchemy_event.listens_for(Session, "after_rollback")
def _discard_after_rollback(session):
    session.info.pop("exchange_after_commit_events", None)


def _book_snapshot(session, match_id, market_type, top_n=5):
    state = session.execute(select(ExchangeMarketState).where(
        ExchangeMarketState.match_id == match_id,
        ExchangeMarketState.market_type == market_type)).scalars().first()
    orders = session.execute(select(ExchangeOrder).where(
        ExchangeOrder.match_id == match_id, ExchangeOrder.market_type == market_type,
        ExchangeOrder.status.in_(["OPEN", "PARTIALLY_MATCHED"]))).scalars().all()
    levels = {side: {} for side in ("BACK", "LAY")}
    for order in orders:
        price = str(order.price)
        levels[order.side][price] = levels[order.side].get(price, Decimal("0.00")) + Decimal(order.unmatched_stake)
    return {"matchId": match_id, "marketType": market_type,
            "version": state.book_version if state else 0,
            "status": state.status if state else "SUSPENDED",
            "back": [{"price": p, "availableSize": str(size)} for p, size in
                     sorted(levels["BACK"].items(), key=lambda x: Decimal(x[0]), reverse=True)[:top_n]],
            "lay": [{"price": p, "availableSize": str(size)} for p, size in
                    sorted(levels["LAY"].items(), key=lambda x: Decimal(x[0]))[:top_n]]}


def _all_exchange_book_snapshots(session):
    markets = session.execute(select(ExchangeMarketState.match_id,
        ExchangeMarketState.market_type).distinct()).all()
    return [_book_snapshot(session, match_id, market_type, 5)
        for match_id, market_type in markets]


def _exchange_snapshots(match_id):
    # A long-lived SSE connection must not occupy a DB pool connection while idle.
    with SessionLocal() as session:
        if match_id:
            return [_book_snapshot(session, match_id, "MATCH_WINNER", 5)]
        return _all_exchange_book_snapshots(session)


from decimal import Decimal


@exchange_router.get("/markets/{match_id}/book")
def get_exchange_book(match_id: str, market_type: str = "MATCH_WINNER",
                      top_n: int = Query(5, ge=1, le=20), db: Session = Depends(get_db)):
    return _book_snapshot(db, match_id, market_type.upper(), top_n)


@exchange_router.get("/stream")
async def stream_exchange_events(request: Request, last_event_id: Optional[int] = None,
                                 match_id: Optional[str] = None,
                                 current_user: User = Depends(get_current_user),
                                 db: Session = Depends(get_db)):
    header_id = request.headers.get("Last-Event-ID")
    cursor = int(header_id) if header_id and header_id.isdigit() else (last_event_id or 0)
    user_id = current_user.id
    db.close()
    try:
        queue = exchange_broadcaster.subscribe(match_id)
    except ExchangeSSECapacityError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    async def events():
        nonlocal cursor
        try:
            if settings.CRICKET_SSE_REDIS_ENABLED:
                # Event IDs are process-local. Read committed state on every connection,
                # even when a browser reconnects to a different API instance.
                replay = []
                for snap in await asyncio.to_thread(_exchange_snapshots, match_id):
                    yield _sse("snapshot", snap)
            else:
                if match_id:
                    for snap in await asyncio.to_thread(_exchange_snapshots, match_id):
                        yield _sse("book", snap, event_id=cursor)
                replay, gap = exchange_broadcaster.since(cursor)
                if gap and match_id:
                    for snap in await asyncio.to_thread(_exchange_snapshots, match_id):
                        yield _sse("snapshot", snap)
            for item in replay:
                if exchange_event_visible_to(item, user_id) and (not match_id or item.get("matchId") == match_id):
                    cursor = item["id"]
                    yield _sse(item["event"], item, event_id=cursor)
            while not await request.is_disconnected():
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if item.get("_resync"):
                    for snap in await asyncio.to_thread(_exchange_snapshots, match_id):
                        yield _sse("snapshot", snap)
                    continue
                if not exchange_event_visible_to(item, user_id) or (match_id and item.get("matchId") != match_id):
                    continue
                if (not settings.CRICKET_SSE_REDIS_ENABLED
                        and int(item.get("id", 0)) <= cursor):
                    continue
                cursor = item["id"]
                yield _sse(item["event"], item, event_id=cursor)
        finally:
            exchange_broadcaster.unsubscribe(queue)
    return StreamingResponse(events(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _poll_once(session_factory: Callable, watermark: Optional[datetime]):
    """Blocking work (runs in a threadpool): sync with provider, then read rows touched since watermark."""
    sync_error: Optional[AppException] = None
    with session_factory() as session:
        try:
            CricketService.sync_live_matches(session)
        except AppException as exc:
            session.rollback()
            sync_error = exc
        query = session.query(CricketMatch).filter(CricketMatch.id.like(f"{PROVIDER_MATCH_PREFIX}%"))
        if watermark:
            query = query.filter(or_(CricketMatch.updated_at > watermark - timedelta(seconds=5),
                                 CricketMatch.is_completed.is_(False)))
        rows = query.all()
        payload = [CricketService._to_match_dict(row) for row in rows]
        new_mark = max((row.updated_at for row in rows if row.updated_at), default=watermark)
    return payload, new_mark, sync_error


async def live_score_poller(session_factory: Callable, stop: asyncio.Event) -> None:
    tick = float(getattr(settings, "CRICKET_PUSH_TICK_SECONDS", 3))
    watermark: Optional[datetime] = None
    failures = 0
    while not stop.is_set():
        delay = tick
        try:
            payload, watermark, sync_error = await run_in_threadpool(_poll_once, session_factory, watermark)
            for match in payload:
                broadcaster.publish(match)
            if sync_error is not None:
                failures += 1
                delay = min(60.0, tick * (2 ** failures))
                logger.warning("Provider sync failed (%s); backing off %.0fs", sync_error.message_code, delay)
            else:
                failures = 0
        except Exception:
            failures += 1
            delay = min(60.0, tick * (2 ** failures))
            logger.exception("Live score poller tick failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=delay)
        except asyncio.TimeoutError:
            pass


def _sse(event: str, data: Dict[str, Any], event_id: Optional[int] = None) -> str:
    prefix = f"id: {event_id}\n" if event_id is not None else ""
    return f"{prefix}event: {event}\ndata: {json.dumps(data, separators=(',', ':'), default=str)}\n\n"


@router.get("/stream")
async def stream_live_scores(request: Request, category: Optional[str] = None):
    # Add your auth dependency here if scores should be private.
    queue = broadcaster.subscribe()  # subscribe first so no update is missed between snapshot and stream
    wanted = category.upper() if category and category.upper() != "ALL" else None

    async def events():
        try:
            for match in broadcaster.snapshot():
                if not wanted or match["category"] == wanted:
                    yield _sse("snapshot", match)
            while not await request.is_disconnected():
                try:
                    match = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"  # stops proxies from closing an idle connection
                    continue
                if not wanted or match["category"] == wanted:
                    yield _sse("score", match)
        finally:
            broadcaster.unsubscribe(queue)

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
