from fastapi import APIRouter, Request
from typing import Dict, Any
from app.schemas.common import success_response

router = APIRouter(prefix="", tags=["Attribution, Telemetry & Web Push"])


@router.get("/bpi/event/pwa")
@router.post("/bpi/event/pwa")
async def log_pwa_event(request: Request):
    # Logs installation events: 'openInChrome', 'installApk', 'installPwa'
    params = dict(request.query_params)
    event_type = params.get("type", "unknown")
    referrer = params.get("referrer", "")
    return success_response(data={"event": event_type, "referrer": referrer, "logged": True})


@router.post("/api/push/subscribe2")
async def subscribe_push_notifications(payload: Dict[str, Any]):
    return success_response(data={"subscribed": True}, message="Web push subscription saved")


@router.post("/api/push/send/item")
async def send_push_item(payload: Dict[str, Any]):
    return success_response(data={"dispatched": True}, message="Push notification dispatched")
