from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import settings
from app.core.security import create_access_token
from app.models.betting import Bet
from app.models.game import Game
from app.models.road_crossing import RoadAction, RoadRound, RoadRuleset
from app.models.user import User
from app.models.wallet import Wallet, WalletHold, WalletLedger
from app.services.road_crossing_rules import MULTIPLIERS_BPS, PROBABILITY_SCALE, SURVIVAL_THRESHOLDS
from app.services.road_crossing_rng import create_commitment, decrypt_seed, lane_result, verify_receipt

ROOT = "/api/v1/road-crossing"


def _headers(user_id: int, role: str = "PLAYER") -> dict:
    return {"Authorization": f"Bearer {create_access_token(user_id, role=role)}"}


@pytest.fixture
def road_ready(monkeypatch):
    monkeypatch.setattr(settings, "ROAD_CROSSING_FREE_PLAY_ENABLED", False)
    monkeypatch.setattr(settings, "ROAD_CROSSING_WAGERING_ENABLED", True)
    monkeypatch.setattr(settings, "OUTBOX_ROAD_CROSSING_ENABLED", True)


@pytest.fixture
def road_player(db_session):
    user = User(mobile=f"road{uuid4().hex[:14]}", nickname="Road test", role="PLAYER",
        status="ACTIVE", age_verified=True, state="Maharashtra")
    db_session.add(user)
    db_session.flush()
    db_session.add(Wallet(user_id=user.id, cash_balance=Decimal("1000.00")))
    db_session.commit()
    return user.id


def _activate(client: TestClient, db_session) -> None:
    first = User(mobile=f"roadadmin{uuid4().hex[:10]}", role="ADMIN", status="ACTIVE", age_verified=True)
    second = User(mobile=f"roadadmin{uuid4().hex[:10]}", role="ADMIN", status="ACTIVE", age_verified=True)
    db_session.add_all([first, second])
    db_session.commit()
    root = ROOT + "/admin/rulesets/road-crossing-easy-v1"
    submitted = client.post(root + "/submit", headers=_headers(first.id, "ADMIN"), json={"reason": "Initial test approval review"})
    assert submitted.json()["status"] == 200
    approved = client.post(root + "/approve", headers=_headers(second.id, "ADMIN"), json={"reason": "Independent test approval"})
    assert approved.json()["status"] == 200


def _create_round(client, player_id: int) -> tuple[dict, dict]:
    headers = _headers(player_id)
    response = client.post(ROOT + "/commitments", headers={**headers, "Idempotency-Key": uuid4().hex},
        json={"difficulty": "easy"})
    assert response.json()["status"] == 200, response.text
    return headers, response.json()["data"]


def _play(client, headers: dict, commitment: dict, *, key: str | None = None, stake: int = 10_000):
    return client.post(f"{ROOT}/rounds/{commitment['roundId']}/play",
        headers={**headers, "Idempotency-Key": key or uuid4().hex}, json={
            "expected_version": 0, "rules_hash": commitment["rulesHash"], "stake_minor": stake,
            "client_seed": "road-crossing-test-seed-1234"})


def test_inactive_draft_and_reproducible_rng(db_session, monkeypatch):
    from app.services import road_crossing_service
    from app.services.road_crossing_rng import create_result_receipt

    rules = db_session.get(RoadRuleset, "road-crossing-easy-v1")
    assert rules is not None and rules.status == "DRAFT"
    assert len(MULTIPLIERS_BPS) == 30
    assert all(left > right for left, right in zip(SURVIVAL_THRESHOLDS, SURVIVAL_THRESHOLDS[1:]))
    assert 0 < SURVIVAL_THRESHOLDS[-1] < SURVIVAL_THRESHOLDS[0] < PROBABILITY_SCALE
    round_id, nonce = str(uuid4()), str(uuid4())
    commitment, receipt, encrypted, iv = create_commitment(round_id, rules.rules_hash, nonce)
    from types import SimpleNamespace
    row = SimpleNamespace(id=round_id, nonce=nonce, ruleset_id=rules.id, ruleset=rules,
        commitment_hash=commitment, commitment_receipt=receipt, encrypted_server_seed=encrypted,
        server_seed_iv=iv, client_seed="road-crossing-test-seed-1234", stake_minor=10000)
    seed = decrypt_seed(row)
    assert len(seed) == 32
    assert verify_receipt(receipt)["commitment"] == commitment
    safe1 = lane_result(seed, round_id, nonce, row.client_seed, rules.rules_hash, 1,
        PROBABILITY_SCALE, SURVIVAL_THRESHOLDS[0], PROBABILITY_SCALE)
    safe2 = lane_result(seed, round_id, nonce, row.client_seed, rules.rules_hash, 1,
        PROBABILITY_SCALE, SURVIVAL_THRESHOLDS[0], PROBABILITY_SCALE)
    assert safe1 == safe2
    assert len(safe1[1]) == 64


