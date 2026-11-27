"""
Live-score replacement methods for CricketService.

How to apply
------------
1. In cricket_service.py DELETE these three members from CricketService:
       _score_for, _to_match_dict, sync_live_matches
2. Add:  from app.services.cricket_live_mixin import CricketLiveMixin
3. Change the class line to:  class CricketService(CricketLiveMixin):
4. (Optional) in _map_provider_match pass the team code as a 3rd argument:
       cls._score_for(home_name, item.get("score"), home_code)
       cls._score_for(away_name, item.get("score"), away_code)

New settings (all optional, defaults shown):
    CRICKET_LIVE_SYNC_INTERVAL_SECONDS = 15   # polling while a match is live
    CRICKET_SYNC_INTERVAL_SECONDS      = 120  # polling when nothing is live (existing)
    CRICKET_QUOTA_RESERVE              = 50   # hits kept back for match_info calls
    CRICKET_MAX_DETAIL_LOOKUPS         = 5    # match_info calls per sync cycle
"""
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import httpx
from sqlalchemy import and_, or_, select, text

from app.config import settings
from app.core.exceptions import AppException
from app.models.cricket import CricketMatch, CricketProviderSyncState

logger = logging.getLogger("cricket_service")

PROVIDER_MATCH_PREFIX = "cric_api_"
CRICAPI_CURRENT_MATCHES = "https://api.cricapi.com/v1/currentMatches"
CRICAPI_MATCH_INFO = "https://api.cricapi.com/v1/match_info"

# One pooled client: no new TCP/TLS handshake on every poll (saves 100-300 ms per cycle).
_HTTP = httpx.Client(timeout=httpx.Timeout(8.0, connect=4.0),
                     limits=httpx.Limits(max_connections=10, max_keepalive_connections=5))

# Last quota numbers reported by the provider (per process).
_QUOTA: Dict[str, Optional[int]] = {"limit": None, "used": None}


