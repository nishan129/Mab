import assert from 'node:assert/strict';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import React from 'react';
import { createServer } from 'vite';

test('Live requests real fixtures only and refreshes even with the socket connected', async (t) => {
  const vite = await createServer({
    root: fileURLToPath(new URL('../../', import.meta.url)), configFile: false, envFile: false,
    server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error',
  });
  t.after(() => vite.close());
  const { CricketPage } = await vite.ssrLoadModule('/src/pages/CricketPage.tsx');
  const { wsService } = await vite.ssrLoadModule('/src/services/websocketService.ts');
  const { api } = await vite.ssrLoadModule('/src/services/api.ts');
  t.mock.method(wsService, 'isConnected', () => true);
  const reads = t.mock.method(api, 'get', async () => ({ matches: [], total: 0 }));
  t.mock.timers.enable({ apis: ['setInterval', 'setTimeout'] });
  const { window, document } = globalThis;
  globalThis.window = Object.assign(new EventTarget(), { setTimeout, clearTimeout, setInterval, clearInterval });
  globalThis.document = Object.assign(new EventTarget(), { visibilityState: 'visible' });
  const react = React.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE;
  const previous = react.H;
  const cleanups = [];
  try {
    react.H = {
      useContext: () => ({}), useState: value => [value === 'ALL' ? 'LIVE' : value, () => {}],
      useMemo: make => make(), useRef: current => ({ current }), useCallback: fn => fn,
      useEffect(effect) { const cleanup = effect(); if (cleanup) cleanups.push(cleanup); },
    };
    CricketPage();
    t.mock.timers.tick(60000);
    const paths = reads.mock.calls.map(call => call.arguments[0]);
    assert.ok(!paths.some(path => path.includes('/demo/')));
    assert.equal(paths.filter(path => path === '/api/cricket/matches/live').length, 2);
  } finally {
    react.H = previous;
    for (const cleanup of cleanups) cleanup();
    Object.assign(globalThis, { window, document });
    t.mock.timers.reset();
  }
});

test('Today keeps a live provider-only match and the stale warning when local markets are unavailable', async (t) => {
  const vite = await createServer({
    root: fileURLToPath(new URL('../../', import.meta.url)), configFile: false, envFile: false,
    server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error',
  });
  t.after(() => vite.close());
  const { cricketService } = await vite.ssrLoadModule('/src/services/cricketService.ts');
  const { api } = await vite.ssrLoadModule('/src/services/api.ts');
  t.mock.method(api, 'get', async path => {
    if (path === '/api/cricket/matches') throw new Error('unavailable');
    assert.equal(path, '/api/cricket/matches/today');
    return { total: 1, stale: true, error: 'Limited coverage', matches: [{
      localId: 'cric_api_1', category: 'LIVE', name: 'Women T10', status: 'Batting',
      startTime: '19 Dec 2026, 00:00 IST', home: { name: 'India', score: '55/1' },
      away: { name: 'Nepal' },
    }] };
  });
  const result = await cricketService.getMatches('TODAY');
  assert.equal(result.stale, true);
  assert.equal(result.error, 'Limited coverage');
  assert.equal(result.matches[0].home.score, '55/1');
  assert.equal(result.matches[0].category, 'LIVE');
  assert.equal(result.matches[0].startTime, '19 Dec 2026, 00:00 IST');
  assert.equal(result.matches[0].markets, undefined);
});

