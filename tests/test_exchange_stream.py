import asyncio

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
