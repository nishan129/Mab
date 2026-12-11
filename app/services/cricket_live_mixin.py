"""Live-sync engine for CricketService (drop-in replacement for the current cricket_live_mixin.py).

What changed vs. the original, and why
  1. CLAIM -> FETCH -> APPLY.  The original held pg_advisory_xact_lock + FOR UPDATE on every match row
     (and every settled wallet) for the whole sync, including up to 6 HTTP calls (8 s timeout each).
     place_bet() on those matches blocked for the duration, and settling match A then locking match B
     while place_bet held B and wanted the same wallet = DEADLOCK.  Now: an atomic UPDATE claims the
     provider slot, HTTP happens with NO locks, and each match is applied in its own short transaction.
  2. A finished match without a `matchWinner` in currentMatches (that field is only guaranteed in
     match_info) used to be VOIDED and every bet refunded.  Now the winner is resolved from the status text
     ("India won by 5 wickets") or one match_info call; only explicit tie/no-result/abandoned voids;
     anything unknown stays PENDING and is retried next cycle.
  3. Provider exchange constants live here once (service re-exports them).
"""
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import httpx
from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.core.exceptions import AppException
from app.models.cricket import CricketMatch, CricketProviderSyncState
from app.services import cricket_results as results
from app.services.cricket_exchange import cached_ratings_map



logger = logging.getLogger("cricket_service")

PROVIDER_MATCH_PREFIX = "cric_api_"
CRICAPI_CURRENT_MATCHES = "https://api.cricapi.com/v1/currentMatches"
CRICAPI_MATCH_INFO = "https://api.cricapi.com/v1/match_info"

_HTTP = httpx.Client(timeout=httpx.Timeout(8.0, connect=4.0),
                     limits=httpx.Limits(max_connections=10, max_keepalive_connections=5))
_QUOTA: Dict[str, Optional[int]] = {"limit": None, "used": None}


