"""L1 regression tests using the actual scheduler, HTTP routes and outbox relay."""
import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
import time
import pytest

from pydantic import SecretStr
from sqlalchemy import event, select
import yaml

from conftest import TestSessionLocal, test_engine
from app.config import settings
from app.models.lottery import LotteryBet, LotteryPeriod
from app.models.outbox import OutboxEvent
from app.models.user import User
from app.models.wallet import Wallet, WalletLedger
from app.schemas.lottery import LotteryBetRequest
from app.services.lottery_service import LIVE_GAME_TYPES, LotteryService
from app.services import lottery_snapshot
from app.core.websocket_manager import ws_manager
from app.services.wallet_ledger_service import WalletLedgerService
from app.workers import lottery_worker, outbox_relay
from app.workers.leadership import (LOTTERY_LEASE_TTL_SECONDS,
    StaleLeadershipEpochError, acquire_lottery_lease, advance_durable_epoch,
    release_lottery_lease, renew_lottery_lease)


ROOT = Path(__file__).resolve().parents[1]


def test_deployment_selects_only_continuous_worker_and_public_result_relay():
    blueprint = yaml.safe_load((ROOT / "render.yaml").read_text(encoding="utf-8"))
    services = {s["name"]: s for s in blueprint["services"]}
    groups = {g["name"]: g["envVars"] for g in blueprint["envVarGroups"]}

    def environment(service):
        values = {}
        for entry in service["envVars"]:
            for var in groups[entry["fromGroup"]] if "fromGroup" in entry else [entry]:
                if "value" in var:
                    values[var["key"]] = var["value"]
        return values

    worker = services["sat-lottery-worker"]
    assert worker["type"] == "worker" and worker["dockerCommand"].endswith("app.workers.lottery_worker")
    assert worker["numInstances"] >= 2
    worker_env = environment(worker)
    assert worker_env["DB_POOL_SIZE"] == "1" and worker_env["DB_MAX_OVERFLOW"] == "0"
    for service in (services["sat-api"], worker):
        env = environment(service)
        assert env["LOTTERY_TICK_OWNER"] == "worker"
        assert env["ENABLE_BACKGROUND_CLOCK"] == "false"
        assert env["OUTBOX_LOTTERY_SETTLEMENT_ENABLED"] == "true"
        assert env["EPOCH_ENFORCEMENT_ENABLED"] == "true"
    assert environment(services["sat-lottery-tick-cron"])["LOTTERY_RENDER_CRON_ENABLED"] == "false"
    relay = services["sat-outbox-relay"]
    assert relay["type"] == "worker" and relay["dockerCommand"].endswith("app.workers.outbox_relay")
    vercel = json.loads((ROOT / "frontend/vercel.json").read_text(encoding="utf-8"))
    assert not any("lottery/cron/tick" in job["path"] for job in vercel.get("crons", []))


def test_two_api_reads_share_the_redis_period_snapshot(client, monkeypatch):
    game_type = "wingo_1min"
    _, _, _, issue_number = LotteryService._period_window(game_type)
    payload = {
        "id": 41, "gameType": game_type, "issueNumber": issue_number,
        "remainingSeconds": 45, "totalSeconds": 60, "status": "OPEN",
        "serverTime": int(time.time() * 1000),
        "periodEnd": int(time.time() * 1000) + 45_000,
        "seedCommitment": "a" * 64, "lastResult": None, "markets": [],
    }

    class SharedRedis:
        async def get(self, key):
            assert key == lottery_snapshot.snapshot_key(game_type)
            return json.dumps(payload)

    monkeypatch.setattr(ws_manager, "_redis", SharedRedis())
    first = client.get(f"/api/v1/lottery/current-period?gameType={game_type}")
    second = client.get(f"/api/v1/lottery/current-period?gameType={game_type}")
    assert first.status_code == second.status_code == 200
    first_data, second_data = first.json()["data"], second.json()["data"]
    assert (first_data["issueNumber"], first_data["status"], first_data["seedCommitment"]) == (
        second_data["issueNumber"], second_data["status"], second_data["seedCommitment"])
    assert first_data["issueNumber"] == issue_number
    assert first_data["remainingSeconds"] <= 45


