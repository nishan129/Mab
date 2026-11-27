import asyncio
import json
import logging
import time
from typing import AsyncIterator

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse

from app.database import SessionLocal
from app.schemas.common import success_response
from app.services.live_wins_service import get_recent_live_wins, live_wins_signature

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["Public Live Wins"])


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
    async def events() -> AsyncIterator[str]:
        previous_signature = None
        last_heartbeat = time.monotonic()
        while not await request.is_disconnected():
            try:
                wins = await asyncio.to_thread(_read_wins, limit)
                signature = live_wins_signature(wins)
                if signature != previous_signature:
                    payload = json.dumps({"wins": wins}, separators=(",", ":"))
                    yield f"event: live-wins\ndata: {payload}\n\n"
                    previous_signature = signature
                    last_heartbeat = time.monotonic()
                elif time.monotonic() - last_heartbeat >= 15:
                    yield ": keep-alive\n\n"
                    last_heartbeat = time.monotonic()
            except Exception:
                logger.exception("Could not read live wins for SSE client")
                yield "event: live-wins-error\ndata: {}\n\n"
            await asyncio.sleep(2)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
