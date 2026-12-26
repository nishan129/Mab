import asyncio
import time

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
        return divmod(time.time_ns() // 1000, 1_000_000)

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

@pytest.mark.asyncio
async def test_first_round_is_betting_and_public_event_hides_crash_point(monkeypatch):
    from conftest import TestSessionLocal
    from app.models.aviator_redis import AviatorRedisRound

    assert aviator_engine.persist_engine_epoch(1) == 1
    redis = RedisRoundFake()
    async def open_round(_redis, fields, *, stream_event, event, expected_round_id,
                         expected_state, lease_token, epoch):
        assert expected_round_id == 0 and expected_state == ""
        assert lease_token == "worker:1" and epoch == 1
        # A different transaction must already see the exact round before Lua
        # can HSET, append round_open to the stream or publish to subscribers.
        with TestSessionLocal() as db:
            row = db.get(AviatorRedisRound, fields["round_id"])
            assert row is not None, "Redis opened betting before the PostgreSQL commit"
            assert row.state == "BETTING"
            assert row.betting_ends_at_ms == fields["ends_ts"] == event["ends"]
            assert row.server_seed_hash == event["hash"]
            assert float(row.crash_point) == float(fields["crash_point"])
        redis.hashes[aviator_redis.ROUND_KEY] = dict(fields)
        redis.stream_events.append(stream_event)
        redis.events.append(event)
        return {"ok": True}
    monkeypatch.setattr(aviator_redis, "open_round", open_round)
    delay = await aviator_engine._process_phase(redis, lease_token="worker:1", epoch=1)
    snapshot = redis.hashes[aviator_redis.ROUND_KEY]
    assert 0 < delay <= aviator_engine.BETTING_SECONDS
    assert snapshot["state"] == "BETTING"
    assert snapshot["epoch"] == 1
    assert 1.0 <= float(snapshot["crash_point"]) <= 50.0
    assert "crash_point" not in redis.events[0]
    assert "server_seed" not in redis.events[0]
    assert redis.events[0]["t"] == "betting"
    assert redis.events[0]["phase_seq"] == 1


@pytest.mark.asyncio
async def test_open_retry_reuses_committed_round_and_rejects_stale_leader(monkeypatch):
    from conftest import TestSessionLocal
    from app.models.aviator_redis import AviatorRedisRound

    redis = RedisRoundFake()
    epoch = aviator_engine.persist_engine_epoch(1)
    attempts = []

    async def open_round(_redis, fields, **kwargs):
        attempts.append(dict(fields))
        if len(attempts) == 1:
            raise ConnectionError("publish interrupted")
        return {"ok": True}

    monkeypatch.setattr(aviator_redis, "open_round", open_round)
    with pytest.raises(ConnectionError):
        await aviator_engine._process_phase(redis, lease_token="leader:1", epoch=epoch)
    await aviator_engine._process_phase(redis, lease_token="leader:1", epoch=epoch)
    assert attempts[1] == attempts[0]
    aviator_engine.persist_engine_epoch(epoch + 1)
    with pytest.raises(RuntimeError, match="Stale Aviator engine epoch"):
        await aviator_engine._process_phase(redis, lease_token="leader:1", epoch=epoch)
    assert len(attempts) == 2
    with TestSessionLocal() as db:
        assert db.query(AviatorRedisRound).count() == 1


@pytest.mark.asyncio
async def test_projector_worker_exit_is_logged_and_round_authority_released(monkeypatch, caplog):
    class RedisReleaseFake:
        async def eval(self, *_args):
            return 1
        async def hgetall(self, *_args):
            return {}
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
    monkeypatch.setattr(aviator_engine, "recover_stuck_bets", lambda _epoch: {})
    with pytest.raises(RuntimeError, match="projection database unavailable"):
        await aviator_engine._lead_until_lost(redis, "worker:1", 1,
            asyncio.Event())
    assert "Aviator projection worker stopped" in caplog.text
    assert "projection database unavailable" in caplog.text
    assert redis.values[aviator_redis.PROJECTION_HEALTH_KEY] == "down"
    assert redis.values[aviator_redis.PROJECTION_METRICS_KEY]["projection_status"] == "down"
