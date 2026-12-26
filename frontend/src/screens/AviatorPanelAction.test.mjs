import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

let AviatorPanelAction;
let aviatorService;
let AviatorBetAmount;
let clampAviatorBetAmount;
let AVIATOR_QUICK_AMOUNTS;
let actionMessage;
let dispatchAviatorSocketMessage;
let useAviatorGameSocket;
let BetPanel;
let BetPanelContent;
test.before(async () => {
  ({ AviatorPanelAction } = await import('./AviatorPanelAction.tsx'));
  ({ AviatorBetAmount, clampAviatorBetAmount, AVIATOR_QUICK_AMOUNTS } =
    await import('./AviatorBetAmount.tsx'));
  ({ actionMessage } = await import('../services/aviatorWallet.mjs'));
  ({ aviatorService } = await import('../services/aviatorService.ts'));
  ({ dispatchAviatorSocketMessage, useAviatorGameSocket } =
    await import('./aviator_useGameSocket.ts'));
  ({ BetPanel, BetPanelContent } = await import('./AviatorPage.tsx'));
});

function panel(props) {
  return AviatorPanelAction({
    panel: 1, phase: 'waiting', rid: 42, wagering: true, canBet: true,
    amount: 125, potential: '₹125.00', ...props,
    onAction: props.onAction ?? (() => {}),
  });
}

function panelFromState(state, props = {}) {
  return panel({ phase: state.phase, rid: state.rid, wagering: state.wagering_enabled,
    bet: state.mine.find(bet => bet.panel === 1 && bet.round_id === state.rid), ...props });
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
      aviatorService.bet({ slot, amount, round_id: 42, idempotency_key: key }) });
    const html = renderToStaticMarkup(element);
    assert.match(html, /av-bet--bet/);
    assert.match(html, />Bet</);
    await findActionButton(element).props.onClick();
    assert.deepEqual(calls, [{ url: '/api/aviator/bet', body: {
      slot: 1, amount: 125, round_id: 42, idempotency_key: key,
    } }]);
  } finally {
    globalThis.fetch = priorFetch;
  }
});