class CricketLiveMixin:
    # ------------------------------------------------------------------ scoring / results
    @staticmethod
    def _score_for(team_name: str, score_items: Any, team_code: str = "") -> str:
        return results.score_for(team_name, score_items, team_code)

    @staticmethod
    def _find_winner(value, home_code, home_name, away_code, away_name):
        return results.find_winner(value, home_code, home_name, away_code, away_name)

    # ------------------------------------------------------------------ adaptive polling
    @staticmethod
    def _live_interval() -> int:
        return max(5, int(getattr(settings, "CRICKET_LIVE_SYNC_INTERVAL_SECONDS", 15)))

    @staticmethod
    def _quota_floor() -> int:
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
        now = datetime.utcnow()
        return session.query(CricketMatch.id).filter(
            CricketMatch.id.like(f"{PROVIDER_MATCH_PREFIX}%"),
            or_(CricketMatch.is_live.is_(True),
                and_(CricketMatch.is_completed.is_(False), CricketMatch.scheduled_at.isnot(None),
                     CricketMatch.scheduled_at >= now - timedelta(hours=1),
                     CricketMatch.scheduled_at <= now + timedelta(minutes=15))),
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

    @staticmethod
    def _remember_quota(info: Dict[str, Any]) -> None:
        try:
            if info.get("hitsLimit") is not None:
                _QUOTA["limit"] = int(info["hitsLimit"])
            if info.get("hitsToday") is not None:
                _QUOTA["used"] = int(info["hitsToday"])
        except (TypeError, ValueError):
            pass

    @classmethod
    def _claim_sync_slot(cls, session, leadership=None) -> tuple[bool, int]:
        """Atomically reserve the next provider call. One UPDATE decides the winner across all workers,
        so no advisory lock and no row lock is held while we talk to the provider."""
        cooldown = cls._sync_cooldown(session)
        if session.get(CricketProviderSyncState, 1) is None:
            try:
                session.add(CricketProviderSyncState(id=1))
                from app.workers.leadership import verify_leadership_epoch
                verify_leadership_epoch(session, leadership)
                session.commit()
            except IntegrityError:
                session.rollback()
        now = datetime.utcnow()
        claimed = session.execute(
            update(CricketProviderSyncState)
            .where(CricketProviderSyncState.id == 1,
                   or_(CricketProviderSyncState.last_sync_at.is_(None),
                       CricketProviderSyncState.last_sync_at <= now - timedelta(seconds=cooldown)))
            .values(last_sync_at=now)).rowcount == 1
        from app.workers.leadership import verify_leadership_epoch
        verify_leadership_epoch(session, leadership)
        session.commit()
        if claimed:
            return True, 0
        state = session.get(CricketProviderSyncState, 1)
        elapsed = (now - state.last_sync_at).total_seconds() if state and state.last_sync_at else 0
        return False, max(1, int(cooldown - elapsed))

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
            "tournament": match.tournament, "matchType": match.match_type,
            "statusText": f"Live provider update delayed · {match.status_text}" if stale else match.status_text,
            "stadium": match.stadium, "stadiumImage": match.stadium_image,
            "startTime": match.start_time,
            "scheduledAt": match.scheduled_at.isoformat() if match.scheduled_at else None,
            "home": {"code": match.home_code, "name": match.home_name, "logo": match.home_logo,
                     "score": match.home_score, "flag": match.home_flag},
            "away": {"code": match.away_code, "name": match.away_name, "logo": match.away_logo,
                     "score": match.away_score, "flag": match.away_flag},
            "liveSummary": match.live_summary, "isLive": bool(match.is_live),
            "lastUpdatedAt": (match.updated_at.isoformat() + "Z") if match.updated_at else None,
            "markets": {
                "tossWinner": cls._market("toss", "Toss Winner", match.toss_home_odds, match.toss_away_odds,
                                          match.toss_winner, match.toss_status, match, "TOSS_WINNER"),
                "matchWinner": cls._market("match", "Match Winner", match.match_home_odds, match.match_away_odds,
                                           match.match_winner, match.match_status, match, "MATCH_WINNER"),
            },
        }

    # ------------------------------------------------------------------ state helpers
    @staticmethod
    def _state_signature(match: CricketMatch) -> tuple:
        return (match.category, match.status_text, match.home_score, match.away_score, match.live_summary,
                match.is_live, match.is_completed, match.toss_winner, match.match_winner, match.toss_status,
                match.match_status, match.match_home_odds, match.match_away_odds)

    @staticmethod
    def _set_market_status(match: CricketMatch) -> None:
        match.toss_status = "SETTLED" if match.toss_winner else "SUSPENDED"
        if match.match_winner:
            match.match_status = "SETTLED"
        elif match.is_completed and results.is_void_result(match.status_text):
            match.match_status = "VOID"
        else:  # finished but result not yet known => stay SUSPENDED, never VOID by omission
            match.match_status = "SUSPENDED"

    @classmethod
    def _settle_from_state(cls, session, match: CricketMatch, settlements: List[Dict[str, Any]]) -> None:
        # Exchange settlement is additive; legacy CricketBet settlement below is unchanged.
        from app.services.exchange_settlement_service import settle_exchange_market

        if match.toss_winner:
            settlements.extend(cls._settle_market(session, match, "TOSS_WINNER", match.toss_winner))
            settle_exchange_market(session, match.id, "TOSS_WINNER", match.toss_winner)
        if match.match_winner:
            settlements.extend(cls._settle_market(session, match, "MATCH_WINNER", match.match_winner))
            settle_exchange_market(session, match.id, "MATCH_WINNER", match.match_winner)
        elif match.is_completed and results.is_void_result(match.status_text):
            settlements.extend(cls._settle_market(session, match, "MATCH_WINNER", None, void=True))
            settle_exchange_market(session, match.id, "MATCH_WINNER", None, void=True)

    # ------------------------------------------------------------------ provider detail (no DB access)
    @classmethod
    def _fetch_match_info(cls, api_key: str, external_id: str) -> Optional[Dict[str, Any]]:
        try:
            payload = cls._provider_get(CRICAPI_MATCH_INFO, {"apikey": api_key, "id": external_id})
        except (httpx.HTTPError, ValueError):
            return None
        if not isinstance(payload, dict) or payload.get("status") != "success":
            return None
        if isinstance(payload.get("info"), dict):
            cls._remember_quota(payload["info"])
        detail = payload.get("data")
        if not isinstance(detail, dict) or str(detail.get("id") or "") != str(external_id):
            return None
        return detail

    @classmethod
    def _fill_result(cls, mapped: Dict[str, Any], api_key: str, budget: int) -> int:
        """Finished match with unknown winner: status text first (free), then one match_info call."""
        if mapped["match_winner"] or results.is_void_result(mapped["status_text"]):
            return budget
        names = (mapped["home_code"], mapped["home_name"], mapped["away_code"], mapped["away_name"])
        winner = results.winner_from_status(mapped["status_text"], *names)
        if winner:
            mapped["match_winner"] = winner
            return budget
        if budget <= 0:
            return budget
        detail = cls._fetch_match_info(api_key, mapped["external_id"])
        if detail:
            status = str(detail.get("status") or "")[:100]
            if status:
                mapped["status_text"] = status
            mapped["match_winner"] = (results.find_winner(detail.get("matchWinner"), *names)
                                      or results.winner_from_status(status, *names))
            mapped["toss_winner"] = (results.find_winner(detail.get("tossWinner"), *names)
                                     or mapped["toss_winner"])
        return budget - 1
    
    

    @classmethod
    def _apply_detail(cls, match: CricketMatch, detail: Dict[str, Any]) -> None:
        names = (match.home_code, match.home_name, match.away_code, match.away_name)
        match.status_text = str(detail.get("status") or match.status_text)[:100]
        match.home_score = cls._score_for(match.home_name, detail.get("score"), match.home_code)
        match.away_score = cls._score_for(match.away_name, detail.get("score"), match.away_code)
        match.toss_winner = results.find_winner(detail.get("tossWinner"), *names) or match.toss_winner
        winner = (results.find_winner(detail.get("matchWinner"), *names)
                  or results.winner_from_status(match.status_text, *names))
        match.match_winner = winner or match.match_winner
        if "fantasyEnabled" in detail:
            match.fantasy_enabled = bool(detail["fantasyEnabled"])
        match.is_completed = bool(detail.get("matchEnded")) or bool(match.match_winner)
        match.is_live = bool(detail.get("matchStarted")) and not match.is_completed
        match.live_summary = match.status_text if match.is_live else None
        match.category = "COMPLETED" if match.is_completed else "LIVE" if match.is_live else "TODAY"
        cls._set_market_status(match)

    # ------------------------------------------------------------------ apply (one short txn per match)
    @classmethod
    def _apply_mapped(cls, session, mapped: Dict[str, Any], now: datetime, ratings_map,
                      leadership=None) -> tuple[list, list]:
        changed: List[Dict[str, Any]] = []
        settlements: List[Dict[str, Any]] = []
        try:
            match = session.execute(select(CricketMatch).where(CricketMatch.id == mapped["id"])
                                    .with_for_update()).scalars().first()
            from app.workers.leadership import verify_leadership_epoch
            verify_leadership_epoch(session, leadership)
            if match is None:
                match = CricketMatch(**mapped, toss_home_odds=None, toss_away_odds=None,
                                     match_home_odds=None, match_away_odds=None,
                                     toss_status="SUSPENDED", match_status="SUSPENDED")
                match.created_at = now
                session.add(match)
                before = None
            else:
                before = cls._state_signature(match)
                for key, value in mapped.items():
                    if value is None and key in ("toss_winner", "match_winner") and getattr(match, key):
                        continue                      # never erase a recorded winner
                    if (key in ("home_score", "away_score") and value == "Yet to bat"
                            and match.is_live and getattr(match, key) != "Yet to bat"):
                        continue                      # transient empty score must not wipe a live score
                    setattr(match, key, value)
                match.toss_home_odds = match.toss_away_odds = None
                match.match_home_odds = match.match_away_odds = None
            cls._set_market_status(match)
            cls._apply_prediction_prices(session, match, ratings_map)
            match.updated_at = now
            if before is None or before != cls._state_signature(match):
                changed.append(cls._to_match_dict(match))
            cls._settle_from_state(session, match, settlements)
            session.commit()
            return changed, settlements
        except Exception as exc:
            session.rollback()
            logger.exception("Cricket sync: failed to apply %s", mapped.get("id"))
            from app.workers.leadership import StaleLeadershipEpochError
            if isinstance(exc, StaleLeadershipEpochError):
                raise
            return [], []

    # ------------------------------------------------------------------ main sync
    @classmethod
    def sync_live_matches(cls, session, leadership=None) -> Dict[str, Any]:
        api_key = settings.CRICKET_API_KEY.strip()
        if not api_key:
            raise AppException(status=503, message="Live cricket data is not configured. Set CRICKET_API_KEY to enable provider sync.",
                               message_code="ERR_CRICKET_PROVIDER_UNCONFIGURED")

        claimed, retry_in = cls._claim_sync_slot(session, leadership=leadership)
        if not claimed:
            count = session.query(CricketMatch).filter(CricketMatch.id.like(f"{PROVIDER_MATCH_PREFIX}%")).count()
            return {"success": True, "syncedCount": count, "updatedCount": 0, "matches": [], "settlements": [],
                    "providerInfo": None, "fromCache": True, "nextSyncInSeconds": retry_in,
                    "message": "Cooldown active; database snapshot is current."}

        # The slot is already stamped, so a failure here is retried at the normal cadence (no hammering).
        try:
            payload = cls._provider_get(CRICAPI_CURRENT_MATCHES, {"apikey": api_key, "offset": 0})
            matches_payload = cls._current_match_list(payload)
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("CricAPI currentMatches sync failed: %s", type(exc).__name__)
            raise AppException(status=503, message="Live cricket provider is temporarily unavailable.",
                               message_code="ERR_CRICKET_PROVIDER_UNAVAILABLE") from exc

        provider_info = payload.get("info") if isinstance(payload.get("info"), dict) else {}
        cls._remember_quota(provider_info)

        ratings_map = cached_ratings_map(session, allow_cold_build=True)
        session.rollback()                                # end the read txn; hold nothing during HTTP

        budget = int(getattr(settings, "CRICKET_MAX_DETAIL_LOOKUPS", 5))
        changed: List[Dict[str, Any]] = []
        settlements: List[Dict[str, Any]] = []
        seen_ids = set()
        now = datetime.utcnow()

        for raw in matches_payload:
            mapped = cls._map_provider_match(raw)
            if not mapped:
                continue
            seen_ids.add(mapped["id"])
            # Don't store or spend match_info calls on old/future fixtures we would never show.
            # Rows that already exist keep updating so pending bets can still settle.
            if (not cls._in_display_window(mapped["scheduled_at"], mapped["is_live"])
                    and session.get(CricketMatch, mapped["id"]) is None):
                continue
            if mapped["is_completed"]:
                budget = cls._fill_result(mapped, api_key, budget)   # HTTP, no locks held
            c, s = cls._apply_mapped(session, mapped, now, ratings_map, leadership=leadership)
            changed.extend(c)
            settlements.extend(s)

        # Live matches that vanished from currentMatches: ask match_info (capped, oldest first).
        vanished = [(m.id, m.external_id) for m in session.execute(select(CricketMatch).where(
            CricketMatch.id.like(f"{PROVIDER_MATCH_PREFIX}%"), CricketMatch.is_live.is_(True))
            .order_by(CricketMatch.updated_at.asc())).scalars().all() if m.id not in seen_ids]
        session.rollback()
        for match_id, external_id in vanished:
            detail = None
            if budget > 0:
                budget -= 1
                detail = cls._fetch_match_info(api_key, external_id)
            local: List[Dict[str, Any]] = []
            try:
                match = session.execute(select(CricketMatch).where(CricketMatch.id == match_id)
                                        .with_for_update()).scalars().first()
                if match is None:
                    session.rollback()
                    continue
                from app.workers.leadership import verify_leadership_epoch
                verify_leadership_epoch(session, leadership)
                if detail:
                    cls._apply_detail(match, detail)
                    match.updated_at = now
                    cls._settle_from_state(session, match, local)
                else:  # omission is not a result: flag stale, retry next cycle, never settle
                    match.category = "STALE"
                    match.status_text = "No longer present in the latest provider feed"
                changed.append(cls._to_match_dict(match))
                session.commit()
                settlements.extend(local)
            except Exception as exc:
                session.rollback()
                logger.exception("Cricket sync: failed to refresh vanished match %s", match_id)
                from app.workers.leadership import StaleLeadershipEpochError
                if isinstance(exc, StaleLeadershipEpochError):
                    raise

        if any(item.get("category") == "COMPLETED" for item in changed):
            cached_ratings_map(session, refresh=True)

        return {
            "success": True,
            "syncedCount": session.query(CricketMatch).filter(CricketMatch.id.like(f"{PROVIDER_MATCH_PREFIX}%")).count(),
            "updatedCount": len(changed), "matches": changed, "settlements": settlements,
            "providerInfo": {k: provider_info[k] for k in ("hitsToday", "hitsLimit", "credits") if k in provider_info},
            "fromCache": False, "nextSyncInSeconds": cls._sync_cooldown(session),
            "message": "Verified CricAPI match data synchronized.",
        }
