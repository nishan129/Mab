import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { basename, dirname, join, resolve } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';

const origin = process.env.FRONTEND_TEST_ORIGIN || 'http://127.0.0.1:3000';
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
const profile = await mkdtemp(join(tmpdir(), 'cricx-next-smoke-'));
const chrome = spawn(process.env.ROAD_TEST_CHROME || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe', [
  '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check', '--disable-background-networking',
  '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank',
], { windowsHide: true, stdio: 'ignore' });

async function until(check, description) {
  const end = Date.now() + 15000;
  while (Date.now() < end) {
    const value = await check();
    if (value) return value;
    await delay(100);
  }
  throw new Error(`Timed out: ${description}`);
}

const routes = ['/', '/games', '/cricket', '/lottery', '/aviator', '/mini-roulette', '/road-crossing', '/vip',
  '/account-issue', '/responsible-gambling', '/login', '/register', '/dashboard', '/deposit', '/withdraw',
  '/history', '/admin', '/mobileAllGame', '/vipClub', '/AccountIssue', '/SignIn', '/SignUp', '/profile',
  '/wallet', '/AccountRight', '/mobileDepositV3', '/mobileWithdraw', '/betHistory', '/mobileHistory'];

let socket;
try {
  const nonceFrom = async () => {
    const response = await fetch(origin + '/login');
    assert.equal(response.headers.get('x-content-type-options'), 'nosniff');
    assert.equal(response.headers.get('x-frame-options'), 'DENY');
    assert.match(response.headers.get('strict-transport-security'), /max-age=31536000/);
    assert.match(response.headers.get('cache-control'), /no-store/);
    const policy = response.headers.get('content-security-policy');
    assert.match(policy, /frame-ancestors 'none'/);
    const scriptPolicy = policy.split('; ').find(value => value.startsWith('script-src '));
    assert.doesNotMatch(scriptPolicy, /unsafe-inline|unsafe-eval/);
    const nonce = scriptPolicy.match(/'nonce-([^']+)'/)[1];
    assert.ok((await response.text()).includes(`nonce="${nonce}"`));
    return nonce;
  };
  assert.notEqual(await nonceFrom(), await nonceFrom());
  await Promise.all(routes.map(async route => {
    const response = await fetch(origin + route, { redirect: 'manual' });
    assert.equal(response.status, 200, route);
    assert.match(await response.text(), /<title>[^<]*CRICX[^<]*<\/title>/, route);
  }));

  const port = await until(async () => {
    try { return Number((await readFile(join(profile, 'DevToolsActivePort'), 'utf8')).split('\n')[0]); }
    catch { return null; }
  }, 'headless Chrome');
  const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  socket = new WebSocket(targets.find(target => target.type === 'page').webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject; });
  const requests = new Map();
  const errors = [];
  let sequence = 0;
  let loggedIn = false;
  const account = { userId: 1, role: 'PLAYER', status: 'ACTIVE', head: '', mobile: '919876543210',
    createTime: 1, nickName: 'Local smoke player', info: { balance: 110, cash: 100, bonus: 10, deposit: 0,
      vip: { vipLevel: 0, experience: 0, dailyCashBack: 0, monthlyCashBack: 0 } } };
  const paths = [];
  const lotteryReads = new Set();
  let turnstileLoaded = false;
  const games = [1, 3].map(minutes => ({ gameId: `wingo_${minutes}min`, gameName: `WinGo ${minutes} Min`,
    category: 'LOTTERY', provider: 'INTERNAL', isHot: false, isNew: false, minBet: 10, maxBet: 5000, rtp: 96 }));
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++sequence;
    requests.set(id, { resolve, reject });
    socket.send(JSON.stringify({ id, method, params }));
  });
  socket.onmessage = ({ data }) => {
    const message = JSON.parse(data);
    if (message.id) {
      const request = requests.get(message.id);
      if (!request) return;
      requests.delete(message.id);
      if (message.error) request.reject(new Error(message.error.message));
      else request.resolve(message.result);
    } else if (message.method === 'Runtime.exceptionThrown') {
      errors.push(message.params.exceptionDetails.exception?.description || message.params.exceptionDetails.text);
    } else if (message.method === 'Fetch.requestPaused') {
      const { requestId, request } = message.params;
      const url = new URL(request.url);
      if (url.origin === 'https://challenges.cloudflare.com' && url.pathname === '/turnstile/v0/api.js') {
        turnstileLoaded = true;
        const script = `window.turnstile = { render(_element, options) {
          queueMicrotask(() => options.callback('local-smoke-verification'));
          return 'local-smoke-widget';
        }, reset() {}, remove() {} };`;
        void send('Fetch.fulfillRequest', { requestId, responseCode: 200,
          responseHeaders: [{ name: 'Content-Type', value: 'application/javascript' }],
          body: Buffer.from(script).toString('base64') }).catch(error => errors.push(error.message));
        return;
      }
      const path = url.pathname;
      paths.push(path);
      let responseCode = 200;
      let response = { status: 200, data: [] };
      if (path === '/api/account/phone/login') { loggedIn = true; response.data = { ...account, acv: 'mock' }; }
      else if (path === '/api/account/info') {
        if (loggedIn) response.data = account;
        else { responseCode = 401; response = { status: 401, message: 'No session' }; }
      } else if (path === '/api/auth/refresh' || path === '/api/ws-ticket') {
        responseCode = 503; response = { status: 503, message: 'Mock endpoint offline' };
      } else if (path === '/api/get/game/list') response.data = { games, total: games.length };
      else if (path === '/api/v1/lottery/current-period') {
        const gameType = url.searchParams.get('gameType');
        lotteryReads.add(gameType);
        response.data = { id: 1, gameType, issueNumber: '1', status: 'OPEN', serverTime: Date.now(),
          periodEnd: Date.now() + 120000, remainingSeconds: 120, totalSeconds: 180, markets: [] };
      }
      else if (path.startsWith('/api/cricket/matches')) response.data = { matches: [], total: 0 };
      else if (path === '/api/withdrawals/history') response.data = { withdrawals: [] };
      else if (path === '/api/live-wins') response.data = { wins: [] };
      else if (/^\/api\/(aviator|v1\/(mini-roulette|road-crossing)|pay|wallet)\//.test(path)) {
        responseCode = 503; response = { status: 503, message: 'Mock endpoint offline' };
      }
      void send('Fetch.fulfillRequest', { requestId, responseCode,
        responseHeaders: [{ name: 'Content-Type', value: 'application/json' }],
        body: Buffer.from(JSON.stringify(response)).toString('base64') }).catch(error => errors.push(error.message));
    }
  };
  const evaluate = async expression => {
    const result = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.text);
    return result.result.value;
  };
  const visit = path => send('Page.navigate', { url: origin + path });
  const click = text => evaluate(`Array.from(document.querySelectorAll('button')).find(button => button.textContent.includes(${JSON.stringify(text)}))?.click()`);
  await send('Page.enable');
  await send('Runtime.enable');
  await send('Fetch.enable', { patterns: [
    { urlPattern: '*/api/*' }, { urlPattern: '*/bpi/*' },
    { urlPattern: 'https://challenges.cloudflare.com/turnstile/v0/api.js*' },
  ] });
  await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
  await visit('/');
  await until(() => evaluate(`document.body.innerText.includes('I Am 18+ & Agree')`), 'age gate hydration');
  await until(() => evaluate(`document.querySelector('.cx-hero img')?.naturalWidth > 0`), 'optimized hero image');
  await click('I Am 18+ & Agree');
  await until(() => evaluate(`localStorage.getItem('7e_age_verified') === 'true'`), 'age gate persistence');
  await evaluate(`window.__nextSmoke = true; document.querySelector('nav[aria-label="Main"] a[href="/games"]').click()`);
  await until(() => evaluate(`location.pathname === '/games' && document.body.innerText.includes('Game Lobby')`), 'client-side game navigation');
  assert.equal(await evaluate('window.__nextSmoke'), true, 'Navigation must preserve the document');
  for (const width of [1440, 768, 390]) {
    await send('Emulation.setDeviceMetricsOverride', { width, height: 900, deviceScaleFactor: 1, mobile: width < 768 });
    assert.ok(await evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1'), `Horizontal overflow at ${width}px`);
  }
  await visit('/lottery?game=wingo_3min');
  await until(() => evaluate(`document.querySelectorAll('.lt-game').length === 2`), 'lottery game picker');
  await until(() => lotteryReads.has('wingo_3min'), 'lottery deep-link API request');
  await evaluate(`document.querySelector('.lt-game[aria-pressed="false"]').click()`);
  await until(() => evaluate(`new URLSearchParams(location.search).get('game') === 'wingo_1min'`), 'lottery game URL update');
  await until(() => lotteryReads.has('wingo_1min'), 'lottery game change API request');
  await visit('/register');
  await until(() => evaluate(`location.pathname === '/register' && document.querySelector('input[type=tel]') &&
    Object.keys(document.querySelector('input[type=tel]')).some(key => key.startsWith('__reactProps$'))`), 'registration hydration');
  assert.equal(await evaluate(`document.querySelector('button[type=submit]').disabled`), true);
  assert.equal(paths.includes('/api/account/register'), false);
  await visit('/history?tab=orders&filter=WITHDRAWAL');
  await until(() => evaluate(`location.pathname === '/login' && document.body.innerText.includes('Guest demo')`), 'protected route redirect');
  assert.equal(await evaluate(`new URLSearchParams(location.search).get('from')`), '/history?tab=orders&filter=WITHDRAWAL');
  await click('Guest demo');
  await until(() => evaluate(`document.body.innerText.includes('Continue as guest')`), 'guest demo tab');
  await until(() => evaluate(`[...document.querySelectorAll('button')].some(
    button => button.textContent.includes('Continue as guest') && !button.disabled)`), 'mock Turnstile verification');
  assert.equal(turnstileLoaded, true);
  await click('Continue as guest');
  await until(() => evaluate(`location.pathname === '/history' && document.body.innerText.includes('Account History')`), 'authenticated return');
  assert.equal(await evaluate('location.search'), '?tab=orders&filter=WITHDRAWAL');
  await until(() => paths.includes('/api/withdrawals/history'), 'history API request');
  assert.equal(await evaluate(`document.querySelector('button[aria-pressed="true"]').textContent.includes('Orders')`), true);
  for (const [route, selector] of [['/aviator', '.aviator-page'], ['/mini-roulette', '.mr-page'], ['/road-crossing', '.road-page']]) {
    await visit(route);
    await until(() => evaluate(`location.pathname === ${JSON.stringify(route)} && !!document.querySelector(${JSON.stringify(selector)})`), `authenticated game ${route}`);
  }
  await visit('/admin');
  await until(() => evaluate(`location.pathname === '/' && !!document.querySelector('.cx-home')`), 'non-admin redirect');
  assert.deepEqual(errors, []);
  console.log(`Passed security headers, nonce rotation, ${routes.length} production routes, image loading, age gate, client navigation, responsive layouts, signup OTP gating and player/admin route guards.`);
} finally {
  socket?.close();
  chrome.kill();
  await delay(600);
  assert.equal(resolve(dirname(profile)), resolve(tmpdir()));
  assert.ok(basename(profile).startsWith('cricx-next-smoke-'));
  await rm(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 250 });
}