test('a connected Cricket page re-reads Today at IST midnight without a provider sync', async (t) => {
  const vite = await createServer({
    root: fileURLToPath(new URL('../../', import.meta.url)), configFile: false, envFile: false,
    server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error',
  });
  t.after(() => vite.close());
  const { CricketPage } = await vite.ssrLoadModule('/src/pages/CricketPage.tsx');
  const { cricketService } = await vite.ssrLoadModule('/src/services/cricketService.ts');
  const { wsService } = await vite.ssrLoadModule('/src/services/websocketService.ts');
  t.mock.method(wsService, 'isConnected', () => true);
  const reads = t.mock.method(cricketService, 'getMatches', async () => ({ matches: [], total: 0 }));
  const sync = t.mock.method(cricketService, 'syncMatches', async () => ({}));
  const now = Date.parse('2026-12-31T18:29:59Z');
  t.mock.timers.enable({ apis: ['Date', 'setTimeout'], now });
  const { window, document } = globalThis;
  globalThis.window = Object.assign(new EventTarget(), { setTimeout, clearTimeout, setInterval, clearInterval });
  globalThis.document = Object.assign(new EventTarget(), { visibilityState: 'visible' });
  const react = React.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE;
  const previous = react.H;
  const cleanups = [];
  function unmount() {
    for (const cleanup of cleanups.splice(0)) cleanup();
  }
  try {
    // Run the page's real effects with the Today tab selected and no socket events.
    react.H = {
      useContext: () => ({}),
      useState: value => [value === 'ALL' ? 'TODAY' : value, () => {}],
      useMemo: make => make(), useRef: current => ({ current }), useCallback: fn => fn,
      useEffect(effect) {
        const cleanup = effect();
        if (cleanup) cleanups.push(cleanup);
      },
    };
    CricketPage();
    react.H = previous;
    t.mock.timers.tick(999);
    assert.equal(reads.mock.callCount(), 1);
    t.mock.timers.tick(1);
    assert.deepEqual(reads.mock.calls.map(call => call.arguments), [['TODAY'], ['TODAY']]);
    t.mock.timers.tick(86_400_000);
    assert.equal(reads.mock.callCount(), 3);
    unmount();
    t.mock.timers.tick(86_400_000);
    assert.equal(reads.mock.callCount(), 3);
    assert.equal(sync.mock.callCount(), 0);
  } finally {
    react.H = previous;
    unmount();
    Object.assign(globalThis, { window, document });
    t.mock.timers.reset();
  }
});

test('Cricket reloads the selected tab once on a socket reconnection', async (t) => {
  const vite = await createServer({
    root: fileURLToPath(new URL('../../', import.meta.url)), configFile: false, envFile: false,
    server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error',
  });
  t.after(() => vite.close());
  const { CricketPage } = await vite.ssrLoadModule('/src/pages/CricketPage.tsx');
  const { cricketService } = await vite.ssrLoadModule('/src/services/cricketService.ts');
  const { wsService } = await vite.ssrLoadModule('/src/services/websocketService.ts');
  const reads = t.mock.method(cricketService, 'getMatches', async () => ({ matches: [], total: 0 }));
  t.mock.method(wsService, 'isConnected', () => true);
  let notifyConnection;
  t.mock.method(wsService, 'subscribeConnection', handler => {
    notifyConnection = handler;
    return () => { notifyConnection = undefined; };
  });
  const { window, document } = globalThis;
  globalThis.window = Object.assign(new EventTarget(), { setTimeout, clearTimeout, setInterval, clearInterval });
  globalThis.document = Object.assign(new EventTarget(), { visibilityState: 'visible' });
  const react = React.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE;
  const previous = react.H;
  const cleanups = [];
  try {
    react.H = {
      useContext: () => ({}),
      useState: value => [value === 'ALL' ? 'TODAY' : value, () => {}],
      useMemo: make => make(), useRef: current => ({ current }), useCallback: fn => fn,
      useEffect(effect) {
        const cleanup = effect();
        if (cleanup) cleanups.push(cleanup);
      },
    };
    CricketPage();
    react.H = previous;
    assert.equal(reads.mock.callCount(), 1);
    notifyConnection(true);
    notifyConnection(false);
    assert.equal(reads.mock.callCount(), 1);
    // The page subscribes to connection state even if no global DOM event is emitted.
    notifyConnection(true);
    assert.equal(reads.mock.callCount(), 2);
    notifyConnection(true);
    // The shared socket service also emits this DOM event on subsequent opens.
    globalThis.window.dispatchEvent(new Event('realtime-resync'));
    assert.equal(reads.mock.callCount(), 2);
    notifyConnection(false);
    globalThis.window.dispatchEvent(new Event('realtime-resync'));
    notifyConnection(true);
    assert.deepEqual(reads.mock.calls.map(call => call.arguments), [['TODAY'], ['TODAY'], ['TODAY']]);
  } finally {
    react.H = previous;
    for (const cleanup of cleanups) cleanup();
    Object.assign(globalThis, { window, document });
  }
});