def test_expired_lottery_leader_epoch_cannot_settle_period(db_session, monkeypatch):
    monkeypatch.setattr(settings, "EPOCH_ENFORCEMENT_ENABLED", True)
    period = LotteryService._new_period(db_session, "wingo_1min",
        int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp()))
    period.end_time = datetime.utcnow() - timedelta(seconds=1)
    db_session.commit()
    old = advance_durable_epoch(test_engine, "lottery", "former-leader")
    advance_durable_epoch(test_engine, "lottery", "replacement-leader")
    with pytest.raises(StaleLeadershipEpochError):
        LotteryService._settle_period(db_session, period, leadership=old)
    db_session.rollback()
    db_session.expire_all()
    assert db_session.get(LotteryPeriod, period.id).status == "OPEN"


def test_only_one_redis_lottery_engine_renews_and_releases_its_own_lease():
    class SharedRedis:
        def __init__(self):
            self.owner = None
            self.ttl = None
        async def set(self, _key, token, *, nx, ex):
            if nx and self.owner is not None:
                return False
            self.owner, self.ttl = token, ex
            return True
        async def eval(self, script, _key_count, _key, token, *args):
            if self.owner != token:
                return 0
            if "EXPIRE" in script:
                self.ttl = int(args[0])
                return 1
            self.owner, self.ttl = None, None
            return 1

    async def exercise():
        shared = SharedRedis()
        assert await acquire_lottery_lease(shared, "engine-a")
        assert shared.ttl == LOTTERY_LEASE_TTL_SECONDS
        assert not await acquire_lottery_lease(shared, "engine-b")
        assert not await renew_lottery_lease(shared, "engine-b")
        assert await renew_lottery_lease(shared, "engine-a")
        assert not await release_lottery_lease(shared, "engine-b")
        assert shared.owner == "engine-a"
        assert await release_lottery_lease(shared, "engine-a")
        assert await acquire_lottery_lease(shared, "engine-b")

    asyncio.run(exercise())


def test_http_reads_never_settle_create_repair_or_lock(db_session, client):
    now = datetime.now(timezone.utc)
    for hours in (2, 3):
        period = LotteryService._new_period(db_session, "wingo_1min", int((now - timedelta(hours=hours)).timestamp()))
        period.status, period.result_color, period.result_size = "SETTLED", "red", "big"
        db_session.commit()
    expired = LotteryService._new_period(db_session, "wingo_1min", int((now - timedelta(hours=1)).timestamp()))
    unseeded = LotteryService._new_period(db_session, "k3_1min")
    unseeded.server_seed = unseeded.seed_commitment = None
    db_session.commit()
    statements = []

    def record(conn, cursor, statement, params, context, many):
        statements.append(statement.strip().upper())

    event.listen(test_engine, "before_cursor_execute", record)
    try:
        missing = client.get("/api/v1/lottery/current-period?gameType=wingo_1min")
        client.get("/api/v1/lottery/current-period?gameType=k3_1min")
        for path in ("history", "trend", "changlong"):
            assert client.get(f"/api/v1/lottery/{path}").json()["status"] == 200
    finally:
        event.remove(test_engine, "before_cursor_execute", record)
    assert statements and all(s.startswith("SELECT") and "FOR UPDATE" not in s for s in statements)
    assert missing.status_code == 503 and missing.headers["retry-after"] == "1"
    db_session.expire_all()
    assert expired.status == "OPEN" and unseeded.server_seed is None
    assert db_session.query(LotteryPeriod).count() == 4
    assert db_session.query(OutboxEvent).count() == 0


def test_http_cannot_impersonate_continuous_worker(db_session, client, monkeypatch):
    monkeypatch.setattr(settings, "LOTTERY_TICK_OWNER", "worker")
    monkeypatch.setattr(settings, "LOTTERY_CRON_SECRET", SecretStr("local-lottery-test"))
    headers = {"X-Cron-Secret": "local-lottery-test", "X-Scheduler-Owner": "worker"}
    url = "/api/v1/lottery/cron/tick"
    assert client.get(url, headers=headers).status_code == 405
    assert client.post(url, headers=headers).json()["data"]["status"] == "owner_mismatch"
    assert db_session.query(LotteryPeriod).count() == 0


