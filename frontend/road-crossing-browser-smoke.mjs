import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';

// Run through scripts/verify_road_crossing_browser.py, which supplies only local test credentials.
const origin = process.env.ROAD_TEST_ORIGIN;
const token = process.env.ROAD_TEST_ACCESS_TOKEN;
const approvalTokens = process.env.ROAD_TEST_ADMIN_TOKENS?.split(',');
const verifyMusic = process.env.ROAD_TEST_MUSIC === '1';
assert.match(origin ?? '', /^http:\/\/127\.0\.0\.1:\d+$/);
assert.ok(token);
if (verifyMusic) {
  const audio = await fetch(`${origin}/sounds/road_crose.mp3`);
  assert.equal(audio.status, 200, 'The local frontend host must serve the bundled MP3');
  assert.match(audio.headers.get('content-type') ?? '', /audio/);
  assert.deepEqual(Buffer.from(await audio.arrayBuffer()), await readFile('public/sounds/road_crose.mp3'));
}
const profile = await mkdtemp(path.join(tmpdir(), 'sat-road-browser-'));
const chrome = spawn(process.env.ROAD_TEST_CHROME || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe', [
  '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check', '--disable-background-networking',
  '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank',
], { windowsHide: true, stdio: 'ignore' });

async function until(fn, description, timeout = 15000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    const result = await fn();
    if (result) return result;
    await sleep(100);
  }
  throw new Error(`Timed out: ${description}`);
}

