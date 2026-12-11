import http from 'k6/http';
import { check, sleep } from 'k6';
import { Rate } from 'k6/metrics';
import { requireStagingUrl } from './phase7_safety.js';

const failures = new Rate('sat_load_failures');
const baseUrl = requireStagingUrl(__ENV.BASE_URL, 'BASE_URL', 'https:');
const cookie = __ENV.LOTTERY_COOKIE;
const gameType = __ENV.GAME_TYPE || 'wingo_30s';
const betAmount = __ENV.BET_AMOUNT || '1';

export const options = {
  summaryTrendStats: ['avg', 'min', 'med', 'max', 'p(50)', 'p(95)', 'p(99)'],
  scenarios: {
    viewers: { executor: 'constant-vus', vus: 500, duration: '2m', exec: 'viewer' },
    bets: { executor: 'constant-arrival-rate', rate: 50, timeUnit: '1s', duration: '1m',
      preAllocatedVUs: 50, maxVUs: 150, exec: 'bet' },
  },
};

function headers(auth = false) {
  const result = { 'Content-Type': 'application/json' };
  if (auth && cookie) result.Cookie = cookie;
  return result;
}

export function viewer() {
  const current = http.get(`${baseUrl}/api/v1/lottery/current-period?gameType=${gameType}`);
  const history = http.get(`${baseUrl}/api/v1/lottery/history?gameType=${gameType}&limit=20`);
  const ok = check(current, { 'current period is 200': (r) => r.status === 200 }) &&
    check(history, { 'history is 200': (r) => r.status === 200 });
  failures.add(!ok);
  sleep(1);
}

export function bet() {
  const current = http.get(`${baseUrl}/api/v1/lottery/current-period?gameType=${gameType}`);
  if (current.status !== 200) { failures.add(true); return; }
  const period = current.json('data');
  const response = http.post(`${baseUrl}/api/v1/lottery/bet`, JSON.stringify({
    gameType, issueNumber: period.issueNumber, betType: 'SIZE', betSelect: 'BIG', amount: betAmount, multiple: 1,
  }), { headers: { ...headers(true), 'X-Idempotency-Key': `k6-${__VU}-${__ITER}-${Date.now()}` } });
  const ok = check(response, { 'bet accepted': (r) => r.status === 200 });
  failures.add(!ok);
}

export function handleSummary(data) {
  const metrics = data.metrics;
  const req = metrics.http_req_duration?.values || {};
  const errors = metrics.http_req_failed?.values?.rate ?? metrics.sat_load_failures?.values?.rate ?? 0;
  const summary = {
    requests: metrics.http_reqs?.values?.count ?? 0,
    p50_ms: req['p(50)'], p95_ms: req['p(95)'], p99_ms: req['p(99)'],
    error_rate: errors,
  };
  return { stdout: `${JSON.stringify(summary, null, 2)}\n` };
}
