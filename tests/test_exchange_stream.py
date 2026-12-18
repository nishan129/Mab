import asyncio
import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import yaml
from redis.asyncio import Redis
from sqlalchemy import update
from starlette.requests import Request

from app.models.cricket import CricketMatch
from app.models.exchange import ExchangeMarketState
from app.services import cricket_live_stream as live
from app.services.cricket_service import CricketService


class FakeSession:
    def __init__(self):
        self.info = {}


def test_events_are_queued_for_after_commit_and_discarded_on_rollback(monkeypatch):
    published = []
    monkeypatch.setattr(live.exchange_broadcaster, "publish", published.append)
    session = FakeSession()
    live.queue_exchange_event(session, "book", "m1", 4, {"version": 4})
    assert published == []
    live._publish_after_commit(session)
    assert len(published) == 1
    assert published[0]["version"] == 4

    live.queue_exchange_event(session, "order", "m1", 5, {"id": 2}, user_id=8)
    live._discard_after_rollback(session)
    assert "exchange_after_commit_events" not in session.info
    assert len(published) == 1


def test_user_specific_events_are_not_visible_to_other_users():
    private = {"event": "wallet", "userId": 7}
    public = {"event": "book", "userId": None}
    assert live.exchange_event_visible_to(private, 7)
    assert not live.exchange_event_visible_to(private, 8)
    assert live.exchange_event_visible_to(public, 8)


def test_reconnect_replays_after_event_id_or_requests_snapshot_on_gap():
    bus = live.ExchangeEventBroadcaster()
    first = bus.publish({"event": "book", "version": 1})
    second = bus.publish({"event": "book", "version": 2})
    replay, gap = bus.since(first["id"])
    assert [item["version"] for item in replay] == [2]
    assert not gap

    bus._history.clear()
    for version in range(1002):
        bus.publish({"event": "book", "version": version})
    replay, gap = bus.since(first["id"])
    assert gap


def test_book_event_version_is_carried_for_gap_detection():
    event = live.exchange_broadcaster.publish({"event": "book", "version": 19})
    assert event["version"] == 19
    assert event["id"] > 0


class ImmediateLoop:
    def is_closed(self):
        return False

    def call_soon_threadsafe(self, callback, *args):
        callback(*args)


def use_immediate_loop(monkeypatch):
    monkeypatch.setattr(live.asyncio, "get_running_loop", lambda: ImmediateLoop())


def test_remote_process_event_reaches_local_sse_clients(monkeypatch):
    bus = live.ExchangeEventBroadcaster()
    monkeypatch.setattr(live, "exchange_broadcaster", bus)
    monkeypatch.setattr(live, "_exchange_instance_id", "process-a")
    use_immediate_loop(monkeypatch)
    queue = bus.subscribe("match-1")
    try:
        received = live.receive_exchange_pubsub({"origin": "process-b", "event": {
            "event": "book", "matchId": "match-1", "version": 7, "data": {"x": 1}}})
        assert received is True
        item = queue.get_nowait()
        assert (item["event"], item["version"], item["matchId"]) == ("book", 7, "match-1")
    finally:
        bus.unsubscribe(queue)


def test_origin_echo_is_ignored_after_local_delivery(monkeypatch):
    bus = live.ExchangeEventBroadcaster()
    monkeypatch.setattr(live, "exchange_broadcaster", bus)
    monkeypatch.setattr(live, "_exchange_instance_id", "process-a")
    use_immediate_loop(monkeypatch)
    queue = bus.subscribe("match-1")
    try:
        live.publish_exchange_event({"event": "book", "matchId": "match-1", "version": 8})
        assert not live.receive_exchange_pubsub({"origin": "process-a", "event": {
            "event": "book", "matchId": "match-1", "version": 8}})
        assert queue.qsize() == 1
    finally:
        bus.unsubscribe(queue)


def test_slow_client_queue_is_bounded_and_other_client_keeps_receiving(monkeypatch):
    monkeypatch.setattr(live.settings, "CRICKET_SSE_CLIENT_QUEUE_SIZE", 2)
    use_immediate_loop(monkeypatch)
    bus = live.ExchangeEventBroadcaster()
    slow, fast = bus.subscribe("match-1"), bus.subscribe("match-1")
    try:
        for version in (1, 2, 3):
            bus.publish({"event": "book", "matchId": "match-1", "version": version})
        assert slow.qsize() == fast.qsize() == 2
        assert [slow.get_nowait()["version"], slow.get_nowait()["version"]] == [2, 3]
        assert [fast.get_nowait()["version"], fast.get_nowait()["version"]] == [2, 3]
    finally:
        bus.unsubscribe(slow)
        bus.unsubscribe(fast)


