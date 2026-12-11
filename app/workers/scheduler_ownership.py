"""Shared owner checks for a scheduled job during Vercel-to-Render rollout."""

LOTTERY_OWNERS = frozenset({"off", "vercel", "render", "worker"})


def lottery_owner_matches(configured_owner: str, caller_owner: str) -> bool:
    return configured_owner.strip().lower() == caller_owner.strip().lower()
