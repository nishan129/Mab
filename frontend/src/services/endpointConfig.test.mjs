import assert from 'node:assert/strict';
import test from 'node:test';
import { createServer } from 'vite';

const ticket = 'one + two&x=/?#';
const api = 'https://api.example.test';
const gateway = 'wss://gateway.example.test';

// Load the actual Vite module with isolated build settings, without opening a socket.
async function loadEndpoints(t, apiUrl, wsUrl, withRewrite) {
  const rewrites = withRewrite
    ? [{ source: '/api/:path*', destination: 'https://legacy.example.test/api/:path*' }]
    : [];
  const vite = await createServer({
    configFile: false,
    envDir: false,
    server: { middlewareMode: true, hmr: false, watch: null },
    optimizeDeps: { noDiscovery: true },
    define: {
      'import.meta.env.VITE_API_URL': JSON.stringify(apiUrl) ?? 'undefined',
      'import.meta.env.VITE_WS_URL': JSON.stringify(wsUrl) ?? 'undefined',
      'window.location.origin': JSON.stringify('http://localhost:3000'),
    },
    plugins: [{
      name: 'test-api-rewrite',
      load(id) {
        if (id.endsWith('/vercel.json')) return JSON.stringify({ rewrites });
      },
    }],
  });
  t.after(() => vite.close());
  return vite.ssrLoadModule('/src/services/endpointConfig.ts');
}

for (const withRewrite of [true, false]) {
  const fallback = withRewrite ? 'wss://legacy.example.test' : 'ws://localhost:3000';
  for (const [name, apiUrl, wsUrl, aviator, generic] of [
    ['neither', undefined, undefined, fallback, fallback],
    ['API only', api, undefined, 'wss://api.example.test', 'wss://api.example.test'],
    ['gateway only', undefined, gateway, fallback, gateway],
    ['both', api, gateway, 'wss://api.example.test', gateway],
    ['blank settings', '  ', '', fallback, fallback],
    ['local origins', ' http://localhost:8000/ ', ' ws://localhost:8001/ws?old=1#old ',
      'ws://localhost:8000', 'ws://localhost:8001'],
  ]) {
    test(`${name} with ${withRewrite ? 'API rewrite' : 'page fallback'}`, async (t) => {
      const { resolveApiUrl, resolveWebSocketUrl } = await loadEndpoints(t, apiUrl, wsUrl, withRewrite);
      assert.equal(resolveApiUrl('/api/aviator/ws-ticket'),
        (apiUrl?.trim().replace(/\/+$/, '') || '') + '/api/aviator/ws-ticket');
      for (const [path, origin] of [['/ws', generic], ['/ws/aviator', aviator]]) {
        const url = new URL(resolveWebSocketUrl(path, ticket));
        assert.equal(url.origin, origin, path);
        assert.equal(url.pathname, path);
        assert.deepEqual([...url.searchParams], [['ticket', ticket]]);
        assert.equal(url.hash, '');
      }
    });
  }
}
