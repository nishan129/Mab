import os
import pytest
from typing import Generator
from starlette.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool

# The application engine is unused in this suite; request dependencies below
# are overridden with an isolated in-memory SQLite database. DATABASE_URL and
# SECRET_KEY must come from the developer's environment or ignored .env file.
os.environ["TESTING"] = "true"

from app.main import app
from app.database import Base, get_db
from app.init_seed import seed_database

test_database_url = os.environ.get("TEST_DATABASE_URL")
if test_database_url:
    test_engine = create_engine(test_database_url, pool_pre_ping=True)
else:
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )

TestSessionLocal = sessionmaker(
    bind=test_engine,
    autocommit=False,
    autoflush=False
)


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    # The shared unit-test fallback is SQLite. Aviator is PostgreSQL-backed,
    # so never create its production tables in that fallback database.
    tables = None
    if test_engine.dialect.name == "sqlite":
        tables = [table for table in Base.metadata.sorted_tables if not table.name.startswith("aviator_")]
    Base.metadata.create_all(bind=test_engine, tables=tables)
    with TestSessionLocal() as session:
        seed_database(session)
    yield
    if not test_database_url:
        Base.metadata.drop_all(bind=test_engine, tables=tables)
    test_engine.dispose()


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    def override_get_db():
        with TestSessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    test_client = TestClient(app, raise_server_exceptions=True)
    yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def db_session(setup_test_db) -> Generator[Session, None, None]:
    with TestSessionLocal() as session:
        yield session
        session.rollback()
