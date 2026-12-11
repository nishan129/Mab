import http from 'k6/http';
import { check, sleep } from 'k6';
import { Rate, Trend } from 'k6/metrics';
import { exec } from 'k6/execution';
import { loadTestUsers, requireStagingUrl } from './phase7_safety.js';

const api = requireStagingUrl(__ENV.API_BASE_URL, 'API_BASE_URL', 'https:');
const users = loadTestUsers(__ENV.STAGING_TEST_USERS_FILE);
const vus = Number(__ENV.PHASE7_VUS || 2);
const duration = __ENV.PHASE7_DURATION || '2m';
if (!Number.isInteger(vus) || vus < 1 || users.length < vus * 4) {
  throw new Error('STAGING_TEST_USERS_FILE needs at least PHASE7_VUS * 4 unique accounts for concurrent scenarios');
}

const failures = new Rate('phase7_failures');
const routeDuration = new Trend('phase7_route_duration_ms', true);
const gameType = __ENV.LOTTERY_GAME_TYPE || 'wingo_1min';
const lotteryAmount = __ENV.LOTTERY_TEST_AMOUNT || '1.00';
const cricketStake = __ENV.CRICKET_TEST_STAKE || '50';
const matchId = __ENV.CRICKET_MATCH_ID;
const team = __ENV.CRICKET_TEST_TEAM;
if (!matchId || !team) throw new Error('Set a staging CRICKET_MATCH_ID and CRICKET_TEST_TEAM');

export const options = {
  summaryTrendStats: ['avg', 'min', 'med', 'max', 'p(50)', 'p(95)', 'p(99)'],
  thresholds: { http_req_failed: ['rate<0.01'], phase7_failures: ['rate<0.01'] },
  scenarios: {
    login: { executor: 'constant-vus', vus, duration, exec: 'login' },
    wallet_read: { executor: 'constant-vus', vus, duration, exec: 'walletRead' },
    lottery_bet: { executor: 'constant-vus', vus, duration, exec: 'lotteryBet' },
    cricket_bet: { executor: 'constant-vus', vus, duration, exec: 'cricketBet' },
  },
};

function userForVu() {
  const offsets = { login: 0, wallet_read: vus, lottery_bet: vus * 2, cricket_bet: vus * 3 };
  return users[offsets[exec.scenario.name] + __VU - 1];
}
function authenticated() {
  const user = userForVu();
  const response = http.post(`${api}/api/account/phone/login`, JSON.stringify({
    phone: user.phone, pwd: user.pwd, isLogin: true,
  }), { headers: { 'Content-Type': 'application/json' }, tags: { route: 'login' } });
  routeDuration.add(response.timings.duration, { route: 'login' });
  const ok = check(response, { 'test account login succeeds': (r) => r.status === 200 && r.json('status') === 200 });
  failures.add(!ok);
  return ok;
}

function record(response, route, expected = 200) {
  routeDuration.add(response.timings.duration, { route });
  const ok = check(response, { [`${route} status ${expected}`]: (r) => r.status === expected });
  failures.add(!ok);
  return ok;
}

export function login() { authenticated(); sleep(1); }

export function walletRead() {
  if (!authenticated()) return;
  record(http.get(`${api}/api/wallet/balance`, { tags: { route: 'wallet_read' } }), 'wallet_read');
  sleep(1);
}

export function lotteryBet() {
  if (!authenticated()) return;
  const current = http.get(`${api}/api/v1/lottery/current-period?gameType=${encodeURIComponent(gameType)}`,
    { tags: { route: 'lottery_period' } });
  if (!record(current, 'lottery_period')) return;
  const issueNumber = current.json('data.issueNumber');
  if (!issueNumber) { failures.add(true); return; }
  const key = `p7-lot-${__VU}-${__ITER}-${Date.now()}`;
  const response = http.post(`${api}/api/v1/lottery/bet`, JSON.stringify({
    gameType, issueNumber, betType: 'SIZE', betSelect: 'BIG', amount: lotteryAmount, multiple: 1,
  }), { headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key }, tags: { route: 'lottery_bet' } });
  record(response, 'lottery_bet');
  sleep(1);
}

export function cricketBet() {
  if (!authenticated()) return;
  const key = `p7-cri-${__VU}-${__ITER}-${Date.now()}`;
  const response = http.post(`${api}/api/cricket/bet`, JSON.stringify({
    matchId, marketType: __ENV.CRICKET_MARKET_TYPE || 'MATCH_WINNER', selectedTeam: team,
    odds: Number(__ENV.CRICKET_TEST_ODDS || 1.5), betType: 'BACK', betAmount: Number(cricketStake),
    idempotencyKey: key,
  }), { headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key }, tags: { route: 'cricket_bet' } });
  record(response, 'cricket_bet');
  sleep(1);
}

export function handleSummary(data) {
  return { stdout: `${JSON.stringify({
    target: 'staging', requests: data.metrics.http_reqs?.values?.count || 0,
    error_rate: data.metrics.http_req_failed?.values?.rate ?? null,
    route_duration: data.metrics.phase7_route_duration_ms?.values || {},
    http_duration: data.metrics.http_req_duration?.values || {},
    thresholds: data.thresholds || {},
  }, null, 2)}\n` };
}