def test_worker_settles_and_relay_publishes_after_commit_without_http(db_session, monkeypatch, caplog):
    monkeypatch.setattr(settings, "LOTTERY_TICK_OWNER", "worker")
    monkeypatch.setattr(settings, "OUTBOX_LOTTERY_SETTLEMENT_ENABLED", True)
    monkeypatch.setattr(settings, "EPOCH_ENFORCEMENT_ENABLED", True)
    caplog.set_level(logging.INFO, logger="app.services.lottery_service")
    caplog.set_level(logging.INFO, logger="outbox_relay")
    old = int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp())
    expired = [LotteryService._new_period(db_session, game, old)
               for game in ("wingo_1min", "k3_1min", "5d_1min")]
    period = expired[0]
    period.end_time = datetime.utcnow() + timedelta(minutes=1)
    user = User(nickname="Local lottery test", role="PLAYER", status="ACTIVE")
    db_session.add(user)
    db_session.flush()
    wallet = Wallet(user_id=user.id)
    db_session.add(wallet)
    db_session.flush()
    WalletLedgerService.credit(db_session, wallet.id, "cash_balance", "100", "OPENING_BALANCE", "opening")
    db_session.commit()
    winning_number = LotteryService._draw_result(period)["number"]
    placed = LotteryService.place_bet(db_session, user.id, LotteryBetRequest(
        gameType=period.game_type, issueNumber=period.issue_number,
        betType="NUMBER", betSelect=str(winning_number), amount="10.00"), "worker-winning-bet")
    period.end_time = datetime.utcnow() - timedelta(seconds=1)
    db_session.commit()
    stop = asyncio.Event()
    direct = AsyncMock()
    monkeypatch.setattr(lottery_worker, "ws_manager", direct)
    monkeypatch.setattr(lottery_worker, "install_shutdown_handlers", lambda: stop)
    monkeypatch.setattr(lottery_worker, "heartbeat", AsyncMock())
    monkeypatch.setattr(lottery_worker, "publish", lambda *_: None)

    async def stop_after_tick(stopping, seconds):
        stopping.set()

    monkeypatch.setattr(lottery_worker, "sleep_or_stop", stop_after_tick)
    asyncio.run(lottery_worker.run())
    db_session.expire_all()
    assert all(p.status == "SETTLED" for p in expired)
    assert set(db_session.scalars(select(LotteryPeriod.game_type).where(
        LotteryPeriod.status != "SETTLED"))) == set(LIVE_GAME_TYPES)
    assert db_session.get(LotteryBet, placed.betId).status == "WON"
    assert db_session.query(WalletLedger).filter_by(wallet_id=wallet.id, entry_type="BET_PAYOUT").count() == 1
    assert all(call.args[0]["code"] != "LOTTERY_RESULT" for call in direct.broadcast_json.await_args_list)
    direct.send_personal_json.assert_awaited_once()
    direct.push_balance_update.assert_awaited_once()
    assert db_session.query(OutboxEvent).filter_by(status="pending").count() == 3
    published = []

    def publish(channel, payload):
        assert channel == outbox_relay.REDIS_CHANNEL
        envelope = json.loads(payload)
        assert envelope["userId"] is None
        message = envelope["message"]
        assert message["code"] == "LOTTERY_RESULT"
        data = message["data"]
        assert "walletUpdates" not in data and "betUpdates" not in data
        with TestSessionLocal() as observer:
            row = observer.get(OutboxEvent, message["eventId"])
            assert observer.get(LotteryPeriod, int(row.aggregate_id)).status == "SETTLED"
        published.append((data["gameType"], data["issueNumber"]))

    sink = SimpleNamespace(publish=publish)
    for _ in expired:
        assert outbox_relay.publish_one(TestSessionLocal, sink) == "sent"
    assert outbox_relay.publish_one(TestSessionLocal, sink) == "idle"
    assert sorted(published) == sorted((p.game_type, p.issue_number) for p in expired)
    for game, issue in published:
        logs = [r.message for r in caplog.records if "lottery.timing" in r.message
                and f"game_type={game} " in r.message and f"issue_number={issue} " in r.message]
        assert [line.split("step=")[1].split()[0] for line in logs] == [
            "expiry", "settlement_start", "commit", "publish"]
        assert all("at_ms=" in line for line in logs)
