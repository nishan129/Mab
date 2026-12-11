import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.compliance import IdempotencyRecord
from app.services import idempotency_service as idem


@pytest.fixture
def db(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    IdempotencyRecord.__table__.create(engine)
    Session = sessionmaker(bind=engine)
    monkeypatch.setattr(idem.settings, "IDEMPOTENCY_ENABLED", True)
    monkeypatch.setattr(idem.settings, "IDEMPOTENCY_RETENTION_HOURS", 168)
    session = Session()
    yield session
    session.close()
    engine.dispose()


def call(db, *, key="key-1", body=None, operation=None):
    return idem.execute_idempotent(db, user_id=7, command_type="lottery.bet", key=key,
        body=body or {"amount": 10}, request_path="/bet",
        operation=operation or (lambda: {"betId": 1, "balance": 90}))


def test_replay_returns_saved_result_without_reexecution(db):
    wallet = {"balance": 100}
    runs = []
    def fn():
        runs.append(1)
        wallet["balance"] -= 20
        return {"betId": 9, "balance": wallet["balance"]}
    assert call(db, operation=fn) == {"betId": 9, "balance": 80}
    assert call(db, operation=fn) == {"betId": 9, "balance": 80}
    assert len(runs) == 1
    assert wallet["balance"] == 80


def test_same_key_different_body_conflicts(db):
    call(db, body={"amount": 10})
    with pytest.raises(idem.IdempotencyConflict):
        call(db, body={"amount": 20})


def test_failed_operation_rolls_back_record(db):
    with pytest.raises(RuntimeError):
        call(db, operation=lambda: (_ for _ in ()).throw(RuntimeError("failure")))
    assert db.query(IdempotencyRecord).count() == 0


def test_expired_key_can_be_reused(db):
    call(db)
    record = db.query(IdempotencyRecord).one()
    from datetime import datetime, timedelta
    record.expires_at = datetime.utcnow() - timedelta(seconds=1)
    db.commit()
    assert call(db, operation=lambda: {"betId": 2}) == {"betId": 2}
    assert db.query(IdempotencyRecord).one().response_body == '{"betId":2}'


def test_flag_off_preserves_legacy_execution(db, monkeypatch):
    monkeypatch.setattr(idem.settings, "IDEMPOTENCY_ENABLED", False)
    runs = []
    fn = lambda: (runs.append(1) or {"legacy": True})
    assert call(db, operation=fn) == {"legacy": True}
    assert call(db, operation=fn) == {"legacy": True}
    assert runs == [1, 1]
    assert db.query(IdempotencyRecord).count() == 0
