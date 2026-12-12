from app.workers import aviator_wallet_repair


def test_legacy_stream_event_uses_redis_id_as_anchor_event_id():
    assert aviator_wallet_repair._stream_event_id({"op": "crash"}, "1700000000000-0") == "1700000000000-0"


def test_stream_event_preserves_embedded_event_id():
    assert aviator_wallet_repair._stream_event_id(
        {"op": "bet", "event_id": "evt-12"}, "1700000000000-0") == "evt-12"
