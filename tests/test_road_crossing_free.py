from datetime import datetime, timedelta
from decimal import Decimal
import hashlib
import json
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.core.security import create_access_token
from app.models.betting import Bet
from app.models.game import Game
from app.models.outbox import OutboxEvent
from app.models.road_crossing import RoadRound, RoadRuleset
from app.models.user import User
from app.models.wallet import Wallet, WalletHold, WalletLedger
from app.services.road_crossing_rng import verify_receipt
from app.services.road_crossing_rules import FREE_RULESET_ID, FREE_TERMS

ROOT = '/api/v1/road-crossing'


@pytest.fixture
def arcade_player(db_session, monkeypatch):
    monkeypatch.setattr(settings, 'ROAD_CROSSING_FREE_PLAY_ENABLED', True)
    monkeypatch.setattr(settings, 'ROAD_CROSSING_WAGERING_ENABLED', True)  # No paid ruleset has been approved.
    monkeypatch.setattr(settings, 'OUTBOX_ROAD_CROSSING_ENABLED', True)
    player = User(mobile=f'arcade{uuid4().hex[:10]}', nickname='Arcade test', role='PLAYER',
        status='ACTIVE', age_verified=True, state='Maharashtra')
    db_session.add(player)
    db_session.flush()
    db_session.add(Wallet(user_id=player.id, cash_balance=Decimal('750.00'), bonus_balance=Decimal('25.00')))
    db_session.commit()
    return player.id, {'Authorization': f'Bearer {create_access_token(player.id)}'}


def command(client, path, headers, body, key=None):
    return client.post(ROOT + path, headers={**headers, 'Idempotency-Key': key or uuid4().hex}, json=body)


def begin(client, headers):
    commitment = command(client, '/free/commitments', headers, {'difficulty': 'free'}).json()['data']
    body = {'expected_version': commitment['version'], 'rules_hash': commitment['rulesHash'],
        'client_seed': uuid4().hex}
    rejected = command(client, f"/free/rounds/{commitment['roundId']}/play", headers, {**body, 'stake_minor': 1000})
    assert rejected.json()['status'] != 200
    started = command(client, f"/free/rounds/{commitment['roundId']}/play", headers, body)
    assert started.json()['status'] == 200, started.text
    return started.json()['data']


def assert_no_money(db_session, user_id):
    db_session.expire_all()
    wallet = db_session.scalar(select(Wallet).where(Wallet.user_id == user_id))
    assert wallet.cash_balance == Decimal('750.00') and wallet.bonus_balance == Decimal('25.00')
    assert wallet.frozen_game == Decimal('0.00')
    for model in (Bet, WalletHold, WalletLedger):
        assert db_session.scalar(select(func.count()).select_from(model).where(model.user_id == user_id)) == 0
    rows = db_session.scalars(select(RoadRound).where(RoadRound.user_id == user_id)).all()
    assert all(row.ruleset_id == FREE_RULESET_ID and row.stake_minor is None and row.bet_id is None and row.wallet_hold_id is None
        and row.gross_paid_minor is None and row.net_result_minor is None for row in rows)
    assert not any(event.event_type == 'ROAD_CROSSING_WALLET' for event in db_session.scalars(select(OutboxEvent)).all())


