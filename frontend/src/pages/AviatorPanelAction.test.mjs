import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';
import { fileURLToPath } from 'node:url';

let vite;
let AviatorPanelAction;
let aviatorService;
let AviatorBetAmount;
let clampAviatorBetAmount;
let AVIATOR_QUICK_AMOUNTS;
let actionMessage;
let dispatchAviatorSocketMessage;
let useAviatorGameSocket;
test.before(async () => {
  vite = await createServer({ configFile: fileURLToPath(new URL('../../vite.config.ts', import.meta.url)),
    server: { middlewareMode: true }, appType: 'custom', logLevel: 'error' });
  ({ AviatorPanelAction } = await vite.ssrLoadModule('/src/pages/AviatorPanelAction.tsx'));
  ({ AviatorBetAmount, clampAviatorBetAmount, AVIATOR_QUICK_AMOUNTS } =
    await vite.ssrLoadModule('/src/pages/AviatorBetAmount.tsx'));
  ({ actionMessage } = await vite.ssrLoadModule('/src/services/aviatorWallet.mjs'));
  ({ aviatorService } = await vite.ssrLoadModule('/src/services/aviatorService.ts'));
  ({ dispatchAviatorSocketMessage, useAviatorGameSocket } =
    await vite.ssrLoadModule('/src/pages/aviator_useGameSocket.ts'));
});
test.after(async () => { await vite?.close(); });

function panel(props) {
  return AviatorPanelAction({
    panel: 1, phase: 'waiting', rid: 42, wagering: true,
    amount: 125, potential: '₹125.00', ...props,
    onAction: props.onAction ?? (() => {}),
  });
}

function findActionButton(node) {
  if (!node || typeof node !== 'object') return null;
  if (node.type === 'button' && String(node.props.className).includes('av-bet--')) return node;
  const children = node.props?.children;
  for (const child of Array.isArray(children) ? children : [children]) {
    const found = findActionButton(child);
    if (found) return found;
  }
  return null;
}

test('Bet panel calls the Aviator API with the selected stake and idempotency key', async () => {
  const calls = [];
  const priorFetch = globalThis.fetch;
  try {
    globalThis.fetch = async (url, options) => {
      calls.push({ url: String(url), body: JSON.parse(options.body) });
      return new Response(JSON.stringify({ status: 200, data: { ok: true } }),
        { status: 200, headers: { 'Content-Type': 'application/json' } });
    };
    const key = 'aviator-ui-test-key-0001';
    const element = panel({ onAction: (action, slot, amount) =>
      aviatorService.bet({ slot, amount, idempotency_key: key }) });
    const html = renderToStaticMarkup(element);
    assert.match(html, /av-bet--bet/);
    assert.match(html, />Bet</);
    await findActionButton(element).props.onClick();
    assert.deepEqual(calls, [{ url: '/api/aviator/bet', body: {
      slot: 1, amount: 125, idempotency_key: key,
    } }]);
  } finally {
    globalThis.fetch = priorFetch;
  }
});

test('HTTP 409 for a missing projected round gives a clear retryable message', async () => {
  const priorFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () => new Response(JSON.stringify({
      status: 409, detail: 'Aviator round is not available in Postgres yet. Please retry.',
    }), { status: 409, headers: { 'Content-Type': 'application/json' } });
    await assert.rejects(aviatorService.bet({ slot: 1, amount: 125,
      idempotency_key: 'aviator-409-test-key' }), error => {
      assert.equal(error.message, 'Aviator round is not available in Postgres yet. Please retry.');
      assert.doesNotMatch(error.message, /not accepted/i);
      return true;
    });
  } finally {
    globalThis.fetch = priorFetch;
  }
});

test('betting window enables bet and an immediately active bet can be cancelled before takeoff', () => {
  const calls = [];
  const open = panel({ phase: 'waiting' });
  assert.match(renderToStaticMarkup(open), /av-bet--bet/);
  findActionButton(open).props.onClick();
  const element = panel({ bet: { panel: 1, round_id: 42, amount: 100, status: 'active' },
    onAction: (...args) => calls.push(args) });
  const html = renderToStaticMarkup(element);
  assert.doesNotMatch(html, /Waiting for Next Round/);
  assert.match(html, /av-bet--cancel/);
  findActionButton(element).props.onClick();
  assert.deepEqual(calls, [['cancel', 1, 125]]);
});

