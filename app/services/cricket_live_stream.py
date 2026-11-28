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
from datetime import datetime
from typing import Any, Callable, Dict, Optional, Set

from sqlalchemy import or_ 
from datetime import timedelta

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.config import settings
from app.core.exceptions import AppException
from app.models.cricket import CricketMatch
from app.services.cricket_service import CricketService, PROVIDER_MATCH_PREFIX

logger = logging.getLogger("cricket_live")
router = APIRouter(prefix="/cricket/live", tags=["cricket-live"])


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


def _sse(event: str, data: Dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, separators=(',', ':'), default=str)}\n\n"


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