@pytest.mark.parametrize('legacy_metadata', [False, True])
def test_free_lobby_round_score_proof_replay_and_wallet_isolation(client, db_session, arcade_player, legacy_metadata):
    user_id, headers = arcade_player
    rules = db_session.get(RoadRuleset, FREE_RULESET_ID)
    if legacy_metadata:
        rules.terms = {**FREE_TERMS, 'mode': 'PAY', 'difficulty': 'easy'}
        rules.rules_hash = hashlib.sha256(json.dumps(rules.terms, sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest()
        db_session.commit()
    stored_hash = rules.rules_hash
    catalog = client.post('/api/get/game/list', json={'category': 'CRASH'}).json()['data']['games']
    card = next(item for item in catalog if item['gameId'] == 'road_crossing')
    assert card['playMode'] == 'FREE_PLAY' and card['minBet'] == card['maxBet'] == 0
    config = client.get(ROOT + '/config', headers=headers).json()['data']
    assert config['freePlayEnabled'] and not config['wageringEnabled']
    assert config['ruleset']['mode'] == 'FREE_PLAY' and config['ruleset']['difficulty'] == 'free'
    assert config['ruleset']['hash'] == stored_hash and 'minimum_stake_minor' not in config['ruleset']
    assert command(client, '/commitments', headers, {'difficulty': 'easy'}).json()['status'] == 503
    active = begin(client, headers)
    assert active['status'] == 'ACTIVE' and active['score'] == 0 and active['availableCashMinor'] is None
    assert command(client, f"/rounds/{active['roundId']}/advance", headers, {'expected_version': active['version']}).json()['status'] == 404
    key = uuid4().hex
    path = f"/free/rounds/{active['roundId']}/advance"
    body = {'expected_version': active['version']}
    first = command(client, path, headers, body, key).json()['data']
    assert first['version'] == active['version'] + 1
    assert command(client, path, headers, body, key).json()['data'] == first
    if first['status'] == 'ACTIVE':
        assert first['score'] == 1
        result = command(client, f"/free/rounds/{first['roundId']}/stop", headers, {'expected_version': first['version']}).json()['data']
        assert result['status'] == 'FINISHED' and result['score'] == 1
    else:
        result = first
        assert result['status'] == 'LOST' and result['score'] == 0
    receipt = client.get(f"{ROOT}/rounds/{result['roundId']}/proof", headers=headers).json()['data']
    verified = verify_receipt(receipt)
    assert verified['mode'] == 'FREE_PLAY' and verified['score'] == result['score']
    assert verified['rules_hash'] == stored_hash
    assert hashlib.sha256(json.dumps(verified['rules'], sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest() == stored_hash
    assert 'stake_minor' not in verified and 'gross_paid_minor' not in verified
    state = client.get(ROOT + '/state', headers=headers).json()['data']
    assert state['bestScore'] == result['score'] and state['cashBalanceMinor'] is None
    history = client.get(ROOT + '/history', headers=headers).json()['data']
    assert history['items'][0]['roundId'] == result['roundId']
    assert_no_money(db_session, user_id)


@pytest.mark.parametrize('legacy_metadata', [True, False])
def test_startup_with_existing_free_ruleset(client, db_session, arcade_player, monkeypatch, legacy_metadata):
    from app import main

    user_id, headers = arcade_player
    rule = db_session.get(RoadRuleset, FREE_RULESET_ID)
    rule.terms = {**FREE_TERMS, 'mode': 'PAY', 'difficulty': 'easy'} if legacy_metadata else {
        **FREE_TERMS, 'lane_scores': [2] * FREE_TERMS['lane_count']}
    rule.rules_hash = hashlib.sha256(json.dumps(rule.terms, sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest()
    stored_hash = rule.rules_hash
    db_session.commit()

    monkeypatch.setattr(settings, 'TESTING', False)
    monkeypatch.setattr(settings, 'ENABLE_BACKGROUND_CLOCK', False)
    monkeypatch.setattr(main, 'aviator_engine_mode', lambda: 'off')
    monkeypatch.setattr(main, 'verify_database_ready', lambda: None)
    monkeypatch.setattr(main, 'ws_manager', AsyncMock())
    monkeypatch.setattr(main, 'start_exchange_redis_fanout', AsyncMock())
    monkeypatch.setattr(main, 'stop_exchange_redis_fanout', AsyncMock())

    with client:
        assert client.get('/health').status_code == 200
        config = client.get(ROOT + '/config?mode=FREE_PLAY', headers=headers).json()
        if legacy_metadata:
            assert config['data']['freePlayEnabled'] and config['data']['ruleset']['hash'] == stored_hash
        else:
            assert config['messageCode'] == 'ROAD_FREE_RULESET_INVALID'
            assert client.get(ROOT + '/state?mode=FREE_PLAY', headers=headers).json()['messageCode'] == 'ROAD_FREE_RULESET_INVALID'
            assert command(client, '/free/commitments', headers, {'difficulty': 'free'}).json()['messageCode'] == 'ROAD_FREE_RULESET_INVALID'
        paid = client.get(ROOT + '/config?mode=PAY', headers=headers).json()['data']
        assert not paid['wageringEnabled']
    db_session.expire_all()
    assert db_session.get(RoadRuleset, FREE_RULESET_ID).rules_hash == stored_hash
    assert_no_money(db_session, user_id)


def test_free_timeout_and_foreign_round_access(client, db_session, arcade_player):
    user_id, headers = arcade_player
    active = begin(client, headers)
    other = User(mobile=f'arcade{uuid4().hex[:10]}', role='PLAYER', status='ACTIVE', age_verified=True)
    db_session.add(other); db_session.commit()
    foreign = {'Authorization': f'Bearer {create_access_token(other.id)}'}
    assert command(client, f"/free/rounds/{active['roundId']}/stop", foreign, {'expected_version': active['version']}).json()['status'] == 404
    row = db_session.get(RoadRound, active['roundId'])
    row.expires_at = datetime.utcnow() - timedelta(seconds=1)
    db_session.commit()
    result = client.get(f"{ROOT}/rounds/{row.id}", headers=headers).json()['data']
    assert result['status'] == 'FINISHED' and result['reason'] == 'TIMEOUT' and result['score'] == 0
    assert_no_money(db_session, user_id)


def test_production_requires_approved_ruleset_for_paid_road_crossing(client, db_session, arcade_player, monkeypatch):
    user_id, headers = arcade_player
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'production')
    monkeypatch.setattr(settings, 'ROAD_CROSSING_FREE_PLAY_ENABLED', False)
    game = db_session.get(Game, 'road_crossing')
    game.status = 'ACTIVE'
    db_session.commit()
    config = client.get(ROOT + '/config', headers=headers).json()['data']
    assert config['mode'] == 'FREE_PLAY' and not config['freePlayEnabled'] and not config['wageringEnabled']
    assert command(client, '/commitments', headers, {'difficulty': 'easy'}).json()['status'] == 503
    assert command(client, '/free/commitments', headers, {'difficulty': 'free'}).json()['status'] == 503
    games = client.post('/api/get/game/list', json={'category': 'CRASH'}).json()['data']['games']
    assert not any(game['gameId'] == 'road_crossing' for game in games)
    assert_no_money(db_session, user_id)
