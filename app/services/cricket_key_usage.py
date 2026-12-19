"""Postgres request reservations for independently authorized CricketData keys.

Each attempt consumes one hit before network I/O. A crash or ambiguous timeout
can overcount by one, but cannot return an already spent hit to the budget.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import logging

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models.cricket import CricketKeyUsage

logger = logging.getLogger("cricket_service")


class KeyBudget:
    def __init__(self, bind, keys):
        self.bind = bind
        self.keys = {sha256(key.encode()).hexdigest(): key for key in keys}
        self.used = 0
        self.remaining = min(1000, 100 * len(self.keys))

    @contextmanager
    def _locked(self, day):
        with Session(self.bind, join_transaction_mode="create_savepoint") as db, db.begin():
            # Serialize the day, including the first insert and config changes.
            db.execute(text("SELECT pg_advisory_xact_lock(7317003, :day)"), {"day": day.toordinal()})
            rows = {r.fingerprint: r for r in db.scalars(
                select(CricketKeyUsage).where(CricketKeyUsage.day == day).with_for_update()
            )}
            for fingerprint in self.keys:
                if fingerprint not in rows:
                    row = CricketKeyUsage(day=day, fingerprint=fingerprint, hits=0, ceiling=100)
                    db.add(row)
                    rows[fingerprint] = row
            yield rows
            self.used = sum(r.hits for r in rows.values())
            self.remaining = max(0, min(1000 - self.used, sum(
                max(0, rows[f].ceiling - rows[f].hits) for f in self.keys
            )))

    def reserve(self):
        day = datetime.now(timezone.utc).date()
        with self._locked(day) as rows:
            if sum(r.hits for r in rows.values()) >= 1000:
                return None
            for fingerprint, key in self.keys.items():
                row = rows[fingerprint]
                if row.hits < row.ceiling:
                    row.hits += 1
                    logger.info("CricketData reservation key=%s hits=%d limit=%d",
                                fingerprint[:8], row.hits, row.ceiling)
                    return day, fingerprint, key
        return None

    def reconcile(self, reservation, used, limit, exhausted=False):
        day, fingerprint, _ = reservation
        with self._locked(day) as rows:
            row = rows[fingerprint]
            if limit is not None:
                row.ceiling = min(row.ceiling, limit)
            if used is not None:
                row.hits = max(row.hits, min(100, used))
            if exhausted:
                row.ceiling = min(row.ceiling, row.hits)