class CricketLiveMixin:
    # ------------------------------------------------------------------ scoring
    @staticmethod
    def _score_for(team_name: str, score_items: Any, team_code: str = "") -> str:
        """Live score string. Handles multiple innings (Tests: '245/10 & 120/3')."""
        if not isinstance(score_items, list):
            return "Yet to bat"
        name, code = team_name.casefold(), team_code.casefold()
        parts: List[str] = []
        for item in score_items:
            if not isinstance(item, dict):
                continue
            inning = str(item.get("inning") or "").casefold()
            if name not in inning and not (code and inning.startswith(code + " ")):
                continue
            runs, wickets, overs = item.get("r"), item.get("w"), item.get("o")
            if runs is None and wickets is None:
                continue
            score = f"{runs or 0}/{wickets or 0}"
            parts.append(f"{score} ({overs} ov)" if overs is not None else score)
        return " & ".join(parts) if parts else "Yet to bat"

    # ------------------------------------------------------------ adaptive polling
    @staticmethod
    def _live_interval() -> int:
        return max(5, int(getattr(settings, "CRICKET_LIVE_SYNC_INTERVAL_SECONDS", 15)))

    @staticmethod
    def _quota_floor() -> int:
        """Smallest safe interval so the provider's daily quota lasts until reset."""
        limit, used = _QUOTA["limit"], _QUOTA["used"]
        if not limit or used is None:
            return 0
        now = datetime.now(timezone.utc)
        midnight = datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
        seconds_left = max(60.0, (midnight - now).total_seconds())
        remaining = limit - used - int(getattr(settings, "CRICKET_QUOTA_RESERVE", 50))
        return int(seconds_left) if remaining <= 0 else int(seconds_left / remaining)

    @classmethod
    def _has_live_window(cls, session) -> bool:
        """True if a match is live or about to start (fast polling needed)."""
        now = datetime.utcnow()
        return session.query(CricketMatch.id).filter(
            CricketMatch.id.like(f"{PROVIDER_MATCH_PREFIX}%"),
            or_(
                CricketMatch.is_live.is_(True),
                and_(CricketMatch.is_completed.is_(False),
                     CricketMatch.scheduled_at.isnot(None),
                     CricketMatch.scheduled_at >= now - timedelta(hours=1),
                     CricketMatch.scheduled_at <= now + timedelta(minutes=15)),
            ),
        ).first() is not None

    @classmethod
    def _sync_cooldown(cls, session) -> int:
        idle = max(30, int(settings.CRICKET_SYNC_INTERVAL_SECONDS))
        base = cls._live_interval() if cls._has_live_window(session) else idle
        return max(base, cls._quota_floor())

    @staticmethod
    def _provider_get(url: str, params: Dict[str, Any]) -> Any:
        response = _HTTP.get(url, params=params)
        response.raise_for_status()
        return response.json()

    # ------------------------------------------------------------------ serialising
    @classmethod
    def _to_match_dict(cls, match: CricketMatch) -> Dict[str, Any]:
        stale_after = max(60, cls._live_interval() * 4, cls._quota_floor() * 2)
        stale = bool(match.is_live and match.updated_at
                     and datetime.utcnow() - match.updated_at > timedelta(seconds=stale_after))
        return {
            "id": match.id,
            "category": "STALE" if stale else match.category,
            "fantasyEnabled": bool(match.fantasy_enabled),
            "tournament": match.tournament,
            "matchType": match.match_type,
            "statusText": f"Live provider update delayed · {match.status_text}" if stale else match.status_text,
            "stadium": match.stadium,
            "stadiumImage": match.stadium_image,
            "startTime": match.start_time,
            "scheduledAt": match.scheduled_at.isoformat() if match.scheduled_at else None,
            "home": {"code": match.home_code, "name": match.home_name, "logo": match.home_logo,
                     "score": match.home_score, "flag": match.home_flag},
            "away": {"code": match.away_code, "name": match.away_name, "logo": match.away_logo,
                     "score": match.away_score, "flag": match.away_flag},
            "liveSummary": match.live_summary,
            "isLive": bool(match.is_live),
            "lastUpdatedAt": (match.updated_at.isoformat() + "Z") if match.updated_at else None,
            "markets": {
                "tossWinner": cls._market("toss", "Toss Winner", match.toss_home_odds, match.toss_away_odds, match.toss_winner, match.toss_status, match, "TOSS_WINNER"),
                "matchWinner": cls._market("match", "Match Winner", match.match_home_odds, match.match_away_odds, match.match_winner, match.match_status, match, "MATCH_WINNER"),
            },
        }

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _state_signature(match: CricketMatch) -> tuple:
        return (match.category, match.status_text, match.home_score, match.away_score,
                match.live_summary, match.is_live, match.is_completed,
                match.toss_winner, match.match_winner, match.toss_status,
                match.match_status, match.match_home_odds, match.match_away_odds)

    @staticmethod
    def _set_market_status(match: CricketMatch) -> None:
        match.toss_status = "SETTLED" if match.toss_winner else "SUSPENDED"
        match.match_status = ("SETTLED" if match.match_winner
                              else "VOID" if match.is_completed else "SUSPENDED")

    @classmethod
    def _settle_from_state(cls, session, match: CricketMatch, settlements: List[Dict[str, Any]]) -> None:
        if match.toss_winner:
            settlements.extend(cls._settle_market(session, match, "TOSS_WINNER", match.toss_winner))
        if match.match_winner:
            settlements.extend(cls._settle_market(session, match, "MATCH_WINNER", match.match_winner))
        elif match.is_completed:
            settlements.extend(cls._settle_market(session, match, "MATCH_WINNER", None, void=True))

    @classmethod
    def _refresh_from_match_info(cls, match: CricketMatch, api_key: str) -> bool:
        """Ask the provider for one match's detail. Returns True if authoritative data was applied."""
        try:
            payload = cls._provider_get(CRICAPI_MATCH_INFO, {"apikey": api_key, "id": match.external_id})
        except (httpx.HTTPError, ValueError):
            return False
        if not isinstance(payload, dict) or payload.get("status") != "success":
            return False
        info = payload.get("info")
        if isinstance(info, dict):
            cls._remember_quota(info)
        detail = payload.get("data")
        if not isinstance(detail, dict) or str(detail.get("id") or "") != str(match.external_id):
            return False

        match.status_text = str(detail.get("status") or match.status_text)[:100]
        match.home_score = cls._score_for(match.home_name, detail.get("score"), match.home_code)
        match.away_score = cls._score_for(match.away_name, detail.get("score"), match.away_code)
        toss = cls._find_winner(detail.get("tossWinner"), match.home_code, match.home_name, match.away_code, match.away_name)
        winner = cls._find_winner(detail.get("matchWinner"), match.home_code, match.home_name, match.away_code, match.away_name)
        match.toss_winner = toss or match.toss_winner
        match.match_winner = winner or match.match_winner
        if "fantasyEnabled" in detail:
            match.fantasy_enabled = bool(detail.get("fantasyEnabled"))
        match.is_completed = bool(detail.get("matchEnded")) or winner is not None
        match.is_live = bool(detail.get("matchStarted")) and not match.is_completed
        match.live_summary = match.status_text if match.is_live else None
        match.category = "COMPLETED" if match.is_completed else "LIVE" if match.is_live else "TODAY"
        cls._set_market_status(match)
        return True

    @staticmethod
    def _remember_quota(info: Dict[str, Any]) -> None:
        try:
            if info.get("hitsLimit") is not None:
                _QUOTA["limit"] = int(info["hitsLimit"])
            if info.get("hitsToday") is not None:
                _QUOTA["used"] = int(info["hitsToday"])
        except (TypeError, ValueError):
            pass

    # ------------------------------------------------------------------ main sync
    @classmethod
    def sync_live_matches(cls, session) -> Dict[str, Any]:
        api_key = settings.CRICKET_API_KEY.strip()
        if not api_key:
            raise AppException(status=503, message="Live cricket data is not configured. Set CRICKET_API_KEY to enable provider sync.",
                               message_code="ERR_CRICKET_PROVIDER_UNCONFIGURED")
        if session.bind is not None and session.bind.dialect.name == "postgresql":
            session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": "cricket-provider-current-matches"})
        sync_state = session.execute(select(CricketProviderSyncState).where(
            CricketProviderSyncState.id == 1).with_for_update()).scalars().first()
        now = datetime.utcnow()
        cooldown = cls._sync_cooldown(session)

        if sync_state and sync_state.last_sync_at:
            elapsed = (now - sync_state.last_sync_at).total_seconds()
            if elapsed < cooldown:
                count = session.query(CricketMatch).filter(CricketMatch.id.like(f"{PROVIDER_MATCH_PREFIX}%")).count()
                session.commit()  # release locks quickly
                return {"success": True, "syncedCount": count, "updatedCount": 0, "matches": [],
                        "settlements": [], "providerInfo": None, "fromCache": True,
                        "nextSyncInSeconds": max(1, int(cooldown - elapsed)),
                        "message": "Cooldown active; database snapshot is current."}
        if sync_state is None:
            sync_state = CricketProviderSyncState(id=1)
            session.add(sync_state)
            session.flush()

        # Stamp the attempt even when it fails, so an outage is retried at the normal
        # cadence instead of being hammered on every tick.
        try:
            payload = cls._provider_get(CRICAPI_CURRENT_MATCHES, {"apikey": api_key, "offset": 0})
            matches_payload = cls._current_match_list(payload)
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("CricAPI currentMatches sync failed: %s", type(exc).__name__)
            sync_state.last_sync_at = now
            session.commit()
            raise AppException(status=503, message="Live cricket provider is temporarily unavailable.",
                               message_code="ERR_CRICKET_PROVIDER_UNAVAILABLE") from exc
        except AppException:
            sync_state.last_sync_at = now
            session.commit()
            raise

        provider_info = payload.get("info") if isinstance(payload.get("info"), dict) else {}
        cls._remember_quota(provider_info)

        changed: List[Dict[str, Any]] = []
        settlements: List[Dict[str, Any]] = []
        seen_ids = set()
        now = datetime.utcnow()

        for raw in matches_payload:
            mapped = cls._map_provider_match(raw)
            if not mapped:
                continue
            seen_ids.add(mapped["id"])
            match = session.execute(select(CricketMatch).where(CricketMatch.id == mapped["id"]).with_for_update()).scalars().first()
            if match is None:
                # **mapped also stores toss_winner / match_winner (the old constructor dropped them).
                match = CricketMatch(**mapped, toss_home_odds=None, toss_away_odds=None,
                                     match_home_odds=None, match_away_odds=None,
                                     toss_status="SUSPENDED", match_status="SUSPENDED")
                match.created_at = now
                session.add(match)
                before = None
            else:
                before = cls._state_signature(match)
                for key, value in mapped.items():
                    # A later payload that omits a winner must not erase a recorded one.
                    if value is None and key in ("toss_winner", "match_winner") and getattr(match, key):
                        continue
                    setattr(match, key, value)
                match.toss_home_odds = match.toss_away_odds = None
                match.match_home_odds = match.match_away_odds = None
            cls._set_market_status(match)
            # Model prices and the persisted Match Winner status are produced
            # together so API serialization and confirmation see the same state.
            cls._apply_prediction_prices(session, match)
            match.updated_at = now
            if before is None or before != cls._state_signature(match):
                changed.append(cls._to_match_dict(match))
            cls._settle_from_state(session, match, settlements)

        # Matches that were live but vanished from currentMatches: ask match_info, capped per
        # cycle (oldest first) so a provider glitch cannot burn the whole daily quota.
        old_live = session.execute(select(CricketMatch).where(
            CricketMatch.id.like(f"{PROVIDER_MATCH_PREFIX}%"), CricketMatch.is_live.is_(True)
        ).order_by(CricketMatch.updated_at.asc()).with_for_update()).scalars().all()
        budget = int(getattr(settings, "CRICKET_MAX_DETAIL_LOOKUPS", 5))
        for match in old_live:
            if match.id in seen_ids:
                continue
            if budget > 0:
                budget -= 1
                if cls._refresh_from_match_info(match, api_key):
                    match.updated_at = now
                    cls._settle_from_state(session, match, settlements)
                    changed.append(cls._to_match_dict(match))
                    continue
            # Omission is not a result: flag stale, retry next cycle, never settle.
            match.category = "STALE"
            match.status_text = "No longer present in the latest provider feed"
            changed.append(cls._to_match_dict(match))

        sync_state.last_sync_at = now
        session.commit()
        return {
            "success": True,
            "syncedCount": session.query(CricketMatch).filter(CricketMatch.id.like(f"{PROVIDER_MATCH_PREFIX}%")).count(),
            "updatedCount": len(changed),
            "matches": changed,
            "settlements": settlements,
            "providerInfo": {k: provider_info[k] for k in ("hitsToday", "hitsLimit", "credits") if k in provider_info},
            "fromCache": False,
            "nextSyncInSeconds": cls._sync_cooldown(session),
            "message": "Verified CricAPI match data synchronized.",
        }
