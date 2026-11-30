"""Deposit provider boundary for manual UTR and gateway-backed payments."""
import hashlib
import hmac
from typing import Any, Protocol

from sqlalchemy.orm import Session


class PaymentProvider(Protocol):
    name: str

    def create_deposit_order(self, service: Any, session: Session, user_id: int, request: Any,
                             idempotency_key: str | None = None): ...

    def verify_webhook(self, raw_body: bytes, signature: str, secret: str) -> bool: ...


class ManualUtrProvider:
    name = "manual_utr"

    def create_deposit_order(self, service, session, user_id, request, idempotency_key=None):
        return service._create_manual_deposit_order(session, user_id, request, idempotency_key)

    def verify_webhook(self, raw_body: bytes, signature: str, secret: str) -> bool:
        return False


class StubGatewayProvider:
    name = "stub_gateway"
    channel = "STUB_GATEWAY"

    def create_deposit_order(self, service, session, user_id, request, idempotency_key=None):
        return service._create_stub_gateway_order(session, user_id, request, idempotency_key)

    def verify_webhook(self, raw_body: bytes, signature: str, secret: str) -> bool:
        expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        supplied = (signature or "").strip().lower()
        if supplied.startswith("sha256="):
            supplied = supplied[7:]
        return hmac.compare_digest(expected, supplied)


MANUAL_UTR_PROVIDER = ManualUtrProvider()
STUB_GATEWAY_PROVIDER = StubGatewayProvider()


def provider_for_channel(channel: str) -> PaymentProvider:
    if channel.upper() == STUB_GATEWAY_PROVIDER.channel:
        return STUB_GATEWAY_PROVIDER
    return MANUAL_UTR_PROVIDER