for (const action of ['bet', 'cancel']) {
  test(`AviatorPage binds ${action} to the displayed round on socket and HTTP retry`, async () => {
    const { AviatorPage } = await import('./AviatorPage.tsx');
    const internals = React.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE;
    const previousDispatcher = internals.H;
    const previousTicket = aviatorService.wsTicket;
    const { WebSocket, window, fetch } = globalThis;
    const requests = [];
    const refs = [];
    let game, refIndex;
    let socket, cleanup;
    try {
      globalThis.window = { location: { origin: 'http://localhost' } };
      globalThis.WebSocket = class {
        static OPEN = 1;
        readyState = 1;
        constructor() { socket = this; }
        send(raw) {
          requests.push(JSON.parse(raw));
          // A new snapshot arrives before the unanswered command falls back to HTTP.
          this.onmessage({ data: JSON.stringify({ t: 'state', phase: 'waiting', rid: 43, phase_seq: 1,
            wagering_enabled: true, betting_closes_at_ms: Date.now() + 9000, server_time: Date.now() / 1000,
            mine: action === 'cancel' ? [{ ...activeBet, round_id: 43 }] : [] }) });
          renderPanel();
          throw new Error('socket lost');
        }
        close() {}
      };
      aviatorService.wsTicket = async () => ({ ticket: 'local-mock-ticket' });
      globalThis.fetch = async (url, options) => {
        if (options.method === 'POST') {
          requests.push({ url: String(url), body: JSON.parse(options.body) });
          return Response.json({ status: 409, message: 'Round changed', messageCode: 'ROUND_MISMATCH' });
        }
        if (String(url).endsWith('/state')) return Response.json({ status: 200, data: game });
        return Response.json({ status: 200, data: { ok: true, cash: 500, version: 2 } });
      };
      const dispatcher = {
        useContext: () => ({ isAuthenticated: true, isLoading: false }),
        useState(value) {
          if (value?.rid !== 0) return [value, () => {}];
          game ??= { ...value, rid: 42, phase_seq: 1, conn: true, wagering_enabled: true,
            betting_closes_at_ms: Date.now() + 9000, mine: action === 'cancel' ? [activeBet] : [] };
          return [game, update => { game = update(game); }];
        },
        useMemo: make => make(), useRef: current => refs[refIndex++] ??= { current }, useCallback: fn => fn,
        useEffect: (effect, deps) => {
          // Run the socket hook's enabled effect only, without mounting the canvas.
          if (deps?.length === 1 && deps[0] === true) cleanup ??= effect();
        },
      };
      function renderPanel() {
        refIndex = 0;
        internals.H = dispatcher;
        try {
          const page = AviatorPage();
          const panelNode = descendants(page).find(node => node.props?.panel === 1);
          assert.ok(panelNode, renderToStaticMarkup(page));
          return panelNode.props;
        } finally { internals.H = previousDispatcher; }
      }
      const props = renderPanel();
      await new Promise(resolve => setTimeout(resolve, 0));
      socket.onmessage({ data: JSON.stringify({ code: 'UPD_BALANCE', data: { cash: 500, version: 1 } }) });
      await props.onAction(action, props.panel, 125);
      assert.equal(game.rid, 43);
      const key = requests[0].idempotency_key;
      assert.ok(key);
      const payload = { slot: 1, round_id: 42, idempotency_key: key, ...(action === 'bet' ? { amount: 125 } : {}) };
      assert.deepEqual(requests, [
        { t: action, ...payload, request_id: key },
        { url: `/api/aviator/${action}`, body: payload },
      ]);
      await renderPanel().onAction(action, props.panel, 125);
      assert.equal(requests[2].round_id, 43);
      assert.notEqual(requests[2].idempotency_key, key);
    } finally {
      cleanup?.();
      internals.H = previousDispatcher;
      aviatorService.wsTicket = previousTicket;
      Object.assign(globalThis, { WebSocket, window, fetch });
    }
  });
}

// Feed the real page's socket callbacks and HTTP resync through the same React state.
async function pageState() {
  const { AviatorPage } = await import('./AviatorPage.tsx');
  const internals = React.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE;
  const refs = [];
  let game, callbacks;
  function renderPanel() {
    let index = 0;
    const previous = internals.H;
    internals.H = {
      useContext: () => ({ isAuthenticated: true, isLoading: false }),
      useState(value) {
        if (value?.rid !== 0) return [value, () => {}];
        game ??= value;
        return [game, update => { game = update(game); }];
      },
      useRef(current) {
        if (current?.onState) callbacks = current;
        return refs[index++] ??= { current };
      },
      useMemo: make => make(), useCallback: fn => fn, useEffect() {},
    };
    try {
      const page = AviatorPage();
      const panelNode = descendants(page).find(node => node.props?.panel === 1);
      assert.ok(panelNode, renderToStaticMarkup(page));
      return panelNode;
    } finally { internals.H = previous; }
  }
  renderPanel();
  callbacks.setConnected(true);
  return { render: () => renderPanel().props, renderPanel, state: () => game, resync: () => callbacks.resync(),
    emit: data => dispatchAviatorSocketMessage(JSON.stringify(data), callbacks, new Map()) };
}

test('late HTTP, WebSocket and personal snapshots cannot rewind the displayed round or phase', async () => {
  const page = await pageState();
  const original = aviatorService.state;
  const waiting = { t: 'state', phase: 'waiting', rid: 42, phase_seq: 1, server_time: 10,
    wagering_enabled: true, betting_closes_at_ms: Date.now() + 5000, mine: [] };
  try {
    let respond;
    aviatorService.state = () => new Promise(resolve => { respond = resolve; });
    const pending = page.resync();
    page.emit(waiting);
    assert.equal(page.render().wagering, true);
    const flight = { ...waiting, phase: 'flying', phase_seq: 2, server_time: 12,
      wagering_enabled: false, mine: [activeBet] };
    page.emit(flight);
    respond(waiting);
    await pending;
    assert.equal(page.render().phase, 'flying');
    page.emit({ ...waiting, server_time: 13 });
    page.emit({ ...flight, server_time: 11, mine: [] });
    page.emit({ ...waiting, t: 'me', server_time: 15 });
    assert.equal(page.render().bet.status, 'active');
    page.emit({ ...flight, phase: 'crashed', phase_seq: 3, server_time: 14 });
    page.emit(flight);
    assert.equal(page.render().phase, 'crashed');
    page.emit({ ...waiting, rid: 43, server_time: 16 });
    page.emit({ ...flight, phase: 'crashed', phase_seq: 3, server_time: 17 });
    assert.equal(page.render().rid, 43);
    assert.equal(page.render().phase, 'waiting');
  } finally { aviatorService.state = original; }
});

