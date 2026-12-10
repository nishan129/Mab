import assert from 'node:assert/strict';
import test from 'node:test';
import { aviatorPingMs, aviatorServerNow, recordAviatorPong, resetAviatorClock } from './aviator_clockSync.mjs';

test('estimates offset from RTT and exposes synchronized server time', () => {
  resetAviatorClock();
  const rtt = recordAviatorPong(1000, 2100, 1100);
  assert.equal(rtt, 100);
  assert.equal(aviatorPingMs(), 100);
  assert.equal(aviatorServerNow(), Date.now() + 1050);
});

test('uses the lowest RTT sample among the last ten pongs', () => {
  resetAviatorClock();
  recordAviatorPong(100, 10_100, 300);
  recordAviatorPong(400, 10_550, 500);
  assert.equal(aviatorServerNow(), Date.now() + 10_100);
});

test('ignores invalid samples', () => {
  resetAviatorClock();
  assert.equal(recordAviatorPong(Number.NaN, 100, 200), 0);
  assert.equal(aviatorServerNow(), Date.now());
});
