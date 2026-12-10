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


def test_first_round_is_betting_and_public_event_hides_crash_point():
    redis = RedisRoundFake()
    delay = run_immediate(aviator_engine._process_phase(redis))
    snapshot = redis.hashes[aviator_redis.ROUND_KEY]
    assert delay == aviator_engine.BETTING_SECONDS
    assert snapshot["state"] == "BETTING"
    assert 1.0 <= float(snapshot["crash_point"]) <= 50.0
    assert "crash_point" not in redis.events[0]
    assert '"t":"betting"' in redis.events[0]
