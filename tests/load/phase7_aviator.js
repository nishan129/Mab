import http from 'k6/http';
import { check, sleep } from 'k6';
import { Rate, Trend } from 'k6/metrics';
import exec from 'k6/execution';
import { loadTestUsers, requireStagingUrl } from './phase7_safety.js';

const api = requireStagingUrl(__ENV.API_BASE_URL, 'API_BASE_URL', 'https:');
const users = loadTestUsers(__ENV.STAGING_TEST_USERS_FILE);
const action = __ENV.AVIATOR_ACTION;
if (!['bet', 'cancel', 'cashout'].includes(action)) throw new Error('AVIATOR_ACTION must be bet, cancel, or cashout');
const vus = Number(__ENV.PHASE7_VUS || 20);
const samples = Number(__ENV.PHASE7_SAMPLES || 500);
const walletMode = __ENV.AVIATOR_WALLET_MODE || 'legacy';
const monitoringToken = __ENV.PHASE7_METRICS_TOKEN;
if (!monitoringToken || monitoringToken.length < 32) {
  throw new Error('PHASE7_METRICS_TOKEN must be set to scrape protected API metrics');
}
if (!Number.isInteger(vus) || vus !== 20 || !Number.isInteger(samples) || samples !== 500 || users.length < samples) {
  throw new Error('Phase 1B Aviator runs require 20 VUs, 500 samples, and 500 unique staging test accounts');
}
if (!['legacy', 'main'].includes(walletMode)) throw new Error('AVIATOR_WALLET_MODE must be legacy or main');
const failures = new Rate('phase7_aviator_failures');
const actionRtt = new Trend('phase7_aviator_http_rtt_ms', true);
const prepare = action === 'cancel' || (__ENV.AVIATOR_PREPARE_ACTION === 'true' && action !== 'bet');

export const options = {
  summaryTrendStats: ['avg', 'min', 'med', 'max', 'p(50)', 'p(95)', 'p(99)'],
  thresholds: { phase7_aviator_failures: ['rate<0.01'] },
  scenarios: { action_wave: { executor: 'shared-iterations', vus, iterations: samples, maxDuration: '20m' } },
};

export default function aviatorAction() {
  const user = users[exec.scenario.iterationInTest];
  const login = http.post(`${api}/api/account/phone/login`, JSON.stringify({
    phone: user.phone, pwd: user.pwd, isLogin: true,
  }), { headers: { 'Content-Type': 'application/json' }, tags: { route: 'login' } });
  if (!check(login, { 'login succeeds': (r) => r.status === 200 && r.json('status') === 200 })) {
    failures.add(true); return;
  }

  const slot = Number(__ENV.AVIATOR_SLOT || 1);
  const key = (verb) => `phase7-${verb}-${__VU}-${Date.now()}-${Math.floor(Math.random() * 1e6)}`;
  const sendAction = (verb, body) => http.post(`${api}/api/aviator/${verb}`, JSON.stringify(body), {
    headers: { 'Content-Type': 'application/json' }, tags: { route: `aviator_${verb}` },
  });

  if (prepare) {
    const setupDeadline = Date.now() + Number(__ENV.AVIATOR_SETUP_TIMEOUT_MS || 45000);
    let state;
    while (Date.now() < setupDeadline) {
      const response = http.get(`${api}/api/aviator/state`, { tags: { route: 'aviator_state' } });
      if (response.status === 200) state = response.json();
      if (state?.state === 'BETTING') break;
      sleep(0.2);
    }
    if (state?.state !== 'BETTING') { failures.add(true); return; }
    const setupBet = sendAction('bet', { slot, amount: Number(__ENV.AVIATOR_TEST_AMOUNT || 1),
      idempotency_key: key('prepare') });
    if (!check(setupBet, { 'preparatory Aviator bet succeeds': (r) => r.status === 200 && r.json('ok') !== false })) {
      failures.add(true); return;
    }
    if (action === 'cashout') {
      while (Date.now() < setupDeadline) {
        const response = http.get(`${api}/api/aviator/state`, { tags: { route: 'aviator_state' } });
        if (response.status === 200) state = response.json();
        if (state?.state === 'RUNNING') break;
        if (state?.state === 'CRASHED') { failures.add(true); return; }
        sleep(0.1);
      }
      if (state?.state !== 'RUNNING') { failures.add(true); return; }
      sleep(0.2);
    }
  }

  const body = { slot, idempotency_key: key(action) };
  if (action === 'bet') body.amount = Number(__ENV.AVIATOR_TEST_AMOUNT || 1);
  if (action === 'cashout') {
    const state = http.get(`${api}/api/aviator/state`, { tags: { route: 'aviator_state' } });
    body.rid = Number(__ENV.AVIATOR_ROUND_ID || state.json('round_id') || state.json('rid'));
  }
  const response = sendAction(action, body);
  actionRtt.add(response.timings.duration, { action });
  const ok = check(response, {
    [`Aviator ${action} accepted`]: (r) => r.status === 200 && r.json('ok') !== false,
  });
  failures.add(!ok);
  sleep(0.1);
}

export function teardown() {
  // The agreed <35 ms measurement is the Redis Lua action boundary, not HTTP RTT.
  // Scrape after traffic; this makes no action-path call. Repeated scrapes can discover
  // more than one API process behind the service load balancer.
  const instances = {};
  const scrapeCount = Number(__ENV.PHASE7_METRICS_SCRAPES || 20);
  for (let i = 0; i < scrapeCount; i += 1) {
    const response = http.get(`${api}/api/v1/lottery/metrics`, {
      headers: { 'X-Monitoring-Token': monitoringToken }, tags: { route: 'metrics_scrape' },
    });
    const text = response.body || '';
    for (const line of text.split('\n')) {
      if (!line.includes(`action="${action}"`) || !line.includes('sat_aviator_action_stage_')
          || !line.includes(`mode="${walletMode}"`)
          || (!line.includes('boundary="redis_lua"') && !line.includes('boundary="action_ack"'))) continue;
      const id = line.match(/instance="([^"]+)"/)?.[1] || 'unknown';
      if (!instances[id]) instances[id] = [];
      instances[id].push(line);
    }
  }
  console.log(`PHASE7_AVIATOR_BOUNDARY_METRICS ${JSON.stringify(instances)}`);
}

export function handleSummary(data) {
  return { stdout: `${JSON.stringify({
    target: 'staging', action, wallet_mode: walletMode, samples, concurrency: vus,
    http_error_rate: data.metrics.http_req_failed?.values?.rate ?? null,
    action_error_rate: data.metrics.phase7_aviator_failures?.values?.rate ?? null,
    action_http_rtt_ms: data.metrics.phase7_aviator_http_rtt_ms?.values || {},
    http_duration_ms: data.metrics.http_req_duration?.values || {},
    agreed_action_boundary: `Read ${walletMode} redis_lua and action_ack p50/p95/p99 from PHASE7_AVIATOR_BOUNDARY_METRICS; compare Redis p95 to <35ms`,
  }, null, 2)}\n` };
}
