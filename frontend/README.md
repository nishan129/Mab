# CRICX frontend

The frontend uses Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4, Lucide React and Framer Motion. It runs independently from the existing API and WebSocket services.

## Run locally

Use Node.js 22 or later (Node.js 22.15+ for the test runner).

```sh
npm ci
npm run dev
```

The development server runs at `http://localhost:3000`.

Copy `.env.example` to `.env.local` to configure the frontend. For an existing local backend on port 8000, set `NEXT_PUBLIC_API_URL=http://localhost:8000`. The frontend also accepts the previous `VITE_API_URL` and `VITE_WS_URL` build variables as fallbacks for existing deployment settings.

- `NEXT_PUBLIC_API_URL` sets the REST API origin and the default WebSocket origin. Leave it empty for same-origin REST requests through Next.js rewrites.
- `NEXT_PUBLIC_WS_URL` optionally sets the dedicated `/ws` gateway. `/ws/aviator` uses the API origin.
- `NEXT_PUBLIC_API_PROXY_ORIGIN` overrides the existing deployed API origin when using the same-origin proxy.
- `NEXT_PUBLIC_SITE_URL` sets the public frontend origin for canonical URLs and the sitemap. Vercel's production hostname is used if this is unset.

Use origins without path segments, and rebuild after changing public production variables. Authentication continues to use the existing API session cookies. Configure the existing API to allow the frontend origin if you use a direct cross-origin API URL.

## Signup phone verification

`auth.js` reads the Firebase Web app settings below. Put them in `frontend/.env.local` for development and in the frontend build environment for deployment. Use the Web app config from one Firebase project. Keep service account credentials out of the frontend.

| Firebase Web app field | Next.js variable |
| --- | --- |
| `apiKey` | `NEXT_PUBLIC_FIREBASE_API_KEY` |
| `authDomain` | `NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN` |
| `projectId` | `NEXT_PUBLIC_FIREBASE_PROJECT_ID` |
| `appId` | `NEXT_PUBLIC_FIREBASE_APP_ID` |

Set `FIREBASE_PROJECT_ID` to that same `projectId` in the repository root `.env` or the deployed `sat-api` environment. Restart the API and Next.js after local changes. Rebuild the frontend after changing deployment variables.

On Register, choose exactly eight characters using A–Z, a–z, numbers, `@` and `#`. Include an uppercase letter, a lowercase letter, a digit and at least one of the two symbols.

**Send OTP** uses Firebase Phone Authentication and reCAPTCHA. Check that Phone is enabled for the project and the site domain is authorized. Use a configured Firebase fictional phone number for local verification. Enter its six-digit code and select **Verify OTP & Create Account**. The API verifies the signed Firebase ID token and checks its phone number against the submitted number before creating an account. Mobile and password login does not use OTP.

## Production and verification

```sh
npm run typecheck
npm run lint
npm test
npm run build
npm start
```

Next.js emits the production application into `.next/`. Deploy the `frontend` directory with the Next.js framework preset on Vercel, or run `npm start` behind a reverse proxy. The existing Vercel lottery cron and REST rewrite destinations are retained.

With the production frontend running at `http://127.0.0.1:3000`, run `npm run test:browser` to verify routes, responsive navigation, image loading, registration, and authentication redirects using isolated browser API fixtures. Set `FRONTEND_TEST_ORIGIN` for another local port and `ROAD_TEST_CHROME` for a custom Chrome executable. The browser smoke test does not require the backend or a real account.

The older repository-level Road Crossing browser harness serves `dist/index.html` with a Python test server. It needs a separate harness migration to run against a Next.js server. The frontend's existing Road Crossing browser test and game component/service tests remain in the project.

## Structure

- `src/app/` contains file-based routes, legacy URL entries, route metadata, the root layout, and application providers.
- `src/screens/` contains the existing page components and game-specific hooks/styles.
- `src/components/`, `src/context/`, `src/services/`, and `src/types/` retain the shared UI, auth, game, wallet, and real-time integration code.
- `public/` contains the existing images, fonts, icons and audio.

Protected screens wait for the existing cookie-session validation before rendering. The admin route also checks the authenticated user's role. Public pages are prerendered when possible and live content continues to load through the existing API services after hydration.
