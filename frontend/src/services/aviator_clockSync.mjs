const MAX_CLOCK_SAMPLES = 10;
let samples = [];
let serverOffsetMs = 0;
let latestRttMs = 0;

export function recordAviatorPong(clientSentMs, serverSentMs, receivedMs = Date.now()) {
  const c = Number(clientSentMs);
  const s = Number(serverSentMs);
  const now = Number(receivedMs);
  if (![c, s, now].every(Number.isFinite) || now < c) return latestRttMs;
  latestRttMs = now - c;
  const offsetMs = s + latestRttMs / 2 - now;
  samples = [...samples, { rttMs: latestRttMs, offsetMs }].slice(-MAX_CLOCK_SAMPLES);
  serverOffsetMs = samples.reduce((best, sample) => sample.rttMs < best.rttMs ? sample : best).offsetMs;
  return latestRttMs;
}

export function aviatorServerNow() {
  return Date.now() + serverOffsetMs;
}

export function aviatorPingMs() {
  return latestRttMs;
}

export function resetAviatorClock() {
  samples = [];
  serverOffsetMs = 0;
  latestRttMs = 0;
}