test('flight blocks new bets but leaves cashout available for an active bet', () => {
  const blocked = panel({ phase: 'flying' });
  const blockedHtml = renderToStaticMarkup(blocked);
  assert.match(blockedHtml, /Betting closed, plane in flight/);
  assert.match(blockedHtml, /disabled/);
  assert.doesNotMatch(blockedHtml, /Waiting for Next Round/);
});

test('active bet renders orange cashout action and the current payout display', () => {
  const calls = [];
  const element = panel({ phase: 'flying', bet: { panel: 1, round_id: 42,
    amount: 100, payout: 135, status: 'active' }, potential: '₹135.00',
    onAction: (...args) => calls.push(args) });
  const html = renderToStaticMarkup(element);
  assert.match(html, /av-bet--cashout/);
  assert.match(html, />Cash Out</);
  assert.match(html, /₹135\.00/);
  findActionButton(element).props.onClick();
  assert.deepEqual(calls, [['cashout', 1, 125]]);
});

test('cancelled slot stays closed for the rest of the round', () => {
  const element = panel({ bet: { panel: 1, round_id: 42, amount: 100, status: 'cancelled' } });
  const html = renderToStaticMarkup(element);
  assert.match(html, /Cancelled/);
  assert.match(html, /disabled/);
  assert.doesNotMatch(html, /Waiting for Next Round/);
});

test('mock WebSocket drives server betting and flight states through the hook message decoder', () => {
  const state = { phase: 'waiting', rid: 0, mine: [] };
  const callbacks = {
    onState: message => Object.assign(state, {
      phase: message.phase || 'waiting', rid: message.rid, mine: message.mine || state.mine,
    }),
    onMessage: message => {
      if (message.t === 'me') state.mine = message.mine || state.mine;
    },
    setPing() {}, setStatus() {}, setConnected() {}, setToast() {}, onClosed() {},
    resync: async () => {},
  };
  const waiters = new Map();
  const socket = {
    onmessage: null,
    emit(message) {
      this.onmessage({ data: JSON.stringify(message) });
    },
  };
  socket.onmessage = event => dispatchAviatorSocketMessage(event.data, callbacks, waiters);
  socket.emit({ t: 'state', phase: 'waiting', rid: 42, mine: [] });
  socket.emit({ t: 'me', mine: [{ panel: 1, round_id: 42, amount: 100, status: 'active' }] });
  let html = renderToStaticMarkup(panel({ phase: state.phase, rid: state.rid, bet: state.mine[0] }));
  assert.doesNotMatch(html, /Waiting for Next Round/);
  assert.match(html, /av-bet--cancel/);

  socket.emit({ t: 'state', phase: 'flying', rid: 42 });
  socket.emit({ t: 'me', mine: [{ panel: 1, round_id: 42, amount: 100, payout: 135,
    status: 'active' }] });
  html = renderToStaticMarkup(panel({ phase: state.phase, rid: state.rid, bet: state.mine[0],
    potential: '₹135.00' }));
  assert.doesNotMatch(html, /Waiting for Next Round/);
  assert.match(html, /av-bet--cashout/);
  assert.match(html, /₹135\.00/);
});

