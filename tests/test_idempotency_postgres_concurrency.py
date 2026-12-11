"""Concurrency contract test; requires an explicitly supplied disposable PG URL."""
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import BigInteger, Column, Integer, MetaData, Table, create_engine, insert, select, text, update
from sqlalchemy.orm import sessionmaker

from app.models.compliance import IdempotencyRecord
from app.services import idempotency_service as idem


@pytest.mark.skipif(not os.getenv("IDEMPOTENCY_TEST_DATABASE_URL"),
                    reason="set IDEMPOTENCY_TEST_DATABASE_URL to a disposable PostgreSQL database")
def test_concurrent_identical_commands_execute_once(monkeypatch):
    admin = create_engine(os.environ["IDEMPOTENCY_TEST_DATABASE_URL"])
    schema = "idem_test_" + uuid.uuid4().hex[:12]
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(os.environ["IDEMPOTENCY_TEST_DATABASE_URL"],
                           connect_args={"options": f"-csearch_path={schema}"})
    metadata = MetaData()
    users = Table("users", metadata, Column("id", BigInteger, primary_key=True))
    mutation = Table("test_mutations", metadata,
                     Column("id", Integer, primary_key=True), Column("count", Integer, nullable=False))
    try:
        metadata.create_all(engine)
        IdempotencyRecord.__table__.create(engine)
        with engine.begin() as connection:
            connection.execute(insert(users).values(id=71))
            connection.execute(insert(mutation).values(id=1, count=0))
        Session = sessionmaker(bind=engine)
        monkeypatch.setattr(idem.settings, "IDEMPOTENCY_ENABLED", True)

        def request():
            session = Session()
            def operation():
                session.execute(update(mutation).where(mutation.c.id == 1).values(count=mutation.c.count + 1))
                time.sleep(0.15)
                return {"accepted": True}
            try:
                return idem.execute_idempotent(session, user_id=71, command_type="test.bet",
                    key="same-key", body={"amount": 50}, request_path="/test", operation=operation)
            finally:
                session.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _n: request(), range(2)))
        assert results == [{"accepted": True}, {"accepted": True}]
        with engine.connect() as connection:
            assert connection.execute(select(mutation.c.count)).scalar_one() == 1
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin.dispose()
