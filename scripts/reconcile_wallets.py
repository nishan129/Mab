"""Read-only wallet ledger reconciliation. Refuses non-local/test database URLs."""
import os
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.services.wallet_ledger_service import WalletLedgerService

url = os.environ.get("TEST_DATABASE_URL")
if not url:
    raise SystemExit("TEST_DATABASE_URL is required")
parsed = make_url(url)
if parsed.host not in {"localhost", "127.0.0.1", "::1"} or "test" not in (parsed.database or "").lower():
    raise SystemExit("Refusing non-local database or database name without 'test'")
engine = create_engine(url)
with Session(engine) as session:
    for item in WalletLedgerService.reconcile(session):
        if item["mismatches"]:
            print(item)
