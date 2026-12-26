"""Collect PostgreSQL execution plans for SQL emitted by the application."""

import argparse
import json
import os
import sys
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from seed_query_benchmark import MARKER, ROOT, connect_test_database, test_database_url

sys.path.insert(0, str(ROOT))


class StatementCaptured(Exception):
    """Stop an application function immediately before executing a write."""


def collect(engine, fn, stop_on=None):
    statements = []

    def record(_conn, _cursor, sql, parameters, _context, many):
        verb = sql.split(maxsplit=1)[0].upper()
        if not many and verb == stop_on:
            statements.append((sql, parameters))
            raise StatementCaptured()
        if verb != "SELECT":
            raise RuntimeError(f"Unexpected statement while capturing application SQL: {verb}")
        if stop_on is None:
            statements.append((sql, parameters))

    with engine.connect() as connection:
        connection.exec_driver_sql("SET TRANSACTION READ ONLY")
        event.listen(connection, "before_cursor_execute", record)
        with Session(bind=connection) as session:
            try:
                fn(session)
            except StatementCaptured:
                pass
    if not statements:
        raise RuntimeError("No application SQL was captured")
    return statements


def explain(connection, sql, params):
    connection.execute("BEGIN")
    try:
        connection.execute("SET LOCAL statement_timeout = '180s'")
        connection.execute("SET LOCAL lock_timeout = '5s'")
        return connection.execute(
            "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, params
        ).fetchone()[0][0]
    finally:
        connection.execute("ROLLBACK")


def summary(plan):
    root = plan["Plan"]
    accesses = []

    def visit(node):
        if "Relation Name" in node or "Index Name" in node:
            accesses.append(" ".join(
                node[key] for key in ("Node Type", "Relation Name", "Index Name") if key in node
            ))
        for child in node.get("Plans", ()):
            visit(child)

    visit(root)
    return {
        "planning_ms": plan.get("Planning Time"),
        "execution_ms": plan["Execution Time"],
        "actual_rows": root["Actual Rows"],
        "shared_hits": root.get("Shared Hit Blocks", 0),
        "shared_reads": root.get("Shared Read Blocks", 0),
        "shared_dirtied": root.get("Shared Dirtied Blocks", 0),
        "accesses": list(dict.fromkeys(accesses)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    url = test_database_url()
    os.environ.update(
        DATABASE_URL=url.render_as_string(hide_password=False), ENVIRONMENT="testing",
        TESTING="true", SECRET_KEY="sat-test-local-benchmark-only",
    )
    from app.api.v1.bets import FinancialOrdersRequest, get_my_financial_orders
    from app.api.v1.cashier import wallet_balance
    from app.services.admin_service import AdminService
    from app.services.bet_history_service import get_user_bet_history
    from app.services.wallet_ledger_service import WalletLedgerService
    from app.services.wallet_service import WalletService
    from app.workers.maintenance import _SCAN_GROUP_SIZE

    engine = create_engine(url, creator=connect_test_database)
    report = {}
    try:
        with connect_test_database() as connection:
            connection.autocommit = True
            connection.execute("""
                ANALYZE users, wallets, bets, wallet_ledger, payment_orders,
                        withdrawal_orders, payout_methods, lottery_bets, cricket_bets
            """)
            report["database"] = connection.execute(
                "SELECT current_database(), host(inet_server_addr()), inet_server_port(), current_user, version()"
            ).fetchone()
            report["settings"] = dict(connection.execute("""
                SELECT name, setting || COALESCE(' ' || unit, '') FROM pg_settings
                WHERE name IN ('work_mem', 'shared_buffers', 'random_page_cost',
                               'effective_cache_size', 'max_parallel_workers_per_gather', 'track_io_timing')
            """).fetchall())
            report["relation_sizes"] = connection.execute("""
                SELECT relname, pg_total_relation_size(relid) FROM pg_stat_user_tables
                WHERE relname IN ('users', 'wallets', 'bets', 'wallet_ledger', 'payment_orders')
                ORDER BY relname
            """).fetchall()
            selected = connection.execute("""
                SELECT u.nickname, u.id, w.id FROM users u JOIN wallets w ON w.user_id = u.id
                WHERE u.channel = %s AND u.nickname IN ('Benchmark 1','Benchmark 6','Benchmark 26')
            """, (MARKER,)).fetchall()
            ids = {int(name.split()[-1]): (user, wallet) for name, user, wallet in selected}
            wallets = connection.execute("""
                SELECT w.id FROM wallets w JOIN users u ON u.id = w.user_id
                WHERE u.channel = %s ORDER BY w.id LIMIT %s
            """, (MARKER, _SCAN_GROUP_SIZE)).fetchall()
            pending_before = connection.execute(
                "SELECT count(*) FROM payment_orders WHERE status = 'PENDING'"
            ).fetchone()[0]
            queries = defaultdict(list)
            for cohort, number in (("heavy", 1), ("regular", 6), ("occasional", 26)):
                user_id, _ = ids[number]
                user = SimpleNamespace(id=user_id)
                queries[f"wallet_balance_{cohort}"] = collect(engine, lambda db: wallet_balance(user, db))
                queries[f"bet_history_{cohort}"] = collect(
                    engine, lambda db: get_user_bet_history(db, user_id)
                )
                with patch.object(WalletService, "expire_stale_deposits", return_value=0):
                    queries[f"financial_orders_{cohort}"] = collect(engine, lambda db: get_my_financial_orders(
                        FinancialOrdersRequest(), user, db
                    ))
            queries["bet_history_heavy_recent_wins"] = collect(
                engine, lambda db: get_user_bet_history(db, ids[1][0], status="WIN", time_range=2)
            )
            with patch.object(WalletService, "expire_stale_deposits", return_value=0):
                queries["admin_approved_deposits"] = collect(
                    engine, lambda db: AdminService.list_deposits(db, status="APPROVED")
                )
            queries[f"reconcile_{len(wallets)}_wallets"] = collect(
                engine, lambda db: WalletLedgerService.reconcile(db, wallet_ids=[row[0] for row in wallets])
            )
            queries["deposit_settlement_order_lock"] = collect(
                engine, lambda db: WalletService.settle_deposit(db, "satbench-pay-1-1"), stop_on="SELECT"
            )
            queries["wallet_row_lock"] = collect(
                engine, lambda db: WalletLedgerService.lock_for_user(db, ids[1][0]), stop_on="SELECT"
            )
            queries["expire_stale_deposits_rollback"] = collect(
                engine, WalletService.expire_stale_deposits, stop_on="UPDATE"
            )
            report["queries"] = {}
            for label, entries in queries.items():
                report["queries"][label] = []
                for sql, params in entries:
                    plan = explain(connection, sql, params)
                    result = {"sql": sql, "parameters": params, "summary": summary(plan), "plan": plan}
                    report["queries"][label].append(result)
                    print(label, result["summary"], flush=True)
            pending_after = connection.execute(
                "SELECT count(*) FROM payment_orders WHERE status = 'PENDING'"
            ).fetchone()[0]
            if pending_before != pending_after:
                raise RuntimeError("Pending order count changed across rollback plan")
            report["pending_orders_before_and_after_update_plan"] = [pending_before, pending_after]
            args.output.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
