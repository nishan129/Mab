import time

import pytest
from pydantic import SecretStr

from app.services import runtime_cache


@pytest.fixture
def reset_runtime_cache(monkeypatch):
    monkeypatch.setattr(runtime_cache.settings, "REDIS_URL", SecretStr("redis://cache.test:6379"))
    runtime_cache._redis = None
    runtime_cache._redis_retry_after = 0.0
    runtime_cache._redis_failure_logged = False
    runtime_cache._memory.clear()
    yield
    runtime_cache._redis = None
    runtime_cache._redis_retry_after = 0.0
    runtime_cache._redis_failure_logged = False
    runtime_cache._memory.clear()


def test_initial_redis_timeout_falls_back_and_retries_after_cooldown(monkeypatch, reset_runtime_cache, caplog):
    import redis

    clients = []

    class Client:
        def __init__(self, fail):
            self.fail = fail

        def ping(self):
            if self.fail:
                raise TimeoutError("cache connection timed out")

        def close(self):
            pass

    def from_url(*_args, **_kwargs):
        client = Client(fail=not clients)
        clients.append(client)
        return client

    monkeypatch.setattr(redis.Redis, "from_url", from_url)

    assert runtime_cache._client() is None
    assert runtime_cache._client() is None
    assert len(clients) == 1
    assert "Traceback" not in caplog.text

    runtime_cache._redis_retry_after = 0.0
    assert runtime_cache._client() is clients[1]
    assert len(clients) == 2


def test_redis_read_timeout_falls_back_to_local_entry_and_marks_client_unavailable(
        monkeypatch, reset_runtime_cache):
    import redis

    class Client:
        def ping(self):
            return True

        def get(self, _key):
            raise TimeoutError("cache read timed out")

        def close(self):
            pass

    client = Client()
    monkeypatch.setattr(redis.Redis, "from_url", lambda *_args, **_kwargs: client)
    runtime_cache._memory["test:key"] = (time.monotonic() + 60, '{"cached":true}')

    assert runtime_cache.get_json("test:key") == {"cached": True}
    assert runtime_cache._redis is None
    assert runtime_cache._redis_retry_after > time.monotonic()
