"""Bounded maintenance reports. Only wallet scan progress is persisted.

Examples: python -m app.workers.maintenance wallet-reconciliation --limit 100
          python -m app.workers.maintenance market-report --since 2026-01-01T00:00:00
"""
from __future__ import annotations

import argparse
import json
import signal
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert

from app.config import settings
from app.database import SessionLocal, verify_database_ready
from app.models.wallet import Wallet, WalletReconciliationProgress
from app.services.market_analysis_service import MarketAnalysisService
from app.services.wallet_ledger_service import WalletLedgerService


# Check the time budget between groups even when --limit is large.
_SCAN_GROUP_SIZE = 100


def wallet_reconciliation(limit: int, timeout_seconds: int) -> dict:
    """Scan one ID-ordered page. A failed transaction retries from its previous cursor."""
    if not 1 <= limit <= 1000 or not 1 <= timeout_seconds <= 300:
        raise ValueError("limit must be 1..1000 and timeout_seconds must be 1..300")
    # Leave time to commit a partially scanned page before the CLI's hard alarm.
    deadline = time.monotonic() + timeout_seconds - min(1, timeout_seconds / 10)
    mismatches = []
    checked = 0
    with SessionLocal() as session, session.begin():
        session.execute(text("SELECT set_config('statement_timeout', :timeout, true)"),
                        {"timeout": f"{timeout_seconds * 1000}ms"})
        # Serialize overlapping jobs without taking locks on wallets or ledger rows.
        session.execute(insert(WalletReconciliationProgress).values(id=1).on_conflict_do_nothing())
        progress = session.get(WalletReconciliationProgress, 1, with_for_update=True)
        if progress.pass_max_id is None:
            # Freeze this pass's upper bound so growth cannot postpone completion.
            progress.pass_total, progress.pass_max_id = session.execute(
                select(func.count(Wallet.id), func.coalesce(func.max(Wallet.id), 0))
            ).one()
            progress.pass_checked = 0

        wallet_ids = session.scalars(select(Wallet.id).where(
            Wallet.id > progress.cursor_wallet_id, Wallet.id <= progress.pass_max_id
        ).order_by(Wallet.id).limit(limit + 1)).all()
        page = wallet_ids[:limit]
        for start in range(0, len(page), _SCAN_GROUP_SIZE):
            if time.monotonic() >= deadline:
                break
            group = page[start:start + _SCAN_GROUP_SIZE]
            results = WalletLedgerService.reconcile(session, wallet_ids=group)
            mismatches.extend(row for row in results if row["mismatches"])
            checked += len(results)
            progress.cursor_wallet_id = group[-1]

        progress.pass_checked += checked
        complete = not wallet_ids or progress.cursor_wallet_id == wallet_ids[-1]
        now = session.scalar(select(func.clock_timestamp()))
        if complete:
            progress.last_full_pass_at = now
            progress.pass_max_id = None
            progress.cursor_wallet_id = 0

        last = progress.last_full_pass_at
        total = progress.pass_total
        coverage = {"checked": progress.pass_checked, "total": total,
                    "percent": round(100 * progress.pass_checked / total, 2) if total else 100}
        return {
            "kind": "wallet_reconciliation", "checked": checked, "truncated": not complete,
            "cursor_wallet_id": progress.cursor_wallet_id, "pass_complete": complete,
            "coverage": coverage, "mismatches": mismatches,
            "last_full_pass_at": last.isoformat() if last else None,
            "last_full_pass_age_seconds": max(0, int((now - last).total_seconds())) if last else None,
        }


def market_report(start: datetime | None, end: datetime | None, timeout_seconds: int) -> dict:
    with SessionLocal() as session:
        session.execute(text("SELECT set_config('statement_timeout', :timeout, true)"),
                        {"timeout": f"{timeout_seconds * 1000}ms"})
        return {"kind": "market_report", **MarketAnalysisService.get_report(session, start, end)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Bounded maintenance reports")
    parser.add_argument("command", choices=("wallet-reconciliation", "market-report"))
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--timeout-seconds", type=int, default=30)
    parser.add_argument("--since", type=datetime.fromisoformat)
    parser.add_argument("--until", type=datetime.fromisoformat)
    parser.add_argument("--window-hours", type=int, default=24)
    args = parser.parse_args()
    if not 1 <= args.limit <= 1000 or not 1 <= args.timeout_seconds <= 300:
        parser.error("limit must be 1..1000 and timeout-seconds must be 1..300")
    if args.since and args.until and args.since >= args.until:
        parser.error("--since must be earlier than --until")
    if not 1 <= args.window_hours <= 24 * 365:
        parser.error("window-hours must be 1..8760")
    owner = (settings.WALLET_RECONCILIATION_OWNER if args.command == "wallet-reconciliation"
             else settings.MARKET_REPORT_OWNER)
    if owner != "render":
        print(json.dumps({"kind": args.command, "status": "owner_mismatch", "owner": owner}))
        return
    previous_handler = None
    if hasattr(signal, "SIGALRM"):
        previous_handler = signal.signal(signal.SIGALRM,
            lambda *_: (_ for _ in ()).throw(TimeoutError("maintenance wall-clock timeout")))
        signal.alarm(args.timeout_seconds)
    try:
        if args.command == "wallet-reconciliation":
            result = wallet_reconciliation(args.limit, args.timeout_seconds)
        else:
            end = args.until or datetime.now(timezone.utc).replace(tzinfo=None)
            start = args.since or end - timedelta(hours=args.window_hours)
            result = market_report(start, end, args.timeout_seconds)
        print(json.dumps(result, default=str, sort_keys=True))
    finally:
        if hasattr(signal, "SIGALRM"):
            signal.alarm(0)
            signal.signal(signal.SIGALRM, previous_handler)


if __name__ == "__main__":
    verify_database_ready()
    main()
