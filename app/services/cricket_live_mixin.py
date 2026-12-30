"""Schedule a single provider request and persist Cricket data for all readers."""
import json
import logging
import math
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.core.exceptions import AppException
from app.models.cricket import CricketBet, CricketFantasySnapshot, CricketMatch, CricketProviderSyncState
from app.models.cricket_exchange import Market, Wager
from app.services import cricket_results as results
from app.services.cricket_feed import (
    CRICAPI_CURRENT_MATCHES, CRICAPI_MATCHES, CRICAPI_MATCH_INFO, CRICAPI_FANTASY_ENDPOINTS,
    CRICAPI_SCORE, PAGE_SIZE, CricketFetch, normalize_scoreboard, number,
)
from app.services.cricket_exchange import cached_ratings_map


logger = logging.getLogger("cricket_service")

PROVIDER_MATCH_PREFIX = "cric_api_"
CRICKET_LOCAL_TZ = ZoneInfo("Asia/Kolkata")
_HTTP = httpx.Client(timeout=httpx.Timeout(8.0, connect=4.0),
                     limits=httpx.Limits(max_connections=10, max_keepalive_connections=5))


class CricketLiveMixin:
    # ------------------------------------------------------------------ scoring / results
    @staticmethod
    def _score_for(team_name: str, score_items: Any, team_code: str = "") -> str:
        return results.score_for(team_name, score_items, team_code)

    @staticmethod
    def _find_winner(value, home_code, home_name, away_code, away_name):
        return results.find_winner(value, home_code, home_name, away_code, away_name)

    @staticmethod
    def _provider_get(url: str, params: Dict[str, Any]) -> Any:
        response = _HTTP.get(url, params=params)
        response.raise_for_status()
        return response.json()

    @classmethod
    def _claim_sync_slot(cls, session, leadership=None):
        """Persist the attempt and its next deadline before any HTTP request."""
        from app.workers.leadership import verify_leadership_epoch

        if session.get(CricketProviderSyncState, 1) is None:
            try:
                session.add(CricketProviderSyncState(id=1))
                verify_leadership_epoch(session, leadership)
                session.commit()
            except IntegrityError:
                session.rollback()

        state = session.get(CricketProviderSyncState, 1, with_for_update=True, populate_existing=True)
        now = datetime.utcnow()
        used = (state.hits_today or 0) if state.last_sync_at and state.last_sync_at.date() == now.date() else 0
        limit = settings.CRICKET_DAILY_HIT_LIMIT
        if state.next_sync_at and now < state.next_sync_at:
            retry = (state.next_sync_at - now).total_seconds()
            session.rollback()
            return None, retry
        if used >= limit:
            reset = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
            session.rollback()
            return None, (reset - now).total_seconds()

        slot = (now, used, state.current_offset, state.archive_offset, state.scoreboard_synced_at)
        state.last_sync_at = now
        state.next_sync_at = now + timedelta(seconds=settings.cricket_fetch_interval_seconds)
        state.hits_today = used + 1
        state.hits_limit = limit
        verify_leadership_epoch(session, leadership)
        session.commit()
        return slot, None

    @classmethod
    def _finish_sync_slot(cls, session, fetch, leadership, *, page_cursor=None, scoreboard=None, error=None):
        from app.workers.leadership import verify_leadership_epoch

        state = session.get(CricketProviderSyncState, 1, with_for_update=True, populate_existing=True)
        if state.last_sync_at != fetch.now:
            session.rollback()
            return 1
        verify_leadership_epoch(session, leadership)
        if page_cursor is not None:
            field, offset = page_cursor
            setattr(state, field, offset)
            if field == "current_offset":
                state.last_discovery_at = fetch.now
        if scoreboard is not None:
            cls._persist_scoreboard_matches(session, scoreboard, fetch.now)
            state.scoreboard_fixtures = scoreboard
            state.scoreboard_synced_at = fetch.now
        if fetch.retry_at:
            state.next_sync_at = max(state.next_sync_at, fetch.retry_at)
        state.last_error = error
        delay = max(0.1, (state.next_sync_at - datetime.utcnow()).total_seconds())
        session.commit()
        return delay

    @classmethod
    def _persist_scoreboard_matches(cls, session, scoreboard, fetched_at: datetime) -> None:
        """Make fresh compact fixtures available to the existing market lifecycle."""
        window_start, window_end = cls._display_window_utc()
        match_ids = [PROVIDER_MATCH_PREFIX + row["id"] for row in scoreboard]
        stored = {
            match.id: match for match in session.scalars(
                select(CricketMatch).where(CricketMatch.id.in_(match_ids))
                .order_by(CricketMatch.id).with_for_update()
            )
        }
        for row in scoreboard:
            teams = [row["home"], row["away"]]
            mapped = cls._map_provider_match({
                **row,
                "teamInfo": [
                    {"name": team["name"], "shortname": team["code"], "img": team["logo"]}
                    for team in teams
                ],
            })
            if mapped is None:
                continue
            match = stored.get(mapped["id"])
            if match is None:
                start = mapped["scheduled_at"]
                if mapped["is_completed"] or not (
                    mapped["is_live"] or (start and window_start <= start < window_end)
                ):
                    continue
                for side in ("home", "away"):
                    mapped[f"{side}_score"] = row[side]["score"] or "Yet to bat"
                match = CricketMatch(**mapped, created_at=fetched_at, updated_at=fetched_at)
                cls._set_market_status(match)
                session.add(match)
                continue

            if (match.updated_at and match.updated_at >= fetched_at) or match.is_completed:
                continue
            scores = {team["name"].strip().casefold(): team["score"] for team in teams}
            home = match.home_name.strip().casefold()
            away = match.away_name.strip().casefold()
            if scores.keys() != {home, away} or (match.is_live and not row["matchStarted"]):
                continue
            match.home_score = scores[home] or match.home_score
            match.away_score = scores[away] or match.away_score
            match.status_text = mapped["status_text"]
            match.category = mapped["category"]
            match.is_live = mapped["is_live"]
            match.is_completed = mapped["is_completed"]
            match.live_summary = mapped["live_summary"]
            if mapped["scheduled_at"]:
                match.scheduled_at = mapped["scheduled_at"]
            match.updated_at = fetched_at
            # Compact scores do not settle wagers or replace verified winners.

    # ------------------------------------------------------------------ serialising
    @classmethod
    def _to_match_dict(cls, match: CricketMatch, *, category: Optional[str] = None) -> Dict[str, Any]:
        category = category or cls._match_category(match)
        scheduled = match.scheduled_at.replace(tzinfo=timezone.utc) if match.scheduled_at else None
        stale_after = 2 * settings.cricket_fetch_interval_seconds
        stale = category == "LIVE" and (
            match.category == "STALE" or
            (match.updated_at and datetime.utcnow() - match.updated_at > timedelta(seconds=stale_after))
        )
        return {
            "id": match.id,
            "category": category,
            "fantasyEnabled": bool(match.fantasy_enabled),
            "tournament": match.tournament, "matchType": match.match_type,
            "statusText": f"Live provider update delayed · {match.status_text}" if stale else match.status_text,
            "stadium": match.stadium, "stadiumImage": match.stadium_image,
            "startTime": scheduled.astimezone(CRICKET_LOCAL_TZ).strftime("%d %b %Y, %H:%M IST") if scheduled else match.start_time,
            "scheduledAt": scheduled.isoformat().replace("+00:00", "Z") if scheduled else None,
            "home": {"code": match.home_code, "name": match.home_name, "logo": match.home_logo,
                     "score": match.home_score, "flag": match.home_flag},
            "away": {"code": match.away_code, "name": match.away_name, "logo": match.away_logo,
                     "score": match.away_score, "flag": match.away_flag},
            "liveSummary": match.live_summary, "isLive": category == "LIVE",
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
        return (match.category, match.scheduled_at, match.status_text, match.home_score, match.away_score, match.live_summary,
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

    @classmethod
    def _apply_detail(cls, match: CricketMatch, detail: Dict[str, Any]) -> None:
        names = (match.home_code, match.home_name, match.away_code, match.away_name)
        match.status_text = str(detail.get("status") or match.status_text)[:100]
        for side in ("home", "away"):
            score = cls._score_for(getattr(match, f"{side}_name"), detail.get("score"), getattr(match, f"{side}_code"))
            if score != "Yet to bat":
                setattr(match, f"{side}_score", score)
        match.toss_winner = results.find_winner(detail.get("tossWinner"), *names) or match.toss_winner
        winner = (results.find_winner(detail.get("matchWinner"), *names)
                  or results.winner_from_status(match.status_text, *names))
        match.match_winner = winner or match.match_winner
        if "fantasyEnabled" in detail:
            match.fantasy_enabled = bool(detail["fantasyEnabled"])
        match.is_completed = bool(match.is_completed or detail.get("matchEnded") or match.match_winner)
        match.is_live = bool(detail.get("matchStarted", match.is_live)) and not match.is_completed
        match.live_summary = match.status_text if match.is_live else None
        match.category = "COMPLETED" if match.is_completed else "LIVE" if match.is_live else "UPCOMING"
        cls._set_market_status(match)

    # ------------------------------------------------------------------ apply (one short txn per match)
    @staticmethod
    def _preserve_team_codes(match, mapped):
        # Match by team name rather than array position: the provider can reverse the order.
        previous = {
            match.home_name.strip().casefold(): (match.home_code, match.home_logo),
            match.away_name.strip().casefold(): (match.away_code, match.away_logo),
        }
        codes = {}
        for side in ("home", "away"):
            name = mapped[f"{side}_name"].strip().casefold()
            if name in previous:
                code, logo = previous[name]
                codes[mapped[f"{side}_code"]] = code
                mapped[f"{side}_code"] = code
                if not mapped[f"{side}_logo"]:
                    mapped[f"{side}_logo"] = logo
        for key in ("match_winner", "toss_winner"):
            mapped[key] = codes.get(mapped[key], mapped[key])

    @classmethod
    def _apply_mapped(cls, session, mapped: Dict[str, Any], now: datetime, ratings_map,
                      leadership=None, *, archive=False) -> tuple[list, list]:
        changed: List[Dict[str, Any]] = []
        settlements: List[Dict[str, Any]] = []
        try:
            match = session.execute(select(CricketMatch).where(CricketMatch.id == mapped["id"])
                                    .with_for_update()).scalars().first()
            from app.workers.leadership import verify_leadership_epoch
            verify_leadership_epoch(session, leadership)
            if match is not None and (archive or (match.is_completed and not mapped["is_completed"])):
                session.rollback()
                return [], []
            if match is None:
                match = CricketMatch(**mapped, toss_home_odds=None, toss_away_odds=None,
                                     match_home_odds=None, match_away_odds=None,
                                     toss_status="SUSPENDED", match_status="SUSPENDED")
                match.created_at = now
                session.add(match)
                before = None
            else:
                before = cls._state_signature(match)
                # An existing selection must keep its code when teamInfo disappears or returns.
                cls._preserve_team_codes(match, mapped)
                for key, value in mapped.items():
                    if value is None and key in ("toss_winner", "match_winner") and getattr(match, key):
                        continue                      # never erase a recorded winner
                    if (key in ("home_score", "away_score") and value == "Yet to bat"
                            and match.is_live and getattr(match, key) != "Yet to bat"):
                        continue                      # transient empty score must not wipe a live score
                    setattr(match, key, value)
                match.toss_home_odds = match.toss_away_odds = None
                match.match_home_odds = match.match_away_odds = None
            match.feed_misses = 0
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

    @classmethod
    def _fetch_fixtures(cls, session, fetch, offset, leadership, *, archive=False):
        endpoint = CRICAPI_MATCHES if archive else CRICAPI_CURRENT_MATCHES
        payload, info = fetch.request(endpoint, offset=offset)
        rows = cls._current_match_list(payload)
        if "data" not in payload or (rows and number(info.get("offsetRows", offset)) != offset):
            raise AppException(503, "CricketData returned an invalid fixture page.", "ERR_CRICKET_PROVIDER_RESPONSE")

        mapped_rows = {}
        for raw in rows:
            mapped = cls._map_provider_match(raw)
            if mapped is not None:
                mapped_rows.setdefault(mapped["id"], mapped)
        existing_ids = set(session.scalars(select(CricketMatch.id).where(
            CricketMatch.id.in_(mapped_rows)
        ))) if archive and mapped_rows else set()
        ratings = cached_ratings_map(session, allow_cold_build=True) if mapped_rows else {}
        session.rollback()
        changed, settlements = [], []
        for match_id, mapped in mapped_rows.items():
            if archive and match_id in existing_ids:
                continue
            if mapped["is_completed"] and not mapped["match_winner"]:
                mapped["match_winner"] = results.winner_from_status(
                    mapped["status_text"], mapped["home_code"], mapped["home_name"],
                    mapped["away_code"], mapped["away_name"])
            updates, events = cls._apply_mapped(session, mapped, fetch.now, ratings, leadership, archive=archive)
            changed.extend(updates)
            settlements.extend(events)

        total = number(info.get("totalRows"))
        end = offset + len(rows)
        has_more = bool(rows) and (end < total if total is not None else len(rows) >= PAGE_SIZE)
        field = "archive_offset" if archive else "current_offset"
        return changed, settlements, (field, end if has_more else 0)

    @classmethod
    def _refresh_result(cls, session, fetch, leadership):
        """Use an occasional slot to resolve pending wagers absent from the fixture feed."""
        pending = select(CricketBet.id).where(CricketBet.match_id == CricketMatch.id,
                                             CricketBet.status == "PENDING").exists()
        exchange_pending = select(Wager.id).join(Market, Market.id == Wager.market_id).where(
            Market.match_id == CricketMatch.id, Wager.status == "OPEN",
        ).exists()
        target = session.execute(select(CricketMatch.id, CricketMatch.external_id).where(
            CricketMatch.id.like(f"{PROVIDER_MATCH_PREFIX}%"),
            CricketMatch.external_id.is_not(None), pending | exchange_pending,
        ).order_by(CricketMatch.updated_at, CricketMatch.id).limit(1)).first()
        session.rollback()
        if not target:
            return None

        match_id, external_id = target
        payload, _ = fetch.request(CRICAPI_MATCH_INFO, id=external_id)
        detail = payload.get("data")
        if not isinstance(detail, dict) or str(detail.get("id")) != external_id:
            raise AppException(503, "CricketData returned invalid match details.", "ERR_CRICKET_PROVIDER_RESPONSE")
        from app.workers.leadership import verify_leadership_epoch
        verify_leadership_epoch(session, leadership)
        match = session.get(CricketMatch, match_id, with_for_update=True)
        if match is None:
            session.rollback()
            return [], [], None

        before = cls._state_signature(match)
        cls._apply_detail(match, detail)
        match.updated_at = fetch.now
        events = []
        cls._settle_from_state(session, match, events)
        changed = [cls._to_match_dict(match)] if before != cls._state_signature(match) else []
        session.commit()
        return changed, events, None

    @classmethod
    def _refresh_fantasy(cls, session, fetch, leadership):
        """Use the same request budget for worker-prefetched fantasy fields."""
        ttl = timedelta(seconds=max(300, settings.CRICKET_FANTASY_CACHE_SECONDS))
        cutoff = fetch.now - ttl
        start, end = cls._display_window_utc()
        candidates = session.execute(select(
            CricketMatch.id, CricketMatch.external_id, CricketFantasySnapshot,
        ).outerjoin(CricketFantasySnapshot, CricketFantasySnapshot.match_id == CricketMatch.id).where(
            CricketMatch.id.like(f"{PROVIDER_MATCH_PREFIX}%"),
            CricketMatch.fantasy_enabled.is_(True), CricketMatch.external_id.is_not(None),
            CricketMatch.scheduled_at >= start, CricketMatch.scheduled_at < end,
        ).order_by(CricketFantasySnapshot.updated_at.asc().nulls_first(), CricketMatch.id)).all()
        target = None
        for match_id, external_id, snapshot in candidates:
            errors = json.loads(snapshot.last_errors or "{}") if snapshot else {}
            for field in CRICAPI_FANTASY_ENDPOINTS:
                synced = getattr(snapshot, f"{field}_synced_at") if snapshot else None
                if (synced is None or synced <= cutoff) and (
                    field not in errors or snapshot.updated_at <= cutoff
                ):
                    target = match_id, external_id, field, errors
                    break
            if target:
                break
        session.rollback()
        if not target:
            return None

        match_id, external_id, field, errors = target
        failure = None
        try:
            payload, _ = fetch.request(CRICAPI_FANTASY_ENDPOINTS[field], offset=0, id=external_id)
            data = payload.get("data")
            if not isinstance(data, (dict, list)):
                raise AppException(503, "CricketData returned invalid fantasy data.", "ERR_CRICKET_FANTASY_RESPONSE")
        except AppException as exc:
            failure = exc
        from app.workers.leadership import verify_leadership_epoch
        verify_leadership_epoch(session, leadership)
        snapshot = session.get(CricketFantasySnapshot, match_id, with_for_update=True)
        if snapshot is None:
            snapshot = CricketFantasySnapshot(match_id=match_id)
            session.add(snapshot)
        if failure:
            errors[field] = failure.message
        else:
            errors.pop(field, None)
            setattr(snapshot, f"{field}_data", json.dumps(data, ensure_ascii=False))
            setattr(snapshot, f"{field}_synced_at", fetch.now)
        snapshot.last_errors = json.dumps(errors) if errors else None
        snapshot.updated_at = fetch.now
        session.commit()
        if failure:
            raise failure
        return [], [], None

    @classmethod
    def provider_sync_status(cls, session):
        state = session.get(CricketProviderSyncState, 1)
        return {
            "success": True,
            "syncedCount": session.scalar(select(func.count()).select_from(CricketMatch).where(
                CricketMatch.id.like(f"{PROVIDER_MATCH_PREFIX}%"))),
            "updatedCount": 0,
            "matches": [],
            "settlements": [],
            "fromCache": True,
            "providerConfigured": bool(state and state.last_sync_at),
            "providerInfo": {"hitsToday": state.hits_today if state.last_sync_at.date() == datetime.utcnow().date() else 0,
                             "hitsLimit": state.hits_limit} if state and state.last_sync_at else None,
            "message": (state.last_error or "Showing the worker's stored Cricket data.")
                       if state and state.last_sync_at else "Waiting for the Cricket worker.",
        }

    @classmethod
    def sync_live_matches(cls, session, leadership=None):
        """Alternate scoreboard snapshots with detailed fixtures and other provider work."""
        if not settings.CRICKET_API_KEY.strip():
            raise AppException(503, "Set CRICKET_API_KEY on the Cricket worker.", "ERR_CRICKET_PROVIDER_UNCONFIGURED")

        slot, retry = cls._claim_sync_slot(session, leadership)
        if slot is None:
            return {"nextSyncInSeconds": retry, "fromCache": True, "message": "Fetch cooldown active."}

        now, attempt, current_offset, archive_offset, scoreboard_synced_at = slot
        fetch = CricketFetch(cls._provider_get, now)
        try:
            rotation = attempt % 8
            scoreboard_overdue = scoreboard_synced_at is not None and (
                now - scoreboard_synced_at >= timedelta(seconds=3 * settings.cricket_fetch_interval_seconds)
            )
            if rotation % 2 == 0 or scoreboard_overdue:
                payload, _ = fetch.request(CRICAPI_SCORE)
                scoreboard = normalize_scoreboard(payload)
                retry = cls._finish_sync_slot(session, fetch, leadership, scoreboard=scoreboard)
                return {"nextSyncInSeconds": retry, "scoreboardUpdated": True,
                        "message": f"Cricket scoreboard refreshed ({len(scoreboard)} fixtures)."}
            if rotation == 3:
                result = cls._fetch_fixtures(session, fetch, archive_offset, leadership, archive=True)
            elif rotation == 5:
                result = cls._refresh_result(session, fetch, leadership)
            elif rotation == 7:
                result = cls._refresh_fantasy(session, fetch, leadership)
            else:
                result = None
            if result is None:
                result = cls._fetch_fixtures(session, fetch, current_offset, leadership)
        except AppException as exc:
            session.rollback()
            retry = cls._finish_sync_slot(session, fetch, leadership, error=exc.message)
            logger.warning("CricketData refresh failed code=%s retrySeconds=%.1f", exc.message_code, retry)
            return {"nextSyncInSeconds": retry, "fromCache": True, "message": exc.message}
        except Exception as exc:
            from app.workers.leadership import StaleLeadershipEpochError

            if isinstance(exc, StaleLeadershipEpochError):
                raise
            session.rollback()
            retry = cls._finish_sync_slot(
                session, fetch, leadership, error="Cricket worker refresh failed."
            )
            logger.exception("Cricket worker refresh failed retrySeconds=%.1f", retry)
            return {
                "nextSyncInSeconds": retry,
                "fromCache": True,
                "message": "Cricket refresh failed. Showing the last stored data.",
            }

        changed, settlements, page_cursor = result
        retry = cls._finish_sync_slot(session, fetch, leadership, page_cursor=page_cursor)
        if any(item.get("category") == "COMPLETED" for item in changed):
            cached_ratings_map(session, refresh=True)
        return {
            "updatedCount": len(changed), "matches": changed, "settlements": settlements,
            "nextSyncInSeconds": retry, "message": "Cricket snapshot refreshed.",
        }
