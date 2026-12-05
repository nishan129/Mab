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
from collections import deque
from datetime import datetime
from typing import Any, Callable, Dict, Optional, Set

from sqlalchemy import or_ 
from datetime import timedelta

from fastapi import APIRouter, Request, Depends, Query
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

    def subscribe(self):
        loop = asyncio.get_running_loop()
        queue = asyncio.Queue(maxsize=200)
        with self._lock:
            self._queues.add((loop, queue))
        return queue

    def unsubscribe(self, queue):
        with self._lock:
            self._queues = {(loop, q) for loop, q in self._queues if q is not queue}

    def publish(self, event):
        with self._lock:
            item = dict(event, id=self._next_id)
            self._next_id += 1
            self._history.append(item)
            queues = list(self._queues)
        for loop, queue in queues:
            def enqueue(q=queue, value=item):
                if q.full():
                    try:
                        q.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                q.put_nowait(value)
            if not loop.is_closed():
                loop.call_soon_threadsafe(enqueue)
        return item

    def since(self, event_id):
        with self._lock:
            items = list(self._history)
        if not items:
            return [], False
        if event_id and event_id < items[0]["id"] - 1:
            return [], True
        return [item for item in items if item["id"] > event_id], False


exchange_broadcaster = ExchangeEventBroadcaster()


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
        exchange_broadcaster.publish(pending)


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
    queue = exchange_broadcaster.subscribe()

    async def events():
        nonlocal cursor
        try:
            if match_id:
                snap = await asyncio.to_thread(_book_snapshot, db, match_id, "MATCH_WINNER", 5)
                yield _sse("book", snap, event_id=cursor)
            replay, gap = exchange_broadcaster.since(cursor)
            if gap and match_id:
                snap = await asyncio.to_thread(_book_snapshot, db, match_id, "MATCH_WINNER", 5)
                yield _sse("snapshot", snap)
            for item in replay:
                if exchange_event_visible_to(item, current_user.id) and (not match_id or item.get("matchId") == match_id):
                    cursor = item["id"]
                    yield _sse(item["event"], item, event_id=cursor)
            while not await request.is_disconnected():
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if not exchange_event_visible_to(item, current_user.id) or (match_id and item.get("matchId") != match_id):
                    continue
                cursor = item["id"]
                yield _sse(item["event"], item, event_id=cursor)
        finally:
            exchange_broadcaster.unsubscribe(queue)
            db.close()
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
