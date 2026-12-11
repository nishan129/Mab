"""Staging-only gateway load probes: fanout, synchronized reconnect, slow reads, and limits."""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import time
from urllib.parse import urlencode, urlsplit, urlunsplit

import httpx
import websockets

try:
    from .phase7_safety import staging_url, test_users
except ImportError:
    from phase7_safety import staging_url, test_users


def percentile(values: list[float], fraction: float) -> float | None:
    ordered = sorted(values)
    if not ordered:
        return None
    return ordered[max(0, math.ceil(len(ordered) * fraction) - 1)]


def socket_url(base: str, ticket: str) -> str:
    parts = urlsplit(base)
    return urlunsplit((parts.scheme, parts.netloc, "/ws", urlencode({"ticket": ticket}), ""))


async def _login(client: httpx.AsyncClient, user: dict[str, str]) -> None:
    login = await client.post("/api/account/phone/login", json={
        "phone": user["phone"], "pwd": user["pwd"], "isLogin": True,
    })
    if login.status_code != 200 or login.json().get("status") != 200:
        raise RuntimeError(f"login failed status={login.status_code}")


async def _ticket(client: httpx.AsyncClient) -> str:
    ticket_response = await client.get("/api/ws-ticket")
    payload = ticket_response.json()
    ticket = payload.get("data", {}).get("ticket")
    if ticket_response.status_code != 200 or payload.get("status") != 200 or not ticket:
        raise RuntimeError(f"ticket issuance failed status={ticket_response.status_code}")
    return ticket


async def _connect(client: httpx.AsyncClient, ws_base: str,
                   timeout: float, max_queue: int):
    ticket_started = time.perf_counter()
    ticket = await _ticket(client)
    ticket_ms = (time.perf_counter() - ticket_started) * 1000
    connect_started = time.perf_counter()
    socket = await websockets.connect(socket_url(ws_base, ticket), open_timeout=timeout,
        close_timeout=1, ping_interval=None, max_queue=max_queue)
    connect_ms = (time.perf_counter() - connect_started) * 1000
    await socket.send(json.dumps({"code": "INIT"}))
    return socket, ticket_ms, connect_ms


async def _poll_public_event(api_base: str, stop: asyncio.Event, poll_seconds: float):
    async with httpx.AsyncClient(base_url=api_base, timeout=10) as client:
        while not stop.is_set():
            try:
                await client.get("/api/v1/lottery/current-period", params={"gameType": "wingo_1min"})
            except Exception:
                pass
            try:
                await asyncio.wait_for(stop.wait(), timeout=poll_seconds)
            except asyncio.TimeoutError:
                pass


async def _fanout_client(index: int, user: dict[str, str], api_base: str, ws_base: str,
                         duration: float, slow: bool, timeout: float, totals: dict):
    async with httpx.AsyncClient(base_url=api_base, timeout=15) as http:
        try:
            await _login(http, user)
            socket, ticket_ms, connect_ms = await _connect(http, ws_base, timeout, 1 if slow else 32)
            totals["ticket_ms"].append(ticket_ms)
            totals["connect_ms"].append(connect_ms)
            totals["accepted"] += 1
            end = time.monotonic() + duration
            async with socket:
                # Read INIT once, then designated slow clients stop draining their queue.
                try:
                    await asyncio.wait_for(socket.recv(), timeout=timeout)
                except Exception:
                    totals["errors"] += 1
                    return
                if slow:
                    await asyncio.sleep(duration)
                    return
                while time.monotonic() < end:
                    try:
                        raw = await asyncio.wait_for(socket.recv(), timeout=max(.1, end - time.monotonic()))
                    except asyncio.TimeoutError:
                        break
                    except Exception:
                        totals["errors"] += 1
                        break
                    totals["messages"] += 1
                    try:
                        message = json.loads(raw)
                        if message.get("code") == "LOTTERY_RESULT":
                            totals["fanout_receipts"] += 1
                    except (ValueError, TypeError):
                        pass
        except Exception as exc:
            totals["errors"] += 1
            totals["error_types"].append(type(exc).__name__)


async def _reconnect_client(index: int, user: dict[str, str], api_base: str, ws_base: str,
                            timeout: float, first_connected: asyncio.Event,
                            ready_count: list[int], all_clients: int, counts_lock: asyncio.Lock,
                            totals: dict):
    async with httpx.AsyncClient(base_url=api_base, timeout=15) as http:
        try:
            await _login(http, user)
            socket, ticket_ms, connect_ms = await _connect(http, ws_base, timeout, 32)
            totals["ticket_ms"].append(ticket_ms)
            totals["connect_ms"].append(connect_ms)
            totals["accepted"] += 1
            await socket.recv()
            ready_count[0] += 1
            if ready_count[0] >= all_clients:
                first_connected.set()
            await asyncio.wait_for(first_connected.wait(), timeout=timeout * 4)
            await socket.close()
            reconnect_started = time.perf_counter()
            socket2, ticket2_ms, connect2_ms = await _connect(http, ws_base, timeout, 32)
            totals["ticket_ms"].append(ticket2_ms)
            totals["reconnect_ms"].append((time.perf_counter() - reconnect_started) * 1000)
            totals["reconnect_handshake_ms"].append(connect2_ms)
            totals["accepted"] += 1
            async with socket2:
                await asyncio.wait_for(socket2.recv(), timeout=timeout)
        except Exception as exc:
            totals["errors"] += 1
            totals["error_types"].append(type(exc).__name__)


