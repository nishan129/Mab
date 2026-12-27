"""Bounded expiry recovery for Road Crossing rounds in the existing database."""
from __future__ import annotations

import json
import logging

from app.core.observability import initialize_sentry
from app.database import SessionLocal, engine, verify_database_ready
from app.services.road_crossing_service import recover_expired_rounds

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("road_crossing_recovery")


def main() -> int:
    initialize_sentry()
    try:
        recovered = recover_expired_rounds(SessionLocal, limit=50)
        print(json.dumps({"kind": "road_crossing_recovery", "recovered": recovered}, sort_keys=True))
        return 0
    except Exception:
        logger.exception("Road Crossing expiry recovery failed")
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    verify_database_ready()
    raise SystemExit(main())
