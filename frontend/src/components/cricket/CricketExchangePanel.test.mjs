import assert from 'node:assert/strict';
import test from 'node:test';
import React from 'react';

let Panel, Slip, Card, Page, exchangeAmounts, quoteUsable, cricketService, wsService, api, exchangeErrorMessage;
test.before(async () => {
  ({ CricketExchangePanel: Panel, CricketExchangeBetSlip: Slip } =
    await import('./CricketExchangePanel.tsx'));
  ({ CricketMatchCard: Card } = await import('./CricketMatchCard.tsx'));
  ({ CricketPage: Page } = await import('../../screens/CricketPage.tsx'));
  ({ cricketService, exchangeErrorMessage, exchangeAmounts, quoteUsable } = await import('../../services/cricketService.ts'));
  ({ wsService } = await import('../../services/websocketService.ts'));
  ({ api } = await import('../../services/api.ts'));
});

const until = () => new Date(Date.now() + 60_000).toISOString();
const market = (type = 'TOSS', status = 'OPEN', back = '1.77', lay = '1.80') => ({
  id: type === 'TOSS' ? 1 : 2, marketType: type, status, version: 1, closesAt: until(),
  selections: [{ id: type === 'TOSS' ? 11 : 21, code: 'IND', name: 'India',
    quote: { back, lay, version: 1, expiresAt: until() } }],
});
const find = (node, predicate) => {
  if (Array.isArray(node)) return node.flatMap(n => find(n, predicate));
  if (!node || typeof node !== 'object') return [];
  return [...(predicate(node) ? [node] : []), ...find(node.props?.children, predicate)];
};
const content = node => Array.isArray(node) ? node.map(content).join(' ') :
  node == null || typeof node === 'boolean' ? '' : typeof node === 'object' ? content(node.props?.children) : String(node);
const settle = () => new Promise(resolve => setImmediate(resolve));

// Exercise actual hook state and effects without requiring a browser or a live betting account.
function harness(context = {}, initialTab) {
  const react = React.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE;
  const states = [], refs = [], effects = [], memos = [];
  return {
    render(component, props) {
      const previous = react.H;
      let stateIndex = 0, refIndex = 0, effectIndex = 0, memoIndex = 0;
      const pending = [];
      const memo = (make, deps) => {
        const i = memoIndex++;
        if (!memos[i] || !deps || deps.some((d, j) => d !== memos[i].deps?.[j])) memos[i] = { value: make(), deps };
        return memos[i].value;
      };
      react.H = {
        useContext: () => context,
        useState(initial) {
          const i = stateIndex++;
          if (!(i in states)) states[i] = initial === 'ALL' && initialTab ? initialTab : typeof initial === 'function' ? initial() : initial;
          return [states[i], value => { states[i] = typeof value === 'function' ? value(states[i]) : value; }];
        },
        useRef(initial) {
          const i = refIndex++;
          if (!(i in refs)) refs[i] = { current: initial };
          return refs[i];
        },
        useMemo: memo, useCallback: (fn, deps) => memo(() => fn, deps),
        useEffect(effect, deps) {
          const i = effectIndex++;
          const old = effects[i];
          if (!old || !deps || deps.some((d, j) => d !== old.deps?.[j])) {
            pending.push(() => { old?.cleanup?.(); effects[i] = { deps, cleanup: effect() }; });
          }
        },
      };
      let tree;
      try { tree = component(props); } finally { react.H = previous; }
      for (const effect of pending) effect();
      return tree;
    },
    unmount() { for (const entry of effects) entry?.cleanup?.(); },
  };
}

test('arena card renders exchange panel for provider fixtures and preserves the demo card', () => {
  const fixture = { id: 'cric_api_123', category: 'LIVE', home: { code: 'IND', name: 'India' },
    away: { code: 'AUS', name: 'Australia' }, tournament: 'Cup', stadium: 'Ground' };
  const props = { match: fixture, onOpenMatch() {}, onExchangeSelect() {} };
  let root = Card(props);
  assert.equal(find(root, node => node.type === Panel)[0].props.matchId, fixture.id);
  root = Card({ ...props, match: { ...fixture, isDemoSimulation: true, markets: {} } });
  assert.equal(find(root, node => node.type === Panel).length, 0);
  assert.equal(root.type, 'button');
  assert.notEqual(root.props.disabled, true);
});

