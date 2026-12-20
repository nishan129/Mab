import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeft, AudioLines, CheckCircle2, CircleHelp, Clock3, History, Volume2, VolumeX, Wallet } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { wsService } from '../services/websocketService';
import { commandKey, completeCommand } from '../services/commandIdempotency';
import { RoadConfig, RoadSnapshot, RoadState, roadCrossingService } from '../services/roadCrossingService';
import './RoadCrossingPage.css';

const observedEasy = [10100,10300,10600,11000,11500,11900,12400,13000,13500,14200,14800,15600,16500,17500,18500,19800,21200,22800,24700,27000,29600,32800,37000,41100,46400,53900,65000,83600,120800,232400];
const money = (minor: number | null | undefined) => `₹${((minor ?? 0) / 100).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const multiplier = (bps: number | null | undefined) => bps == null ? '—' : `${(bps / 10000).toFixed(2)}×`;
const terminal = (status?: RoadSnapshot['status']) => Boolean(status && ['LOST', 'FINISHED', 'CASHED_OUT', 'REFUNDED', 'EXPIRED'].includes(status));

const RoadScene: React.FC<{ multipliers: number[]; round: RoadSnapshot | null; hopNonce: number }> = ({ multipliers, round, hopNonce }) => {
  const canvas = useRef<HTMLCanvasElement>(null);
  const camera = useRef(0);
  const dragging = useRef(false);
  const lastX = useRef(0);
  const maxCamera = useRef(0);
  const previousLane = useRef(round?.lastSafeLane ?? 0);
  const hopTime = useRef(0);

  useEffect(() => {
    if (hopNonce > 0) hopTime.current = performance.now();
  }, [hopNonce]);

  useEffect(() => {
    const element = canvas.current;
    const ctx = element?.getContext('2d');
    if (!element || !ctx) return;
    let frame = 0;
    let width = 900;
    let height = 420;
    let last = 0;
    const laneWidth = 158;
    const start = 98;
    const pixelRatio = Math.min(window.devicePixelRatio || 1, 1.6);
    const resize = () => {
      const rect = element.getBoundingClientRect();
      width = Math.max(280, rect.width);
      height = Math.max(280, rect.height);
      element.width = Math.round(width * pixelRatio);
      element.height = Math.round(height * pixelRatio);
      ctx.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
      maxCamera.current = Math.max(0, start + multipliers.length * laneWidth - width + 70);
      camera.current = Math.min(camera.current, maxCamera.current);
    };
    const observer = new ResizeObserver(resize);
    observer.observe(element);
    resize();

    const roundRect = (x: number, y: number, w: number, h: number, r: number, fill: string, stroke?: string) => {
      ctx.beginPath();
      ctx.roundRect(x, y, w, h, r);
      ctx.fillStyle = fill;
      ctx.fill();
      if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = 2; ctx.stroke(); }
    };
    const drawCar = (x: number, y: number, color: string, phase: number) => {
      ctx.save();
      ctx.translate(x, y);
      ctx.rotate(Math.PI / 2 + Math.sin(phase) * 0.025);
      roundRect(-24, -39, 48, 78, 12, '#22272b', '#101214');
      roundRect(-19, -33, 38, 22, 7, color, '#ffdf70');
      roundRect(-15, -6, 30, 23, 5, '#84c9d4', '#193137');
      roundRect(-19, 21, 38, 14, 5, color, '#ffdf70');
      ctx.fillStyle = '#fffae5';
      ctx.fillRect(-17, -35, 7, 3); ctx.fillRect(10, -35, 7, 3);
      ctx.fillStyle = '#141719';
      ctx.fillRect(-28, -24, 6, 15); ctx.fillRect(22, -24, 6, 15);
      ctx.restore();
    };
    const drawChicken = (x: number, y: number, now: number) => {
      const elapsed = now - hopTime.current;
      const hop = elapsed < 360 ? Math.sin((elapsed / 360) * Math.PI) * 27 : 0;
      const bob = Math.sin(now / 420) * 2;
      ctx.save(); ctx.translate(x, y - hop + bob);
      ctx.fillStyle = '#ffd94e'; ctx.fillRect(-8, 19, 5, 13); ctx.fillRect(7, 19, 5, 13);
      ctx.beginPath(); ctx.ellipse(0, 4, 25, 23, 0, 0, Math.PI * 2); ctx.fillStyle = '#f8fbf4'; ctx.fill();
      ctx.beginPath(); ctx.arc(-11, -7, 10, 0, Math.PI * 2); ctx.arc(3, -12, 11, 0, Math.PI * 2); ctx.arc(14, -6, 9, 0, Math.PI * 2); ctx.fillStyle = '#ffffff'; ctx.fill();
      ctx.fillStyle = '#e7353f'; ctx.beginPath(); ctx.arc(-7, -24, 6, Math.PI, 0); ctx.arc(2, -26, 7, Math.PI, 0); ctx.arc(11, -23, 5, Math.PI, 0); ctx.fill();
      ctx.beginPath(); ctx.ellipse(6, 0, 8, 6, 0, 0, Math.PI * 2); ctx.fillStyle = '#f5a81d'; ctx.fill();
      ctx.beginPath(); ctx.arc(-9, -7, 4, 0, Math.PI * 2); ctx.arc(8, -8, 4, 0, Math.PI * 2); ctx.fillStyle = '#dfb84b'; ctx.fill();
      ctx.beginPath(); ctx.arc(-9, -7, 2, 0, Math.PI * 2); ctx.arc(8, -8, 2, 0, Math.PI * 2); ctx.fillStyle = '#172024'; ctx.fill();
      ctx.restore();
    };

    const draw = (now: number) => {
      frame = requestAnimationFrame(draw);
      if (now - last < 32) return;
      last = now;
      const lane = round?.status === 'ACTIVE' ? round.lastSafeLane : 0;
      if (!dragging.current && round?.status === 'ACTIVE' && lane !== previousLane.current) {
        const target = Math.max(0, Math.min(maxCamera.current, start + lane * laneWidth - width * 0.38));
        camera.current += (target - camera.current) * 0.18;
      }
      previousLane.current = lane;

      ctx.clearRect(0, 0, width, height);
      ctx.fillStyle = '#6a9c36'; ctx.fillRect(0, 0, width, height);
      ctx.fillStyle = '#80b844';
      for (let i = 0; i < 16; i++) {
        const x = ((i * 123 - camera.current * 0.22) % (width + 140) + width + 140) % (width + 140) - 70;
        ctx.beginPath(); ctx.arc(x, 35 + (i % 3) * 108, 22 + (i % 4) * 5, 0, Math.PI * 2); ctx.fill();
      }
      ctx.fillStyle = '#c5c2b5'; ctx.fillRect(0, 0, width, 18); ctx.fillRect(0, height - 18, width, 18);
      ctx.fillStyle = '#777573'; ctx.fillRect(0, 18, width, height - 36);
      ctx.fillStyle = '#eee9d8';
      for (let i = 0; i <= multipliers.length; i++) {
        const x = start + i * laneWidth - camera.current;
        if (x < -8 || x > width + 8) continue;
        ctx.fillRect(x - 2, 28, 4, height - 56);
        for (let y = 30; y < height - 30; y += 34) {
          ctx.clearRect(x - 2, y, 4, 14);
          ctx.fillRect(x - 2, y + 14, 4, 20);
        }
      }
      for (let index = 0; index < multipliers.length; index++) {
        const x = start + index * laneWidth + laneWidth / 2 - camera.current;
        if (x < -50 || x > width + 50) continue;
        ctx.beginPath(); ctx.arc(x, height * 0.54, 39, 0, Math.PI * 2);
        ctx.fillStyle = '#696862'; ctx.fill(); ctx.strokeStyle = '#4b4a48'; ctx.lineWidth = 4; ctx.stroke();
        ctx.beginPath(); ctx.arc(x, height * 0.54, 31, 0, Math.PI * 2); ctx.strokeStyle = '#8e8b83'; ctx.lineWidth = 2; ctx.stroke();
        ctx.fillStyle = '#f5f0e4'; ctx.font = 'bold 17px system-ui'; ctx.textAlign = 'center';
        ctx.fillText(multiplier(multipliers[index]), x, height * 0.54 + 6);
        const phase = now / 1100 + index * 1.6;
        const carY = 38 + ((now / 15 + index * 127) % Math.max(80, height - 60));
        if (index % 3 !== 1 || index === 1) drawCar(x + Math.sin(phase) * 7, carY, ['#f6a723','#3984b5','#d9454e','#45a35d'][index % 4], phase);
      }
      const chickenLane = Math.max(0, lane);
      drawChicken(start + chickenLane * laneWidth - camera.current, height * 0.77, now);
      if (camera.current > 0) {
        const target = start + multipliers.length * laneWidth - camera.current;
        if (target > -40 && target < width + 40) {
          ctx.fillStyle = '#f4c845'; ctx.fillRect(target - 9, 28, 5, height - 56); ctx.fillRect(target + 5, 28, 5, height - 56);
          ctx.fillStyle = '#303035'; ctx.font = 'bold 16px system-ui'; ctx.fillText('FINISH', target, height * 0.4);
        }
      }
    };
    frame = requestAnimationFrame(draw);
    return () => { cancelAnimationFrame(frame); observer.disconnect(); };
  }, [multipliers, round?.status, round?.lastSafeLane, hopNonce]);

  const onPointerDown = (event: React.PointerEvent<HTMLCanvasElement>) => {
    dragging.current = true; lastX.current = event.clientX; event.currentTarget.setPointerCapture(event.pointerId);
  };
  const onPointerMove = (event: React.PointerEvent<HTMLCanvasElement>) => {
    if (!dragging.current) return;
    camera.current = Math.max(0, Math.min(maxCamera.current, camera.current - (event.clientX - lastX.current)));
    lastX.current = event.clientX;
  };
  const onPointerUp = () => { dragging.current = false; };

  return <div className="road-scene-wrap">
    <canvas ref={canvas} className="road-scene" aria-hidden="true" onPointerDown={onPointerDown}
      onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={onPointerUp} />
    <span className="sr-only">A chicken is at lane {round?.lastSafeLane ?? 0}. The road shows {multipliers.length} multiplier lanes. Traffic is decorative. The server determines every result.</span>
    <span className="road-scene-hint">Drag to look along the road</span>
  </div>;
};

export const RoadCrossingPage: React.FC = () => {
  const { refreshAccount } = useAuth();
  const [config, setConfig] = useState<RoadConfig | null>(null);
  const [state, setState] = useState<RoadState | null>(null);
  const [round, setRound] = useState<RoadSnapshot | null>(null);
  const [stake, setStake] = useState(1000);
  const [difficulty, setDifficulty] = useState('easy');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [drawer, setDrawer] = useState<'help' | 'history' | 'proof' | null>(null);
  const [proof, setProof] = useState<Record<string, unknown> | null>(null);
  const [wins, setWins] = useState<Array<{ id: string; username: string; amount: number; settledAt: string }>>([]);
  const [muted, setMuted] = useState(true);
  const [now, setNow] = useState(Date.now());
  const [hopNonce, setHopNonce] = useState(0);
  const serverOffset = useRef(0);
  const roundRef = useRef<RoadSnapshot | null>(null);
  const busyRef = useRef(false);
  roundRef.current = round;

  const safeSync = useCallback(async () => {
    const next = await roadCrossingService.state();
    serverOffset.current = Date.parse(next.serverTime) - Date.now();
    setState(next);
    setRound(next.activeRound);
  }, []);

  useEffect(() => {
    let alive = true;
    void Promise.all([roadCrossingService.config(), roadCrossingService.state()]).then(([game, current]) => {
      if (!alive) return;
      setConfig(game); setState(current); setRound(current.activeRound);
      serverOffset.current = Date.parse(current.serverTime) - Date.now();
      const draft = game.ruleset;
      if (draft?.quick_stakes_minor?.length) setStake(draft.quick_stakes_minor[0]);
    }).catch((reason: unknown) => {
      if (alive) setError(reason instanceof Error ? reason.message : 'Road Crossing could not load.');
    }).finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    let alive = true;
    const load = () => void roadCrossingService.liveWins().then((data) => {
      if (alive) setWins(data.wins || []);
    }).catch(() => undefined);
    load();
    const timer = window.setInterval(load, 15000);
    return () => { alive = false; window.clearInterval(timer); };
  }, []);

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 250);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    if (!round || !['ACTIVE', 'COMMITTED'].includes(round.status)) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState !== 'visible') return;
      void roadCrossingService.round(round.roundId).then((latest) => {
        if (latest.version >= (roundRef.current?.version ?? -1)) setRound(latest);
      }).catch(() => undefined);
    }, 5000);
    return () => window.clearInterval(timer);
  }, [round?.roundId, round?.status]);

  useEffect(() => {
    const unsubscribe = wsService.subscribe((event: any) => {
      const type = event?.type;
      const data = event?.data;
      const current = roundRef.current;
      if (type === 'ROAD_ROUND_CHANGED' && current && data?.roundId === current.roundId && data.version >= current.version) {
        setRound(data as RoadSnapshot);
      }
      if (type === 'ROAD_WALLET_CHANGED') {
        void refreshAccount();
        void safeSync().catch(() => undefined);
      }
    });
    const resync = () => { void safeSync().catch(() => undefined); };
    window.addEventListener('realtime-resync', resync);
    return () => { unsubscribe(); window.removeEventListener('realtime-resync', resync); };
  }, [refreshAccount, safeSync]);

  const terms = config?.ruleset;
  const multipliers = terms?.multipliers_bps?.length === 30 ? terms.multipliers_bps : observedEasy;
  const quickStakes = terms?.quick_stakes_minor || [1000, 5000, 10000, 50000];
  const balance = round?.availableCashMinor ?? state?.cashBalanceMinor ?? 0;
  const minimum = terms?.minimum_stake_minor ?? 1000;
  const maximum = Math.max(0, Math.floor(Math.min(terms?.maximum_stake_minor ?? 100000, balance) / (terms?.stake_increment_minor ?? 1000)) * (terms?.stake_increment_minor ?? 1000));
  const active = round?.status === 'ACTIVE';
  const final = terminal(round?.status);
  const currentOffer = round?.cashoutMinor ?? 0;
  const secondsLeft = round?.expiresAt ? Math.max(0, Math.ceil((Date.parse(round.expiresAt) - (now + serverOffset.current)) / 1000)) : null;
  const available = config?.wageringEnabled === true && state?.wageringEnabled === true;
  const canStart = available && !busy && !active && !['COMMITTED', 'REVIEW_REQUIRED'].includes(round?.status || '') && stake >= minimum && stake <= maximum;

  const playCue = (outcome: 'safe' | 'loss' | 'win') => {
    if (muted) return;
    try {
      const Audio = window.AudioContext;
      if (!Audio) return;
      const context = new Audio();
      const tones = outcome === 'safe' ? [480, 660] : outcome === 'loss' ? [190] : [580, 740, 880];
      tones.forEach((frequency, index) => {
        const oscillator = context.createOscillator();
        const gain = context.createGain();
        oscillator.type = 'sine'; oscillator.frequency.value = frequency;
        gain.gain.setValueAtTime(0.0001, context.currentTime + index * 0.09);
        gain.gain.exponentialRampToValueAtTime(0.055, context.currentTime + index * 0.09 + 0.025);
        gain.gain.exponentialRampToValueAtTime(0.0001, context.currentTime + index * 0.09 + 0.12);
        oscillator.connect(gain); gain.connect(context.destination);
        oscillator.start(context.currentTime + index * 0.09); oscillator.stop(context.currentTime + index * 0.09 + 0.13);
      });
      window.setTimeout(() => { void context.close(); }, 650);
    } catch { /* Audio is an optional presentation cue. */ }
  };

  const run = async (name: string, payload: unknown, operation: (key: string) => Promise<RoadSnapshot>) => {
    if (busyRef.current) return;
    busyRef.current = true; setBusy(true); setError(''); setMessage('');
    const key = commandKey(`road:${name}`, payload);
    try {
      const result = await operation(key);
      completeCommand(`road:${name}`, payload);
      setRound(result);
      if (result.availableCashMinor != null) {
        setState((previous) => previous ? { ...previous, cashBalanceMinor: result.availableCashMinor ?? previous.cashBalanceMinor, activeRound: result } : previous);
      }
      if (result.lastSafeLane > (roundRef.current?.lastSafeLane ?? 0)) setHopNonce((value) => value + 1);
      if (result.status === 'LOST') playCue('loss');
      else if (terminal(result.status) && result.status !== 'REFUNDED' && result.status !== 'EXPIRED') playCue('win');
      else if (result.lastSafeLane > (roundRef.current?.lastSafeLane ?? 0)) playCue('safe');
      if (terminal(result.status)) {
        void refreshAccount();
        void safeSync().catch(() => undefined);
        setMessage(result.status === 'LOST' ? 'The crossing ended. Your settled result is shown below.' : 'Your round is settled.');
      } else if (result.status === 'ACTIVE' && result.lastSafeLane > 0) {
        setMessage(`Safe crossing ${result.lastSafeLane} of ${multipliers.length}.`);
      }
      return result;
    } catch (reason) {
      const text = reason instanceof Error ? reason.message : 'The command could not be confirmed.';
      setError(text);
      try {
        const latest = await roadCrossingService.state();
        setState(latest); setRound(latest.activeRound);
      } catch { setMessage('Connection interrupted. Check the round before trying again.'); }
      return null;
    } finally { busyRef.current = false; setBusy(false); }
  };

  const start = () => {
    if (!terms || !canStart) return;
    void (async () => {
      setBusy(true); busyRef.current = true; setError(''); setMessage('');
      const commitmentPayload = { difficulty };
      const key = commandKey('road:commitment', commitmentPayload);
      try {
        const commitment = await roadCrossingService.commitment(difficulty, key);
        completeCommand('road:commitment', commitmentPayload);
        const body = { expected_version: commitment.version, rules_hash: commitment.rulesHash,
          stake_minor: stake, client_seed: crypto.randomUUID().replaceAll('-', '') };
        const playPayload = { round_id: commitment.roundId, ...body };
        const playKey = commandKey('road:play', playPayload);
        const started = await roadCrossingService.play(commitment.roundId, body, playKey);
        completeCommand('road:play', playPayload);
        setRound(started);
        setState((previous) => previous ? { ...previous, cashBalanceMinor: started.availableCashMinor ?? previous.cashBalanceMinor, activeRound: started } : previous);
        void refreshAccount();
      } catch (reason) {
        setError(reason instanceof Error ? reason.message : 'Play could not be confirmed.');
        try { await safeSync(); } catch { setMessage('Connection interrupted. Check the round before trying again.'); }
      } finally { busyRef.current = false; setBusy(false); }
    })();
  };

  const doAdvance = () => round && void run('advance', { round_id: round.roundId, expected_version: round.version }, (key) => roadCrossingService.advance(round.roundId, round.version, key));
  const doCashout = () => round && void run('cashout', { round_id: round.roundId, expected_version: round.version }, (key) => roadCrossingService.cashout(round.roundId, round.version, key));
  const doReturn = () => round && void run('return', { round_id: round.roundId, expected_version: round.version }, (key) => roadCrossingService.returnStake(round.roundId, round.version, key));
  const statusText = useMemo(() => {
    if (!round) return available ? 'Ready to cross' : 'Wagering paused';
    if (round.status === 'ACTIVE') return `Lane ${round.lastSafeLane} · Round active`;
    if (round.status === 'COMMITTED') return 'Ready to start';
    if (round.status === 'REVIEW_REQUIRED') return 'Round under review';
    if (round.status === 'LOST') return 'Crossing ended';
    if (round.status === 'FINISHED') return 'Finish reached';
    if (round.status === 'CASHED_OUT') return round.reason === 'TIMEOUT' ? 'Automatically collected' : 'Collected';
    if (round.status === 'REFUNDED') return 'Stake returned';
    return 'Round complete';
  }, [available, round]);

  const openProof = async () => {
    if (!round) return;
    try { setProof(await roadCrossingService.proof(round.roundId)); setDrawer('proof'); }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Receipt could not load.'); }
  };

  const doRefresh = async () => {
    setError(''); setMessage('');
    try { await safeSync(); setMessage('Round state refreshed from the server.'); }
    catch { setError('Could not refresh the round.'); }
  };

  return <div className="road-page">
    <div className="road-frame">
      <header className="road-topbar">
        <div className="road-top-actions"><Link to="/games" aria-label="Back to games"><ArrowLeft size={18} /></Link>
          <button type="button" onClick={() => void doRefresh()} aria-label="Refresh round state"><span className="road-refresh">↻</span></button></div>
        <Link className="road-brand" to="/games"><span>R</span> ROAD CROSSING</Link>
        <div className="road-header-tools"><span className="road-balance"><Wallet size={15} /> {money(balance)}</span>
          <Link to="/deposit" className="road-deposit">Deposit</Link></div>
      </header>

      <div className="road-subbar"><div><span className={`road-live-dot ${available ? 'is-ready' : ''}`} />{available ? 'ROUND READY' : 'WAGERING PAUSED'}</div>
        <div className="road-social"><strong>Live wins</strong>{wins.length ? <span>{wins[0].username} <b>+{money(Math.round(wins[0].amount * 100))}</b></span> : <span>Recent settled results</span>}</div>
        <button type="button" className="road-icon-button" onClick={() => setDrawer('history')} aria-label="Open round history"><History size={18} /></button>
        <button type="button" className="road-icon-button" onClick={() => setMuted((value) => !value)} aria-label={muted ? 'Enable game sounds' : 'Mute game sounds'}>{muted ? <VolumeX size={18} /> : <Volume2 size={18} />}</button>
        <button type="button" className="road-icon-button" onClick={() => setDrawer('help')} aria-label="Game help"><CircleHelp size={18} /></button>
      </div>

      <main className="road-main">
        <section className="road-stage" aria-label="Road Crossing game board">
          <RoadScene multipliers={multipliers} round={round} hopNonce={hopNonce} />
          <div className="road-stage-caption"><span>SERVER RESOLVED</span><b>{statusText}</b></div>
          {loading && <div className="road-stage-loading">Loading game state…</div>}
        </section>

        <section className="road-controls" aria-label="Game controls">
          {error && <div className="road-alert" role="alert">{error}<button type="button" onClick={() => setError('')}>Dismiss</button></div>}
          {message && <div className="road-message" role="status">{message}</div>}
          {!available && <div className="road-paused"><span className="road-pause-mark">!</span><div><b>Paid play is currently paused</b><small>{config?.availabilityReason || state?.availabilityReason || 'An approved ruleset and launch flag are required.'}</small></div></div>}

          {active ? <div className="road-active-summary">
            <div><small>HELD STAKE</small><strong>{money(round?.stakeMinor)}</strong></div>
            <div><small>LAST SAFE LANE</small><strong>{round?.lastSafeLane} / {multipliers.length}</strong></div>
            <div><small>GROSS CASH OUT</small><strong>{money(currentOffer)}</strong></div>
            <div className="road-countdown"><Clock3 size={14} /> {secondsLeft ?? 0}s</div>
          </div> : <div className="road-stake-line">
            <button type="button" onClick={() => setStake(minimum)} disabled={busy || !terms}>MIN</button>
            <label className="sr-only" htmlFor="road-stake">Stake in rupees</label>
            <div><span>₹</span><input id="road-stake" inputMode="numeric" type="number" min={minimum / 100} max={maximum / 100}
              step={(terms?.stake_increment_minor ?? 1000) / 100} value={stake / 100} disabled={busy || active}
              onChange={(event) => setStake(Math.max(0, Math.floor(Number(event.target.value || 0) * 100)))} /></div>
            <button type="button" onClick={() => setStake(maximum)} disabled={busy || !terms}>MAX</button>
          </div>}

          {!active && <div className="road-quick-stakes">
            {quickStakes.map((value) => <button type="button" key={value} className={stake === value ? 'is-selected' : ''}
              disabled={busy || !terms} onClick={() => setStake(value)}>{money(value)}</button>)}
          </div>}

          {!active && <label className="road-difficulty">Difficulty
            <select value={difficulty} disabled={busy || active} onChange={(event) => setDifficulty(event.target.value)}>
              <option value="easy">Easy · 30 lanes</option>
            </select>
          </label>}

          {active ? <div className="road-action-row">
            {round?.lastSafeLane === 0 ? <button type="button" className="road-secondary-action" disabled={busy} onClick={doReturn}>Return {money(round.stakeMinor)}</button> :
              <button type="button" className="road-cashout" disabled={busy} onClick={doCashout}>Cash out {money(currentOffer)}</button>}
            <button type="button" className="road-play" disabled={busy || secondsLeft === 0} onClick={doAdvance}>{busy ? 'Checking…' : `Cross lane ${round.lastSafeLane + 1}`}</button>
          </div> : <button type="button" className="road-play road-start" disabled={!canStart} onClick={start}>
            {loading ? 'Loading…' : busy ? 'Starting…' : available ? 'Play' : 'Unavailable'}
          </button>}

          {round?.status === 'REVIEW_REQUIRED' && <div className="road-review-note">This round is preserved for review. No further wagers are accepted on it.</div>}
          {final && <div className={`road-result ${round?.status === 'LOST' ? 'is-loss' : 'is-win'}`}>
            <CheckCircle2 size={18} /><div><b>{statusText}</b><small>Stake {money(round?.stakeMinor)} · Returned {money((round?.grossPaidMinor ?? 0) + (round?.refundMinor ?? 0))} · Net {money(round?.netMinor)}</small></div>
            <button type="button" onClick={() => void openProof()}>Fairness receipt</button>
          </div>}

          <p className="road-fairness-note"><AudioLines size={14} /> Traffic is decorative. Each lane is decided by the server.</p>
        </section>
      </main>
      <footer className="road-footer"><span><span className="road-footer-dot" /> {available ? 'Ready' : 'Board preview'}</span>
        <span>{terms?.target_rtp_bps ? `Draft target RTP ${(terms.target_rtp_bps / 100).toFixed(2)}%` : 'Check the rules before playing'}</span></footer>
    </div>

    {drawer && <div className="road-overlay" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setDrawer(null); }}>
      <section className="road-dialog" role="dialog" aria-modal="true" aria-labelledby="road-dialog-title">
        <div className="road-dialog-head"><h2 id="road-dialog-title">{drawer === 'help' ? 'How Road Crossing works' : drawer === 'history' ? 'Round history' : 'Fairness receipt'}</h2>
          <button type="button" onClick={() => setDrawer(null)} aria-label="Close">×</button></div>
        {drawer === 'help' && <div className="road-help-copy">
          <p>Choose a stake and select Play. The server reserves the stake from your Main Wallet before the round begins.</p>
          <p>Cross one lane at a time. On a safe crossing, choose whether to collect the displayed gross return or risk another lane. A collision ends the round and loses the held stake. Reaching the finish collects the final displayed return.</p>
          <p>Lane labels show the gross return including the original stake. Amounts are rounded down to one paise. The traffic animation does not change the outcome.</p>
          <p>At lane zero, you can return the unplayed stake. After a safe crossing, cash out or continue. An idle round is automatically returned before the first crossing, or cashed out at the last safe offer.</p>
          <p>Only a separately approved ruleset and server launch flag can enable paid play. Read the current limits and return target before wagering.</p>
          {terms && <dl><div><dt>Stake range</dt><dd>{money(terms.minimum_stake_minor)} – {money(terms.maximum_stake_minor)}</dd></div>
            <div><dt>Ruleset</dt><dd>{terms.id} · {terms.approvalStatus}</dd></div><div><dt>Target RTP</dt><dd>{((terms.target_rtp_bps || 0) / 100).toFixed(2)}%</dd></div></dl>}
        </div>}
        {drawer === 'history' && <div className="road-history-list">{(state?.recentRounds || []).length ? state?.recentRounds.map((item) => <div key={item.roundId} className="road-history-item">
          <div><b>{item.status === 'CASHED_OUT' ? 'Collected' : item.status === 'FINISHED' ? 'Finish' : item.status === 'LOST' ? 'Collision' : item.status === 'REFUNDED' ? 'Returned' : item.status}</b>
            <small>{item.difficulty} · lane {item.lastSafeLane} · {item.settledAt ? new Date(item.settledAt).toLocaleString() : 'Pending'}</small></div>
          <strong>{item.netMinor == null ? '—' : `${item.netMinor > 0 ? '+' : ''}${money(item.netMinor)}`}</strong>
        </div>) : <p className="road-empty-history">Settled rounds will appear here.</p>}</div>}
        {drawer === 'proof' && <div className="road-proof-copy"><p>Signed server receipt for round {round?.roundId}</p>
          <pre>{JSON.stringify(proof, null, 2)}</pre></div>}
      </section>
    </div>}
  </div>;
};
