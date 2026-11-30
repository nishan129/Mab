import test from 'node:test';
import assert from 'node:assert/strict';
import { observeServerTime, secondsUntil, serverClockOffset } from './serverClock.ts';
import { PollingBackoff } from './pollingBackoff.ts';

test('countdown uses the sampled server clock offset', () => {
  observeServerTime(1100, 1000, 1020);
  assert.equal(secondsUntil(2100, 1000), 2);
  const bestSampleOffset = serverClockOffset();
  observeServerTime(1300, 1100, 1300); // slower sample must not move the estimate
  assert.equal(serverClockOffset(), bestSampleOffset);
});

test('polling backs off only while disconnected and resets on reconnect/foreground', () => {
  const polling = new PollingBackoff();
  assert.equal(polling.shouldPoll(true), true);
  assert.equal(polling.shouldPoll(false), false);
  assert.deepEqual([polling.nextDelay(0), polling.nextDelay(0), polling.nextDelay(0), polling.nextDelay(0)],
    [4000, 8000, 16000, 30000]);
  polling.setConnected(true);
  assert.equal(polling.shouldPoll(true), false);
  polling.setConnected(false);
  assert.equal(polling.nextDelay(0), 4000);
  polling.reset();
  assert.equal(polling.nextDelay(0), 4000);
});
