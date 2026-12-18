import assert from 'node:assert/strict';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import React from 'react';
import { createServer } from 'vite';

test('exchange modal applies the reconnect snapshot and ignores an older book event', async (t) => {
  const vite = await createServer({
    root: fileURLToPath(new URL('../../../', import.meta.url)), configFile: false, envFile: false,
    server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error',
  });
  t.after(() => vite.close());
  const { CricketBettingModal } = await vite.ssrLoadModule('/src/components/cricket/CricketBettingModal.tsx');
  const { cricketService } = await vite.ssrLoadModule('/src/services/cricketService.ts');
  const book = version => ({ matchId: 'fixture', marketType: 'MATCH_WINNER', version,
    status: 'OPEN', back: [], lay: [] });
  t.mock.method(cricketService, 'getExchangeBook', async () => book(1));
  t.mock.method(cricketService, 'getExchangeOrders', async () => []);
  const originalEventSource = globalThis.EventSource;
  let stream;
  globalThis.EventSource = class extends EventTarget {
    constructor() { super(); stream = this; }
    close() {}
  };
  const react = React.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE;
  const previous = react.H;
  const cleanups = [];
  const books = [];
  let index = 0;
  try {
    react.H = {
      useContext: () => ({ isAuthenticated: true, wallet: {}, refreshAccount: async () => {} }),
      useState(value) {
        const slot = index++;
        return [value, next => { if (slot === 8) books.push(next); }];
      },
      useRef: current => ({ current }), useCallback: fn => fn,
      useEffect(effect) {
        const cleanup = effect();
        if (cleanup) cleanups.push(cleanup);
      },
    };
    const market = { status: 'SUSPENDED', orderPlacementEnabled: false };
    CricketBettingModal({
      match: { id: 'fixture', category: 'TODAY', home: { code: 'IND', name: 'India' },
        away: { code: 'AUS', name: 'Australia' }, markets: { matchWinner: market, tossWinner: market } },
      onClose() {},
    });
    react.H = previous;
    await new Promise(resolve => setImmediate(resolve));
    stream.onopen();
    stream.onopen(); // Browser EventSource reconnect.
    stream.dispatchEvent(new MessageEvent('snapshot', { data: JSON.stringify(book(3)) }));
    stream.dispatchEvent(new MessageEvent('book', { data: JSON.stringify({ version: 2, data: book(2) }) }));
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(books.at(-1).version, 3);
  } finally {
    react.H = previous;
    for (const cleanup of cleanups) cleanup();
    globalThis.EventSource = originalEventSource;
  }
});