let socket;
try {
  const port = await until(async () => {
    try { return Number((await readFile(path.join(profile, 'DevToolsActivePort'), 'utf8')).split('\n')[0]); }
    catch { return null; }
  }, 'Chrome debugger');
  const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  socket = new WebSocket(targets.find(target => target.type === 'page').webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject; });
  let sequence = 0;
  const requests = new Map();
  const events = [];
  let dropped = false;
  let dropCount = 0;
  let authenticatedSocket = false;
  let stateFault = null;
  let stateFaultHandled = false;
  socket.onmessage = event => {
    const message = JSON.parse(event.data);
    if (message.id) {
      const task = requests.get(message.id);
      if (!task) return;
      requests.delete(message.id);
      if (message.error) task.reject(new Error(message.error.message));
      else task.resolve(message.result);
    } else if (message.method === 'Network.webSocketFrameReceived') {
      try { events.push(JSON.parse(message.params.response.payloadData)); } catch { /* Ignore non-JSON heartbeats. */ }
    } else if (message.method === 'Network.webSocketHandshakeResponseReceived') {
      authenticatedSocket = message.params.response.status === 101;
      console.log('Browser WebSocket handshake:', message.params.response.status);
    } else if (message.method === 'Network.webSocketFrameError') {
      console.log('Browser WebSocket frame error');
    } else if (message.method === 'Network.responseReceived' && message.params.response.url.endsWith('/api/ws-ticket')) {
      console.log('Browser ticket response:', message.params.response.status);
    } else if (message.method === 'Page.javascriptDialogOpening' && approvalTokens &&
      message.params.message.startsWith('Confirm independent review')) {
      void send('Page.handleJavaScriptDialog', { accept: true });
    } else if (message.method === 'Fetch.requestPaused') {
      if (stateFault && message.params.request.url.includes('/road-crossing/state?')) {
        const fault = stateFault;
        stateFault = null;
        void (async () => {
          if (fault === 'clock') {
            const response = await send('Fetch.getResponseBody', { requestId: message.params.requestId });
            const body = JSON.parse(response.base64Encoded ? Buffer.from(response.body, 'base64').toString() : response.body);
            // Simulate only clock skew between API replicas, without changing the actual game or wallet result.
            body.data.serverTime = new Date(Date.parse(body.data.serverTime) - 60000).toISOString();
            await send('Fetch.fulfillRequest', { requestId: message.params.requestId, responseCode: message.params.responseStatusCode,
              responseHeaders: [{ name: 'Content-Type', value: 'application/json' }], body: Buffer.from(JSON.stringify(body)).toString('base64') });
          } else await send('Fetch.failRequest', { requestId: message.params.requestId, errorReason: 'ConnectionReset' });
          stateFaultHandled = true;
        })();
        return;
      }
      if (message.params.request.url.includes('/road-crossing/state?')) {
        void send('Fetch.continueRequest', { requestId: message.params.requestId });
        return;
      }
      // Drop exactly one committed advance response to exercise real lost-response recovery.
      dropped = true;
      dropCount += 1;
      void send('Fetch.failRequest', { requestId: message.params.requestId, errorReason: 'ConnectionReset' });
    }
  };
  function send(method, params = {}) {
    return new Promise((resolve, reject) => {
      const id = ++sequence;
      requests.set(id, { resolve, reject });
      socket.send(JSON.stringify({ id, method, params }));
    });
  }
  async function evaluate(expression) {
    const result = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description ?? 'Browser evaluation failed');
    return result.result.value;
  }
  const $ = selector => `document.querySelector(${JSON.stringify(selector)})`;
  const text = selector => evaluate(`${$(selector)}?.innerText ?? ''`);
  const waitEnabled = selector => until(() => evaluate(`!!${$(selector)} && !${$(selector)}.disabled`), selector);
  const click = async selector => { await waitEnabled(selector); await evaluate(`${$(selector)}.click()`); };
  const trustedClick = async selector => {
    await waitEnabled(selector);
    await send('Page.bringToFront');
    await evaluate(`${$(selector)}.scrollIntoView({block:'center',behavior:'instant'})`);
    const point = await until(() => evaluate(`(() => { const element = ${$(selector)}; const box=element.getBoundingClientRect(); const x=box.left+box.width/2, y=box.top+box.height/2; return element.contains(document.elementFromPoint(x,y)) ? {x,y} : null; })()`), `unobstructed target ${selector}`);
    await send('Input.dispatchMouseEvent', { type: 'mouseMoved', ...point });
    await send('Input.dispatchMouseEvent', { type: 'mousePressed', ...point, button: 'left', clickCount: 1 });
    await send('Input.dispatchMouseEvent', { type: 'mouseReleased', ...point, button: 'left', clickCount: 1 });
  };
  const musicSelector = '.road-page audio[src="/sounds/road_crose.mp3"]';
  const musicPlaying = () => evaluate(`!!${$(musicSelector)} && !${$(musicSelector)}.paused && ${$(musicSelector)}.currentTime > 0`);
  const musicPaused = () => evaluate(`!!${$(musicSelector)} && ${$(musicSelector)}.paused`);
  const verifyMusicLifecycle = async () => {
    if (!verifyMusic) return;
    await until(musicPlaying, 'background audio starts with an active round');
    assert.equal(await evaluate(`document.querySelectorAll(${JSON.stringify(musicSelector)}).length`), 1);
    const position = await evaluate(`${$(musicSelector)}.currentTime`);
    await evaluate("window.dispatchEvent(new Event('blur'))");
    await until(musicPaused, 'music pauses when focus leaves the game');
    await evaluate("window.dispatchEvent(new Event('focus'))");
    await until(musicPlaying, 'music resumes when focus returns');
    assert.ok(await evaluate(`${$(musicSelector)}.currentTime`) >= position);
    await trustedClick('[aria-label="Mute game sounds"]');
    await until(musicPaused, 'music respects mute');
    await trustedClick('[aria-label="Enable game sounds"]');
    await until(musicPlaying, 'music resumes without another player');
    console.log('PASS local looping music, focus recovery and mute controls');
  };
  const verifyNoReceiptUi = async () => {
    assert.equal(await evaluate(`Array.from(document.querySelectorAll('.road-page button')).some(button => /receipt/i.test(button.innerText))`), false);
    assert.equal(await evaluate('!!document.querySelector(".road-proof-copy")'), false);
  };
  const verifyMusicExit = async () => {
    if (!verifyMusic) return;
    await evaluate(`void (window.previousRoadTrack = ${$(musicSelector)})`);
    await trustedClick('[aria-label="Back to games"]');
    await until(() => evaluate('location.pathname === "/games" && window.previousRoadTrack.paused && !window.previousRoadTrack.isConnected'), 'leaving the game stops its audio element');
    await evaluate('delete window.previousRoadTrack');
    await until(() => evaluate(`Array.from(document.querySelectorAll('button')).some(button=>button.innerText.includes('Road Crossing'))`), 'Road Crossing lobby card');
    await evaluate(`Array.from(document.querySelectorAll('button')).find(button=>button.innerText.includes('Road Crossing')).click()`);
    await waitEnabled('.road-secondary-action');
    await trustedClick('.road-progress');
    await until(musicPlaying, 'returning to active game resumes music');
    console.log('PASS music cleanup on exit and active-round re-entry');
  };
  const state = () => evaluate(`fetch('/api/v1/road-crossing/state?mode=${free ? 'FREE_PLAY' : 'PAY'}').then(r=>r.json()).then(r=>r.data)`);
  const balanceText = minor => `₹${(minor / 100).toLocaleString('en-IN', {minimumFractionDigits:2,maximumFractionDigits:2})}`;
  const expectBalance = async minor => {
    const account = await evaluate(`fetch('/api/account/info',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}).then(r=>r.json()).then(r=>r.data.info)`);
    assert.equal(Math.round(account.cash * 100), minor);
    assert.equal(Math.round(account.bonus * 100), 11000);
    assert.equal(Math.round(account.balance * 100), minor + 11000);
    await until(async () => (await text('.road-balance')).includes(balanceText(minor + 11000)), `main wallet ${minor + 11000}`);
  };
  const waitRound = async predicate => until(async () => {
    const snapshot = await state();
    const round = snapshot.activeRound ?? snapshot.recentRounds[0];
    return round && predicate(round) ? round : null;
  }, 'committed round');
  await send('Page.enable'); await send('Network.enable'); await send('Runtime.enable');
  const setAuthCookie = value => send('Network.setCookie', { name: process.env.ROAD_TEST_COOKIE_NAME || 'sat_access_token', value, url: origin, httpOnly: true });
  if (approvalTokens) {
    assert.equal(approvalTokens.length, 2);
    const management = '[aria-label="Road Crossing ruleset management"]';
    const findButton = label => `Array.from(document.querySelectorAll(${JSON.stringify(`${management} button`)})).find(button=>button.innerText.trim()===${JSON.stringify(label)})`;
    const openManagement = async adminToken => {
      await setAuthCookie(adminToken);
      await send('Page.navigate', { url: `${origin}/admin` });
      await until(() => evaluate('Array.from(document.querySelectorAll("button")).some(button=>button.innerText.trim()==="Road Crossing")'), 'admin console navigation');
      await evaluate('Array.from(document.querySelectorAll("button")).find(button=>button.innerText.trim()==="Road Crossing").click()');
      await until(async () => (await text(management)).includes('road-crossing-easy-v1'), 'stored Easy ruleset');
    };
    const fillReason = async reason => {
      await evaluate('document.querySelector("#road-approval-reason").focus()');
      await send('Input.insertText', { text: reason });
    };
    await openManagement(approvalTokens[0]);
    assert.match(await text(management), /LOCKED/);
    await fillReason('Local test submission for independent review');
    await until(() => evaluate(`!!${findButton('Submit for independent review')} && !${findButton('Submit for independent review')}.disabled`), 'submit enabled');
    await evaluate(`${findButton('Submit for independent review')}.click()`);
    await until(async () => (await text(management)).includes('PENDING_APPROVAL') && (await text(management)).includes('Awaiting an independent administrator'), 'submitted and blocked from self-approval');
    assert.equal(await evaluate(`!!${findButton('Approve reviewed ruleset')}`), false);
    await openManagement(approvalTokens[1]);
    await until(() => evaluate(`!!${findButton('Approve reviewed ruleset')}`), 'independent approval button');
    await fillReason('Local independent review and approval');
    await until(() => evaluate(`!${findButton('Approve reviewed ruleset')}.disabled`), 'approval enabled');
    await evaluate(`${findButton('Approve reviewed ruleset')}.click()`);
    await until(async () => (await text(management)).includes('The server confirms Pay Mode is available for eligible users.'), 'server confirms authorized activation');
    await evaluate("localStorage.removeItem('7e_user')");
    console.log('PASS admin console submission, independent approval, and server-confirmed Pay Mode activation');
  }
  await setAuthCookie(token);
  await send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  const free = process.env.ROAD_TEST_MODE === 'free';
  await send('Page.navigate', { url: `${origin}/${free ? 'games' : 'road-crossing'}` });
  if (free) {
    await until(() => evaluate(`Array.from(document.querySelectorAll('button')).some(button=>button.innerText.includes('Road Crossing'))`), 'free-play lobby card');
    const card = await evaluate(`Array.from(document.querySelectorAll('button')).find(button=>button.innerText.includes('Road Crossing')).innerText`);
    assert.match(card, /FREE PLAY/i);
    assert.doesNotMatch(card, /₹|RTP/);
    await until(() => authenticatedSocket, 'authenticated lobby session');
    await evaluate(`Array.from(document.querySelectorAll('button')).find(button=>button.innerText.includes('Road Crossing')).click()`);
  }
  try { await until(() => evaluate('document.querySelectorAll(".road-quick-stakes button").length === 4'), 'default Pay Mode panel'); }
  catch (error) {
    console.log('Page diagnostic:', await evaluate(`({path:location.pathname, controls: document.querySelector('.road-controls')?.innerText ?? 'missing'})`));
    throw error;
  }
  await until(async () => (await text('.road-footer')).includes('Live connection'), 'authenticated WebSocket');
  assert.equal(await evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), true, 'mobile layout overflows');
  const payMode = '[data-mode="PAY"]';
  const freeMode = '[data-mode="FREE_PLAY"]';
  assert.equal(await evaluate(`${$(payMode)}.getAttribute('aria-pressed')`), 'true');
  assert.equal(await musicPaused(), true, 'Music must be paused before gameplay');
  if (free) {
    await until(async () => (await text('.road-paused')).includes('Pay Mode locked'), 'locked Pay Mode');
    assert.match(await text('.road-paused'), /Pay Mode locked/);
    assert.ok(await evaluate('document.querySelector(".road-start").disabled && document.querySelector("#road-stake").disabled'));
    await click(freeMode);
    await waitEnabled('.road-start');
    console.log('PASS disabled wagering preview and return to Free Play');
  } else {
    await waitEnabled('.road-start');
    await expectBalance(100000);
    for (const fault of ['clock', 'failure']) {
      stateFaultHandled = false;
      stateFault = fault;
      await send('Fetch.enable', { patterns: [{ urlPattern: '*/api/v1/road-crossing/state?mode=PAY', requestStage: 'Response' }] });
      await evaluate(`document.dispatchEvent(new Event('visibilitychange'))`);
      await until(() => stateFaultHandled, `state ${fault}`);
      await until(async () => await evaluate('!!document.querySelector(".road-start") && !document.querySelector(".road-start").disabled') &&
        !(await text('.road-controls')).includes('Waiting for server confirmation'), `state ${fault} recovery`);
      await send('Fetch.disable');
    }
    console.log('PASS default Pay Mode, consolidated wallet and server confirmation recovery');
    const stake = () => evaluate(`${$('#road-stake')}.valueAsNumber`);
    assert.equal(await evaluate('document.querySelector(".road-difficulty select").value'), 'easy');
    for (const [i, value] of [10, 50, 100, 500].entries()) {
      await click(`.road-quick-stakes button:nth-child(${i + 1})`);
      assert.equal(await stake(), value);
    }
    await click('.road-stake-line button:last-child');
    assert.equal(await stake(), 1000);
    await evaluate(`${$('#road-stake')}.focus(); ${$('#road-stake')}.select()`);
    await send('Input.insertText', { text: '1010' });
    // Above the stake cap but still covered by the ₹1,110 main wallet.
    await until(async () => (await text('#road-stake-hint')).includes('increments'), 'stake limit warning');
    await evaluate(`${$('#road-stake')}.select()`);
    await send('Input.insertText', { text: '1120' });
    await until(async () => (await text('#road-stake-hint')).includes('Insufficient'), 'insufficient balance warning');
    assert.equal(await evaluate(`${$('.road-start')}.disabled`), true);
    await click('.road-stake-line button:first-child');
    assert.equal(await stake(), 10);
    await evaluate(`${$('#road-stake')}.blur()`);
    console.log('PASS Pay Mode selection, quick stakes, limits and insufficient balance');
  }
  const viewport = async (width, height, deviceScaleFactor = 1) => {
    await send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor, mobile: width < 768 });
    await until(() => evaluate(`innerWidth === ${width} && innerHeight === ${height} && devicePixelRatio === ${deviceScaleFactor}`), 'viewport resize');
    await evaluate('new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true))))');
    const layout = await evaluate(`(() => {
      const frame = document.querySelector('.road-frame');
      const controls = document.querySelector('.road-controls');
      const scene = document.querySelector('.road-scene');
      const labels = scene.getContext('2d').getImageData(0, Math.floor(scene.height * .825), scene.width, 1);
      return {
        painted: labels.data.some((value, i) => i % 4 === 3 && value > 0),
        overflow: [frame, controls, ...frame.querySelectorAll('button, .road-topbar, .road-stakes, .road-progress')].some(e => e.scrollWidth > e.clientWidth + 1),
        canvas: scene.width === Math.round(scene.getBoundingClientRect().width * Math.min(devicePixelRatio, 2)),
        actionBottom: frame.querySelector('.road-play').getBoundingClientRect().bottom,
        navTop: document.querySelector('nav.fixed')?.getBoundingClientRect().top || innerHeight,
        header: frame.querySelector('.road-topbar').getBoundingClientRect().height,
        board: scene.getBoundingClientRect().height,
        controls: controls.getBoundingClientRect().height,
      };
    })()`);
    assert.ok(layout.painted, `Lane signs disappeared after resize to ${width}×${height}`);
    assert.equal(layout.overflow, false, `Road Crossing overflows at ${width}×${height}`);
    assert.equal(layout.canvas, true, `Canvas resolution did not follow resize at ${width}×${height}`);
    if (free || height >= 800) {
      assert.ok(layout.actionBottom <= layout.navTop, `Primary action obscured at ${width}×${height} ${JSON.stringify(layout)}`);
    }
  };
  await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: 'reduce' }] });
  for (const [width, height, scale] of [[320, 568], [360, 800, 3], [667, 375], [768, 1024], [844, 390], [1366, 900], [390, 844]]) {
    await viewport(width, height, scale);
  }
  // Check the moving layer without depending on particular sprite positions.
  const sceneMoves = () => evaluate(`(async () => {
    const canvas = document.querySelector('.road-scene');
    const nextFrame = () => new Promise(resolve => requestAnimationFrame(resolve));
    await nextFrame();
    const before = canvas.toDataURL();
    await nextFrame();
    await nextFrame();
    return canvas.toDataURL() !== before;
  })()`);
  assert.equal(await sceneMoves(), false, 'Reduced motion must stop idle animation');
  await evaluate(`document.querySelector('.road-scene').focus({preventScroll:true})`);
  await send('Input.dispatchKeyEvent', { type: 'keyDown', key: 'End', code: 'End' });
  await send('Input.dispatchKeyEvent', { type: 'keyUp', key: 'End', code: 'End' });
  await waitEnabled('.road-scene-hint');
  await click('.road-scene-hint');
  await until(() => evaluate('!document.querySelector(".road-scene-hint")'), 'return camera to player');
  await send('Emulation.setEmulatedMedia', { features: [] });
  await until(sceneMoves, 'traffic animations resume after reduced motion');
  console.log('PASS responsive controls, resized canvas, reduced motion and keyboard camera');
  if (free) {
    const accountCash = () => evaluate(`fetch('/api/account/info',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}).then(r=>r.json()).then(r=>r.data.info.cash)`);
    const cashBefore = await accountCash();
    assert.equal(await evaluate(`!document.querySelector('#road-stake, .road-deposit, .road-quick-stakes')`), true);
    assert.match(await text('.road-topbar'), /FREE PLAY/);
    assert.doesNotMatch(await text('.road-controls'), /₹|cash out|stake amount/i);
    await send('Fetch.enable', { patterns: [{ urlPattern: '*/api/v1/road-crossing/free/rounds/*/play', requestStage: 'Response' }] });
    await (verifyMusic ? trustedClick : click)('.road-start');
    let active = await waitRound(round => round.status === 'ACTIVE');
    await until(() => dropCount === 1, 'free-play lost start response');
    await send('Fetch.disable');
    await waitEnabled('.road-secondary-action');
    await verifyMusicLifecycle();
    await verifyMusicExit();
    assert.equal(active.score, 0);
    assert.equal(await evaluate(`${$(payMode)}.disabled`), true);
    await viewport(320, 568);
    await viewport(844, 390);
    await viewport(390, 844);
    const initialId = active.roundId;
    await send('Page.reload');
    await waitEnabled('.road-secondary-action');
    assert.equal((await state()).activeRound.roundId, initialId);
    await click('.road-secondary-action');
    await waitRound(round => round.roundId === initialId && round.status === 'FINISHED');
    await until(musicPaused, 'music stops after finishing free play');
    await until(() => events.some(event => event.type === 'ROAD_ROUND_CHANGED' && event.data.roundId === initialId && event.data.mode === 'FREE_PLAY'), 'free-play private WebSocket');
    assert.equal(await accountCash(), cashBefore);
    console.log('PASS free-play lobby, no monetary controls, lost Play response, reload, saved score, wallet unchanged');

    let safe = false, collision = false;
    for (let attempt = 0; attempt < 8 && (!safe || !collision); attempt++) {
      const old = (await state()).recentRounds[0]?.roundId;
      await click('.road-start');
      active = await waitRound(round => round.status === 'ACTIVE' && round.roundId !== old);
      while (active.status === 'ACTIVE') {
        const prior = active;
        await sleep(550);
        await click('.road-action-row .road-play');
        active = await waitRound(round => round.roundId === prior.roundId && round.version > prior.version);
        if (active.lastSafeLane > prior.lastSafeLane) {
          safe = true;
          assert.equal(active.score, prior.score + 1);
        }
        if (active.status === 'LOST') { collision = true; assert.equal(active.score, prior.score); }
      }
      assert.equal(await accountCash(), cashBefore);
      await until(async () => (await text('.road-result')).includes('Final score'), 'score result');
      await verifyNoReceiptUi();
      const proof = await evaluate(`fetch('/api/v1/road-crossing/rounds/${active.roundId}/proof').then(r=>r.json()).then(r=>r.data)`);
      assert.equal(proof.mode, 'FREE_PLAY');
      assert.equal(proof.score, active.score);
      assert.equal('stake_minor' in proof, false);
    }
    assert.ok(safe && collision, 'Real server outcomes must include a safe lane and collision');
    await click('[aria-label="Open round history"]');
    await until(async () => (await text('.road-history-list')).includes('Collision'), 'arcade score history');
    assert.doesNotMatch(await text('.road-history-list'), /₹|stake|refund/i);
    await verifyNoReceiptUi();
    await click('.road-dialog-head button');
    assert.equal(await accountCash(), cashBefore);
    console.log('PASS real safe crossing, collision, signed score receipt, score history, wallet untouched');
  } else {
  const starting = (await state()).cashBalanceMinor;
  await expectBalance(starting);
  await send('Fetch.enable', { patterns: [{ urlPattern: '*/api/v1/road-crossing/rounds/*/play', requestStage: 'Response' }] });
  await (verifyMusic ? trustedClick : click)('.road-start');
  let active = await waitRound(round => round.status === 'ACTIVE');
  await until(() => dropCount === 1, 'lost Play response');
  await send('Fetch.disable');
  await waitEnabled('.road-secondary-action');
  await verifyMusicLifecycle();
  await verifyMusicExit();
  assert.equal((await state()).activeRound.version, 1);
  assert.equal(await evaluate(`${$(freeMode)}.disabled`), true);
  await viewport(320, 568);
  await viewport(390, 844);
  const firstId = active.roundId;
  await expectBalance(starting - active.stakeMinor);
  await until(() => events.some(event => event.type === 'ROAD_WALLET_CHANGED' && event.data.roundId === firstId), 'private wallet outbox event');
  await send('Page.reload');
  await waitEnabled('.road-secondary-action');
  assert.equal((await state()).activeRound.roundId, firstId);
  await click('.road-secondary-action');
  await waitRound(round => round.roundId === firstId && round.status === 'REFUNDED');
  await until(musicPaused, 'music stops when the stake is returned');
  await expectBalance(starting);
  await until(async () => (await text('.road-result')).includes('Stake returned'), 'refund remains on screen');
  await verifyNoReceiptUi();
  await click('[aria-label="Open round history"]');
  await until(async () => (await text('.road-history-list')).includes('Returned'), 'paid history after refund');
  await verifyNoReceiptUi();
  await click('.road-dialog-head button');
  await evaluate(`void (window.previousRoadTrack = ${$(musicSelector)})`);
  await click(freeMode);
  await waitEnabled('.road-start');
  assert.equal(await evaluate('window.previousRoadTrack.paused && !window.previousRoadTrack.isConnected'), true);
  await evaluate('delete window.previousRoadTrack');
  assert.equal(await evaluate('!!document.querySelector(".road-arcade-summary") && !document.querySelector("#road-stake")'), true);
  await click(payMode);
  await waitEnabled('.road-start');
  await expectBalance(starting);
  console.log('PASS stake hold, reload recovery, refund, wallet, private WebSocket event and mobile layout');

  await click('.road-start');
  const remote = await waitRound(round => round.status === 'ACTIVE' && round.roundId !== firstId);
  await expectBalance(starting - remote.stakeMinor);
  const returnedElsewhere = await fetch(`${origin}/api/v1/road-crossing/rounds/${remote.roundId}/return`, {
    method: 'POST', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID() },
    body: JSON.stringify({ expected_version: remote.version }),
  }).then(response => response.json());
  assert.equal(returnedElsewhere.data.status, 'REFUNDED');
  await until(() => events.some(event => event.type === 'ROAD_ROUND_CHANGED' && event.data.roundId === remote.roundId && event.data.status === 'REFUNDED'), 'remote round WebSocket event');
  await until(async () => (await text('.road-result')).includes('Stake returned'), 'remote settlement displayed');
  await expectBalance(starting);
  console.log('PASS second client settlement synchronized through real WebSocket');

  let won = false;
  let lost = false;
  let responseRecovery = false;
  // Outcomes are produced by the real server RNG. No override or fixture draw is used.
  for (let attempt = 0; attempt < 12 && (!won || !lost); attempt++) {
    const before = (await state()).cashBalanceMinor;
    const old = (await state()).recentRounds[0]?.roundId;
    await click('.road-start');
    active = await waitRound(round => round.status === 'ACTIVE' && round.roundId !== old);
    const stake = active.stakeMinor;
    await expectBalance(before - stake);
    while (active.status === 'ACTIVE') {
      const version = active.version;
      if (!responseRecovery) {
        dropped = false;
        await send('Fetch.enable', { patterns: [{ urlPattern: '*/api/v1/road-crossing/rounds/*/advance', requestStage: 'Response' }] });
      }
      await click('.road-action-row .road-play');
      active = await waitRound(round => round.roundId === active.roundId && round.version > version);
      if (!responseRecovery) {
        await until(() => dropped, 'lost response');
        await send('Fetch.disable');
        await until(async () => !(await text('.road-controls')).includes('Previous action awaiting confirmation'), 'recover committed advance');
        assert.equal((await state()).recentRounds[0].version, version + 1);
        responseRecovery = true;
        console.log('PASS committed advance response loss recovery without duplicate crossing');
      }
      if (active.status === 'ACTIVE' && !won) {
        const version = active.version;
        await click('.road-cashout');
        active = await waitRound(round => round.roundId === active.roundId && round.version > version);
      }
      if (active.status !== 'ACTIVE') {
        const expected = before + active.netMinor;
        await expectBalance(expected);
        await until(async () => (await text('.road-result')).includes('Net'), 'terminal result');
        await verifyNoReceiptUi();
        const proof = await evaluate(`fetch('/api/v1/road-crossing/rounds/${active.roundId}/proof').then(r=>r.json()).then(r=>r.data)`);
        assert.equal(proof.round_id, active.roundId);
        await until(musicPaused, 'music stops at paid round settlement');
        if (active.status === 'LOST') { lost = true; assert.equal(active.netMinor, -stake); console.log('PASS collision loss, wallet and receipt'); }
        if (active.status === 'CASHED_OUT' || active.status === 'FINISHED') { won = true; assert.ok(active.netMinor > 0); console.log('PASS win, wallet and receipt'); }
      }
    }
  }
  assert.ok(won && lost && responseRecovery, 'Both real outcomes and recovery must be observed');
  await click('[aria-label="Open round history"]');
  await until(async () => (await text('.road-history-list')).includes('Collision') && (await text('.road-history-list')).includes('Collected'), 'history');
  await verifyNoReceiptUi();
  await click('.road-dialog-head button');
  await send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  assert.equal(await evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), true, 'desktop layout overflows');
  console.log('PASS paginated API history and desktop layout');
  }
} finally {
  socket?.close();
  chrome.kill();
  await sleep(1000);
  await rm(profile, { recursive: true, force: true, maxRetries: 3, retryDelay: 300 }).catch(() => undefined);
}
