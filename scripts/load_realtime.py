"""Small authenticated concurrency probe for SAT.

Set SAT_API_URL, SAT_WS_URL and SAT_TOKENS (comma-separated existing JWTs).
Optional SAT_BET_PATH and SAT_BET_JSON enable one wager per token; supply a
separate account/token per simulated user and a valid idempotent bet payload.
"""
import asyncio
import json
import os
import time
import uuid

import httpx
import websockets

API = os.getenv("SAT_API_URL", "https://mab-7lc3.onrender.com").rstrip("/")
WS = os.getenv("SAT_WS_URL", "wss://mab-7lc3.onrender.com/ws")
TOKENS = [item.strip() for item in os.getenv("SAT_TOKENS", "").split(",") if item.strip()]
BET_PATH = os.getenv("SAT_BET_PATH", "/api/cricket/bet")
BET_JSON = os.getenv("SAT_BET_JSON")

async def hold_socket(token: str, duration: int = 60):
    url = f"{WS}?token={token}"
    async with websockets.connect(url, ping_interval=20, ping_timeout=10) as socket:
        started = time.monotonic()
        messages = 0
        while time.monotonic() - started < duration:
            try:
                await asyncio.wait_for(socket.recv(), timeout=1)
                messages += 1
            except asyncio.TimeoutError:
                continue
        return messages

async def place_bet(client: httpx.AsyncClient, token: str):
    payload = json.loads(BET_JSON)
    payload["idempotencyKey"] = uuid.uuid4().hex + uuid.uuid4().hex
    started = time.monotonic()
    response = await client.post(BET_PATH, headers={"Token": token}, json=payload)
    return response.status_code, round((time.monotonic() - started) * 1000, 1)

async def main():
    if len(TOKENS) < 2:
        raise SystemExit("Provide at least 2 existing user JWTs in SAT_TOKENS.")
    tokens = TOKENS[:50]
    print(f"Starting {len(tokens)} WebSocket clients against {WS}")
    socket_task = asyncio.gather(*(hold_socket(token) for token in tokens))
    if BET_JSON:
        async with httpx.AsyncClient(base_url=API, timeout=15) as client:
            results = await asyncio.gather(*(place_bet(client, token) for token in tokens), return_exceptions=True)
        valid = [item for item in results if isinstance(item, tuple)]
        print(f"Bet responses: {valid}")
    messages = await socket_task
    print(f"WebSocket connections completed; messages received per client: {messages}")

if __name__ == "__main__":
    asyncio.run(main())