def test_resync_marker_is_preserved_for_connected_clients(monkeypatch):
    bus = live.ExchangeEventBroadcaster()
    monkeypatch.setattr(live.settings, "CRICKET_SSE_CLIENT_QUEUE_SIZE", 1)
    use_immediate_loop(monkeypatch)
    queue = bus.subscribe("match-1")
    try:
        bus.publish({"event": "book", "matchId": "match-1", "version": 3})
        bus.request_resync()
        assert queue.qsize() == 1
        assert queue.get_nowait() == {"_resync": True}
    finally:
        bus.unsubscribe(queue)


def test_remote_resync_notice_reaches_local_sse_clients(monkeypatch):
    bus = live.ExchangeEventBroadcaster()
    monkeypatch.setattr(live, "exchange_broadcaster", bus)
    monkeypatch.setattr(live, "_exchange_instance_id", "process-a")
    use_immediate_loop(monkeypatch)
    queue = bus.subscribe("match-1")
    try:
        assert live.receive_exchange_pubsub({"origin": "process-b", "resync": True})
        assert queue.get_nowait() == {"_resync": True}
    finally:
        bus.unsubscribe(queue)


def test_flag_off_still_publishes_process_locally(monkeypatch):
    monkeypatch.setattr(live.settings, "CRICKET_SSE_REDIS_ENABLED", False)
    bus = live.ExchangeEventBroadcaster()
    monkeypatch.setattr(live, "exchange_broadcaster", bus)
    event = live.publish_exchange_event({"event": "book", "matchId": "match-1", "version": 2})
    assert event["version"] == 2
    assert bus.since(0)[0] == [event]


def test_connection_limit_is_enforced_per_process(monkeypatch):
    monkeypatch.setattr(live.settings, "CRICKET_SSE_MAX_CONNECTIONS_PER_PROCESS", 1)
    use_immediate_loop(monkeypatch)
    bus = live.ExchangeEventBroadcaster()
    queue = bus.subscribe("match-1")
    try:
        with pytest.raises(live.ExchangeSSECapacityError):
            bus.subscribe("match-1")
    finally:
        bus.unsubscribe(queue)


def test_render_enables_exchange_pubsub_on_api_and_cricket_worker():
    blueprint = yaml.safe_load((Path(__file__).resolve().parents[1] / "render.yaml").read_text())
    groups = {group["name"]: group["envVars"] for group in blueprint["envVarGroups"]}
    for name in ("sat-api", "sat-cricket-worker"):
        service = next(service for service in blueprint["services"] if service["name"] == name)
        variables = {}
        for entry in service["envVars"]:
            if "fromGroup" in entry:
                variables.update({v["key"]: v.get("value") for v in groups[entry["fromGroup"]]})
            else:
                variables[entry["key"]] = entry.get("value")
        assert variables.get("CRICKET_SSE_REDIS_ENABLED") == "true", name


@pytest.mark.asyncio
async def test_cricket_worker_starts_and_stops_exchange_relay(monkeypatch):
    from app.workers import cricket_worker

    stopping = asyncio.Event()
    stopping.set()
    monkeypatch.setattr(cricket_worker, "install_shutdown_handlers", lambda: stopping)
    monkeypatch.setattr(cricket_worker, "heartbeat", AsyncMock())
    monkeypatch.setattr(cricket_worker, "ws_manager", SimpleNamespace(start=AsyncMock(), stop=AsyncMock()))
    start = AsyncMock()
    stop = AsyncMock()
    monkeypatch.setattr(cricket_worker, "start_exchange_redis_fanout", start, raising=False)
    monkeypatch.setattr(cricket_worker, "stop_exchange_redis_fanout", stop, raising=False)
    await cricket_worker.run()
    start.assert_awaited_once()
    stop.assert_awaited_once()


def test_redis_publish_queue_overflow_notifies_remote_subscribers(monkeypatch):
    monkeypatch.setattr(live.settings, "CRICKET_SSE_REDIS_ENABLED", True)
    monkeypatch.setattr(live, "exchange_broadcaster", live.ExchangeEventBroadcaster())
    queue = asyncio.Queue(maxsize=1)
    monkeypatch.setattr(live, "_exchange_publish_queue", queue)
    monkeypatch.setattr(live, "_exchange_redis_loop", ImmediateLoop())
    live.publish_exchange_event({"event": "book", "version": 1})
    live.publish_exchange_event({"event": "book", "version": 2})
    assert queue.get_nowait()["resync"] is True


async def _wait_for_subscribers(redis, channel, count):
    async with asyncio.timeout(5):
        while dict(await redis.pubsub_numsub(channel)).get(channel, 0) < count:
            await asyncio.sleep(0.02)


def _read_sse(chunk):
    lines = dict(line.split(": ", 1) for line in chunk.strip().splitlines() if ": " in line)
    return lines["event"], json.loads(lines["data"])


