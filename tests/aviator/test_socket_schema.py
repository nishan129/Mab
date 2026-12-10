import pytest
from pydantic import ValidationError

from app.schemas.aviator_schemas import AviatorSocketMessage


def test_socket_schema_accepts_ping_and_round_bound_cashout():
    assert AviatorSocketMessage.model_validate({"t": "ping", "c": 42}).t == "ping"
    message = AviatorSocketMessage.model_validate({"t": "cashout", "rid": 17,
        "slot": 2, "request_id": "1234567890123456"})
    assert message.rid == 17 and message.slot == 2


@pytest.mark.parametrize("payload", [
    {"t": "cashout", "slot": 1},
    {"t": "bet", "slot": 3, "amount": 5},
    {"t": "bet", "slot": 1, "amount": 0},
    {"t": "unknown"},
])
def test_socket_schema_rejects_malformed_actions(payload):
    with pytest.raises(ValidationError):
        AviatorSocketMessage.model_validate(payload)
