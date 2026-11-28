"""One place that answers 'what time is it?'. Tests/simulations override it, so a
30-minute game session can be replayed in milliseconds. All datetimes are naive UTC."""
from datetime import datetime, timezone
from typing import Optional

_override: Optional[datetime] = None


def utcnow() -> datetime:
    return _override if _override is not None else datetime.now(timezone.utc).replace(tzinfo=None)


def set_now(value: Optional[datetime]) -> None:
    global _override
    _override = value