@pytest.mark.asyncio
async def test_cross_process_exchange_event_and_reconnect_snapshot(db_session, monkeypatch):
    # conftest validates both the DB URL and Redis URL before app imports.
    redis_url = live.settings.REDIS_URL.get_secret_value()
    assert redis_url.endswith("/15")
    redis = Redis.from_url(redis_url, decode_responses=True)
    channel = f"sat:testing:cricket:exchange:{uuid4().hex}"
    monkeypatch.setattr(live.settings, "CRICKET_SSE_REDIS_ENABLED", True)
    monkeypatch.setattr(live, "_EXCHANGE_REDIS_CHANNEL", channel)
    monkeypatch.setattr(live, "exchange_broadcaster", live.ExchangeEventBroadcaster())
    match_id = "cric_api_sse-local"
    db_session.add(CricketMatch(**CricketService._map_provider_match({
        "id": "sse-local", "dateTimeGMT": (datetime.utcnow() + timedelta(hours=1)).isoformat(),
        "teams": ["India", "Australia"], "teamInfo": [{"name": "India", "shortname": "IND"},
                                                        {"name": "Australia", "shortname": "AUS"}],
    })))
    db_session.flush()
    db_session.add(ExchangeMarketState(match_id=match_id, market_type="MATCH_WINNER",
                                        status="OPEN", book_version=1))
    db_session.commit()

    async def receive():
        await asyncio.Future()

    async def connect(last_id=None, filtered=True):
        headers = [] if last_id is None else [(b"last-event-id", str(last_id).encode())]
        request = Request({"type": "http", "headers": headers}, receive)
        response = await live.stream_exchange_events(request, match_id=match_id if filtered else None,
                                                      current_user=SimpleNamespace(id=7), db=db_session)
        return response.body_iterator

    # The publisher is a separate OS process using the same application commit hook and Redis relay.
    producer = """
import asyncio, sys
from redis.asyncio import Redis
from sqlalchemy import update
from app.database import SessionLocal
from app.models.exchange import ExchangeMarketState
from app.services import cricket_live_stream as live

async def main():
    channel, match_id = sys.argv[1:]
    live.settings.CRICKET_SSE_REDIS_ENABLED = True
    live._EXCHANGE_REDIS_CHANNEL = channel
    redis = Redis.from_url(live.settings.REDIS_URL.get_secret_value(), decode_responses=True)
    await live.start_exchange_redis_fanout()
    try:
        async with redis.pubsub() as observer:
            await observer.subscribe(channel)
            async with asyncio.timeout(5):
                while dict(await redis.pubsub_numsub(channel)).get(channel, 0) < 3:
                    await asyncio.sleep(0.02)
            with SessionLocal() as db:
                db.execute(update(ExchangeMarketState).where(ExchangeMarketState.match_id == match_id)
                           .values(book_version=2))
                live.queue_exchange_event(db, "book", match_id, 2, live._book_snapshot(db, match_id, "MATCH_WINNER"))
                db.commit()
            async with asyncio.timeout(5):
                while True:
                    message = await observer.get_message(ignore_subscribe_messages=True, timeout=0.2)
                    if message and message["type"] == "message":
                        break
    finally:
        await live.stop_exchange_redis_fanout()
        await redis.aclose()

asyncio.run(main())
"""
    stream = None
    try:
        await redis.ping()
        await live.start_exchange_redis_fanout()
        await _wait_for_subscribers(redis, channel, 1)
        stream = await connect()
        first = _read_sse(await asyncio.wait_for(anext(stream), 3))
        assert first[1]["version"] == 1
        child = await asyncio.to_thread(subprocess.run, [sys.executable, "-c", producer, channel, match_id],
                                        capture_output=True, text=True, timeout=15)
        assert child.returncode == 0, child.stderr
        async with asyncio.timeout(4):
            while True:
                event, envelope = _read_sse(await anext(stream))
                if event != "snapshot":
                    break
                # A subscription acknowledgement may also request a fresh snapshot.
        assert event == "book" and envelope["version"] == 2 and envelope["data"]["version"] == 2
        await stream.aclose()
        stream = None

        # A reconnect can hit a new instance and carry an unrelated, larger local event ID.
        # It must still receive the current committed book.
        db_session.execute(update(ExchangeMarketState).where(ExchangeMarketState.match_id == match_id)
                           .values(book_version=3, status="SUSPENDED"))
        db_session.commit()
        stream = await connect(last_id=999999)
        event, snapshot = _read_sse(await asyncio.wait_for(anext(stream), 3))
        assert event == "snapshot"
        assert snapshot["version"] == 3 and snapshot["status"] == "SUSPENDED"
        await stream.aclose()
        stream = await connect(filtered=False)
        event, snapshot = _read_sse(await asyncio.wait_for(anext(stream), 3))
        assert event == "snapshot" and snapshot["version"] == 3
    finally:
        if stream is not None:
            await stream.aclose()
        await live.stop_exchange_redis_fanout()
        await redis.aclose()
