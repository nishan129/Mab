"""Bounded, read-only one-off reconciliation and reporting commands.

Examples: python -m app.workers.maintenance wallet-reconciliation --limit 100
          python -m app.workers.maintenance market-report --since 2026-01-01T00:00:00
"""
from __future__ import annotations

import argparse
import json
import signal
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, text

from app.config import settings
from app.database import SessionLocal
from app.models.wallet import Wallet
from app.services.market_analysis_service import MarketAnalysisService
from app.services.wallet_ledger_service import WalletLedgerService


def wallet_reconciliation(limit: int, timeout_seconds: int) -> dict:
    deadline = time.monotonic() + timeout_seconds
    report = []
    with SessionLocal() as session:
        session.execute(text("SELECT set_config('statement_timeout', :timeout, true)"),
                        {"timeout": f"{timeout_seconds * 1000}ms"})
        wallet_ids = session.execute(select(Wallet.id).order_by(Wallet.id).limit(limit)).scalars().all()
        for wallet_id in wallet_ids:
            if time.monotonic() >= deadline:
                break
            report.extend(WalletLedgerService.reconcile(session, wallet_id))
    return {"kind": "wallet_reconciliation", "checked": len(report), "truncated": len(report) >= limit,
            "mismatches": [row for row in report if row["mismatches"]]}


def market_report(start: datetime | None, end: datetime | None, timeout_seconds: int) -> dict:
    with SessionLocal() as session:
        session.execute(text("SELECT set_config('statement_timeout', :timeout, true)"),
                        {"timeout": f"{timeout_seconds * 1000}ms"})
        return {"kind": "market_report", **MarketAnalysisService.get_report(session, start, end)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Bounded read-only maintenance reports")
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
    main()
