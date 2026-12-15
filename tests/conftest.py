import os
import pytest
from typing import Generator
from starlette.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool
from sqlalchemy.engine import make_url

# The application engine is unused in this suite; request dependencies below
# are overridden with an isolated in-memory SQLite database. DATABASE_URL and
# SECRET_KEY must come from the developer's environment or ignored .env file.
os.environ["TESTING"] = "true"

from app.main import app
from app.database import Base, get_db
from app.init_seed import seed_database
from app.models.payment import PaymentMethod

def _validated_test_database_url() -> str | None:
    value = os.environ.get("TEST_DATABASE_URL")
    if not value:
        return None
    try:
        test_url = make_url(value)
        app_url_value = os.environ.get("DATABASE_URL")
        app_url = make_url(app_url_value) if app_url_value else None
    except Exception as exc:
        raise RuntimeError("TEST_DATABASE_URL is not a valid SQLAlchemy URL") from exc
    if test_url.get_backend_name() != "postgresql":
        raise RuntimeError("TEST_DATABASE_URL must point to a disposable PostgreSQL database")
    if (test_url.host or "").lower() not in {"localhost", "127.0.0.1", "::1"}:
        raise RuntimeError("Refusing TEST_DATABASE_URL with a non-local host; use a disposable local database")
    database_name = (test_url.database or "").lower()
    if "sat" not in database_name:
        raise RuntimeError("Refusing TEST_DATABASE_URL unless the database name contains 'sat'")
    if app_url and (test_url.host, test_url.port, test_url.database, test_url.username) == (
            app_url.host, app_url.port, app_url.database, app_url.username):
        raise RuntimeError("TEST_DATABASE_URL must be isolated from DATABASE_URL")
    return value


test_database_url = _validated_test_database_url()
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


@pytest.fixture(scope="function", autouse=True)
def setup_test_db():
    # The shared unit-test fallback is SQLite. Aviator is PostgreSQL-backed,
    # so never create its production tables in that fallback database.
    tables = None
    if test_engine.dialect.name == "sqlite":
        tables = [table for table in Base.metadata.sorted_tables if not table.name.startswith("aviator_")]
    # Rebuild the schema per test so metadata changes (including indexes) take
    # effect on a persistent disposable PostgreSQL test database.
    Base.metadata.drop_all(bind=test_engine, tables=tables)
    Base.metadata.create_all(bind=test_engine, tables=tables)
    with TestSessionLocal() as session:
        seed_database(session)
        if not session.query(PaymentMethod).filter_by(code="UPI_PAYTM").first():
            from decimal import Decimal
            session.add_all([
                PaymentMethod(code=code, name=name, type="UPI", upi_id=f"{code.lower()}@test",
                    instructions="Pytest fixture only", min_amount=Decimal("100.00"),
                    max_amount=Decimal("50000.00"), is_active=True)
                for code, name in (("UPI_PAYTM", "Test Paytm"), ("UPI_PHONEPE", "Test PhonePe"),
                    ("UPI_GPAY", "Test Google Pay"))
            ])
            session.commit()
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
