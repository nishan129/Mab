"""Render Cron caller for the protected lottery tick endpoint."""
from __future__ import annotations

import logging
import sys

import httpx

from app.config import settings
from app.core.observability import initialize_sentry

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("lottery_tick_cron")


def main() -> int:
    initialize_sentry()
    if not settings.LOTTERY_RENDER_CRON_ENABLED:
        logger.info("lottery Render cron disabled by LOTTERY_RENDER_CRON_ENABLED")
        return 0
    if not settings.LOTTERY_CRON_SECRET or not settings.LOTTERY_TICK_API_URL:
        logger.error("LOTTERY_CRON_SECRET and LOTTERY_TICK_API_URL are required")
        return 2
    url = settings.LOTTERY_TICK_API_URL.rstrip("/")
    if not url.endswith("/api/v1/lottery/cron/tick"):
        url += "/api/v1/lottery/cron/tick"
    try:
        response = httpx.post(url, headers={
            "X-Cron-Secret": settings.LOTTERY_CRON_SECRET.get_secret_value(),
            "X-Scheduler-Owner": "render",
        }, timeout=httpx.Timeout(25.0, connect=5.0))
        response.raise_for_status()
        result = response.json().get("data", {})
        logger.info("lottery tick result status=%s events=%s settlements=%s",
                    result.get("status", "unknown"), result.get("eventCount", 0),
                    result.get("settlementCount", 0))
        return 0
    except Exception as exc:
        logger.exception("Render lottery tick request failed")
        try:
            import sentry_sdk
            sentry_sdk.capture_exception(exc)
        except Exception:
            logger.exception("Could not report lottery cron failure to Sentry")
        return 1


if __name__ == "__main__":
    sys.exit(main())
