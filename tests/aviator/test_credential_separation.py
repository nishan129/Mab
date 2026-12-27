import uuid
from datetime import datetime, timezone
from decimal import Decimal

import jwt
import pytest
from starlette.websockets import WebSocketDisconnect

from app.config import settings
from app.core.security import create_access_token
from app.core.websocket_manager import ws_manager
from app.models.aviator_redis import AviatorRedisRound
from app.models.user import User
from app.models.wallet import Wallet
from app.services.auth_service import AuthService


@pytest.fixture
def credentials(client, db_session, monkeypatch):
    monkeypatch.setattr(ws_manager, "_redis", None)
    user = User(mobile=f"919{uuid.uuid4().int % 10**9:09d}", role="PLAYER",
                status="ACTIVE", age_verified=True, state="Maharashtra")
    db_session.add(user)
    db_session.flush()
    db_session.add(Wallet(user_id=user.id, cash_balance=Decimal("100")))
    db_session.add(AviatorRedisRound(round_id=1, state="BETTING",
        betting_ends_at_ms=int(datetime.now(timezone.utc).timestamp() * 1000) + 30_000,
        server_seed_hash="a" * 64, client_seed="test-seed", nonce=1, crash_point=2))
    db_session.commit()
    family = str(uuid.uuid4())
    refresh = AuthService.issue_refresh_token(db_session, user.id, family, None, None)
    access = create_access_token(user.id, family_id=family)
    response = client.get("/api/aviator/ws-ticket", headers={"Authorization": f"Bearer {access}"})
    assert response.status_code == 200
    return access, refresh, response.json()["data"]["ticket"]


def test_http_auth_rejects_aviator_ticket_and_refresh_token(client, credentials):
    access, refresh, ticket = credentials
    for token, expected in ((ticket, 401), (refresh, 401), (access, 200)):
        response = client.get("/api/aviator/ws-ticket", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == expected


def test_http_auth_requires_both_access_claims(client, credentials):
    access, _, _ = credentials
    for claim, value in (("purpose", "ws_ticket"), ("aud", "aviator_ws"),
                         ("aud", ["sat_api"]), ("purpose", None), ("aud", None),
                         ("exp", None), ("sub", None)):
        claims = jwt.decode(access, options={"verify_signature": False})
        if value is None:
            claims.pop(claim)
        else:
            claims[claim] = value
        invalid = jwt.encode(claims, settings.SECRET_KEY.get_secret_value(), algorithm=settings.ALGORITHM)
        response = client.get("/api/aviator/ws-ticket", headers={"Authorization": f"Bearer {invalid}"})
        assert response.status_code == 401


@pytest.mark.parametrize("credential", ["access_query", "access_cookie", "missing"])
def test_aviator_socket_requires_its_ticket(client, credentials, credential):
    access, _, _ = credentials
    url = "/ws/aviator"
    if credential == "access_query":
        url += f"?ticket={access}"
    elif credential == "access_cookie":
        client.cookies.set(settings.AUTH_COOKIE_NAME, access)
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect(url) as socket:
            socket.receive_json()
    assert exc.value.code == 4401


def test_aviator_socket_accepts_its_ticket(client, credentials):
    access, _, ticket = credentials
    access_claims = jwt.decode(access, options={"verify_signature": False})
    assert (access_claims["purpose"], access_claims["aud"]) == ("access", "sat_api")
    ticket_claims = jwt.decode(ticket, options={"verify_signature": False})
    assert (ticket_claims["purpose"], ticket_claims["aud"]) == ("ws_ticket", "aviator_ws")
    with client.websocket_connect(f"/ws/aviator?ticket={ticket}") as socket:
        snapshot = socket.receive_json()
        if snapshot.get("code") == "AVIATOR_EVENT":
            snapshot = socket.receive_json()
        assert snapshot["t"] == "state"
        assert snapshot["balance"] == 100


@pytest.mark.parametrize(("claim", "value"), [
    ("purpose", None), ("purpose", "access"), ("aud", None), ("aud", "generic_ws"),
])
def test_aviator_socket_requires_both_ticket_claims(client, credentials, claim, value):
    _, _, ticket = credentials
    claims = jwt.decode(ticket, options={"verify_signature": False})
    if value is None:
        claims.pop(claim)
    else:
        claims[claim] = value
    invalid = jwt.encode(claims, settings.SECRET_KEY.get_secret_value(), algorithm=settings.ALGORITHM)
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect(f"/ws/aviator?ticket={invalid}") as socket:
            socket.receive_json()
    assert exc.value.code == 4401


def test_aviator_socket_rejects_ticket_after_session_revocation(client, credentials, db_session):
    access, _, ticket = credentials
    assert AuthService.logout(access, db_session)
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect(f"/ws/aviator?ticket={ticket}") as socket:
            socket.receive_json()
    assert exc.value.code == 4401


def test_refresh_endpoint_checks_credential_type_and_rotates(client, credentials):
    access, refresh, ticket = credentials
    for invalid in (access, ticket):
        client.cookies.set(settings.REFRESH_COOKIE_NAME, invalid, path="/api/auth/refresh")
        assert client.post("/api/auth/refresh").status_code == 401
    client.cookies.set(settings.REFRESH_COOKIE_NAME, refresh, path="/api/auth/refresh")
    response = client.post("/api/auth/refresh")
    assert response.status_code == 200
    replacement = response.cookies[settings.REFRESH_COOKIE_NAME]
    assert replacement != refresh
    for original in (refresh, replacement):
        claims = jwt.decode(original, options={"verify_signature": False})
        assert claims["purpose"] == "refresh"
        assert claims["aud"] == "sat_auth_refresh"
    assert client.get("/api/aviator/ws-ticket").status_code == 200
