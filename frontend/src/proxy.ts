import { randomBytes } from 'node:crypto';
import { NextResponse, type NextRequest } from 'next/server';

function origin(value: string | undefined, websocket = false): string | undefined {
  if (!value) return;
  try {
    const url = new URL(value);
    if (url.username || url.password) return;
    if (websocket && url.protocol === 'https:') url.protocol = 'wss:';
    if (websocket && url.protocol === 'http:') url.protocol = 'ws:';
    const allowed = websocket ? ['ws:', 'wss:'] : ['http:', 'https:'];
    if (allowed.includes(url.protocol)) return url.origin;
  } catch {
    return undefined;
  }
}

export function proxy(request: NextRequest) {
  const nonce = randomBytes(16).toString('base64');
  const api = process.env.NEXT_PUBLIC_API_URL;
  const apiSockets = api || process.env.NEXT_PUBLIC_API_PROXY_ORIGIN;
  const gateway = process.env.NEXT_PUBLIC_WS_URL;
  const firebaseDomain = process.env.NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN;
  const firebase = firebaseDomain ? origin(`https://${firebaseDomain}`) : undefined;
  const captchas = ['https://challenges.cloudflare.com', 'https://www.google.com', 'https://www.recaptcha.net'];
  const connections = [
    origin(api), origin(apiSockets, true), origin(gateway, true), firebase, ...captchas,
    'https://identitytoolkit.googleapis.com', 'https://securetoken.googleapis.com',
    'https://www.googleapis.com', 'https://recaptchaenterprise.googleapis.com',
  ].filter(Boolean).join(' ');
  const frames = [...captchas, ...(firebase ? [firebase] : [])].join(' ');
  const developmentScript = process.env.NODE_ENV === 'development' ? " 'unsafe-eval'" : '';
  const policy = [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${developmentScript} ${frames} https://www.gstatic.com`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob: https:",
    "font-src 'self' data:",
    "media-src 'self' data: blob:",
    `connect-src 'self' ${connections}`,
    `frame-src ${frames}`,
    "frame-ancestors 'none'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
  ].join('; ');

  const headers = new Headers(request.headers);
  headers.set('Content-Security-Policy', policy);
  const response = NextResponse.next({ request: { headers } });
  response.headers.set('Content-Security-Policy', policy);
  // Shared caches must not reuse HTML containing a request-specific nonce.
  response.headers.set('Cache-Control', 'private, no-store');
  return response;
}

export const config = {
  matcher: ['/((?!api(?:/|$)|bpi(?:/|$)|_next/|favicon\\.svg$|robots\\.txt$|sitemap\\.xml$).*)'],
};
