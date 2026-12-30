import os
import pytest
import secrets
import time
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from threading import Lock
from decimal import Decimal
from cryptography.hazmat.primitives import hashes
from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from cryptography.hazmat.primitives.twofactor.totp import TOTP
import jwt
from typing import Generator
from starlette.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.engine import make_url

def _validated_test_database_url() -> str:
    """Require an explicit local test target before app imports or DB setup."""
    value = os.environ.get("TEST_DATABASE_URL")
    app_value = os.environ.get("DATABASE_URL")
    if not value:
        raise RuntimeError("Test setup requires TEST_DATABASE_URL for a local PostgreSQL database whose name contains 'test'.")
    if not app_value:
        raise RuntimeError("Test setup requires DATABASE_URL to be set equal to TEST_DATABASE_URL.")
    if not os.environ.get("SECRET_KEY", "").strip():
        raise RuntimeError("Test setup requires SECRET_KEY; use a harmless local-only test value.")
    try:
        test_url = make_url(value)
        app_url = make_url(app_value)
    except Exception as exc:
        raise RuntimeError("Test setup requires valid TEST_DATABASE_URL and DATABASE_URL values.") from exc
    if test_url.get_backend_name() != "postgresql":
        raise RuntimeError("TEST_DATABASE_URL must point to PostgreSQL.")
    if (test_url.host or "").lower() not in {"localhost", "127.0.0.1", "::1"}:
        raise RuntimeError("Refusing TEST_DATABASE_URL with a non-local host; use localhost.")
    if "test" not in (test_url.database or "").lower():
        raise RuntimeError("Refusing TEST_DATABASE_URL unless the database name contains 'test'.")
    target = lambda url: ((url.host or "").lower(), url.port or 5432, url.database, url.username)
    if target(test_url) != target(app_url):
        raise RuntimeError("DATABASE_URL must target the same local test database as TEST_DATABASE_URL.")
    for variable in ("REDIS_URL", "AVIATOR_TEST_REDIS_URL"):
        redis_value = os.environ.get(variable)
        if redis_value:
            from urllib.parse import urlsplit
            redis_url = urlsplit(redis_value)
            if (redis_url.scheme not in {"redis", "rediss"}
                    or (redis_url.hostname or "").lower() not in {"localhost", "127.0.0.1", "::1"}
                    or redis_url.path.rstrip("/") != "/15"):
                raise RuntimeError(f"{variable} must point only to local Redis DB 15 during tests.")
    # Fixtures use synchronous SQLAlchemy DDL. The app's own DB engine passes
    # DATABASE_URL through normalize_database_url; mirror that behavior here.
    test_url = test_url.set(drivername="postgresql+psycopg")
    return test_url.render_as_string(hide_password=False)


# Fail with an actionable message before Settings or the application are imported.
test_database_url = _validated_test_database_url()
os.environ["TESTING"] = "true"
os.environ["ENVIRONMENT"] = "testing"

from app.main import app
from app.database import Base, get_db
from app.init_seed import seed_database
from app.core.security import get_password_hash
from app.models.payment import PaymentMethod
from app.models.user import User, UserCredential
from app.models.auth_state import AdminAuthenticator
from app.services.admin_mfa import encrypt_seed
from app.services import request_limits
from app.services import firebase_phone
from app.models.wallet import Wallet, WalletEntryType
from app.models.aviator_redis import AviatorEngineEpoch
from app.services.wallet_ledger_service import WalletLedgerService
test_engine = create_engine(test_database_url, pool_pre_ping=True)

TestSessionLocal = sessionmaker(
    bind=test_engine,
    autocommit=False,
    autoflush=False
)


@pytest.fixture(autouse=True)
def request_budget_store(monkeypatch):
    """Isolate normal tests from shared Redis budgets. Integration cases use Redis."""
    class LocalBudgetStore:
        def __init__(self):
            self.state = {}
            self.lock = Lock()

        def eval(self, _script, n, *args):
            keys = args[:n]
            window = args[n]
            budgets = args[n + 1:]
            now = time.monotonic()
            with self.lock:
                for key in keys:
                    if key in self.state and self.state[key][1] <= now:
                        del self.state[key]
                retry = max((self.state[key][1] - now for key, limit in zip(keys, budgets)
                             if key in self.state and self.state[key][0] >= limit), default=0)
                if retry:
                    return max(1, int(retry))
                for key in keys:
                    count, end = self.state.get(key, (0, now + window))
                    self.state[key] = count + 1, end
                return 0

    store = LocalBudgetStore()
    monkeypatch.setattr(request_limits, "_client", lambda: store)


