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
import re
from urllib.parse import urlsplit, urlencode, urlunsplit

import httpx
import websockets

API = os.getenv("SAT_API_URL", "").rstrip("/")
WS = os.getenv("SAT_WS_URL", "")
TOKENS = [item.strip() for item in os.getenv("SAT_TOKENS", "").split(",") if item.strip()]
BET_PATH = os.getenv("SAT_BET_PATH", "/api/cricket/bet")
BET_JSON = os.getenv("SAT_BET_JSON")

async def hold_socket(token: str, duration: int = 60):
    async with httpx.AsyncClient(base_url=API, timeout=15) as client:
        response = await client.get("/api/ws-ticket", headers={"Token": token})
        ticket = response.json().get("data", {}).get("ticket")
        if response.status_code != 200 or not ticket:
            raise RuntimeError(f"WebSocket ticket issue failed ({response.status_code})")
    parts = urlsplit(WS)
    url = urlunsplit((parts.scheme, parts.netloc, "/ws", urlencode({"ticket": ticket}), ""))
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
    if os.getenv("PHASE7_TARGET_ENV") != "staging" or os.getenv("PHASE7_STAGING_CONFIRM") != "ONLY-STAGING":
        raise SystemExit("Phase 7 load requires PHASE7_TARGET_ENV=staging and PHASE7_STAGING_CONFIRM=ONLY-STAGING")
    allowed_hosts = {host.strip().lower() for host in os.getenv("STAGING_ALLOWED_HOSTS", "").split(",") if host.strip()}
    for label, raw, scheme in (("SAT_API_URL", API, "https"), ("SAT_WS_URL", WS, "wss")):
        parsed = urlsplit(raw)
        if (parsed.scheme != scheme or not parsed.hostname or parsed.hostname.lower() not in allowed_hosts
                or re.search(r"(^|[.-])(prod|production|live)([.-]|$)", parsed.hostname, re.IGNORECASE)):
            raise SystemExit(f"{label} must use an exact staging-allowlisted {scheme} hostname")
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
