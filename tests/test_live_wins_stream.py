import asyncio
import threading

import pytest
from fastapi import HTTPException

from app.api.v1 import live_wins
from app.config import settings


def test_live_wins_stream_cap_rejects_excess_connections(monkeypatch):
    monkeypatch.setattr(settings, "LIVE_WINS_MAX_STREAMS", 1)
    previous_count = live_wins._stream_count
    live_wins._stream_count = 1

    class Request:
        async def is_disconnected(self):
            return False

    async def run():
        with pytest.raises(HTTPException) as error:
            await live_wins.live_wins_stream(Request())
        assert error.value.status_code == 503

    try:
        asyncio.run(run())
    finally:
        live_wins._stream_count = previous_count


def test_live_wins_snapshot_poller_reads_once_for_all_streams(monkeypatch):
    read_done = threading.Event()
    calls = []

    def read_snapshot(limit):
        calls.append(limit)
        read_done.set()
        return []

    monkeypatch.setattr(live_wins, "_read_wins", read_snapshot)
    monkeypatch.setattr(settings, "LIVE_WINS_POLL_SECONDS", 10.0)

    async def run():
        task = asyncio.create_task(live_wins._poll_live_wins())
        try:
            assert await asyncio.to_thread(read_done.wait, 2)
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

    asyncio.run(run())
    assert calls == [50]
