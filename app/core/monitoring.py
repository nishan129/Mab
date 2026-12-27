import hmac

from fastapi import Header, HTTPException

from app.config import settings


def validate_monitoring_settings() -> None:
    """Require the monitoring secret only in processes that expose metrics routes."""
    if settings.ENVIRONMENT != "production":
        return

    token = settings.MONITORING_TOKEN.get_secret_value() if settings.MONITORING_TOKEN else ""
    signing_key = settings.SECRET_KEY.get_secret_value()
    if (len(token.encode("utf-8")) < 32 or not token.isascii()
            or token != token.strip() or len(set(token)) < 16 or token == signing_key):
        raise RuntimeError(
            "MONITORING_TOKEN must be a unique, strong ASCII secret of at least 32 bytes in production"
        )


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