@pytest.fixture(scope="session")
def firebase_signing_key():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "SAT Firebase fixture")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=1)).sign(key, hashes.SHA256()))
    return key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()), cert.public_bytes(Encoding.PEM).decode()


@pytest.fixture
def signup_password():
    return "Qv" + secrets.choice("@#") + f"{secrets.randbelow(100_000):05d}"


@pytest.fixture
def firebase_signup(monkeypatch, firebase_signing_key):
    key, cert = firebase_signing_key
    project = "sat-local-test-fixture"
    monkeypatch.setattr(firebase_phone.settings, "FIREBASE_PROJECT_ID", project)
    monkeypatch.setattr(firebase_phone, "_certificates", lambda: {"fixture": cert})

    def payload(fields, *, claims=None, kid="fixture"):
        phone = fields["phone"]
        phone = f"+91{phone}" if len(phone) == 10 and phone.isdigit() else f"+{phone.lstrip('+')}"
        now = int(time.time())
        token_claims = {
            "iss": f"https://securetoken.google.com/{project}", "aud": project,
            "sub": "fixture-" + phone[1:], "iat": now, "exp": now + 600, "auth_time": now - 1,
            "phone_number": phone, "firebase": {"sign_in_provider": "phone"},
        }
        token_claims.update(claims or {})
        return {**fields, "phone": phone,
                "signupUserId": fields.get("signupUserId", "test-" + uuid4().hex[:12]),
                "firebaseIdToken": jwt.encode(token_claims, key, algorithm="RS256", headers={"kid": kid})}

    return payload


@pytest.fixture(scope="session")
def admin_login_payload():
    return {"phone": "12025550123", "pwd": secrets.token_urlsafe(32)}


@pytest.fixture(scope="session")
def admin_password_hash(admin_login_payload):
    return get_password_hash(admin_login_payload["pwd"])


@pytest.fixture
def admin_verification(db_session, admin_login_payload):
    seed = secrets.token_bytes(20)
    admin = db_session.query(User).filter_by(mobile=admin_login_payload["phone"]).one()
    key_id, ciphertext = encrypt_seed(seed)
    db_session.add(AdminAuthenticator(user_id=admin.id, key_id=key_id, encrypted_seed=ciphertext))
    db_session.commit()
    return {"password": admin_login_payload["pwd"],
            "code": TOTP(seed, 6, hashes.SHA1(), 30).generate(time.time()).decode()}


@pytest.fixture(scope="function", autouse=True)
def setup_test_db(admin_login_payload, admin_password_hash):
    # Rebuild the schema per test so metadata changes (including indexes) take
    # effect on a persistent disposable PostgreSQL test database.
    Base.metadata.drop_all(bind=test_engine)
    Base.metadata.create_all(bind=test_engine)
    with TestSessionLocal() as session:
        seed_database(session)
        admin = User(mobile=admin_login_payload["phone"], nickname="Test Admin", role="ADMIN", status="ACTIVE")
        session.add(admin)
        session.flush()
        wallet = Wallet(user_id=admin.id)
        session.add_all([wallet, UserCredential(
            user_id=admin.id, identity_type="PHONE_PASSWORD", identifier=admin.mobile,
            credential_hash=admin_password_hash,
        )])
        session.flush()
        WalletLedgerService.post(
            session, wallet.id, "cash_balance", Decimal("100000.00"),
            WalletEntryType.OPENING_BALANCE, transaction_id=f"test-admin:{admin.id}",
            reference_type="TEST_ADMIN", reference_id=str(admin.id), idempotency_key=f"test-admin:{admin.id}",
        )
        if session.get(AviatorEngineEpoch, 1) is None:
            from datetime import datetime
            session.add(AviatorEngineEpoch(id=1, epoch=0, wallet_stream_anchor=None,
                updated_at=datetime.utcnow()))
        if not session.query(PaymentMethod).filter_by(code="UPI_PAYTM").first():
            session.add_all([
                PaymentMethod(code=code, name=name, type="UPI", upi_id=f"{code.lower()}@test",
                    instructions="Pytest fixture only", min_amount=Decimal("100.00"),
                    max_amount=Decimal("50000.00"), is_active=True)
                for code, name in (("UPI_PAYTM", "Test Paytm"), ("UPI_PHONEPE", "Test PhonePe"),
                    ("UPI_GPAY", "Test Google Pay"))
            ])
        session.commit()
    yield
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
