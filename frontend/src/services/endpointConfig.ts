/** Public endpoint configuration shared by REST and WebSocket clients. */
const apiOrigin = (process.env.NEXT_PUBLIC_API_URL || '').trim().replace(/\/+$/, '');
const gatewayOrigin = (process.env.NEXT_PUBLIC_WS_URL || '').trim();
const proxyOrigin = (process.env.NEXT_PUBLIC_API_PROXY_ORIGIN ?? 'https://mab-7lc3.onrender.com').trim();

export function resolveApiUrl(endpoint: string): string {
  if (/^https?:\/\//i.test(endpoint)) return endpoint;
  return apiOrigin ? `${apiOrigin}${endpoint.startsWith('/') ? endpoint : `/${endpoint}`}` : endpoint;
}

export function resolveWebSocketUrl(path: '/ws' | '/ws/aviator', ticket: string): string {
  // The dedicated gateway serves only /ws. The API owns /ws/aviator.
  const gateway = path === '/ws' ? gatewayOrigin : '';
  const endpoint = new URL(gateway || apiOrigin || proxyOrigin || window.location.origin);
  endpoint.protocol = endpoint.protocol === 'https:' || endpoint.protocol === 'wss:' ? 'wss:' : 'ws:';
  endpoint.pathname = path;
  endpoint.search = new URLSearchParams({ ticket }).toString();
  endpoint.hash = '';
  return endpoint.toString();
}
