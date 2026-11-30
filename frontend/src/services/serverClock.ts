let offsetMs = 0;
let bestRttMs = Number.POSITIVE_INFINITY;

/** Keep the least-delayed server clock sample and smooth nearby samples. */
export function observeServerTime(serverTime: number, startedAt: number, receivedAt: number): void {
  const rtt = Math.max(0, receivedAt - startedAt);
  const sample = serverTime - (startedAt + receivedAt) / 2;
  if (!Number.isFinite(sample)) return;
  if (rtt < bestRttMs) {
    offsetMs = Number.isFinite(bestRttMs) ? offsetMs * 0.75 + sample * 0.25 : sample;
    bestRttMs = rtt;
  } else if (rtt <= bestRttMs * 1.25) {
    offsetMs = offsetMs * 0.9 + sample * 0.1;
  }
}

export function serverClockOffset(): number {
  return offsetMs;
}

export function secondsUntil(periodEnd: number, now: number, offset = offsetMs): number {
  return Math.max(0, Math.ceil((periodEnd + offset - now) / 1000));
}
