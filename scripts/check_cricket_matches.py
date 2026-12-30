"""Check persisted Cricket tabs without spending provider quota."""
from app.database import SessionLocal
from app.services.cricket_listings import stored_listings


def main() -> int:
    with SessionLocal() as db:
        tabs = {tab: stored_listings(db, tab) for tab in ("live", "today", "tomorrow", "completed", "all")}
    stale = False
    for tab, data in tabs.items():
        print(tab, data["total"], "stale", data["stale"])
        if data["error"]:
            print(data["error"])
        stale |= data["stale"]
    return 2 if stale else 0


if __name__ == "__main__":
    raise SystemExit(main())