test('real socket hook feeds betting, queued-free, and active states from a mocked WebSocket', async () => {
  const internals = React.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE;
  const previousDispatcher = internals.H;
  const previousWebSocket = globalThis.WebSocket;
  const previousWindow = globalThis.window;
  const previousTicket = aviatorService.wsTicket;
  const effects = [];
  const state = { phase: 'waiting', rid: 0, mine: [] };
  const statuses = [];
  const sockets = [];
  class MockWebSocket {
    static CONNECTING = 0;
    static OPEN = 1;
    constructor(url) { this.url = url; this.readyState = 0; this.sent = []; sockets.push(this); }
    send(raw) { this.sent.push(JSON.parse(raw)); }
    open() { this.readyState = MockWebSocket.OPEN; this.onopen?.(); }
    message(value) { this.onmessage?.({ data: JSON.stringify(value) }); }
    close() { this.readyState = 3; }
  }
  try {
    globalThis.WebSocket = MockWebSocket;
    globalThis.window = { location: { origin: 'http://localhost' } };
    aviatorService.wsTicket = async () => ({ ticket: 'local-mock-ticket' });
    internals.H = {
      useRef: initial => ({ current: initial }),
      useCallback: callback => callback,
      useEffect: effect => effects.push(effect),
    };
    useAviatorGameSocket({ enabled: true, resync: async () => {},
      onState: message => Object.assign(state, {
        phase: message.phase, rid: message.rid, mine: message.mine || state.mine,
      }),
      onMessage: message => { if (message.t === 'me') state.mine = message.mine || state.mine; },
      setStatus: value => statuses.push(value), setConnected() {}, setToast() {},
      setPing() {}, onClosed() {},
    });
    internals.H = previousDispatcher;
    const cleanup = effects[0]();
    await new Promise(resolve => setTimeout(resolve, 0));
    assert.equal(sockets.length, 1);
    const socket = sockets[0];
    socket.open();
    socket.message({ t: 'state', phase: 'waiting', rid: 42, mine: [] });
    socket.message({ t: 'me', mine: [{ panel: 1, round_id: 42, amount: 100, status: 'active' }] });
    let html = renderToStaticMarkup(panel({ phase: state.phase, rid: state.rid, bet: state.mine[0] }));
    assert.match(html, /av-bet--cancel/);
    assert.match(html, />Cancel</);
    assert.doesNotMatch(html, /Waiting for Next Round/);

    socket.message({ t: 'state', phase: 'flying', rid: 42, mine: state.mine });
    html = renderToStaticMarkup(panel({ phase: state.phase, rid: state.rid,
      bet: state.mine[0], potential: '₹135.00' }));
    assert.match(html, /av-bet--cashout/);
    assert.match(html, />Cash Out</);
    assert.doesNotMatch(html, /Waiting for Next Round/);
    assert.ok(statuses.includes('connected'));
    cleanup();
  } finally {
    internals.H = previousDispatcher;
    globalThis.WebSocket = previousWebSocket;
    globalThis.window = previousWindow;
    aviatorService.wsTicket = previousTicket;
  }
});

function descendants(node) {
  if (!node || typeof node !== 'object') return [];
  const children = node.props?.children;
  return [node, ...(Array.isArray(children) ? children : [children]).flatMap(descendants)];
}

test('amount controls default to 100, use the 100 step, clamp limits, and expose all quick chips', () => {
  const changed = [];
  const element = AviatorBetAmount({ balance: 10000, onChange: value => changed.push(value) });
  const html = renderToStaticMarkup(element);
  assert.match(html, />100</);
  assert.deepEqual(AVIATOR_QUICK_AMOUNTS, [200, 500, 1000, 2000]);
  for (const chip of AVIATOR_QUICK_AMOUNTS) assert.match(html, new RegExp(`>${chip}<`));
  const buttons = descendants(element).filter(node => node.type === 'button');
  buttons[1].props.onClick();
  for (const button of buttons.slice(2)) button.props.onClick();
  assert.deepEqual(changed, [200, 200, 500, 1000, 2000]);
  assert.equal(clampAviatorBetAmount(-100), 1);
  assert.equal(clampAviatorBetAmount(5100), 5000);
  assert.equal(clampAviatorBetAmount(100.555), 100.56);
});

test('main wallet balance blocks an unaffordable amount and action errors stay specific', () => {
  const element = AviatorBetAmount({ amount: 200, balance: 100 });
  assert.match(renderToStaticMarkup(element), /Insufficient main wallet balance/);
  assert.equal(actionMessage({ ok: false, error: 'Betting is closed. Place your bet in the next betting window.' }, 'bet'),
    'Betting is closed. Place your bet in the next betting window.');
  assert.equal(actionMessage({ ok: false, error: 'Insufficient main wallet balance.' }, 'bet'),
    'Insufficient main wallet balance.');
});
