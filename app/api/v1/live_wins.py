import asyncio
import json
import logging
import time
from contextlib import suppress
from typing import AsyncIterator

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.database import SessionLocal
from app.config import settings
from app.schemas.common import success_response
from app.services.live_wins_service import get_recent_live_wins, live_wins_signature

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["Public Live Wins"])
_stream_count = 0
_stream_lock = asyncio.Lock()
_poller_task: asyncio.Task | None = None
_latest_wins: list[dict] = []
_latest_signature: str | None = None


def _read_wins(limit: int):
    with SessionLocal() as session:
        return get_recent_live_wins(session, limit=limit)


@router.get("/live-wins")
def recent_live_wins(limit: int = Query(20, ge=1, le=50)):
    """A public, privacy-masked snapshot of real settled winning bets."""
    return success_response(data={"wins": _read_wins(limit)})


@router.get("/live-wins/stream")
async def live_wins_stream(
    request: Request,
    limit: int = Query(20, ge=1, le=50),
) -> StreamingResponse:
    global _stream_count, _poller_task
    async with _stream_lock:
        if _stream_count >= settings.LIVE_WINS_MAX_STREAMS:
            raise HTTPException(status_code=503, detail="Live-wins stream capacity is full")
        _stream_count += 1
        if _poller_task is None or _poller_task.done():
            _poller_task = asyncio.create_task(_poll_live_wins())

    async def events() -> AsyncIterator[str]:
        previous_signature = None
        last_heartbeat = time.monotonic()
        try:
            while not await request.is_disconnected():
                wins = _latest_wins[:limit]
                signature = live_wins_signature(wins)
                if _latest_signature is not None and signature != previous_signature:
                    payload = json.dumps({"wins": wins}, separators=(",", ":"))
                    yield f"event: live-wins\ndata: {payload}\n\n"
                    previous_signature = signature
                    last_heartbeat = time.monotonic()
                elif time.monotonic() - last_heartbeat >= 15:
                    yield ": keep-alive\n\n"
                    last_heartbeat = time.monotonic()
                await asyncio.sleep(min(1.0, settings.LIVE_WINS_POLL_SECONDS))
        finally:
            await _release_stream()

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


async def _poll_live_wins() -> None:
    global _latest_wins, _latest_signature
    try:
        while True:
            try:
                wins = await asyncio.to_thread(_read_wins, 50)
                _latest_wins = wins
                _latest_signature = live_wins_signature(wins)
            except Exception:
                logger.exception("Could not refresh shared live-wins snapshot")
            await asyncio.sleep(max(0.25, settings.LIVE_WINS_POLL_SECONDS))
    except asyncio.CancelledError:
        raise


async def _release_stream() -> None:
    global _stream_count, _poller_task
    async with _stream_lock:
        _stream_count = max(0, _stream_count - 1)
        if _stream_count == 0 and _poller_task is not None:
            _poller_task.cancel()
            with suppress(asyncio.CancelledError):
                await _poller_task
            _poller_task = None
