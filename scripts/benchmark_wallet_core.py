"""Benchmark WalletLedgerService on a local PostgreSQL test database only."""
import math
import os
import platform
import statistics
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from sqlalchemy import create_engine, event, select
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
sql_stats = threading.local()


@event.listens_for(engine, "before_cursor_execute")
def _sql_start(conn, cursor, statement, parameters, context, executemany):
    if getattr(sql_stats, "active", False):
        sql_stats.count += 1
        sql_stats.started = time.perf_counter()


@event.listens_for(engine, "after_cursor_execute")
def _sql_end(conn, cursor, statement, parameters, context, executemany):
    if getattr(sql_stats, "active", False):
        sql_stats.sql_seconds += time.perf_counter() - sql_stats.started


with Factory.begin() as session:
    wallets = session.execute(select(Wallet).order_by(Wallet.id).limit(WORKERS + 1)).scalars().all()
    while len(wallets) < WORKERS + 1:
        user = User(mobile="wb" + uuid.uuid4().hex[:16], nickname="Wallet Benchmark", role="PLAYER", status="ACTIVE")
        session.add(user)
        session.flush()
        wallet = Wallet(user_id=user.id, cash_balance=Decimal("0.00"))
        session.add(wallet)
        session.flush()
        wallets.append(wallet)
    for wallet in wallets:
        if wallet.cash_balance < Decimal("100000.00"):
            Core.credit(session, wallet.id, "cash_balance", Decimal("100000.00"),
                WalletEntryType.OPENING_BALANCE.value, "bench-fund-" + uuid.uuid4().hex)


def debit(wallet_id):
    sql_stats.active, sql_stats.count, sql_stats.sql_seconds = True, 0, 0.0
    start = time.perf_counter()
    with Factory.begin() as session:
        Core.debit(session, wallet_id, "cash_balance", Decimal("0.01"),
            WalletEntryType.BET_DEBIT.value, "bench-" + uuid.uuid4().hex)
    elapsed = time.perf_counter() - start
    count, sql_seconds = sql_stats.count, sql_stats.sql_seconds
    sql_stats.active = False
    return elapsed, count, sql_seconds


def run(ids, workers, operations):
    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        samples = list(pool.map(debit, [ids[i % len(ids)] for i in range(operations)]))
    return samples, operations / (time.perf_counter() - start)


def percentile(samples, pct):
    values = sorted(samples)
    return values[max(0, math.ceil(pct * len(values)) - 1)]


# Idle latency: one worker, sequential calls, and a different wallet each time.
idle, _ = run([wallet.id for wallet in wallets], 1, N)
# Contention latency and throughput: every worker serializes on a single wallet.
same, same_tps = run([wallets[0].id], WORKERS, N)
# Throughput without same-wallet row-lock contention.
many, many_tps = run([wallet.id for wallet in wallets[1:]], WORKERS, N)

hold_samples = []
for _ in range(50):
    key = "bench-hold-" + uuid.uuid4().hex
    start = time.perf_counter()
    with Factory.begin() as session:
        hold = Core.hold(session, wallets[0].id, "1.00", key, "cash_balance", "BENCH", key)
    with Factory.begin() as session:
        Core.settle(session, hold["hold_id"], key + "-settle")
    hold_samples.append(time.perf_counter() - start)

idle_elapsed = [sample[0] for sample in idle]
same_elapsed = [sample[0] for sample in same]
all_statements = sum(sample[1] for sample in idle)
all_sql_time = sum(sample[2] for sample in idle)
print(f"machine={platform.platform()} cpu={platform.processor() or 'unspecified'} database=local:{parsed.database} pool={POOL} workers={WORKERS}")
print(f"idle sequential debit latency (one worker, different wallets, n={N}): p50={statistics.median(idle_elapsed)*1000:.3f}ms p95={percentile(idle_elapsed,.95)*1000:.3f}ms")
print(f"single-wallet parallel debit latency (workers={WORKERS}, n={N}): p50={statistics.median(same_elapsed)*1000:.3f}ms p95={percentile(same_elapsed,.95)*1000:.3f}ms throughput={same_tps:.2f} debits/s")
print(f"many-wallet parallel throughput (workers={WORKERS}, n={N}): {many_tps:.2f} debits/s")
print(f"hold+settle pair (n={len(hold_samples)}): p50={statistics.median(hold_samples)*1000:.3f}ms p95={percentile(hold_samples,.95)*1000:.3f}ms throughput={len(hold_samples)/sum(hold_samples):.2f} pairs/s")
print(f"debit SQL statements: total={all_statements} operations={N} average={all_statements/N:.2f}/debit; SQL execution total={all_sql_time*1000:.3f}ms average={all_sql_time/N*1000:.3f}ms/operation average={all_sql_time/all_statements*1000:.3f}ms/statement")