async def _limit_client(user: dict[str, str], api_base: str, ws_base: str,
                        timeout: float, hold: float, totals: dict):
    async with httpx.AsyncClient(base_url=api_base, timeout=15) as http:
        try:
            await _login(http, user)
            socket, ticket_ms, connect_ms = await _connect(http, ws_base, timeout, 4)
            totals["ticket_ms"].append(ticket_ms)
            totals["connect_ms"].append(connect_ms)
            totals["accepted"] += 1
            async with socket:
                await asyncio.sleep(hold)
        except websockets.exceptions.InvalidStatus as exc:
            totals["rejected"] += 1
        except Exception as exc:
            totals["errors"] += 1
            totals["error_types"].append(type(exc).__name__)


async def run(args):
    api_base = staging_url(os.environ.get("API_BASE_URL"), "API_BASE_URL", "https")
    ws_base = staging_url(os.environ.get("WS_BASE_URL"), "WS_BASE_URL", "wss")
    users = test_users(args.users_file or os.environ.get("STAGING_TEST_USERS_FILE"))
    if args.clients > len(users) and not args.same_user:
        raise ValueError("Need one pre-provisioned unique test account per client, or pass --same-user for per-user limit checks")
    totals = {"accepted": 0, "rejected": 0, "errors": 0, "messages": 0,
        "fanout_receipts": 0, "ticket_ms": [], "connect_ms": [], "reconnect_ms": [],
        "reconnect_handshake_ms": [], "error_types": []}
    timeout = args.timeout

    if args.mode == "reconnect":
        barrier = asyncio.Event()
        ready_count = [0]
        lock = asyncio.Lock()
        jobs = [_reconnect_client(i, users[0] if args.same_user else users[i], api_base,
            ws_base, timeout, barrier, ready_count, args.clients, lock, totals)
            for i in range(args.clients)]
        await asyncio.gather(*jobs)
    elif args.mode in {"fanout", "slow"}:
        stop = asyncio.Event()
        trigger = asyncio.create_task(_poll_public_event(api_base, stop, args.trigger_poll_seconds))
        slow_count = args.slow_clients if args.mode == "slow" else 0
        jobs = [_fanout_client(i, users[i], api_base, ws_base, args.duration,
            i < slow_count, timeout, totals) for i in range(args.clients)]
        await asyncio.gather(*jobs)
        stop.set()
        await trigger
    else:
        jobs = [_limit_client(users[0] if args.same_user else users[i], api_base,
            ws_base, timeout, args.duration, totals) for i in range(args.clients)]
        await asyncio.gather(*jobs)

    for name, values in (("ticket_issue_ms", totals["ticket_ms"]),
                         ("ws_connect_ms", totals["connect_ms"]),
                         ("reconnect_recovery_ms", totals["reconnect_ms"]),
                         ("reconnect_handshake_ms", totals["reconnect_handshake_ms"])):
        totals[name] = {"p50": percentile(values, .50), "p95": percentile(values, .95),
                        "p99": percentile(values, .99), "samples": len(values)}
    errors = totals["errors"] + totals["rejected"]
    totals["error_rate"] = errors / max(1, totals["accepted"] + errors)
    totals.update({"target": "staging", "mode": args.mode, "requested_clients": args.clients,
        "event_messages_received": totals["messages"], "lottery_result_fanout_receipts": totals["fanout_receipts"],
        "error_types": totals["error_types"][:20]})
    print(json.dumps(totals, indent=2, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", required=True, choices=("fanout", "reconnect", "slow", "limits"))
    parser.add_argument("--clients", required=True, type=int)
    parser.add_argument("--duration", type=float, default=60)
    parser.add_argument("--timeout", type=float, default=15)
    parser.add_argument("--users-file")
    parser.add_argument("--same-user", action="store_true", help="Use first account for every client to probe the per-user cap")
    parser.add_argument("--slow-clients", type=int, default=1)
    parser.add_argument("--trigger-poll-seconds", type=float, default=2)
    args = parser.parse_args()
    if args.clients < 1 or args.duration <= 0 or args.timeout <= 0:
        parser.error("clients, duration, and timeout must be positive")
    if args.mode == "slow" and not 0 <= args.slow_clients < args.clients:
        parser.error("slow-clients must be at least 0 and fewer than clients, leaving fast controls")
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
