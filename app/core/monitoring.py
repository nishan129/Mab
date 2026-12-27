import hmac

from fastapi import Header, HTTPException

from app.config import settings


def require_monitoring_token(
    supplied: str | None = Header(default=None, alias="X-Monitoring-Token", max_length=512),
) -> None:
    configured = settings.MONITORING_TOKEN
    if configured is None:
        raise HTTPException(status_code=503, detail="Monitoring access is not configured")

    expected_bytes = configured.get_secret_value().encode("utf-8")
    supplied_bytes = (supplied or "").encode("utf-8")
    if not hmac.compare_digest(supplied_bytes, expected_bytes):
        raise HTTPException(status_code=401, detail="Monitoring token is required")