def test_full_cashout_flow_atomic_wallet_receipt_and_replay(client, db_session, road_ready, road_player, monkeypatch):
    from app.services import road_crossing_service as service

    _activate(client, db_session)
    monkeypatch.setattr(service, "lane_result", lambda *args: (True, "a" * 64))
    headers, commitment = _create_round(client, road_player)
    play_key = uuid4().hex
    started = _play(client, headers, commitment, key=play_key)
    assert started.json()["status"] == 200, started.text
    active = started.json()["data"]
    assert active["availableCashMinor"] == 90000
    assert active["status"] == "ACTIVE" and active["lastSafeLane"] == 0
    assert active["multipliersBps"] == list(MULTIPLIERS_BPS)
    assert started.headers["cache-control"] == "no-store"

    step_key = uuid4().hex
    stepped = client.post(f"{ROOT}/rounds/{commitment['roundId']}/advance",
        headers={**headers, "Idempotency-Key": step_key}, json={"expected_version": active["version"]})
    assert stepped.json()["status"] == 200, stepped.text
    safe = stepped.json()["data"]
    assert safe["lastSafeLane"] == 1 and safe["cashoutMinor"] == 10100
    replay = client.post(f"{ROOT}/rounds/{commitment['roundId']}/advance",
        headers={**headers, "Idempotency-Key": step_key}, json={"expected_version": active["version"]})
    assert replay.json()["data"] == safe

    cashout_key = uuid4().hex
    paid = client.post(f"{ROOT}/rounds/{commitment['roundId']}/cashout",
        headers={**headers, "Idempotency-Key": cashout_key}, json={"expected_version": safe["version"]})
    assert paid.json()["status"] == 200, paid.text
    result = paid.json()["data"]
    assert result["status"] == "CASHED_OUT" and result["grossPaidMinor"] == 10100
    assert result["netMinor"] == 100 and result["availableCashMinor"] == 100100

    wallet = db_session.scalar(select(Wallet).where(Wallet.user_id == road_player))
    bet = db_session.scalar(select(Bet).where(Bet.game_id == "road_crossing", Bet.user_id == road_player))
    hold = db_session.scalar(select(WalletHold).where(WalletHold.reference_id == commitment["roundId"]))
    assert wallet.cash_balance == Decimal("1001.00") and wallet.frozen_game == Decimal("0.00")
    assert bet.status == "SETTLED" and bet.actual_profit_loss == Decimal("1.00")
    assert hold.status == "SETTLED"
    assert len(db_session.scalars(select(WalletLedger).where(WalletLedger.reference_id == commitment["roundId"])).all()) == 4
    proof = client.get(f"{ROOT}/rounds/{commitment['roundId']}/proof", headers=headers).json()["data"]
    assert proof["outcome"] == "CASHED_OUT" and proof["round_id"] == commitment["roundId"]
    assert verify_receipt(proof)["gross_paid_minor"] == 10100
    history = client.get(ROOT + "/history", headers=headers).json()["data"]["items"]
    assert len(history) == 1 and history[0]["status"] == "CASHED_OUT"


