import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';
import { fileURLToPath } from 'node:url';

let vite;
let AviatorPanelAction;
let aviatorService;
test.before(async () => {
  vite = await createServer({ configFile: fileURLToPath(new URL('../../vite.config.ts', import.meta.url)),
    server: { middlewareMode: true }, appType: 'custom', logLevel: 'error' });
  ({ AviatorPanelAction } = await vite.ssrLoadModule('/src/pages/AviatorPanelAction.tsx'));
  ({ aviatorService } = await vite.ssrLoadModule('/src/services/aviatorService.ts'));
});
test.after(async () => { await vite?.close(); });

function panel(props) {
  return AviatorPanelAction({
    panel: 1, phase: 'waiting', rid: 42, wagering: true,
    amount: 125, autoCashout: null, potential: '₹125.00', ...props,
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
    const element = panel({ onAction: (action, slot, amount, auto) =>
      aviatorService.bet({ slot, amount, auto_cashout: auto, idempotency_key: key }) });
    const html = renderToStaticMarkup(element);
    assert.match(html, /av-bet--bet/);
    assert.match(html, />Bet</);
    await findActionButton(element).props.onClick();
    assert.deepEqual(calls, [{ url: '/api/aviator/bet', body: {
      slot: 1, amount: 125, auto_cashout: null, idempotency_key: key,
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

test('queued bet renders waiting label and red cancel action', () => {
  const calls = [];
  const element = panel({ bet: { panel: 1, round_id: 42, amount: 100, status: 'queued' },
    onAction: (...args) => calls.push(args) });
  const html = renderToStaticMarkup(element);
  assert.match(html, /Waiting for Next Round/);
  assert.match(html, /av-bet--cancel/);
  findActionButton(element).props.onClick();
  assert.deepEqual(calls, [['cancel', 1, 125, null]]);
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
  assert.deepEqual(calls, [['cashout', 1, 125, null]]);
});
