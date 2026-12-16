"""Benchmark WalletLedgerService on a disposable local test database only."""
import os
import platform
import statistics
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

url = os.environ.get("TEST_DATABASE_URL")
if not url:
    raise SystemExit("TEST_DATABASE_URL required")
parsed = make_url(url)
if parsed.host not in {"localhost", "127.0.0.1", "::1"} or "test" not in (parsed.database or "").lower():
    raise SystemExit("Refusing non-local/test database")
from app.models.user import User
from app.models.wallet import Wallet, WalletEntryType
from app.services.wallet_ledger_service import WalletLedgerService as Core

POOL, WORKERS, N = 10, 10, 200
engine = create_engine(url, pool_size=POOL, max_overflow=0, pool_pre_ping=True)
Factory = sessionmaker(engine, expire_on_commit=False)
with Factory.begin() as s:
    wallets = s.execute(select(Wallet).order_by(Wallet.id).limit(11)).scalars().all()
    while len(wallets) < 11:
        user = User(mobile="wb" + uuid.uuid4().hex[:16], nickname="Wallet Benchmark", role="PLAYER", status="ACTIVE")
        s.add(user); s.flush()
        wallet = Wallet(user_id=user.id, cash_balance=Decimal("0.00")); s.add(wallet); s.flush()
        wallets.append(wallet)
    for w in wallets:
        if w.cash_balance < Decimal("100000.00"):
            Core.credit(s,w.id,"cash_balance",Decimal("100000.00"),WalletEntryType.OPENING_BALANCE.value,"bench-fund-"+uuid.uuid4().hex)

def debit(wallet_id):
    start=time.perf_counter()
    with Factory.begin() as s:
        Core.debit(s,wallet_id,"cash_balance",Decimal("0.01"),WalletEntryType.BET_DEBIT.value,"bench-"+uuid.uuid4().hex)
    return time.perf_counter()-start

def run(ids):
    start=time.perf_counter()
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        samples=list(pool.map(debit,[ids[i % len(ids)] for i in range(N)]))
    return sorted(samples),N/(time.perf_counter()-start)

one,one_tps=run([wallets[0].id]); many,many_tps=run([w.id for w in wallets[1:]])
hold=[]
for _ in range(50):
    key="bench-hold-"+uuid.uuid4().hex; start=time.perf_counter()
    with Factory.begin() as s: h=Core.hold(s,wallets[0].id,"1.00",key,"cash_balance","BENCH",key)
    with Factory.begin() as s: Core.settle(s,h["hold_id"],key+"-settle")
    hold.append(time.perf_counter()-start)
def p95(xs): return xs[int(.95*(len(xs)-1))]
print(f"machine={platform.platform()} cpu={platform.processor() or 'unspecified'} pool={POOL} workers={WORKERS} debits={N}")
print(f"single debit p50={statistics.median(one)*1000:.3f}ms p95={p95(one)*1000:.3f}ms; tps one-wallet={one_tps:.2f}")
print(f"tps many-wallets={many_tps:.2f}; hold-settle pairs/sec={50/sum(hold):.2f} p50={statistics.median(hold)*1000:.3f}ms p95={p95(hold)*1000:.3f}ms")
