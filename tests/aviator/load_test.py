"""500-client Aviator WebSocket cashout RTT probe.

Requires one unique short-lived ticket per client and an active bet for each ticket.
Tickets are read from a JSON string array. The script never creates or alters bets.
"""
import argparse
import asyncio
import json
import os
import re
import time
import uuid
from urllib.parse import urlsplit

import websockets


def percentile(samples: list[float], percent: float) -> float:
    ordered = sorted(samples)
    if not ordered:
        return float("nan")
    index = round((len(ordered) - 1) * percent)
    return ordered[index]


async def sample(url: str, ticket: str, round_id: int, panel: int, timeout: float) -> tuple[float | None, str | None]:
    endpoint = f"{url}{'&' if '?' in url else '?'}ticket={ticket}"
    request_id = str(uuid.uuid4())
    try:
        async with websockets.connect(endpoint, compression=None, open_timeout=timeout,
                                      close_timeout=1, ping_interval=None) as ws:
            # Wait for the initial state snapshot before issuing one server-authoritative action.
            while True:
                message = json.loads(await asyncio.wait_for(ws.recv(), timeout=timeout))
                if message.get("t") == "state":
                    break
            started = time.perf_counter()
            await ws.send(json.dumps({"t": "cashout", "rid": round_id, "slot": panel,
                                      "request_id": request_id, "idempotency_key": request_id}))
            while True:
                message = json.loads(await asyncio.wait_for(ws.recv(), timeout=timeout))
                if message.get("request_id") == request_id:
                    elapsed = (time.perf_counter() - started) * 1000
                    if message.get("t") == "ack":
                        return elapsed, None
                    return elapsed, str(message.get("msg", "action rejected"))
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ws-url", required=True, help="e.g. wss://backend.example/ws/aviator")
    parser.add_argument("--tickets-json", required=True, help="JSON file containing one unique ticket per client")
    parser.add_argument("--round-id", required=True, type=int)
    parser.add_argument("--panel", default=1, type=int, choices=(1, 2))
    parser.add_argument("--clients", default=500, type=int)
    parser.add_argument("--timeout", default=15, type=float)
    args = parser.parse_args()
    if os.environ.get("PHASE7_TARGET_ENV") != "staging" or os.environ.get("PHASE7_STAGING_CONFIRM") != "ONLY-STAGING":
        parser.error("Phase 7 Aviator load requires PHASE7_TARGET_ENV=staging and PHASE7_STAGING_CONFIRM=ONLY-STAGING")
    allowed_hosts = {host.strip().lower() for host in os.environ.get("STAGING_ALLOWED_HOSTS", "").split(",") if host.strip()}
    parsed_url = urlsplit(args.ws_url)
    if (parsed_url.scheme != "wss" or not parsed_url.hostname or parsed_url.hostname.lower() not in allowed_hosts
            or re.search(r"(^|[.-])(prod|production|live)([.-]|$)", parsed_url.hostname, re.IGNORECASE)):
        parser.error("--ws-url must be a WSS URL on the exact staging hostname allowlist")
    with open(args.tickets_json, encoding="utf-8") as source:
        tickets = json.load(source)
    if not isinstance(tickets, list) or len(tickets) < args.clients:
        parser.error("tickets JSON must contain at least --clients unique valid ticket strings")
    samples = await asyncio.gather(*(sample(args.ws_url, ticket, args.round_id,
        args.panel, args.timeout) for ticket in tickets[:args.clients]))
    latencies = [latency for latency, _ in samples if latency is not None]
    errors = [error for _, error in samples if error]
    print(json.dumps({"clients": args.clients, "successful_responses": len(latencies),
        "errors": len(errors), "p50_ms": percentile(latencies, .50),
        "p95_ms": percentile(latencies, .95), "p99_ms": percentile(latencies, .99),
        "error_samples": errors[:10]}, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