test('panel fetches both markets, shows blue Back and pink Lay, disables suspended/missing quotes and selects server IDs', async (t) => {
  const rows = [market(), market('MATCH_WINNER', 'SUSPENDED', null, '1.90')];
  const fetchMarkets = t.mock.method(cricketService, 'getExchangeMarkets', async () => rows);
  const original = globalThis.document;
  globalThis.document = { visibilityState: 'visible' };
  const selected = [];
  const h = harness();
  try {
    const props = { matchId: 'cric_api_123', onSelect: target => selected.push(target) };
    h.render(Panel, props);
    await settle();
    const tree = h.render(Panel, props);
    assert.deepEqual(fetchMarkets.mock.calls[0].arguments, ['cric_api_123']);
    const buttons = find(tree, node => node.type === 'button');
    assert.equal(buttons.length, 4);
    assert.match(buttons[0].props.className, /sky/);
    assert.match(buttons[1].props.className, /pink/);
    assert.deepEqual(buttons.map(b => b.props.disabled), [false, false, true, true]);
    assert.match(content(tree), /Suspended/);
    assert.match(content(tree), /Odds unavailable/);
    buttons[1].props.onClick();
    assert.deepEqual(selected, [{ matchId: 'cric_api_123', marketId: 1, selectionId: 11,
      marketName: 'Toss Winner', selectionName: 'India', side: 'LAY', odds: '1.80' }]);
  } finally { h.unmount(); globalThis.document = original; }
});

test('disabled endpoint renders a clear message and both market sections', async (t) => {
  t.mock.method(cricketService, 'getExchangeMarkets', async () => { throw Object.assign(new Error('Forbidden'), { status: 403 }); });
  const original = globalThis.document;
  globalThis.document = { visibilityState: 'visible' };
  const h = harness();
  try {
    const props = { matchId: 'fixture', onSelect() {} };
    h.render(Panel, props);
    await settle();
    const tree = h.render(Panel, props);
    assert.match(content(tree), /Exchange betting is disabled/);
    assert.match(content(tree), /Toss Winner/);
    assert.match(content(tree), /Match Winner/);
    assert.equal(find(tree, node => node.type === 'button').length, 0);
  } finally { h.unmount(); globalThis.document = original; }
});

test('quote expiry and the stake bounds are enforced; Back and Lay preview exact cents', () => {
  const row = market();
  assert.ok(quoteUsable(row, row.selections[0], 'BACK'));
  assert.ok(!quoteUsable(row, row.selections[0], 'BACK', Date.parse(row.selections[0].quote.expiresAt)));
  assert.deepEqual(exchangeAmounts('55.55', '1.77', 'BACK'), { stake: '55.55', debit: '55.55', profit: '42.77' });
  assert.deepEqual(exchangeAmounts('55.55', '1.77', 'LAY'), { stake: '55.55', debit: '42.77', profit: '55.55' });
  for (const amount of ['49.99', '50000.01', '100.001', '0', '-50']) assert.equal(exchangeAmounts(amount, '1.77', 'LAY'), null);
  assert.ok(exchangeAmounts('50', '1.77', 'LAY'));
  assert.ok(exchangeAmounts('50000', '1.77', 'BACK'));
});

test('slip submits the selected side and decimal values, refreshes wallet and history only on success', async (t) => {
  const target = { matchId: 'fixture', marketId: 1, selectionId: 11, selectionName: 'India',
    marketName: 'Toss Winner', side: 'LAY', odds: '1.77' };
  const calls = [], toasts = [];
  let refreshes = 0, histories = 0;
  const post = t.mock.method(cricketService, 'placeFixedExchangeBet', async (payload, user) => {
    calls.push({ payload, user });
    if (calls.length === 1) throw new Error('Insufficient main wallet cash.');
    return { id: 'bet1' };
  });
  const h = harness({ isAuthenticated: true, user: { userId: 15 }, wallet: { cash: 60, balance: 500 },
    refreshAccount: async () => { refreshes++; } });
  const props = { target, onToast: (message, error) => toasts.push([message, error]), onBetPlaced: () => histories++, onClose() {} };
  try {
    let tree = h.render(Slip, props);
    assert.equal(tree.props.availableBalance, 60);
    assert.equal(tree.props.requiredBalance, 77);
    assert.equal(await tree.props.onConfirm(), false);
    assert.equal(post.mock.callCount(), 0);
    tree.props.onAmountChange('55.55');
    tree = h.render(Slip, props);
    assert.equal(tree.props.requiredBalance, 42.77);
    assert.equal(await tree.props.onConfirm(), false);
    assert.match(toasts[0][0], /Insufficient/);
    assert.equal(refreshes, 0);
    tree = h.render(Slip, props);
    assert.equal(await tree.props.onConfirm(), true);
    assert.deepEqual(calls[1], { payload: { marketId: 1, selectionId: 11, side: 'LAY', odds: '1.77', stake: '55.55' }, user: '15' });
    assert.equal(refreshes, 1);
    assert.equal(histories, 1);
    assert.match(toasts[1][0], /successfully/);
  } finally { h.unmount(); }
});

