"""Fail-closed target and credential checks for Phase 7 staging probes."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

_BLOCKED_HOST = re.compile(r"(^|[.-])(prod|production|live)([.-]|$)", re.IGNORECASE)


def staging_url(raw: str | None, label: str, scheme: str, environ=None) -> str:
    env = os.environ if environ is None else environ
    if env.get("PHASE7_TARGET_ENV") != "staging" or env.get("PHASE7_STAGING_CONFIRM") != "ONLY-STAGING":
        raise ValueError("Phase 7 load requires PHASE7_TARGET_ENV=staging and PHASE7_STAGING_CONFIRM=ONLY-STAGING")
    allowed_hosts = {host.strip().lower() for host in env.get("STAGING_ALLOWED_HOSTS", "").split(",") if host.strip()}
    if not allowed_hosts:
        raise ValueError("STAGING_ALLOWED_HOSTS must contain an exact staging hostname allowlist")
    parsed = urlsplit(raw or "")
    if parsed.scheme != scheme or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError(f"{label} must be an absolute {scheme} URL without credentials, query, or fragment")
    if parsed.hostname.lower() not in allowed_hosts or _BLOCKED_HOST.search(parsed.hostname):
        raise ValueError(f"{label} host is not an allowed staging hostname")
    return raw.rstrip("/")


def test_users(path: str | None) -> list[dict[str, str]]:
    if not path:
        raise ValueError("STAGING_TEST_USERS_FILE is required")
    users = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(users, list) or not users or any(not row.get("phone") or not row.get("pwd") for row in users):
        raise ValueError("Test-user file must contain an array of {phone,pwd} staging accounts")
    return users