test('the panel stays closed without a valid server cutoff and closes before takeoff without another push', async () => {
  const page = await pageState();
  const now = Date.now();
  const originalNow = Date.now;
  const waiting = { t: 'state', rid: 12, phase: 'waiting', phase_seq: 1, server_time: now / 1000,
    wagering_enabled: true, ends_ts: now + 1000 };
  try {
    Date.now = () => now;
    assert.equal(page.render().wagering, false);
    page.emit(waiting);
    assert.equal(page.render().wagering, false);
    page.emit({ ...waiting, betting_closes_at_ms: now + 900 });
    assert.equal(page.render().wagering, true);
    Date.now = () => now + 900;
    assert.equal(page.render().wagering, false);
    page.emit({ ...waiting, rid: 13, phase: 'flying', phase_seq: 2, betting_closes_at_ms: now + 2000 });
    assert.equal(page.render().wagering, false);
  } finally { Date.now = originalNow; }
});

test('a delayed full snapshot cannot erase a newer same-phase bets update', async () => {
  const page = await pageState();
  const flight = { t: 'state', rid: 20, phase: 'flying', phase_seq: 2, server_time: 10,
    wagering_enabled: false, mine: [], list: [], count: 0 };
  page.emit(flight);
  page.emit({ ...flight, t: 'bets', server_time: 12, count: 1, list: [{ id: 71 }] });
  page.emit({ ...flight, server_time: 11 });
  assert.equal(page.state().list[0]?.id, 71);
  page.emit({ ...flight, rid: 21, server_time: 13 });
  page.emit({ ...flight, t: 'bets', server_time: 14, count: 1, list: [{ id: 72 }] });
  assert.deepEqual(page.state().list, []);
});

test('a submitted bet is never shown as active before the server accepts it', async () => {
  const page = await pageState();
  const original = { ...aviatorService };
  const previousFetch = globalThis.fetch;
  const waiting = { t: 'state', rid: 42, phase: 'waiting', phase_seq: 1, server_time: Date.now()/1000,
    wagering_enabled: true, betting_closes_at_ms: Date.now() + 5000, mine: [] };
  page.emit(waiting);
  page.emit({ code: 'UPD_BALANCE', data: { cash: 500, version: 1 } });
  let done;
  try {
    globalThis.fetch = async () => Response.json({ status: 200, data: { cash: 500, version: 2 } });
    aviatorService.bet = () => new Promise(resolve => { done = resolve; });
    aviatorService.state = async () => waiting;
    const action = page.render().onAction('bet', 1, 100);
    await Promise.resolve();
    const beforeAck = page.render().bet;
    done({ ok: false, reason_code: 'BETTING_CLOSED' });
    await action;
    assert.equal(beforeAck, undefined);
    assert.equal(page.render().bet, undefined);
  } finally { Object.assign(aviatorService, original); globalThis.fetch = previousFetch; }
});