test('API sends server IDs and Idempotency-Key, keeps it on retry, handles flag-off and loads cursor history', async () => {
  const oldFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url: String(url), options });
    if (String(url).endsWith('/markets')) return new Response(JSON.stringify({ status: 404, message: 'Not Found' }), { status: 404 });
    if (String(url).includes('/bets/my')) return new Response(JSON.stringify({ status: 200, data: { bets: [{ id: 'mine' }], nextCursor: null } }));
    if (calls.filter(c => c.options.method === 'POST').length === 1) throw new Error('transient network failure');
    return new Response(JSON.stringify({ status: 200, data: { id: 'bet1' } }));
  };
  try {
    await assert.rejects(cricketService.getExchangeMarkets('fixture'), error => exchangeErrorMessage(error) === 'Exchange betting is disabled');
    const body = { marketId: 1, selectionId: 11, side: 'BACK', stake: '50.00', odds: '1.77' };
    await assert.rejects(cricketService.placeFixedExchangeBet(body, 'account'));
    assert.equal((await cricketService.placeFixedExchangeBet(body, 'account')).id, 'bet1');
    const posts = calls.filter(call => call.options.method === 'POST');
    assert.equal(posts[0].options.headers['Idempotency-Key'], posts[1].options.headers['Idempotency-Key']);
    assert.match(posts[0].options.headers['Idempotency-Key'], /^[A-Za-z0-9_-]{1,64}$/);
    assert.deepEqual(JSON.parse(posts[1].options.body), body);
    assert.equal(posts[1].options.credentials, 'include');
    assert.equal((await cricketService.getMyExchangeBets('previous')).bets[0].id, 'mine');
    assert.match(calls.at(-1).url, /\/api\/cricket\/bets\/my\?limit=50&cursor=previous$/);
  } finally { globalThis.fetch = oldFetch; }
});

test('My Predictions loads the new exchange history alongside the existing history', async (t) => {
  const bet = { id: 'wager-1', marketId: 2, selectionId: 21, side: 'LAY',
    stake: '100.00', odds: '1.80', liability: '80.00', potentialPayout: '180.00',
    status: 'OPEN', payout: null, createdAt: '2026-12-19T11:00:00Z' };
  const legacy = t.mock.method(cricketService, 'getMyBets', async () => ({ bets: [], total: 0 }));
  const exchange = t.mock.method(cricketService, 'getMyExchangeBets', async () => ({ bets: [bet], nextCursor: 'one' }));
  t.mock.method(wsService, 'isConnected', () => true);
  const { window, document } = globalThis;
  globalThis.window = Object.assign(new EventTarget(), { setTimeout, clearTimeout, setInterval, clearInterval });
  globalThis.document = Object.assign(new EventTarget(), { visibilityState: 'visible' });
  const h = harness({ isAuthenticated: true, user: { userId: 44 } }, 'MY_BETS');
  try {
    h.render(Page, {});
    await settle();
    const tree = h.render(Page, {});
    assert.equal(legacy.mock.callCount(), 1);
    assert.equal(exchange.mock.callCount(), 1);
    assert.match(content(tree), /LAY/);
    assert.match(content(tree), /Debit ₹\s*80\.00/);
    assert.match(content(tree), /Potential payout ₹180.00/);
    assert.match(content(tree), /Load more exchange predictions/);
    assert.doesNotMatch(content(tree), /No predictions yet/);
  } finally { h.unmount(); Object.assign(globalThis, { window, document }); }
});

