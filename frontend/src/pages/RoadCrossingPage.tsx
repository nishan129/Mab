import React, { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeft, AudioLines, CheckCircle2, CircleHelp, Clock3, History, Volume2, VolumeX, Wallet } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { roadCrossingService } from '../services/roadCrossingService';
import type { RoadHistory, RoadSnapshot } from '../services/roadCrossingService';
import { useRoadCrossing } from './useRoadCrossing';
import './RoadCrossingPage.css';

const emptyBoard: number[] = [];
const money = (minor: number | null | undefined) => `₹${((minor ?? 0) / 100).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const multiplier = (bps: number | null | undefined) => bps == null ? '—' : `${(bps / 10000).toFixed(2)}×`;
const terminal = (status?: RoadSnapshot['status']) => Boolean(status && ['LOST', 'FINISHED', 'CASHED_OUT', 'REFUNDED'].includes(status));

const RoadScene: React.FC<{ multipliers: number[]; round: RoadSnapshot | null; animate: boolean; freePlay?: boolean }> = ({ multipliers, round, animate, freePlay }) => {
  const canvas = useRef<HTMLCanvasElement>(null);
  const camera = useRef(0);
  const dragging = useRef(false);
  const lastX = useRef(0);
  const maxCamera = useRef(0);
  const position = useRef<number | null>(null);
  const follow = useRef(true);
  const reduced = useRef(false);

  useEffect(() => {
    const element = canvas.current;
    const ctx = element?.getContext('2d');
    if (!element || !ctx) return;
    let frame = 0;
    let width = 900;
    let height = 420;
    let last = 0;
    let started = 0;
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    reduced.current = motion.matches;
    const updateMotion = () => { reduced.current = motion.matches; };
    motion.addEventListener("change", updateMotion);
    const laneWidth = 158;
    const start = 98;
    const lane = round?.status === 'LOST' ? round.attemptedLane ?? round.lastSafeLane : round?.lastSafeLane ?? 0;
    const targetX = lane > 0 ? start + (lane - .5) * laneWidth : start / 2;
    const fromX = animate && position.current != null ? position.current : targetX;
    position.current = fromX;
    follow.current = true;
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
      ctx.rotate(Math.sin(phase) * 0.025);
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
    const drawChicken = (x: number, y: number, now: number, progress: number) => {
      const hop = reduced.current ? 0 : Math.sin(progress * Math.PI) * 27;
      const bob = reduced.current ? 0 : Math.sin(now / 420) * 2;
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
      if (document.visibilityState !== 'visible' || now - last < 16) return;
      const delta = last ? Math.min(64, now - last) : 16;
      last = now;
      if (!started) started = now;
      const progress = reduced.current || fromX === targetX ? 1 : Math.min(1, (now - started) / 320);
      const eased = 1 - (1 - progress) ** 2;
      position.current = fromX + (targetX - fromX) * eased;
      if (!dragging.current && follow.current) {
        const target = Math.max(0, Math.min(maxCamera.current, targetX - width * .38));
        camera.current = reduced.current || !animate ? target : camera.current + (target - camera.current) * Math.min(1, delta / 100);
      }
      const clock = reduced.current ? 0 : now;

      ctx.clearRect(0, 0, width, height);
      ctx.fillStyle = '#6a9c36'; ctx.fillRect(0, 0, width, height);
      ctx.fillStyle = '#80b844';
      for (let i = 0; i < 16; i++) {
        const x = ((i * 123 - camera.current * 0.22) % (width + 140) + width + 140) % (width + 140) - 70;
        ctx.beginPath(); ctx.arc(x, 35 + (i % 3) * 108, 22 + (i % 4) * 5, 0, Math.PI * 2); ctx.fill();
      }
      ctx.fillStyle = '#c5c2b5'; ctx.fillRect(0, 0, width, 18); ctx.fillRect(0, height - 18, width, 18);
      ctx.fillStyle = '#777573'; ctx.fillRect(0, 18, width, height - 36);
      ctx.fillStyle = '#9fc060'; ctx.fillRect(-camera.current, 18, start, height - 36);
      ctx.fillRect(start + multipliers.length * laneWidth - camera.current, 18, 100, height - 36);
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
        ctx.fillStyle = round?.status === 'LOST' && round.attemptedLane === index + 1 ? '#983d3d' : index < (round?.lastSafeLane ?? 0) ? '#527749' : '#696862'; ctx.fill(); ctx.strokeStyle = '#4b4a48'; ctx.lineWidth = 4; ctx.stroke();
        ctx.beginPath(); ctx.arc(x, height * 0.54, 31, 0, Math.PI * 2); ctx.strokeStyle = '#8e8b83'; ctx.lineWidth = 2; ctx.stroke();
        ctx.fillStyle = '#f5f0e4'; ctx.font = 'bold 17px system-ui'; ctx.textAlign = 'center';
        ctx.fillText(freePlay ? `Lane ${index + 1}` : multiplier(multipliers[index]), x, height * 0.54 + 6);
        const phase = clock / 1100 + index * 1.6;
        const carY = 38 + ((clock / 15 + index * 127) % Math.max(80, height - 60));
        if (round?.status === 'LOST' && round.attemptedLane === index + 1 && progress >= .8) drawCar(x, height * .77, '#ce454a', 0);
        else if (index % 3 !== 1 || index === 1) drawCar(x, carY, ['#f6a723','#3984b5','#d9454e','#45a35d'][index % 4], phase);
      }
      if (round?.status !== 'LOST' || progress < .8) drawChicken(position.current - camera.current, height * .77, clock, progress);
      else {
        ctx.fillStyle = '#ffdfd8'; ctx.font = 'bold 32px system-ui'; ctx.textAlign = 'center';
        ctx.fillText('×', targetX - camera.current, height * .77 - 40);
      }
      if (camera.current > 0) {
        const target = start + multipliers.length * laneWidth - camera.current;
        if (target > -40 && target < width + 40) {
          ctx.fillStyle = '#f4c845'; ctx.fillRect(target - 9, 28, 5, height - 56); ctx.fillRect(target + 5, 28, 5, height - 56);
          ctx.fillStyle = '#303035'; ctx.font = 'bold 16px system-ui'; ctx.fillText('FINISH', target, height * 0.4);
        }
      }
    };
    frame = requestAnimationFrame(draw);
    return () => { cancelAnimationFrame(frame); observer.disconnect(); motion.removeEventListener("change", updateMotion); };
  }, [multipliers, round?.roundId, round?.status, round?.lastSafeLane, round?.attemptedLane, animate, freePlay]);

  const onPointerDown = (event: React.PointerEvent<HTMLCanvasElement>) => {
    dragging.current = true; follow.current = false; lastX.current = event.clientX; event.currentTarget.setPointerCapture(event.pointerId);
  };
  const onPointerMove = (event: React.PointerEvent<HTMLCanvasElement>) => {
    if (!dragging.current) return;
    camera.current = Math.max(0, Math.min(maxCamera.current, camera.current - (event.clientX - lastX.current)));
    lastX.current = event.clientX;
  };
  const onPointerUp = () => { dragging.current = false; };

  return <div className="road-scene-wrap">
    <canvas ref={canvas} className="road-scene" tabIndex={0} aria-label="Road preview. Use left and right arrows to browse." onKeyDown={event => {
      if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
      event.preventDefault(); follow.current = false;
      camera.current = event.key === 'Home' ? 0 : event.key === 'End' ? maxCamera.current : Math.max(0, Math.min(maxCamera.current, camera.current + (event.key === 'ArrowRight' ? 158 : -158)));
    }} onPointerDown={onPointerDown}
      onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={onPointerUp} />
    <span className="sr-only">A chicken is at lane {round?.lastSafeLane ?? 0}. The road shows {multipliers.length} lanes. Traffic is decorative. The server determines every result.</span>
    <button className="road-scene-hint" type="button" onClick={() => { follow.current = true; }}>Return to player</button>
  </div>;
};

export const RoadCrossingPage: React.FC = () => {
  const { user, refreshAccount } = useAuth();
  return user ? <RoadCrossingGame key={user.userId} userId={user.userId} refreshAccount={refreshAccount} /> : null;
};

const RoadCrossingGame: React.FC<{ userId: number; refreshAccount: () => Promise<void> }> = ({ userId, refreshAccount }) => {
  const { config, state, round, pending, busy, loading, synced, connected, error, setError,
    serverOffset, balance, effect, sync, start, act, retry } = useRoadCrossing(userId, refreshAccount);
  const [stakeInput, setStakeInput] = useState('');
  const [drawer, setDrawer] = useState<'help' | 'history' | 'proof' | null>(null);
  const [proof, setProof] = useState<{ roundId: string; receipt: Record<string, unknown> } | null>(null);
  const [history, setHistory] = useState<RoadHistory | null>(null);
  const [drawerLoading, setDrawerLoading] = useState(false);
  const [drawerError, setDrawerError] = useState('');
  const dialogRef = useRef<HTMLElement>(null);
  const drawerFocus = useRef<HTMLElement | null>(null);
  const [wins, setWins] = useState<Array<{ id: string; username: string; amount: number; settledAt: string }>>([]);
  const [muted, setMuted] = useState(() => localStorage.getItem('sat.road.sound') !== 'on');
  const audio = useRef<AudioContext | null>(null);
  const [now, setNow] = useState(Date.now());
  const terms = config?.ruleset;
  const freePlay = config?.mode === 'FREE_PLAY';
  const showPaid = config !== null && !freePlay;
  const difficulty = terms?.difficulty ?? '';
  const active = round?.status === 'ACTIVE';
  const final = terminal(round?.status);
  const schedule = freePlay ? (round?.laneScores ?? terms?.lane_scores ?? emptyBoard)
    : round?.multipliersBps?.length && (active || final || round.status === 'REVIEW_REQUIRED')
      ? round.multipliersBps : terms?.multipliers_bps ?? emptyBoard;
  const scheduleKey = schedule.join(',');
  const multipliers = useMemo(() => scheduleKey ? scheduleKey.split(',').map(Number) : emptyBoard, [scheduleKey]);
  const quickStakes = terms?.quick_stakes_minor ?? [];
  const stake = /^\d+(?:\.\d{0,2})?$/.test(stakeInput) ? Math.round(Number(stakeInput) * 100) : NaN;
  const setStake = (minor: number) => setStakeInput(String(minor / 100));
  const minimum = terms?.minimum_stake_minor ?? 0;
  const increment = terms?.stake_increment_minor ?? 1;
  const maximum = Math.max(0, Math.floor(Math.min(terms?.maximum_stake_minor ?? 0, balance ?? 0) / increment) * increment);
  const currentOffer = round?.cashoutMinor ?? 0;
  const secondsLeft = round?.expiresAt ? Math.max(0, Math.ceil((Date.parse(round.expiresAt) - (now + serverOffset)) / 1000)) : null;
  const available = freePlay ? config?.freePlayEnabled === true && state?.freePlayEnabled === true : config?.wageringEnabled === true && state?.wageringEnabled === true;
  const validStake = Number.isSafeInteger(stake) && stake >= minimum && stake <= maximum && stake % increment === 0;
  const canStart = available && synced && !busy && !pending && !active && round?.status !== 'REVIEW_REQUIRED' && !!terms && (freePlay || validStake);
  const canAct = synced && !busy && !pending && active && (secondsLeft ?? 0) > 0;

  useEffect(() => {
    if (terms && !freePlay) setStakeInput(previous => previous || String(terms.minimum_stake_minor / 100));
  }, [terms, freePlay]);

  useEffect(() => {
    if (!showPaid) return;
    let alive = true;
    const load = () => {
      if (document.visibilityState !== 'visible') return;
      void roadCrossingService.liveWins().then(data => { if (alive) setWins(data.wins); }).catch(() => undefined);
    };
    load();
    const timer = window.setInterval(load, 15000);
    return () => { alive = false; window.clearInterval(timer); };
  }, [round?.settledAt, showPaid]);

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    if (!drawer) return;
    drawerFocus.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    dialogRef.current?.querySelector('button')?.focus();
    const keydown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setDrawer(null);
      if (event.key !== 'Tab') return;
      const buttons = Array.from(dialogRef.current?.querySelectorAll<HTMLElement>('button:not(:disabled),a[href]') ?? []);
      const first = buttons[0], last = buttons.at(-1);
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
    };
    document.addEventListener('keydown', keydown);
    return () => { document.removeEventListener('keydown', keydown); drawerFocus.current?.focus(); };
  }, [drawer]);

  const unlockAudio = () => {
    if (!muted && window.AudioContext) {
      audio.current ??= new AudioContext();
      void audio.current.resume().catch(() => undefined);
    }
  };

  const toggleSound = () => {
    const next = !muted;
    setMuted(next);
    localStorage.setItem('sat.road.sound', next ? 'off' : 'on');
    if (next) void audio.current?.suspend();
    if (!next && window.AudioContext) {
      audio.current ??= new AudioContext();
      void audio.current.resume();
    }
  };
  useEffect(() => () => { void audio.current?.close(); audio.current = null; }, []);
  useEffect(() => {
    if (muted || !effect || !audio.current || document.visibilityState !== 'visible') return;
    const context = audio.current;
    const tones = effect.outcome === 'safe' ? [480, 660] : effect.outcome === 'loss' ? [190] : [580, 740, 880];
    tones.forEach((frequency, index) => {
      const oscillator = context.createOscillator();
      const gain = context.createGain();
      const time = context.currentTime + index * .09;
      oscillator.frequency.value = frequency;
      gain.gain.setValueAtTime(.0001, time);
      gain.gain.exponentialRampToValueAtTime(.055, time + .025);
      gain.gain.exponentialRampToValueAtTime(.0001, time + .12);
      oscillator.connect(gain); gain.connect(context.destination);
      oscillator.start(time); oscillator.stop(time + .13);
      oscillator.onended = () => { oscillator.disconnect(); gain.disconnect(); };
    });
  }, [effect, muted]);

  const loadHistory = async (cursor?: string) => {
    setDrawerLoading(true); setDrawerError('');
    try {
      const result = await roadCrossingService.history(cursor);
      setHistory(previous => cursor && previous ? { ...result, items: [...previous.items, ...result.items.filter(item => !previous.items.some(old => old.roundId === item.roundId))] } : result);
    } catch (reason) { setDrawerError(reason instanceof Error ? reason.message : 'History could not load.'); }
    finally { setDrawerLoading(false); }
  };
  const openHistory = () => { setDrawer('history'); setHistory(null); void loadHistory(); };
  useEffect(() => {
    if (drawer === 'history' && round?.settledAt) void loadHistory();
  }, [round?.settledAt]);

  const statusText = useMemo(() => {
    if (!round) return available ? 'Ready to cross' : freePlay ? 'Free play unavailable' : 'Game unavailable';
    if (round.status === 'ACTIVE') return `Lane ${round.lastSafeLane} · Round active`;
    if (round.status === 'COMMITTED') return 'Ready to start';
    if (round.status === 'REVIEW_REQUIRED') return 'Round under review';
    if (round.status === 'LOST') return 'Crossing ended';
    if (round.status === 'FINISHED') return freePlay && round.reason !== 'FINISH' ? 'Score saved' : 'Finish reached';
    if (round.status === 'CASHED_OUT') return round.reason === 'TIMEOUT' ? 'Automatically collected' : 'Collected';
    if (round.status === 'REFUNDED') return 'Stake returned';
    return 'Round complete';
  }, [available, round, freePlay]);

  const openProof = async (roundId: string) => {
    setDrawer('proof'); setProof(null); setDrawerError(''); setDrawerLoading(true);
    try { setProof({ roundId, receipt: await roadCrossingService.proof(roundId) }); }
    catch (reason) { setDrawerError(reason instanceof Error ? reason.message : 'Receipt could not load.'); }
    finally { setDrawerLoading(false); }
  };
  const doRefresh = () => { setError(''); void sync(true).catch(() => undefined); };

  return <div className="road-page" onPointerDown={unlockAudio}>
    <div className="road-frame">
      <header className="road-topbar">
        <div className="road-top-actions"><Link to="/games" aria-label="Back to games"><ArrowLeft size={18} /></Link>
          <button type="button" onClick={() => void doRefresh()} aria-label="Refresh round state"><span className="road-refresh">↻</span></button></div>
        <Link className="road-brand" to="/games"><span>R</span> ROAD CROSSING</Link>
        <div className="road-header-tools">{freePlay ? <span className="road-balance">FREE PLAY</span> : showPaid && <><span className="road-balance"><Wallet size={15} /> {balance == null ? '—' : money(balance)}</span>
          <Link to="/deposit" className="road-deposit">Deposit</Link></>}</div>
      </header>

      <div className="road-subbar"><div><span className={`road-live-dot ${available ? 'is-ready' : ''}`} />{!synced ? 'SYNCING' : active ? 'ROUND ACTIVE' : available ? 'ROUND READY' : 'UNAVAILABLE'}</div>
        <div className="road-social">{freePlay ? <strong>Cross the road · Beat your score</strong> : showPaid && <><strong>Live wins</strong>{wins.length ? <span>{wins[0].username} <b>+{money(Math.round(wins[0].amount * 100))}</b></span> : <span>Recent settled results</span>}</>}</div>
        <button type="button" className="road-icon-button" onClick={openHistory} aria-label="Open round history"><History size={18} /></button>
        <button type="button" className="road-icon-button" onClick={toggleSound} aria-label={muted ? 'Enable game sounds' : 'Mute game sounds'}>{muted ? <VolumeX size={18} /> : <Volume2 size={18} />}</button>
        <button type="button" className="road-icon-button" onClick={() => setDrawer('help')} aria-label="Game help"><CircleHelp size={18} /></button>
      </div>

      <main className="road-main">
        <section className="road-stage" aria-label="Road Crossing game board">
          <RoadScene multipliers={multipliers} round={round} animate={!!effect && effect.roundId === round?.roundId && effect.version === round?.version} freePlay={freePlay} />
          <div className="road-stage-caption" role="status" aria-live="polite"><span>SERVER RESOLVED</span><b>{statusText}</b></div>
          {loading && <div className="road-stage-loading">Loading game state…</div>}
        </section>

        <section className="road-controls" aria-label="Game controls">
          {error && <div className="road-alert" role="alert">{error}<button type="button" onClick={() => setError('')}>Dismiss</button></div>}
          {!synced && !loading && <div className="road-alert" role="status">Waiting for server confirmation.<button type="button" onClick={doRefresh}>Retry sync</button></div>}
          {pending && <div className="road-alert" role="status">Previous action awaiting confirmation.<button type="button" disabled={busy} onClick={retry}>Check / retry</button></div>}
          {!available && !loading && <div className="road-paused"><span className="road-pause-mark">!</span><div><b>{freePlay ? "Free play unavailable" : showPaid ? "Paid play is currently paused" : "Game unavailable"}</b><small>{state?.availabilityReason || config?.availabilityReason || "Refresh the game to check availability."}</small></div></div>}

          {freePlay ? <div className="road-arcade-summary">
            <div><small>SCORE</small><strong>{round?.score ?? 0} / {multipliers.length}</strong></div>
            <div><small>BEST SCORE</small><strong>{Math.max(state?.bestScore ?? 0, round?.score ?? 0)}</strong></div>
            {active && <div className="road-countdown"><Clock3 size={14} /> {secondsLeft ?? 0}s</div>}
          </div> : showPaid && (active ? <div className="road-active-summary">
            <div><small>HELD STAKE</small><strong>{money(round?.stakeMinor)}</strong></div>
            <div><small>LAST SAFE LANE</small><strong>{round?.lastSafeLane} / {multipliers.length}</strong></div>
            <div><small>NEXT MULTIPLIER</small><strong>{multiplier(round?.nextMultiplierBps)}</strong></div>
            <div><small>GROSS CASH OUT</small><strong>{money(currentOffer)}</strong></div>
            <div className="road-countdown"><Clock3 size={14} /> {secondsLeft ?? 0}s</div>
          </div> : <div className="road-stake-line">
            <button type="button" onClick={() => setStake(minimum)} disabled={busy || !!pending || !terms}>MIN</button>
            <label className="sr-only" htmlFor="road-stake">Stake in rupees</label>
            <div><span>₹</span><input id="road-stake" inputMode="numeric" type="number" min={minimum / 100} max={maximum / 100}
              step={increment / 100} value={stakeInput} disabled={busy || !!pending || !terms}
              onChange={(event) => setStakeInput(event.target.value)} /></div>
            <button type="button" onClick={() => setStake(maximum)} disabled={busy || !!pending || !terms}>MAX</button>
          </div>)}

          {showPaid && !active && <div className="road-quick-stakes">
            {quickStakes.map((value) => <button type="button" key={value} className={stake === value ? 'is-selected' : ''}
              disabled={busy || !!pending || !terms} onClick={() => setStake(value)}>{money(value)}</button>)}
          </div>}

          {showPaid && !active && <label className="road-difficulty">Difficulty
            <select value={difficulty} disabled>
              <option value={difficulty}>{terms ? `${difficulty[0].toUpperCase()}${difficulty.slice(1)} · ${terms.lane_count} lanes` : "Loading rules"}</option>
            </select>
          </label>}

          {active ? <div className="road-action-row">
            {freePlay ? <button type="button" className="road-secondary-action" disabled={!canAct || !round.availableActions.includes('STOP')} onClick={() => act('stop')}>Finish run</button> : round?.lastSafeLane === 0 ? <button type="button" className="road-secondary-action" disabled={!canAct || !round.availableActions.includes('RETURN')} onClick={() => act('return')}>Return {money(round.stakeMinor)}</button> :
              <button type="button" className="road-cashout" disabled={!canAct || !round.availableActions.includes('CASH_OUT')} onClick={() => act('cashout')}>Cash out {money(currentOffer)}</button>}
            <button type="button" className="road-play" disabled={!canAct || !round.availableActions.includes('ADVANCE')} onClick={() => act('advance')}>{busy ? 'Checking…' : `Cross lane ${round.lastSafeLane + 1}`}</button>
          </div> : <button type="button" className="road-play road-start" disabled={!canStart} onClick={() => start(freePlay ? 0 : stake, difficulty)}>
            {loading ? 'Loading…' : busy ? 'Starting…' : !synced ? 'Syncing…' : available ? freePlay ? 'Start free run' : 'Play' : 'Unavailable'}
          </button>}

          {showPaid && available && !active && terms && !validStake && <p className="road-fairness-note">{maximum < minimum ? 'Insufficient available cash for the minimum stake.' : `Enter ${money(minimum)}–${money(maximum)} in ${money(increment)} increments.`}</p>}
          {round?.status === 'REVIEW_REQUIRED' && <div className="road-review-note">This round is preserved for review.</div>}
          {final && <div className={`road-result ${round?.status === 'LOST' ? 'is-loss' : 'is-win'}`}>
            <CheckCircle2 size={18} /><div><b>{statusText}</b><small>{freePlay ? `Final score: ${round?.score ?? 0} · ${multipliers.length} lanes` : <>Stake {money(round?.stakeMinor)} · Gross {money(round?.grossPaidMinor)} · Refund {money(round?.refundMinor)} · Net {money(round?.netMinor)}</>}</small></div>
            <button type="button" onClick={() => round && void openProof(round.roundId)}>Fairness receipt</button>
          </div>}

          <p className="road-fairness-note"><AudioLines size={14} /> {freePlay ? "Free arcade play. Scores have no monetary value." : "Traffic is decorative. Each lane is decided by the server."}</p>
        </section>
      </main>
      <footer className="road-footer"><span><span className="road-footer-dot" /> {connected ? 'Live connection' : 'HTTP sync'}</span>
        <span>{freePlay ? 'Score is saved to your account' : terms?.target_rtp_bps ? `Target RTP ${(terms.target_rtp_bps / 100).toFixed(2)}%` : 'Check the rules before playing'}</span></footer>
    </div>

    {drawer && <div className="road-overlay" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setDrawer(null); }}>
      <section ref={dialogRef} className="road-dialog" role="dialog" aria-modal="true" aria-labelledby="road-dialog-title">
        <div className="road-dialog-head"><h2 id="road-dialog-title">{drawer === 'help' ? 'How Road Crossing works' : drawer === 'history' ? 'Round history' : 'Fairness receipt'}</h2>
          <button type="button" onClick={() => setDrawer(null)} aria-label="Close">×</button></div>
        {drawer === 'help' && <div className="road-help-copy">{freePlay ? <>
          <p>Start a free run and cross one lane at a time. Each safe crossing adds one point to your score. A collision ends the run, and reaching the far curb completes it.</p>
          <p>Finish a run at any time to save your score. If you leave the game, your run resumes until its timeout. The server saves your completed score in history.</p>
          <p>Traffic is decorative. Lane outcomes are determined by the server. The game is free, and scores cannot be exchanged for cash or prizes.</p>
          </> : showPaid && <>
          <p>Choose a stake and select Play. The server reserves the stake from your Main Wallet before the round begins.</p>
          <p>Cross one lane at a time. On a safe crossing, choose whether to collect the displayed gross return or risk another lane. A collision ends the round and loses the held stake. Reaching the finish collects the final displayed return.</p>
          <p>Lane labels show the gross return including the original stake. Amounts are rounded down to one paise. The traffic animation does not change the outcome.</p>
          <p>At lane zero, you can return the unplayed stake. After a safe crossing, cash out or continue. An idle round is automatically returned before the first crossing, or cashed out at the last safe offer.</p>
          <p>Only a separately approved ruleset and server launch flag can enable paid play. Read the current limits and return target before wagering.</p>
          {terms && <dl><div><dt>Stake range</dt><dd>{money(terms.minimum_stake_minor)} – {money(terms.maximum_stake_minor)}</dd></div>
            <div><dt>Ruleset</dt><dd>{terms.id} · {terms.approvalStatus}</dd></div><div><dt>Target RTP</dt><dd>{((terms.target_rtp_bps || 0) / 100).toFixed(2)}%</dd></div></dl>}
          {terms && <details><summary>Lane multipliers and conditional chances</summary><ul className="road-odds-list">
            {terms.multipliers_bps.map((value, index) => <li key={index}><span>Lane {index + 1}</span><b>{multiplier(value)}</b><span>{(terms.conditional_survival[index].probability_bps / 100).toFixed(2)}% safe</span></li>)}
          </ul></details>}
          <Link to="/responsible-gambling">Responsible play and account limits</Link>
          </>}
        </div>}
        {drawerLoading && <p role="status" className="road-empty-history">Loading…</p>}
        {drawerError && <p role="alert" className="road-alert">{drawerError}</p>}
        {drawer === 'history' && <div className="road-history-list">
          {history?.items.map(item => <div key={item.roundId} className="road-history-item">
            <div><b>{item.status === 'CASHED_OUT' ? 'Collected' : item.status === 'FINISHED' ? (item.mode === 'FREE_PLAY' && item.reason !== 'FINISH' ? 'Score saved' : 'Finish') : item.status === 'LOST' ? 'Collision' : item.status === 'REFUNDED' ? 'Returned' : item.status}</b>
              <small>{item.difficulty} · lane {item.lastSafeLane} · {item.settledAt ? new Date(item.settledAt).toLocaleString() : 'Pending'}</small>
              {item.mode !== 'FREE_PLAY' && <small>Stake {money(item.stakeMinor)} · Gross {money(item.grossPaidMinor)} · Refund {money(item.refundMinor)}</small>}</div>
            <strong>{item.mode === 'FREE_PLAY' ? `${item.score ?? 0} pts` : item.netMinor == null ? '—' : `${item.netMinor > 0 ? '+' : ''}${money(item.netMinor)}`}</strong>
            {terminal(item.status) && <button type="button" onClick={() => void openProof(item.roundId)}>Receipt</button>}
          </div>)}
          {history && !history.items.length && <p className="road-empty-history">No rounds yet.</p>}
          {history?.hasMore && history.nextCursor && <button type="button" disabled={drawerLoading} onClick={() => void loadHistory(history.nextCursor!)}>Load more</button>}
          {drawerError && <button type="button" onClick={() => void loadHistory()}>Retry history</button>}
        </div>}
        {drawer === 'proof' && proof && <div className="road-proof-copy"><p>Signed server receipt for round {proof.roundId}</p>
          <pre>{JSON.stringify(proof.receipt, null, 2)}</pre></div>}
      </section>
    </div>}
  </div>;
};