test('HTTP 409 for a missing projected round gives a clear retryable message', async () => {
  const priorFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () => new Response(JSON.stringify({
      status: 409, detail: 'Aviator round is not available in Postgres yet. Please retry.',
    }), { status: 409, headers: { 'Content-Type': 'application/json' } });
    await assert.rejects(aviatorService.bet({ slot: 1, amount: 125, round_id: 42,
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
  const open = panel({ phase: 'waiting', onAction: (...args) => calls.push(args) });
  assert.match(renderToStaticMarkup(open), /av-bet--bet/);
  assert.equal(findActionButton(open).props.disabled, false);
  findActionButton(open).props.onClick();
  const element = panel({ canBet: false, bet: { panel: 1, round_id: 42, amount: 100, status: 'active' },
    onAction: (...args) => calls.push(args) });
  const html = renderToStaticMarkup(element);
  assert.doesNotMatch(html, /Waiting for Next Round/);
  assert.match(html, /av-bet--cancel/);
  assert.equal(findActionButton(element).props.disabled, false);
  findActionButton(element).props.onClick();
  assert.deepEqual(calls, [['bet', 1, 125], ['cancel', 1, 125]]);
});

const activeBet = { panel: 1, round_id: 42, amount: 100, status: 'active' };
for (const [name, props] of [
  ['waiting with insufficient funds blocks Bet', { phase: 'waiting', canBet: false }],
  ['waiting with betting closed blocks Bet', { phase: 'waiting', wagering: false }],
  ['waiting with betting closed blocks Cancel', { phase: 'waiting', wagering: false, bet: activeBet }],
  ['crashed with an active bet blocks all actions', { phase: 'crashed', bet: activeBet }],
  ['crashed with no bet blocks Bet', { phase: 'crashed', wagering: false }],
  ['flight with no bet blocks Bet even if wagering is enabled', { phase: 'flying' }],
  ['flight with no bet and wagering disabled blocks all actions', { phase: 'flying', wagering: false }],
  ['flight with a previous round bet blocks Cash Out', { phase: 'flying', rid: 43, bet: activeBet }],
  ['flight with a cashed-out bet blocks Cash Out', { phase: 'flying', bet: { ...activeBet, status: 'won' } }],
]) {
  test(name, () => {
    const element = panel({ ...props, onAction: () => assert.fail('disabled action was dispatched') });
    const button = findActionButton(element);
    assert.equal(button.props.disabled, true);
    button.props.onClick();
    const html = renderToStaticMarkup(element);
    assert.doesNotMatch(html, /Waiting for Next Round|>Cash Out</);
    if (props.phase === 'flying' && !props.bet) assert.match(html, /Betting closed/);
  });
}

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
    onState: message => Object.assign(state, message),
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
  socket.emit({ t: 'state', phase: 'waiting', rid: 42, wagering_enabled: true, mine: [] });
  socket.emit({ t: 'me', mine: [{ panel: 1, round_id: 42, amount: 100, status: 'active' }] });
  let html = renderToStaticMarkup(panelFromState(state));
  assert.doesNotMatch(html, /Waiting for Next Round/);
  assert.match(html, /av-bet--cancel/);

  socket.emit({ t: 'state', phase: 'flying', rid: 42, wagering_enabled: false });
  socket.emit({ t: 'me', mine: [{ panel: 1, round_id: 42, amount: 100, payout: 135,
    status: 'active' }] });
  html = renderToStaticMarkup(panelFromState(state, { potential: '₹135.00' }));
  assert.doesNotMatch(html, /disabled/);
  assert.doesNotMatch(html, /Waiting for Next Round/);
  assert.match(html, /av-bet--cashout/);
  assert.match(html, /₹135\.00/);
});

test('real socket hook enables Cash Out for an active flight even with wagering_enabled=false', async () => {
  const internals = React.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE;
  const previousDispatcher = internals.H;
  const previousWebSocket = globalThis.WebSocket;
  const previousWindow = globalThis.window;
  const previousTicket = aviatorService.wsTicket;
  const effects = [];
  const state = { phase: 'waiting', rid: 0, mine: [] };
  const statuses = [];
  const sockets = [];
  let cleanup;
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
      onState: message => Object.assign(state, message),
      onMessage: message => { if (message.t === 'me') state.mine = message.mine || state.mine; },
      setStatus: value => statuses.push(value), setConnected() {}, setToast() {},
      setPing() {}, onClosed() {},
    });
    internals.H = previousDispatcher;
    cleanup = effects[0]();
    await new Promise(resolve => setTimeout(resolve, 0));
    assert.equal(sockets.length, 1);
    const socket = sockets[0];
    socket.open();
    socket.message({ t: 'state', phase: 'waiting', rid: 42, wagering_enabled: true, mine: [] });
    socket.message({ t: 'me', mine: [{ panel: 1, round_id: 42, amount: 100, status: 'active' }] });
    let html = renderToStaticMarkup(panelFromState(state));
    assert.match(html, /av-bet--cancel/);
    assert.match(html, />Cancel</);
    assert.doesNotMatch(html, /Waiting for Next Round/);

    socket.message({ t: 'state', phase: 'flying', rid: 42, wagering_enabled: false, mine: [activeBet] });
    const calls = [];
    const element = panelFromState(state, { canBet: false, potential: '₹135.00',
      onAction: (...args) => calls.push(args) });
    html = renderToStaticMarkup(element);
    assert.match(html, /av-bet--cashout/);
    assert.match(html, />Cash Out</);
    const button = findActionButton(element);
    assert.equal(button.props.disabled, false);
    button.props.onClick();
    assert.deepEqual(calls, [['cashout', 1, 125]]);
    assert.doesNotMatch(html, /Waiting for Next Round/);
    assert.ok(statuses.includes('connected'));
  } finally {
    cleanup?.();
    internals.H = previousDispatcher;
    globalThis.WebSocket = previousWebSocket;
    globalThis.window = previousWindow;
    aviatorService.wsTicket = previousTicket;
  }
});

