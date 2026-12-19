"""Claim one provider tick, fetch without locks, then apply each match under its own lock.

Discovery pages the fixture list. Between discoveries only live and imminent matches
need score refreshes. Only complete discoveries can establish a missing match.
"""
import logging
import math
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.core.exceptions import AppException
from app.models.cricket import CricketMatch, CricketProviderSyncState
from app.services import cricket_results as results
from app.services.cricket_feed import CricketFeed, freshness_seconds
from app.services.cricket_exchange import cached_ratings_map


logger = logging.getLogger("cricket_service")

PROVIDER_MATCH_PREFIX = "cric_api_"
CRICKET_LOCAL_TZ = ZoneInfo("Asia/Kolkata")
_HTTP = httpx.Client(timeout=httpx.Timeout(8.0, connect=4.0),
                     limits=httpx.Limits(max_connections=10, max_keepalive_connections=5))


class CricketLiveMixin:
    @staticmethod
    def _discovery_interval():
        return timedelta(seconds=max(21600 if settings.CRICKET_LOW_QUOTA_MODE else 30,
                                     settings.CRICKET_SYNC_INTERVAL_SECONDS))

    @staticmethod
    def _live_demand(session, now):
        # Market GETs refresh selection quotes, including on suspended markets.
        # This signal is shared by all API instances and never updates a match's age.
        from app.models.cricket_exchange import Market, Selection
        return settings.EXCHANGE_BETTING_ENABLED and session.scalar(
            select(Market.id).join(Selection, Selection.market_id == Market.id)
            .join(CricketMatch, CricketMatch.id == Market.match_id)
            .where(Market.market_type == "MATCH_WINNER", Market.status.in_(("OPEN", "SUSPENDED")),
                   CricketMatch.is_completed.is_not(True),
                   or_(CricketMatch.is_live.is_(True), CricketMatch.scheduled_at.between(
                       now - timedelta(hours=1), now)),
                   Selection.updated_at >= now.replace(tzinfo=timezone.utc)
                   - timedelta(seconds=settings.CRICKET_SCORE_POLL_SECONDS + 5))
            .limit(1)
        ) is not None

    # ------------------------------------------------------------------ scoring / results
    @staticmethod
    def _score_for(team_name: str, score_items: Any, team_code: str = "") -> str:
        return results.score_for(team_name, score_items, team_code)

    @staticmethod
    def _find_winner(value, home_code, home_name, away_code, away_name):
        return results.find_winner(value, home_code, home_name, away_code, away_name)

    # ------------------------------------------------------------------ adaptive polling
    @staticmethod
    def _refresh_candidates(session, now):
        return session.query(CricketMatch).filter(
            CricketMatch.id.like(f"{PROVIDER_MATCH_PREFIX}%"),
            CricketMatch.is_completed.is_not(True),
            or_(CricketMatch.is_live.is_(True),
                CricketMatch.scheduled_at.between(now - timedelta(hours=1), now + timedelta(minutes=15))),
        )

    @staticmethod
    def _provider_get(url: str, params: Dict[str, Any]) -> Any:
        response = _HTTP.get(url, params=params)
        response.raise_for_status()
        return response.json()

    @classmethod
    def _claim_sync_slot(cls, session, leadership=None):
        """Serialize API and worker claims, then release all locks before provider I/O."""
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
        if state.next_sync_at and now < state.next_sync_at:
            retry = math.ceil((state.next_sync_at - now).total_seconds())
            session.rollback()
            return None, retry

        if (settings.CRICKET_LOW_QUOTA_MODE and state.last_discovery_at
                and now - state.last_discovery_at < cls._discovery_interval()
                and not cls._live_demand(session, now)):
            session.rollback()
            return None, 10  # Check for viewers locally. No provider request.

        same_day = state.last_sync_at and state.last_sync_at.date() == now.date()
        from app.services.cricket_key_usage import KeyBudget
        keys = settings.cricket_worker_keys()
        feed = CricketFeed(cls._provider_get, now, state.hits_today if same_day else None,
                           state.hits_limit if same_day else None,
                           budget=KeyBudget(session.get_bind(), keys) if keys else None)
        last_discovery = state.last_discovery_at
        state.last_sync_at = now
        # A crashed claimant releases the slot after the bounded batch's request budget.
        requests = settings.CRICKET_MAX_DISCOVERY_PAGES + settings.CRICKET_MAX_DETAIL_LOOKUPS
        state.next_sync_at = now + timedelta(seconds=10 * requests + 30)
        verify_leadership_epoch(session, leadership)
        session.commit()
        return feed, last_discovery

    @classmethod
    def _finish_sync_slot(cls, session, feed, leadership):
        from app.workers.leadership import verify_leadership_epoch

        state = session.get(CricketProviderSyncState, 1, with_for_update=True, populate_existing=True)
        if state.last_sync_at != feed.now:
            session.rollback()
            return 1  # A newer claimant owns the schedule.
        if feed.pages:
            state.last_discovery_at = feed.now
        next_discovery = (state.last_discovery_at or feed.now) + cls._discovery_interval()
        next_tick = next_discovery
        live = False
        if settings.CRICKET_LOW_QUOTA_MODE:
            live = True  # The demand gate above handles idle periods.
            next_tick = min(next_tick, feed.now + timedelta(seconds=settings.CRICKET_SCORE_POLL_SECONDS))
        elif settings.CRICKET_MAX_DETAIL_LOOKUPS:
            candidates = cls._refresh_candidates(session, feed.now)
            if candidates.first():
                live = (settings.EXCHANGE_BETTING_ENABLED and
                        candidates.filter(CricketMatch.is_live.is_(True)).first() is not None)
                next_tick = min(next_tick, feed.now + timedelta(seconds=settings.CRICKET_LIVE_SYNC_INTERVAL_SECONDS))
            else:
                # An idle worker can enter the live refresh window between discoveries.
                lead = timedelta(minutes=15)
                kickoff = session.scalar(select(CricketMatch.scheduled_at).where(
                    CricketMatch.id.like(f"{PROVIDER_MATCH_PREFIX}%"),
                    CricketMatch.is_completed.is_not(True),
                    CricketMatch.scheduled_at > feed.now + lead,
                    CricketMatch.scheduled_at < next_discovery + lead,
                ).order_by(CricketMatch.scheduled_at).limit(1))
                if kickoff:
                    next_tick = kickoff - lead
        state.next_sync_at = feed.next_allowed(next_tick, live=live)
        state.hits_today, state.hits_limit = feed.used, feed.limit
        retry = max(1, math.ceil((state.next_sync_at - feed.now).total_seconds()))
        verify_leadership_epoch(session, leadership)
        session.commit()
        if feed.blocked:
            logger.warning("CricketData quota backoff hitsToday=%s hitsLimit=%s retrySeconds=%s",
                           feed.used, feed.limit, retry)
        return retry

    # ------------------------------------------------------------------ serialising
    @classmethod
    def _to_match_dict(cls, match: CricketMatch, *, category: Optional[str] = None) -> Dict[str, Any]:
        category = category or cls._match_category(match)
        scheduled = match.scheduled_at.replace(tzinfo=timezone.utc) if match.scheduled_at else None
        stale_after = freshness_seconds()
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

    # ------------------------------------------------------------------ provider detail (no DB access)
    @staticmethod
    def _fill_result(mapped: Dict[str, Any], feed: CricketFeed) -> None:
        """Finished match with unknown winner: status text first (free), then one match_info call."""
        if mapped["match_winner"] or results.is_void_result(mapped["status_text"]):
            return
        names = (mapped["home_code"], mapped["home_name"], mapped["away_code"], mapped["away_name"])
        winner = results.winner_from_status(mapped["status_text"], *names)
        if winner:
            mapped["match_winner"] = winner
            return
        detail = feed.detail(mapped["external_id"])
        if detail:
            status = str(detail.get("status") or "")[:100]
            if status:
                mapped["status_text"] = status
            mapped["match_winner"] = (results.find_winner(detail.get("matchWinner"), *names)
                                      or results.winner_from_status(status, *names))
            mapped["toss_winner"] = (results.find_winner(detail.get("tossWinner"), *names)
                                     or mapped["toss_winner"])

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
        match.is_completed = bool(detail.get("matchEnded")) or bool(match.match_winner)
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
    def _discover_fixtures(cls, session, feed, changed, settlements, leadership):
        rows, complete = feed.discover(cls._current_match_list)
        if not feed.pages:
            return False
        ratings = cached_ratings_map(session, allow_cold_build=True)
        window = cls._display_window_utc()
        seen = set()
        for raw in rows:
            mapped = cls._map_provider_match(raw)
            if not mapped:
                logger.warning("CricketData discovery incomplete reason=invalid_team_or_id match=%s", raw.get("id"))
                complete = False
                continue
            seen.add(mapped["id"])
            # Existing rows outside the display window still need confirmed results.
            if (not cls._in_display_window(mapped["scheduled_at"], mapped["is_live"], window=window)
                    and session.get(CricketMatch, mapped["id"]) is None):
                continue
            if mapped["is_completed"]:
                session.rollback()  # no read transaction held during a potential detail request
                cls._fill_result(mapped, feed)
            updates, events = cls._apply_mapped(session, mapped, feed.now, ratings, leadership=leadership)
            changed.extend(updates)
            settlements.extend(events)
        session.rollback()
        if complete:
            cls._refresh_scores(session, feed, changed, settlements, leadership, seen=seen)
        return complete

    @classmethod
    def _refresh_scores(cls, session, feed, changed, settlements, leadership, *, seen=None):
        """A non-None seen set comes exclusively from a complete discovery."""
        from app.workers.leadership import StaleLeadershipEpochError, verify_leadership_epoch

        query = cls._refresh_candidates(session, feed.now)
        if seen is not None:
            query = query.filter(CricketMatch.is_live.is_(True), ~CricketMatch.id.in_(seen))
        query = query.order_by(CricketMatch.updated_at.asc(), CricketMatch.id)
        compact = seen is None and settings.CRICKET_LOW_QUOTA_MODE
        bulk = (seen is None and settings.EXCHANGE_BETTING_ENABLED and feed.details_left
                and query.offset(feed.details_left).first() is not None)
        if seen is None and not bulk and not compact:
            query = query.limit(feed.details_left)
        candidates = query.with_entities(CricketMatch.id, CricketMatch.external_id).all()
        session.rollback()

        scores = None
        if compact:
            scores = feed.scoreboard()
        elif bulk:
            wanted = {external_id for _, external_id in candidates if external_id}
            scores = feed.live_scores(wanted, cls._current_match_list) if wanted else {}
            logger.info("CricketData live batch requested=%d refreshed=%d calls=%d",
                        len(wanted), len(scores), feed.calls)
        for match_id, external_id in candidates:
            detail = scores.get(external_id) if scores is not None else feed.detail(external_id)
            if not detail and seen is None:
                continue  # Failed refreshes never count as discovery misses.
            try:
                match = session.get(CricketMatch, match_id, with_for_update=True, populate_existing=True)
                if match is None or match.is_completed:
                    session.rollback()
                    continue
                verify_leadership_epoch(session, leadership)
                if compact:
                    detail = feed.score_detail(detail, match)
                    if not detail:
                        session.rollback()
                        continue
                if not detail:
                    if not match.is_live or match.category == "STALE":
                        session.rollback()
                        continue
                    misses = match.feed_misses + 1
                    # Recording a miss must not move the timestamp of the last good score.
                    session.execute(update(CricketMatch).where(CricketMatch.id == match_id).values(
                        feed_misses=misses, updated_at=CricketMatch.updated_at,
                        category="STALE" if misses >= 2 else match.category))
                    if misses >= 2:
                        session.refresh(match)
                        payload = cls._to_match_dict(match)
                    session.commit()
                    if misses >= 2:
                        changed.append(payload)
                        logger.warning("CricketData stale match=%s complete_misses=%d", match_id, misses)
                    continue
                before = cls._state_signature(match)
                cls._apply_detail(match, detail)
                match.feed_misses = 0
                match.updated_at = feed.now
                local = []
                cls._settle_from_state(session, match, local)
                payload = cls._to_match_dict(match) if before != cls._state_signature(match) else None
                session.commit()
                if payload:
                    changed.append(payload)
                settlements.extend(local)
            except Exception as exc:
                session.rollback()
                if isinstance(exc, StaleLeadershipEpochError):
                    raise
                logger.exception("CricketData failed to refresh match=%s", match_id)

    @classmethod
    def sync_live_matches(cls, session, leadership=None) -> Dict[str, Any]:
        if not settings.cricket_worker_configured:
            raise AppException(status=503, message="Live cricket data is not configured. Set CRICKET_API_KEY to enable provider sync.",
                               message_code="ERR_CRICKET_PROVIDER_UNCONFIGURED")

        feed, previous = cls._claim_sync_slot(session, leadership=leadership)
        changed, settlements = [], []
        complete = None
        if feed is None:
            retry = previous
            message = "Cooldown active. Showing saved matches."
        else:
            due = previous is None or feed.now - previous >= cls._discovery_interval()
            try:
                if due:
                    complete = cls._discover_fixtures(session, feed, changed, settlements, leadership)
                else:
                    cls._refresh_scores(session, feed, changed, settlements, leadership)
            except AppException:
                session.rollback()
                feed.retry_at = feed.retry_at or feed.now + timedelta(seconds=60)
                cls._finish_sync_slot(session, feed, leadership)
                raise
            retry = cls._finish_sync_slot(session, feed, leadership)
            if feed.blocked:
                message = "Provider quota reached. Showing available matches until retry."
            elif complete is False:
                message = "Partial fixture feed. Previously saved matches retained."
            else:
                message = "Cricket fixtures synchronized." if due else "Live cricket scores refreshed."

        if any(item.get("category") == "COMPLETED" for item in changed):
            cached_ratings_map(session, refresh=True)
        return {
            "success": True,
            "syncedCount": session.query(CricketMatch).filter(CricketMatch.id.like(f"{PROVIDER_MATCH_PREFIX}%")).count(),
            "updatedCount": len(changed), "matches": changed, "settlements": settlements,
            "providerInfo": feed.info if feed else None,
            "feedComplete": complete, "pagesFetched": feed.pages + feed.live_pages if feed else 0,
            "fromCache": feed is None or (feed.blocked and not feed.pages and not feed.live_pages and not changed),
            "nextSyncInSeconds": retry, "message": message,
        }