def test_collision_settles_once_and_cannot_replay_as_cashout(client, db_session, road_ready, road_player, monkeypatch):
    from app.services import road_crossing_service as service

    _activate(client, db_session)
    monkeypatch.setattr(service, "lane_result", lambda *args: (False, "b" * 64))
    headers, commitment = _create_round(client, road_player)
    started = _play(client, headers, commitment).json()["data"]
    response = client.post(f"{ROOT}/rounds/{commitment['roundId']}/advance",
        headers={**headers, "Idempotency-Key": uuid4().hex}, json={"expected_version": started["version"]})
    assert response.json()["status"] == 200, response.text
    lost = response.json()["data"]
    assert lost["status"] == "LOST" and lost["reason"] == "COLLISION"
    assert lost["grossPaidMinor"] == 0 and lost["netMinor"] == -10000
    wallet = db_session.scalar(select(Wallet).where(Wallet.user_id == road_player))
    assert wallet.cash_balance == Decimal("900.00") and wallet.frozen_game == Decimal("0.00")
    bet = db_session.scalar(select(Bet).where(Bet.user_id == road_player, Bet.game_id == "road_crossing"))
    assert bet.status == "SETTLED" and bet.actual_profit_loss == Decimal("-100.00")
    proof = client.get(f"{ROOT}/rounds/{commitment['roundId']}/proof", headers=headers).json()["data"]
    assert verify_receipt(proof)["outcome"] == "LOST"
    # A different browser can submit an obsolete Advance after a terminal event.
    late = client.post(f"{ROOT}/rounds/{commitment['roundId']}/advance",
        headers={**headers, "Idempotency-Key": uuid4().hex}, json={"expected_version": started["version"]})
    assert late.json()["status"] == 200
    assert late.json()["data"]["version"] == lost["version"]
    assert late.json()["data"]["status"] == "LOST"


def test_unplayed_return_and_insufficient_funds(client, db_session, road_ready, road_player):
    _activate(client, db_session)
    headers, commitment = _create_round(client, road_player)
    started = _play(client, headers, commitment, stake=10_000).json()["data"]
    returned = client.post(f"{ROOT}/rounds/{commitment['roundId']}/return",
        headers={**headers, "Idempotency-Key": uuid4().hex}, json={"expected_version": started["version"]})
    assert returned.json()["status"] == 200, returned.text
    result = returned.json()["data"]
    assert result["status"] == "REFUNDED" and result["refundMinor"] == 10000
    wallet = db_session.scalar(select(Wallet).where(Wallet.user_id == road_player))
    assert wallet.cash_balance == Decimal("1000.00") and wallet.frozen_game == Decimal("0.00")
    poor = User(mobile=f"road{uuid4().hex[:14]}", role="PLAYER", status="ACTIVE", age_verified=True, state="Maharashtra")
    db_session.add(poor)
    db_session.flush()
    db_session.add(Wallet(user_id=poor.id, cash_balance=Decimal("5.00")))
    db_session.commit()
    poor_headers, poor_commitment = _create_round(client, poor.id)
    rejected = _play(client, poor_headers, poor_commitment, stake=1000)
    assert rejected.json()["status"] == 400
    assert db_session.scalar(select(Bet).where(Bet.user_id == poor.id, Bet.game_id == "road_crossing")) is None
    assert db_session.scalar(select(WalletHold).where(WalletHold.user_id == poor.id)) is None


def test_owner_and_version_checks(client, db_session, road_ready, road_player):
    _activate(client, db_session)
    headers, commitment = _create_round(client, road_player)
    other = User(mobile=f"road{uuid4().hex[:14]}", role="PLAYER", status="ACTIVE", age_verified=True, state="Maharashtra")
    db_session.add(other)
    db_session.commit()
    foreign = client.get(f"{ROOT}/rounds/{commitment['roundId']}", headers=_headers(other.id))
    assert foreign.json()["status"] == 404
    accepted = _play(client, headers, commitment)
    assert accepted.json()["status"] == 200
    duplicate = _play(client, headers, commitment)
    assert duplicate.json()["status"] == 409
    stale = client.post(f"{ROOT}/rounds/{commitment['roundId']}/play",
        headers={**headers, "Idempotency-Key": uuid4().hex}, json={"expected_version": 1,
        "rules_hash": commitment["rulesHash"], "stake_minor": 10000, "client_seed": "road-crossing-test-seed-1234"})
    assert stale.json()["status"] == 409