function descendants(node) {
  if (!node || typeof node !== 'object') return [];
  if (Array.isArray(node)) return node.flatMap(descendants);
  if (node.type === BetPanel && node.props) return [node, ...descendants(BetPanelContent(node.props))];
  const children = node.props?.children;
  return [node, ...(Array.isArray(children) ? children : [children]).flatMap(descendants)];
}

test('Bet defaults to ₹10 and resets after cash-out and on the next round', async () => {
  const page = await pageState();
  const waiting = { t: 'state', rid: 42, phase: 'waiting', phase_seq: 1, server_time: 1,
    wagering_enabled: true, betting_closes_at_ms: Date.now() + 5000, min_bet: 1, mine: [] };
  page.emit(waiting);
  const panel = () => renderToStaticMarkup(page.renderPanel());
  assert.equal(page.render().minBet, 10);
  assert.match(panel(), />Bet<.*₹10\.00</);

  const flight = { ...waiting, phase: 'flying', phase_seq: 2, server_time: 2, mine: [activeBet] };
  page.emit(flight);
  assert.match(panel(), />Cash Out<.*data-stake="100"/);
  page.emit({ ...flight, server_time: 3, mine: [{ ...activeBet, status: 'won', payout: 345 }] });
  const settled = panel();
  assert.match(settled, /<strong>10<\/strong>/);
  assert.match(settled, />Cashed Out<.*₹10\.00</);
  assert.doesNotMatch(settled, /data-stake|₹345/);
  page.emit({ ...waiting, rid: 43, server_time: 4 });
  assert.match(panel(), />Bet<.*₹10\.00</);
});

test('amount controls default to 10, step by 10 and stop at the minimum', () => {
  const changed = [];
  const element = AviatorBetAmount({ balance: 10000, onChange: value => changed.push(value) });
  const html = renderToStaticMarkup(element);
  assert.match(html, /<strong>10<\/strong>/);
  assert.deepEqual(AVIATOR_QUICK_AMOUNTS, [100, 200, 500, 1000]);
  for (const chip of AVIATOR_QUICK_AMOUNTS) assert.match(html, new RegExp(`>${chip}<`));
  const buttons = descendants(element).filter(node => node.type === 'button');
  assert.equal(buttons[0].props.disabled, true);
  buttons[1].props.onClick();
  for (const button of buttons.slice(2)) button.props.onClick();
  assert.deepEqual(changed, [20, 100, 200, 500, 1000]);
  assert.equal(clampAviatorBetAmount(-100), 10);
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
