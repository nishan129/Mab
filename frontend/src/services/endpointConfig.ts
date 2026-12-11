import vercelConfig from '../../vercel.json';

/** Public endpoint configuration shared by REST and WebSocket clients. */
const apiOrigin = (import.meta.env.VITE_API_URL || '').trim().replace(/\/+$/, '');
const wsOrigin = (import.meta.env.VITE_WS_URL || '').trim();
const legacyApiRewrite = (vercelConfig.rewrites as Array<{ source: string; destination: string }> | undefined)
  ?.find((rewrite) => rewrite.source === '/api/:path*');
const legacyApiOrigin = legacyApiRewrite ? new URL(legacyApiRewrite.destination).origin : '';

export function resolveApiUrl(endpoint: string): string {
  if (/^https?:\/\//i.test(endpoint)) return endpoint;
  return apiOrigin ? `${apiOrigin}${endpoint.startsWith('/') ? endpoint : `/${endpoint}`}` : endpoint;
}

export function resolveWebSocketUrl(path: '/ws' | '/ws/aviator', ticket: string): string {
  let endpoint: URL;
  if (wsOrigin) {
    endpoint = new URL(wsOrigin);
  } else if (apiOrigin) {
    endpoint = new URL(apiOrigin);
  } else if (legacyApiOrigin) {
    // Preserve the accepted legacy API-host socket path during env-only rollback.
    endpoint = new URL(legacyApiOrigin);
  } else {
    endpoint = new URL(window.location.origin);
  }
  endpoint.protocol = endpoint.protocol === 'https:' || endpoint.protocol === 'wss:' ? 'wss:' : 'ws:';
  endpoint.pathname = path;
  endpoint.search = new URLSearchParams({ ticket }).toString();
  endpoint.hash = '';
  return endpoint.toString();
}
