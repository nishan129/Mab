import assert from 'node:assert/strict';
import test from 'node:test';

const ticket = 'one + two&x=/?#';
const api = 'https://api.example.test';
const gateway = 'wss://gateway.example.test';

// Load the same endpoint module under isolated public Next.js build settings.
let sequence = 0;
async function loadEndpoints(t, apiUrl, wsUrl, withRewrite) {
  const variables = {
    NEXT_PUBLIC_API_URL: apiUrl,
    NEXT_PUBLIC_WS_URL: wsUrl,
    NEXT_PUBLIC_API_PROXY_ORIGIN: withRewrite ? 'https://legacy.example.test' : '',
  };
  const previous = Object.fromEntries(Object.keys(variables).map(key => [key, process.env[key]]));
  const previousWindow = globalThis.window;
  for (const [key, value] of Object.entries(variables)) {
    if (value === undefined) delete process.env[key];
    else process.env[key] = value;
  }
  globalThis.window = { location: { origin: 'http://localhost:3000' } };
  t.after(() => {
    for (const [key, value] of Object.entries(previous)) {
      if (value === undefined) delete process.env[key];
      else process.env[key] = value;
    }
    globalThis.window = previousWindow;
  });
  return import(`./endpointConfig.ts?test=${++sequence}`);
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
