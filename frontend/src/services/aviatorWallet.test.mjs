import test from 'node:test';
import assert from 'node:assert/strict';
import { actionMessage, actionState, applyWalletSnapshot, formatWalletCash, showLoginPrompt, walletSnapshot } from './aviatorWallet.mjs';

test('wallet snapshot accepts the main wallet cash field, never Aviator balance', () => {
  assert.deepEqual(walletSnapshot({ data: { cash: 88.25, version: 7, balance: 9999 } }),
    { cash: 88.25, version: 7 });
  assert.equal(walletSnapshot({ balance: 9999 }), null);
  assert.equal(walletSnapshot({ cash: 823.16 }), null);
});

test('post-action wallet endpoint snapshots update the displayed balance', () => {
  const before = walletSnapshot({ cash: 100, version: 4 });
  const committed = walletSnapshot({ data: { cash: 90, version: 5 } });
  assert.deepEqual(applyWalletSnapshot(before, committed), { cash: 90, version: 5 });
});

test('duplicate and out-of-order wallet events cannot roll back the balance', () => {
  const latest = { cash: 95, version: 12 };
  assert.equal(applyWalletSnapshot(latest, { cash: 95, version: 12 }), latest);
  assert.equal(applyWalletSnapshot(latest, { cash: 99, version: 10 }), latest);
  assert.deepEqual(applyWalletSnapshot(latest, { cash: 92, version: 13 }), { cash: 92, version: 13 });
});

test('cash changes from 50 to 150 with a newer wallet timestamp or a tied version', () => {
  const before = walletSnapshot({ cash: 50, version: 1800000000000000 });
  const after = walletSnapshot({ data: { cash: 150, version: 1800000000000001 } });
  assert.equal(applyWalletSnapshot(before, after), after);
  assert.equal(applyWalletSnapshot(after, before), after);
  assert.equal(applyWalletSnapshot(before, { cash: 150, version: before.version }).cash, 150);
});

test('WebSocket UPD_BALANCE payload advances the displayed main wallet snapshot', () => {
  const current = { cash: 100, version: 4 };
  const event = { t: 'wallet', data: { cash: 90, version: 5, balance: 9999 } };
  assert.deepEqual(applyWalletSnapshot(current, walletSnapshot(event.data)),
    { cash: 90, version: 5 });
});

test('wallet cash uses exact decimal rounding and consistent two-place formatting', () => {
  assert.equal(formatWalletCash('823.20'), '₹823.20');
  assert.equal(formatWalletCash(823.2), '₹823.20');
  assert.equal(formatWalletCash('823.205'), '₹823.21');
  assert.equal(formatWalletCash('999.999'), '₹1,000.00');
});

test('cashout decided credit pending is distinct from completed and rejected actions', () => {
  const pending = { ok: false, state: 'credit_pending' };
  const rejected = { ok: false, error: 'Bet rejected; the stake was refunded.' };
  assert.equal(actionState(pending), 'pending');
  assert.match(actionMessage(pending, 'cashout'), /credit pending/i);
  assert.equal(actionState(rejected), 'rejected');
  assert.match(actionMessage(rejected, 'bet'), /refunded/i);
  assert.equal(actionState({ ok: true }), 'completed');
});

test('ambiguous Main Balance bet registration stays pending instead of showing a false refund', () => {
  const pending = { ok: true, state: 'registration_pending' };
  assert.equal(actionState(pending), 'pending');
  assert.match(actionMessage(pending, 'bet'), /stake is reserved/);
});

test('Aviator displays the server reason for specific bet and cashout rejections', () => {
  const cases = [
    ['Insufficient Main Balance.', 'bet'],
    ['Betting has closed; this bet can no longer be cancelled.', 'cancel'],
    ['Bet amount must be between ₹1 and ₹5,000.', 'bet'],
    ['This bet has already been cashed out.', 'cashout'],
    ['Too late — the round has already crashed.', 'cashout'],
    ['Aviator round is not available in Postgres yet. Please retry.', 'bet'],
  ];
  for (const [error, action] of cases) {
    const message = actionMessage({ ok: false, error }, action);
    assert.equal(message, error);
    assert.doesNotMatch(message, /not accepted/i);
  }
});

test('guest sees the sign-in prompt and no wager interface condition', () => {
  assert.equal(showLoginPrompt(false, false), true);
  assert.equal(showLoginPrompt(true, false), false);
  assert.equal(showLoginPrompt(false, true), false);
});
