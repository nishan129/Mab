"""Wallet scan progress against the disposable local PostgreSQL database."""
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from types import SimpleNamespace

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import insert, select

from app.models.user import User
from app.models.wallet import Wallet, WalletReconciliationProgress
from app.services.wallet_ledger_service import WalletLedgerService
from app.workers import maintenance


def add_wallets(db, count):
    # Sparse IDs with a historical opening gap make every visit observable in
    # the actual mismatch report. The seeded administrator is reconciled.
    users = db.scalars(insert(User).returning(User.id), [{"nickname": "Scan"}] * count).all()
    ids = sorted(10 + user_id * 3 for user_id in users)
    db.execute(insert(Wallet), [
        {"user_id": user_id, "id": wallet_id, "bonus_balance": 1}
        for user_id, wallet_id in zip(users, ids)
    ])
    db.commit()
    return ids


def mismatched_ids(report):
    return [item["walletId"] for item in report["mismatches"]]


def test_all_2500_wallets_scanned_once_across_bounded_runs(db_session):
    seeded = db_session.scalars(select(Wallet.id)).all()
    ids = add_wallets(db_session, 2500 - len(seeded))
    seen = []
    checked = 0
    for size in (25, 25, 1000, 1000, 1000):
        report = maintenance.wallet_reconciliation(size, 25)
        seen.extend(mismatched_ids(report))
        checked += report["checked"]
        assert seen == ids[:checked - len(seeded)]
        assert 0 < report["checked"] <= size
        assert report["truncated"] == (checked < 2500)
    assert checked == 2500
    assert seen == ids
    assert report["pass_complete"]
    assert report["coverage"] == {"checked": 2500, "total": 2500, "percent": 100}
    assert report["last_full_pass_age_seconds"] == 0


def test_cursor_survives_worker_process_restart(db_session):
    ids = add_wallets(db_session, 4)

    def run_worker():
        # The owner flag enables the CLI only. The test URL stays local.
        result = subprocess.run(
            [sys.executable, "-m", "app.workers.maintenance", "wallet-reconciliation", "--limit", "2"],
            env={**os.environ, "WALLET_RECONCILIATION_OWNER": "render"},
            check=True, capture_output=True, text=True, timeout=12,
        )
        return json.loads(result.stdout.splitlines()[-1])

    first, restarted = run_worker(), run_worker()
    assert mismatched_ids(first) == ids[:1]
    assert mismatched_ids(restarted) == ids[1:3]
    assert first["cursor_wallet_id"] == ids[0]
    assert restarted["cursor_wallet_id"] == ids[2]
    assert restarted["coverage"] == {"checked": 4, "total": 5, "percent": 80}
    assert restarted["last_full_pass_at"] is None
    assert restarted["last_full_pass_age_seconds"] is None


def test_new_wallet_waits_for_next_pass_and_age_is_reported(db_session):
    ids = add_wallets(db_session, 3)
    first = maintenance.wallet_reconciliation(2, 10)
    new_ids = add_wallets(db_session, 1)
    last = maintenance.wallet_reconciliation(2, 10)
    assert mismatched_ids(first) + mismatched_ids(last) == ids
    assert last["pass_complete"] and not last["truncated"]
    assert last["cursor_wallet_id"] == 0
    assert last["coverage"]["total"] == 4

    past = datetime.now(timezone.utc) - timedelta(minutes=5)
    db_session.get(WalletReconciliationProgress, 1).last_full_pass_at = past
    db_session.commit()
    next_pass = maintenance.wallet_reconciliation(2, 10)
    assert next_pass["coverage"] == {"checked": 2, "total": 5, "percent": 40}
    assert 300 <= next_pass["last_full_pass_age_seconds"] < 310
    assert not next_pass["pass_complete"]
    assert mismatched_ids(maintenance.wallet_reconciliation(5, 10)) == ids[1:] + new_ids


def test_overlapping_workers_take_disjoint_batches(db_session):
    ids = add_wallets(db_session, 5)
    ready = Barrier(2)

    def run():
        ready.wait(timeout=5)
        return maintenance.wallet_reconciliation(3, 10)

    with ThreadPoolExecutor(max_workers=2) as pool:
        batches = [pool.submit(run) for _ in range(2)]
        reports = [batch.result() for batch in batches]
    assert sorted(i for report in reports for i in mismatched_ids(report)) == ids
    assert sum(report["pass_complete"] for report in reports) == 1


@pytest.mark.parametrize("interrupted", [False, True])
def test_resume_after_time_budget_or_rolled_back_batch(db_session, monkeypatch, interrupted):
    ids = add_wallets(db_session, 205)
    first = maintenance.wallet_reconciliation(2, 10)
    assert mismatched_ids(first) == ids[:1]
    # The first group finishes. At the next clock check either the soft
    # deadline expires or the worker fails before committing its progress.
    times = iter([0, 1])

    def clock():
        value = next(times, None)
        if value is None and interrupted:
            raise TimeoutError("worker interrupted")
        return 10 if value is None else value

    with monkeypatch.context() as patch:
        patch.setattr(maintenance, "time", SimpleNamespace(monotonic=clock))
        if interrupted:
            with pytest.raises(TimeoutError, match="worker interrupted"):
                maintenance.wallet_reconciliation(200, 10)
            remaining = ids[1:]
        else:
            partial = maintenance.wallet_reconciliation(200, 10)
            assert 0 < partial["checked"] < 200 and partial["truncated"]
            scanned = 1 + partial["checked"]
            assert mismatched_ids(partial) == ids[1:scanned]
            assert partial["cursor_wallet_id"] == ids[scanned - 1]
            assert partial["last_full_pass_at"] is None
            remaining = ids[scanned:]
    resumed = maintenance.wallet_reconciliation(500, 10)
    assert mismatched_ids(resumed) == remaining
    assert resumed["pass_complete"] and resumed["coverage"]["checked"] == 206


def test_batch_preserves_opening_and_signed_ledger_movements(db_session):
    wallet_id, other_id = add_wallets(db_session, 2)
    for key, movement, amount in (("in", WalletLedgerService.credit, "7.50"),
                                  ("out", WalletLedgerService.debit, "2.25")):
        movement(db_session, wallet_id, "bonus_balance", amount, "ADMIN_ADJUST", key)
    db_session.commit()
    report = maintenance.wallet_reconciliation(3, 10)
    assert mismatched_ids(report) == [other_id]
    assert report["mismatches"][0]["mismatches"]["bonus_balance"] == {"wallet": 1, "ledger": 0}
    assert db_session.get(Wallet, wallet_id).bonus_balance == 6.25


def test_checkpoint_migration_is_reversible_in_isolated_schema(db_session):
    # Exercise real DDL without changing the fixture's public tables.
    migration = ScriptDirectory.from_config(Config("alembic.ini")).get_revision("c31e7b2a48d9").module
    connection = db_session.connection()
    connection.exec_driver_sql("SET LOCAL search_path TO pg_temp")
    exists = "SELECT to_regclass('pg_temp.wallet_reconciliation_progress') IS NOT NULL"
    with Operations.context(MigrationContext.configure(connection)):
        migration.upgrade()
        assert connection.exec_driver_sql(exists).scalar_one()
        db_session.execute(insert(WalletReconciliationProgress).values(id=1))
        progress = db_session.get(WalletReconciliationProgress, 1)
        assert progress.cursor_wallet_id == 0 and progress.last_full_pass_at is None
        migration.downgrade()
        assert not connection.exec_driver_sql(exists).scalar_one()
