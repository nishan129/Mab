import json
import pytest
from starlette.testclient import TestClient
from app.main import app
from app.core.security import create_access_token


def test_websocket_lifecycle():
    client = TestClient(app)
    token = create_access_token(subject=1084920, role="PLAYER", mobile="919876543210")

    # Connect to WebSocket Gateway
    with client.websocket_connect(f"/ws/og/ws/{token}") as websocket:
        # Send PING heartbeat
        websocket.send_text("ping")
        pong = websocket.receive_text()
        assert pong == "pong"

        # Send JSON INIT event
        init_msg = {
            "code": "INIT",
            "data": {
                "loginVersion": "13.5.7",
                "loginDevice": "TestDevice | 862x692",
                "language": "en-US"
            }
        }
        websocket.send_text(json.dumps(init_msg))
        resp_text = websocket.receive_text()
        resp_data = json.loads(resp_text)
        assert resp_data["code"] == "INIT"
        assert resp_data["data"]["version"] == "13.5.7"
        assert resp_data["data"]["homeGameDataMd5"] is not None