test('changed quote requires confirmation again and submits updated server odds', async (t) => {
  const target = { matchId: 'fixture', marketId: 1, selectionId: 11, selectionName: 'India',
    marketName: 'Toss Winner', side: 'BACK', odds: '1.77' };
  const changes = [];
  t.mock.method(cricketService, 'placeFixedExchangeBet', async payload => {
    changes.push(payload.odds);
    if (changes.length === 1) throw Object.assign(new Error('Refresh the market quote.'), { messageCode: 'PRICE_CHANGED' });
    return { id: 'new-bet' };
  });
  t.mock.method(cricketService, 'getExchangeMarkets', async () => [market('TOSS', 'OPEN', '1.85', '1.90')]);
  const h = harness({ isAuthenticated: true, user: { userId: 4 }, wallet: { cash: 500 }, refreshAccount: async () => {} });
  const props = { target, onToast() {}, onBetPlaced() {}, onClose() {} };
  try {
    let tree = h.render(Slip, props);
    assert.equal(await tree.props.onConfirm(), false);
    assert.deepEqual(changes, ['1.77']);
    tree = h.render(Slip, props);
    assert.match(tree.props.feedback, /confirm again/);
    assert.match(content(tree.props.heading), /1.85/);
    assert.equal(await tree.props.onConfirm(), true);
    assert.deepEqual(changes, ['1.77', '1.85']);
  } finally { h.unmount(); }
});

test('switching the slip side refreshes the quote and preserves the stake', async (t) => {
  let deliver;
  const read = t.mock.method(cricketService, 'getExchangeMarkets', () => new Promise(resolve => { deliver = resolve; }));
  const post = t.mock.method(cricketService, 'placeFixedExchangeBet', async () => ({ id: 'test-bet' }));
  const h = harness({ isAuthenticated: true, user: { userId: 4 }, wallet: { cash: 500 }, refreshAccount: async () => {} });
  const props = { target: { matchId: 'fixture', marketId: 1, selectionId: 11, selectionName: 'India',
    marketName: 'Toss Winner', side: 'BACK', odds: '1.77' }, onToast() {}, onBetPlaced() {}, onClose() {} };
  const button = (tree, side) => find(tree.props.details, n => n.type === 'button' && n.props['data-side'] === side)[0];
  try {
    let tree = h.render(Slip, props);
    tree.props.onAmountChange('125');
    tree = h.render(Slip, props);
    button(tree, 'LAY').props.onClick();
    tree = h.render(Slip, props);
    assert.equal(tree.props.disabled, true);
    assert.equal(await tree.props.onConfirm(), false);
    deliver([market('TOSS', 'OPEN', '1.77', '2.10')]);
    await settle();
    tree = h.render(Slip, props);
    assert.equal(button(tree, 'LAY').props['aria-pressed'], true);
    assert.equal(tree.props.amount, '125');
    assert.equal(tree.props.requiredBalance, 137.50);
    assert.match(content(tree.props.details), /₹125\.00/);
    assert.match(content(tree.props.heading), /2.10/);

    button(tree, 'BACK').props.onClick();
    deliver([market('TOSS', 'OPEN', null, '2.10')]);
    await settle();
    tree = h.render(Slip, props);
    assert.match(content(tree.props.details), /Back odds are unavailable/);
    assert.equal(button(tree, 'LAY').props['aria-pressed'], true);
    assert.equal(read.mock.callCount(), 2);
    assert.equal(await tree.props.onConfirm(), true);
    assert.deepEqual(post.mock.calls[0].arguments[0],
      { marketId: 1, selectionId: 11, side: 'LAY', odds: '2.10', stake: '125.00' });
  } finally { h.unmount(); }
});

test('multiple cards share duplicate market reads and bound simultaneous requests', async (t) => {
  let active = 0, peak = 0;
  const reads = t.mock.method(api, 'get', async () => {
    active++;
    peak = Math.max(peak, active);
    await new Promise(resolve => setTimeout(resolve, 5));
    active--;
    return [];
  });
  await Promise.all([...Array.from({ length: 8 }, (_, i) => cricketService.getExchangeMarkets(`card-${i}`)),
    cricketService.getExchangeMarkets('card-0')]);
  assert.equal(reads.mock.callCount(), 8);
  assert.equal(peak, 4);
});
