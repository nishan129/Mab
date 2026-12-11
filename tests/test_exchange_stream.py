import asyncio
import pytest

from app.services import cricket_live_stream as live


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
