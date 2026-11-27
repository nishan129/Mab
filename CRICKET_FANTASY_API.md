# CricketData API: verified integration

This note records provider behavior checked against CricketData's current documentation and the key configured in this workspace on 25 November 2026. The key is not included here or sent to the frontend.

## Provider API workflow

All requests use `https://api.cricapi.com/v1/`, an `apikey` query parameter, and a JSON response envelope with `status`, `data`, and usage metadata under `info`. Match and player identifiers are provider-generated IDs and must be passed unchanged to dependent endpoints.

| Purpose | Endpoint | Required input | Availability and use |
| --- | --- | --- | --- |
| Current fixtures and scores | `currentMatches` | `apikey`, optional `offset` | Returns live/current matches, scores, team info, status, series ID and `fantasyEnabled`. |
| Match detail | `match_info` | `apikey`, `id` | Match metadata, score/status and result fields. |
| Series schedule | `series_info` | `apikey`, `id` | Series metadata and its match list. |
| Player detail | `players_info` | `apikey`, `id` | Player name, role, batting/bowling styles and country. Provider documentation says player photos are not currently supplied. |
| Fantasy squad | `match_squad` | `apikey`, `id` | Match-specific squads and player identifiers when the provider has published them. An empty successful response means the provider has not published a squad yet. |
| Fantasy scorecard | `match_scorecard` | `apikey`, `id` | Detailed innings batting, bowling, fielding, extras and totals. |
| Fantasy points | `match_points` | `apikey`, `id`, optional `ruleset` | Provider-calculated per-innings and total player points for the selected ruleset. Points can change while a match is in progress. |
| Ball by ball | Not enabled in this integration | — | CricketData describes this API as still in testing / details forthcoming. We do not invent or call an undocumented endpoint. |

The documented dependency order is: fetch `currentMatches`, select a match whose `fantasyEnabled` flag is true, then pass its `id` to the squad, scorecard and points endpoints. Fantasy endpoints require a paid plan according to the provider documentation. Current scores are described as being updated approximately to the minute; this describes provider freshness, not the app's polling interval.

Fantasy points are calculated by CricketData using the account's configured ruleset (or its default ruleset when omitted). The app displays the returned values; it does not reproduce or guess provider scoring rules.

References: [Fantasy API documentation](https://cricketdata.org/how-to-use-fantasy-cricket-api.aspx), [general API guide](https://cricketdata.org/how-to-use-cricket-data-api.aspx), [live score API](https://cricketdata.org/live-cricket-score-api/), [Python examples](https://cricketdata.org/python-code-samples/), [pricing and quotas](https://cricketdata.org/pricing/).

## Verification against the configured key

The API key was present in the backend environment. A sanitized read-only provider check succeeded for `currentMatches`, `match_scorecard`, and `match_points`. The selected match advertised `fantasyEnabled: true`; `match_squad` returned a successful but empty list, so the UI reports that the provider has not published a lineup instead of filling in sample players. The observed `info` reported a 100-unit limit, and each fantasy endpoint call increased `hitsToday` by 10. CricketData's free-plan documentation describes a 100-request daily quota, while its fantasy APIs are paid-plan features. This quota is too small for continuous polling of all three fantasy endpoints across many matches; a higher-quota plan is needed for frequent live updates.

## App integration

- `CricketService.sync_live_matches` maps the provider match ID and `fantasyEnabled` flag to the existing `CricketMatch` row. Failed or malformed provider responses do not replace stored match data.
- The Cricket Arena's **Sync** action now calls the provider sync operation. A shared database cooldown prevents repeated clicks or multiple app workers from spending the provider quota repeatedly. The default match polling interval is 1800 seconds; set `CRICKET_SYNC_INTERVAL_SECONDS` to a lower value only when the provider plan supports the added request volume.
- `GET /api/cricket/match/{match_id}/fantasy` accepts only a provider-backed app match and serves squad, scorecard and points from a PostgreSQL snapshot. It only replaces a cached endpoint payload after a successful, structurally valid provider response. Advisory locking prevents concurrent workers from duplicating the same refresh.
- `CRICKET_FANTASY_CACHE_SECONDS` defaults to 7200 seconds. The browser reads the app endpoint every 60 seconds, while actual provider calls are throttled by the shared cache. Increase the provider plan before lowering the cache interval.
- The API key stays in backend settings. No fantasy data is fabricated when the provider has not published it, rejects access, or exhausts quota.
- Existing cricket match websocket updates continue to update match cards. The fantasy panel displays the last provider snapshot and its refresh time; the browser does not calculate points locally.

## Database and rollout

The existing `cricket_matches` table remains the canonical match record. The new `fantasy_enabled` column records provider eligibility. `cricket_fantasy_snapshots` stores raw JSON snapshots for squad, scorecard and points with per-endpoint sync timestamps. `cricket_provider_sync_state` stores the shared match-feed cooldown so app workers coordinate against one provider quota.

Apply the new Alembic migration (`f8d42a91c6b3`) before deploying the app. Configure `CRICKET_API_KEY`, `CRICKET_SYNC_INTERVAL_SECONDS`, and `CRICKET_FANTASY_CACHE_SECONDS` on the backend. Test API access and quota on the provider account before reducing cache/polling intervals.
