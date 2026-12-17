from app.services import aviator_redis as ar


class RedisScriptFake:
    def __init__(self):
        self.loaded = []
        self.calls = []

    async def script_load(self, source):
        self.loaded.append(source)
        return f"sha-{len(self.loaded)}"

    async def evalsha(self, sha, numkeys, *args):
        self.calls.append((sha, numkeys, args))
        return '{"ok":true,"balance_minor":9900}'


def run_immediate(coroutine):
    """Drive these immediate fake I/O coroutines without a platform event loop."""
    try:
        coroutine.send(None)
    except StopIteration as done:
        return done.value
    raise AssertionError("Fake Redis unexpectedly performed pending async I/O")


def test_preloads_aviator_scripts_for_evalsha():
    redis = RedisScriptFake()
    loaded = run_immediate(ar.preload_scripts(redis))
    assert set(loaded) == {"place_bet", "cashout", "cancel_bet", "promote_bets", "crash_round",
        "acquire_leader", "open_round", "reconcile_leader_epoch", "claim_missing_registration"}
    assert len(redis.loaded) == len(ar.ACTION_SCRIPTS)
    assert all("redis.call" in script for script in redis.loaded)


def test_bet_cancel_and_cashout_each_use_one_atomic_evalsha():
    redis = RedisScriptFake()
    run_immediate(ar.preload_scripts(redis))
    run_immediate(ar.place_bet(redis, user_id=4, panel=1, amount_minor=1250,
        request_key="request-bet"))
    run_immediate(ar.cancel_bet(redis, user_id=4, panel=1, round_id=5, request_key="request-cancel"))
    run_immediate(ar.cashout(redis, user_id=4, panel=1, round_id=5,
        request_key="request-cash", growth_rate=0.1))
    assert len(redis.calls) == 3
    assert [call[1] for call in redis.calls] == [6, 6, 6]
    assert [call[0] for call in redis.calls] == [
        ar.script_sha("place_bet"), ar.script_sha("cancel_bet"), ar.script_sha("cashout")]
    assert all(call[2][0] == ar.ROUND_KEY for call in redis.calls)


def test_action_keys_and_fingerprints_are_scoped_without_extra_evalsha_calls():
    redis = RedisScriptFake()
    run_immediate(ar.preload_scripts(redis))
    run_immediate(ar.place_bet(redis, user_id=4, panel=1, amount_minor=1250,
        request_key="stable-action-uuid", idempotency_enabled=True))
    assert len(redis.calls) == 1
    _, numkeys, args = redis.calls[0]
    assert numkeys == 6
    assert args[2] == "aviator:action:4:bet:stable-action-uuid"
    assert args[-5] == 1
    assert len(args[-4]) == 64
    assert args[-3] == ar.ACTION_IDEMPOTENCY_TTL_SECONDS


def test_hot_keys_and_pubsub_are_aviator_namespaced():
    assert ar.wallet_key(19) == "aviator:wallet:19"
    assert ar.bets_key(21) == "aviator:bets:21"
    assert ar.ROUND_KEY == "aviator:round:current"
    assert ar.EVENTS_CHANNEL == "aviator:events"
    assert ar.LEADER_KEY == "aviator:leader"