def test_modes_share_one_round_and_one_wallet(client, db_session, monkeypatch, road_ready, road_player):
    monkeypatch.setattr(settings, "ROAD_CROSSING_FREE_PLAY_ENABLED", True)
    _activate(client, db_session)
    headers = _headers(road_player)

    def read(endpoint, mode):
        return client.get(f"{ROOT}/{endpoint}?mode={mode}", headers=headers).json()["data"]

    assert read("config", "FREE_PLAY")["wageringEnabled"] is False
    pay = read("config", "PAY")
    assert pay["wageringEnabled"] and pay["freePlayEnabled"]
    assert pay["rulesets"][0]["quick_stakes_minor"] == [1000, 5000, 10000, 50000]
    _, commitment = _create_round(client, road_player)
    key = uuid4().hex
    with ThreadPoolExecutor(max_workers=2) as executor:
        requests = [executor.submit(_play, client, headers, commitment, key=key) for _ in range(2)]
        first, retry = [request.result().json() for request in requests]
    assert first["status"] == 200 and first == retry
    assert _play(client, headers, commitment, key=key, stake=1000).status_code == 409
    assert _play(client, headers, commitment).json()["status"] == 409
    assert len(db_session.scalars(select(WalletHold).where(WalletHold.user_id == road_player)).all()) == 1
    assert len(db_session.scalars(select(Bet).where(Bet.user_id == road_player)).all()) == 1
    assert read("state", "PAY")["cashBalanceMinor"] == 90000
    free = read("state", "FREE_PLAY")
    assert free["activeMode"] == "PAY" and not free["freePlayEnabled"]
    assert free["cashBalanceMinor"] is None and free["activeRound"] is None
    assert read("history", "FREE_PLAY")["items"] == []
    assert client.post(ROOT + "/free/commitments", headers={**headers, "Idempotency-Key": uuid4().hex},
                       json={"difficulty": "free"}).json()["status"] == 409

    # Pausing new stakes must leave the existing refund available.
    monkeypatch.setattr(settings, "ROAD_CROSSING_WAGERING_ENABLED", False)
    path = f"{ROOT}/rounds/{commitment['roundId']}"
    body = {"expected_version": first["data"]["version"]}
    assert client.post(path + "/advance", headers={**headers, "Idempotency-Key": uuid4().hex},
                       json=body).json()["status"] == 503
    returned = client.post(path + "/return", headers={**headers, "Idempotency-Key": uuid4().hex}, json=body)
    assert returned.json()["data"]["availableCashMinor"] == 100000
    assert read("history", "PAY")["items"][0]["status"] == "REFUNDED"
    assert read("state", "FREE_PLAY")["freePlayEnabled"]
    monkeypatch.setattr(settings, "ROAD_CROSSING_WAGERING_ENABLED", True)
    free_round = client.post(ROOT + "/free/commitments", headers={**headers, "Idempotency-Key": uuid4().hex},
                             json={"difficulty": "free"}).json()["data"]
    blocked = read("state", "PAY")
    assert blocked["activeMode"] == "FREE_PLAY" and not blocked["wageringEnabled"]
    assert blocked["activeRound"] is None and blocked["cashBalanceMinor"] == 100000
    assert client.post(ROOT + "/commitments", headers={**headers, "Idempotency-Key": uuid4().hex},
                       json={"difficulty": "easy"}).json()["status"] == 409
    assert read("state", "FREE_PLAY")["activeRound"]["roundId"] == free_round["roundId"]


@pytest.mark.parametrize("environment", ["production", "staging", "development"])
def test_paid_mode_uses_operator_flag_and_approved_ruleset_in_each_environment(
    client, db_session, monkeypatch, road_ready, road_player, environment
):
    monkeypatch.setattr(settings, "ROAD_CROSSING_FREE_PLAY_ENABLED", True)
    _activate(client, db_session)
    monkeypatch.setattr(settings, "ENVIRONMENT", environment)
    monkeypatch.setattr(settings, "ROAD_CROSSING_WAGERING_ENABLED", False)
    headers = _headers(road_player)
    for endpoint in ("config", "state"):
        result = client.get(f"{ROOT}/{endpoint}?mode=PAY", headers=headers).json()["data"]
        assert result["mode"] == "PAY" and not result["wageringEnabled"]
    assert client.post(ROOT + "/commitments?mode=PAY", headers={**headers, "Idempotency-Key": uuid4().hex},
                       json={"difficulty": "easy"}).json()["status"] == 503
    assert db_session.scalar(select(Wallet).where(Wallet.user_id == road_player)).cash_balance == Decimal("1000")
    for model in (WalletHold, WalletLedger, Bet):
        assert db_session.scalar(select(model).where(model.user_id == road_player)) is None

    monkeypatch.setattr(settings, "ROAD_CROSSING_WAGERING_ENABLED", True)
    headers = _headers(road_player)
    for endpoint in ("config", "state"):
        result = client.get(f"{ROOT}/{endpoint}?mode=PAY", headers=headers).json()["data"]
        assert result["mode"] == "PAY" and result["wageringEnabled"]
    headers, commitment = _create_round(client, road_player)
    started = _play(client, headers, commitment)
    assert started.json()["status"] == 200, started.text
    db_session.expire_all()
    assert db_session.scalar(select(Wallet).where(Wallet.user_id == road_player)).cash_balance == Decimal("900")
    assert db_session.scalar(select(WalletHold).where(WalletHold.user_id == road_player)) is not None
    assert db_session.scalar(select(Bet).where(Bet.user_id == road_player)) is not None


