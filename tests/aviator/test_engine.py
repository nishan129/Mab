import asyncio

import pytest

from app.services import aviator_engine, aviator_redis


class RedisRoundFake:
    def __init__(self):
        self.hashes = {}
        self.events = []
        self.stream_events = []
        self.sequence = 0

    async def hgetall(self, key):
        return dict(self.hashes.get(key, {}))

    async def time(self):
        return 1_800_000_000, 0

    async def incr(self, _key):
        self.sequence += 1
        return self.sequence

    async def hset(self, key, mapping):
        self.hashes.setdefault(key, {}).update(mapping)

    async def expire(self, *_args):
        return True

    async def publish(self, _channel, event):
        self.events.append(event)

    async def xadd(self, _stream, data):
        self.stream_events.append(data["event"])

def run_immediate(coroutine):
    try:
        coroutine.send(None)
    except StopIteration as done:
        return done.value
    raise AssertionError("Fake Redis unexpectedly performed pending async I/O")


def test_first_round_is_betting_and_public_event_hides_crash_point(monkeypatch):
    redis = RedisRoundFake()
    async def open_round(_redis, fields, *, stream_event, event, expected_round_id,
                         expected_state, lease_token, epoch):
        assert expected_round_id == 0 and expected_state == ""
        assert lease_token == "worker:1" and epoch == 1
        redis.hashes[aviator_redis.ROUND_KEY] = dict(fields)
        redis.stream_events.append(stream_event)
        redis.events.append(event)
        return {"ok": True}
    monkeypatch.setattr(aviator_redis, "open_round", open_round)
    delay = run_immediate(aviator_engine._process_phase(redis, lease_token="worker:1", epoch=1))
    snapshot = redis.hashes[aviator_redis.ROUND_KEY]
    assert delay == aviator_engine.BETTING_SECONDS
    assert snapshot["state"] == "BETTING"
    assert snapshot["epoch"] == 1
    assert 1.0 <= float(snapshot["crash_point"]) <= 50.0
    assert "crash_point" not in redis.events[0]
    assert redis.events[0]["t"] == "betting"


@pytest.mark.asyncio
async def test_projector_worker_exit_is_logged_and_round_authority_released(monkeypatch, caplog):
    class RedisReleaseFake:
        async def eval(self, *_args):
            return 1
        def __init__(self):
            self.values = {}
        async def set(self, key, value, **_kwargs):
            self.values[key] = value
            return True
        async def hset(self, key, mapping):
            self.values.setdefault(key, {}).update(mapping)

    async def failed_projector(*_args):
        raise RuntimeError("projection database unavailable")

    async def phase(*_args, **_kwargs):
        await asyncio.sleep(0)
        return 0.001

    monkeypatch.setattr(aviator_engine, "consume_stream", failed_projector)
    monkeypatch.setattr(aviator_engine, "_process_phase", phase)
    redis = RedisReleaseFake()
    monkeypatch.setattr(aviator_engine, "recover_stuck_bets", lambda: {})
    with pytest.raises(RuntimeError, match="projection database unavailable"):
        await aviator_engine._lead_until_lost(redis, "worker:1", 1,
            asyncio.Event())
    assert "Aviator projection worker stopped" in caplog.text
    assert "projection database unavailable" in caplog.text
    assert redis.values[aviator_redis.PROJECTION_HEALTH_KEY] == "down"
    assert redis.values[aviator_redis.PROJECTION_METRICS_KEY]["projection_status"] == "down"
