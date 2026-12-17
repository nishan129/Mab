# Phase 6: API and WebSocket hostname cutover

## Routing change staged in this phase

Set the public build variables in Vercel after DNS, TLS and health checks pass. Use
origins without paths and rebuild the frontend after changing them.

- `VITE_API_URL=https://api.example.com` selects `sat-api` for REST, including the
  Aviator ticket request, and `wss://api.example.com/ws/aviator` for the game.
  Keep `API_WEBSOCKET_ROUTES_ENABLED=true` on `sat-api` even with a dedicated gateway.
- `VITE_WS_URL=wss://ws.example.com` selects `sat-ws-gateway` for generic `/ws` only.

| Vercel settings | REST | Aviator `/ws/aviator` | Generic `/ws` |
| --- | --- | --- | --- |
| Both | API | API | Gateway |
| API only | API | API | API |
| Gateway only | Relative `/api` | API fallback | Gateway |
| Both blank | Relative `/api` | API fallback | API fallback |

The API fallback uses the origin of the `/api/:path*` rewrite destination if present,
then the page origin. HTTPS origins use WSS and HTTP origins use WS.

The `/api` rewrite is deliberately **retained** in this phase. The SPA fallback also remains.
The current `frontend/vercel.json` is:

```json
{
  "crons": [
    { "path": "/api/v1/lottery/cron/tick", "schedule": "* * * * *" }
  ],
  "rewrites": [
    { "source": "/api/:path*", "destination": "https://mab-7lc3.onrender.com/api/:path*" },
    { "source": "/(.*)", "destination": "/index.html" }
  ]
}
```

After direct API traffic has been stable and the rewrite-removal step is separately approved,
the planned rewrite list is:

```json
{
  "crons": [
    { "path": "/api/v1/lottery/cron/tick", "schedule": "* * * * *" }
  ],
  "rewrites": [
    { "source": "/(.*)", "destination": "/index.html" }
  ]
}
```

This later step removes only the API rewrite; the SPA deep-link fallback and the existing
cron definition remain. The frontend does not treat Vercel's HTTP rewrite as a WebSocket
tunnel; its blank-env legacy fallback connects directly to the API host named by the rewrite
destination.

## Cookie, CORS, and CSRF

- Access and refresh cookies are host-only (no `Domain` attribute), so for the example
  deployment they belong to `api.example.com` and are not exposed to sibling hosts.
- Both cookies are `Secure`, `HttpOnly`, and `SameSite=Lax` in production. The frontend
  makes credentialed HTTPS requests from `app.example.com` to `api.example.com`; these
  are cross-origin but same-site, so Lax permits the cookie without widening it to
  cross-site `SameSite=None`. The refresh cookie remains restricted to `/api/auth/refresh`.
- Cookie-authenticated POST/PUT/PATCH/DELETE requests require an `Origin` exactly present
  in `BACKEND_CORS_ORIGINS`; a missing or untrusted Origin is rejected. CORS uses the
  same exact origins with credentials and explicit methods/headers.
- `WS_ALLOWED_ORIGINS` must match `BACKEND_CORS_ORIGINS` in deployment configuration.
  The API and gateway Render entries must be given the same exact app-origin list.
- Refresh continues rotating the refresh token and issuing the access cookie on the API
  host. Logout deletes both host-only cookies with their original paths and attributes.

## Cutover and rollback

1. Configure and verify `api.` and `ws.` DNS, TLS, API `/health`, gateway `/health` and
   `/readyz`; confirm both services use the exact app origin in CORS/WS allowlists.
2. Run the full flow in staging: login, token refresh, wallet read, bet with
   `Idempotency-Key`, cashier, generic/Aviator ticket sockets and reconnect/resync, logout,
   and a refresh on a nested SPA route.
3. Set public `VITE_API_URL` and `VITE_WS_URL` in the staging Vercel build environment and
   deploy. Verify direct traffic and browser cookies.
4. Repeat with limited production traffic, then move all production traffic by setting the
   two public Vercel build variables and rebuilding. Keep both old API and WS hosts alive
   during DNS/cache transition.
5. Only after the production interval is accepted, separately remove the `/api` rewrite
   using the after example above. Keep the `/(.*)` SPA fallback.

Rollback the hostname cutover by unsetting `VITE_API_URL` and `VITE_WS_URL`, restoring the
retained `/api` rewrite if it was removed later, and rebuilding. The client then sends REST
through the rewrite and opens the legacy direct API-host WSS connection from the same public
rewrite destination config. Revert cookie and CORS settings together
with the frontend cutover: set `AUTH_COOKIE_SAMESITE=none` (Secure remains required) and
restore the matching exact API/WS origin lists in the same backend deployment. The default
and normal production setting remains `lax`. Keep old API/WS DNS endpoints live until cached
clients have rolled back. Do not combine rewrite removal with the first env cutover.

Only public endpoint origins belong in Vercel build variables; never put credentials or
backend secrets there.