def test_paid_mode_does_not_require_account_location(client, db_session, road_ready, road_player):
    _activate(client, db_session)
    user = db_session.get(User, road_player)
    user.state = None
    db_session.commit()
    headers = _headers(road_player)
    for endpoint in ("config", "state"):
        view = client.get(f"{ROOT}/{endpoint}?mode=PAY", headers=headers).json()["data"]
        assert view["wageringEnabled"]
    headers, commitment = _create_round(client, road_player)
    started = _play(client, headers, commitment)
    assert started.json()["status"] == 200, started.text
    db_session.expire_all()
    assert db_session.scalar(select(Wallet).where(Wallet.user_id == road_player)).cash_balance == Decimal("900")
    assert db_session.scalar(select(WalletHold).where(WalletHold.user_id == road_player)) is not None


@pytest.mark.parametrize("cash,bonus,stake", [
    (11140, 11000, 10000), (8100, 0, 8000), (525, 7575, 1000), (0, 8100, 8000), (4050, 4050, 8000),
])
def test_pay_wallet_total_matches_account_and_refunds_sources(client, db_session, road_ready, road_player,
                                                            cash, bonus, stake):
    _activate(client, db_session)
    wallet = db_session.scalar(select(Wallet).where(Wallet.user_id == road_player))
    wallet.cash_balance = Decimal(cash) / 100
    wallet.bonus_balance = Decimal(bonus) / 100
    db_session.commit()
    headers, commitment = _create_round(client, road_player)

    def check_balances(cash_minor, bonus_minor, held):
        state = client.get(ROOT + "/state?mode=PAY", headers=headers).json()["data"]
        main = client.post("/api/account/info", headers=headers, json={}).json()["data"]["info"]
        assert state["cashBalanceMinor"] == cash_minor == round(main["cash"] * 100)
        assert state["walletBalanceMinor"] == cash_minor + bonus_minor == round(main["balance"] * 100)
        assert round(main["bonus"] * 100) == bonus_minor
        db_session.refresh(wallet)
        assert wallet.frozen_game * 100 == held

    check_balances(cash, bonus, 0)
    too_much = ((cash + bonus) // 1000 + 1) * 1000
    assert _play(client, headers, commitment, stake=too_much).json()["messageCode"] == "ROAD_INSUFFICIENT_FUNDS"
    check_balances(cash, bonus, 0)
    key = uuid4().hex
    started = _play(client, headers, commitment, key=key, stake=stake).json()["data"]
    assert _play(client, headers, commitment, key=key, stake=stake).json()["data"] == started
    assert started["availableCashMinor"] == max(0, cash - stake)
    assert started["walletBalanceMinor"] == cash + bonus - stake
    check_balances(max(0, cash - stake), bonus - max(0, stake - cash), stake)
    returned = client.post(f"{ROOT}/rounds/{commitment['roundId']}/return",
        headers={**headers, "Idempotency-Key": uuid4().hex}, json={"expected_version": started["version"]}).json()["data"]
    assert returned["availableCashMinor"] == cash and returned["walletBalanceMinor"] == cash + bonus
    check_balances(cash, bonus, 0)


def test_return_refreshes_wallet_after_external_credit(client, db_session, road_ready, road_player):
    from sqlalchemy.orm import Session
    from app.services.road_crossing_service import return_stake
    from app.services.wallet_ledger_service import WalletLedgerService

    _activate(client, db_session)
    headers, commitment = _create_round(client, road_player)
    started = _play(client, headers, commitment).json()["data"]
    db_session.expire_all()
    cached_wallet = db_session.scalar(select(Wallet).where(Wallet.user_id == road_player))
    assert cached_wallet.cash_balance == Decimal("900")
    with Session(db_session.get_bind()) as other:
        wallet = WalletLedgerService.lock_for_user(other, road_player)
        WalletLedgerService.credit(other, wallet.id, "cash_balance", Decimal("25"), "DEPOSIT", uuid4().hex)
        other.commit()
    assert cached_wallet.cash_balance == Decimal("900")
    returned = return_stake(db_session, user_id=road_player, round_id=commitment["roundId"],
        expected_version=started["version"])
    db_session.commit()
    assert returned["availableCashMinor"] == 102500
    assert db_session.scalar(select(Wallet).where(Wallet.user_id == road_player)).cash_balance == Decimal("1025")


def test_paid_rules_are_rechecked_before_hold(client, db_session, road_ready, road_player):
    _activate(client, db_session)
    headers, commitment = _create_round(client, road_player)
    rule = db_session.get(RoadRuleset, commitment["rulesetId"])
    rule.terms = {**rule.terms, "maximum_stake_minor": 200000}
    db_session.commit()
    assert _play(client, headers, commitment).json()["messageCode"] == "ROAD_RULESET_CHANGED"
    rule.approved_by = rule.submitted_by
    db_session.commit()
    assert _play(client, headers, commitment).json()["messageCode"] == "ROAD_WAGERING_PAUSED"
    assert db_session.scalar(select(WalletHold).where(WalletHold.user_id == road_player)) is None


@pytest.mark.parametrize("activation_problem", ["paused", "missing", "invalid_approval"])
def test_authorized_catalog_reactivation(client, db_session, road_ready, road_player, activation_problem):
    _activate(client, db_session)
    game = db_session.get(Game, "road_crossing")
    if activation_problem == "missing":
        db_session.delete(game)
    elif activation_problem == "paused":
        game.status = "PAUSED"
    else:
        db_session.get(RoadRuleset, "road-crossing-easy-v1").approved_at = None
    db_session.commit()

    headers = _headers(road_player)
    admins = [User(mobile=f"roadadmin{uuid4().hex[:10]}", role="ADMIN", status="ACTIVE") for _ in range(2)]
    db_session.add_all(admins)
    db_session.commit()
    first, second = [_headers(admin.id, "ADMIN") for admin in admins]
    admin_root = ROOT + "/admin/rulesets"
    action_path = admin_root + "/road-crossing-easy-v1"
    body = {"reason": "Independent catalog reactivation test"}

    config = client.get(ROOT + "/config?mode=PAY", headers=headers).json()["data"]
    assert not config["wageringEnabled"]
    reasons = {"missing": "Road Crossing is missing from the game catalog.",
        "paused": "Road Crossing Pay Mode is paused in the game catalog.",
        "invalid_approval": "An approved Road Crossing ruleset is not active."}
    assert config["availabilityReason"] == reasons[activation_problem]
    status = client.get(admin_root, headers=first).json()["data"]
    assert status["gameStatus"] == {"missing": None, "paused": "PAUSED", "invalid_approval": "ACTIVE"}[activation_problem]
    assert status["wageringConfigured"] and not status["wageringEnabled"]
    assert client.post(action_path + "/submit", headers=headers, json=body).json()["status"] == 403
    assert client.post(action_path + "/submit", headers=first, json=body).json()["status"] == 200
    assert client.post(action_path + "/approve", headers=first, json=body).json()["status"] == 409
    assert client.post(ROOT + "/commitments", headers={**headers, "Idempotency-Key": uuid4().hex},
                       json={"difficulty": "easy"}).json()["status"] == 503

    assert client.post(action_path + "/approve", headers=second, json=body).json()["status"] == 200
    status = client.get(admin_root, headers=second).json()["data"]
    assert status["gameStatus"] == "ACTIVE" and status["wageringEnabled"]
    headers, commitment = _create_round(client, road_player)
    started = _play(client, headers, commitment).json()["data"]
    assert started["status"] == "ACTIVE" and started["availableCashMinor"] == 90000

    assert client.post(ROOT + "/admin/pause", headers=first, json=body).json()["status"] == 200
    assert not client.get(ROOT + "/config?mode=PAY", headers=headers).json()["data"]["wageringEnabled"]
    result = client.post(f"{ROOT}/rounds/{commitment['roundId']}/return",
        headers={**headers, "Idempotency-Key": uuid4().hex}, json={"expected_version": started["version"]})
    assert result.json()["data"]["availableCashMinor"] == 100000

