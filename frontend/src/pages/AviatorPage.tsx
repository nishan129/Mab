import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { aviatorService } from '../services/aviatorService';
import { aviatorServerNow } from '../services/aviator_clockSync.mjs';
import { useAviatorGameSocket } from './aviator_useGameSocket';
import './AviatorPage.css';

type AnyRow = Record<string, any>;
type Phase = 'waiting' | 'flying' | 'crashed';
type GameState = { conn: boolean; phase: Phase; rid: number; growth: number; ts: number; ends_ts: number; countdown: number; countdown_total: number; elapsed: number; history: number[]; online: number; balance: number; mine: AnyRow[]; list: AnyRow[]; count: number; target: number; total: number; top: AnyRow[]; crash: number | null; wagering_enabled: boolean; bots: AnyRow[]; auto_bets: AnyRow[] };
type Status = 'connecting' | 'connected' | 'reconnecting' | 'failed';
const initial: GameState = { conn: false, phase: 'waiting', rid: 0, growth: .1, ts: 0, ends_ts: 0, countdown: 6, countdown_total: 6, elapsed: 0, history: [], online: 0, balance: 0, mine: [], list: [], count: 0, target: 0, total: 0, top: [], crash: null, wagering_enabled: true, bots: [], auto_bets: [] };
const fmt = (n: number) => Number(n || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const inr = (n: number) => `₹${fmt(n)}`;
const multColor = (n: number) => n < 2 ? 'm-blue' : n < 10 ? 'm-violet' : 'm-pink';
const avatarColors = ['#3b4a5a', '#2f6fa8', '#d9a21b', '#8a3b3b', '#3b8a5a'];
const avatarBg = (name = '') => avatarColors[[...name].reduce((a, c) => a + c.charCodeAt(0), 0) % avatarColors.length];

const Avatars: React.FC<{ names?: string[] }> = ({ names = ['a', 'b', 'c'] }) => <span className="av-avatars">{names.slice(0, 3).map((n, i) => <i key={i} style={{ background: avatarBg(n) }}>{(n[0] || '?').toUpperCase()}</i>)}</span>;

type PanelBet = { panel: number; round_id: number; amount: number; auto_cashout?: number | null; cashout_multiplier?: number | null; payout?: number; status: string };
type PanelProps = { panel: 1 | 2; state: GameState; bet?: PanelBet; busy: boolean; potentialRef: React.Ref<HTMLSpanElement>; onAction: (action: 'bet' | 'cancel' | 'cashout', panel: 1 | 2, amount: number, auto: number | null) => void; onAuto: (panel: 1 | 2, payload: AnyRow) => void; auto?: AnyRow };
const BetPanel: React.FC<PanelProps> = ({ panel, state, bet, busy, potentialRef, onAction, onAuto, auto }) => {
  const [amount, setAmount] = useState(panel === 1 ? 1000 : 100);
  const [mode, setMode] = useState<'Bet' | 'Auto'>('Bet');
  const [autoCashout, setAutoCashout] = useState('2.00');
  const [autoEnabled, setAutoEnabled] = useState(false);
  const [stopOnWin, setStopOnWin] = useState('');
  const [stopOnLoss, setStopOnLoss] = useState('');
  const [rounds, setRounds] = useState('');
  const updateAmount = (v: number) => setAmount(Math.max(1, Math.min(5000, Math.round(v * 100) / 100)));
  const pending = bet?.status === 'pending';
  const waitingQueued = bet?.status === 'queued';
  const active = bet?.status === 'active' && state.phase === 'flying';
  const activeRoundEnded = bet?.status === 'active' && state.phase !== 'flying';
  const queued = waitingQueued;
  const canCancel = pending || waitingQueued;
  const action = canCancel ? 'cancel' : active && state.phase === 'flying' ? 'cashout' : 'bet';
  const canAct = state.wagering_enabled && (canCancel || (!bet) || active);
  const label = canCancel ? 'Cancel' : active ? 'Cash Out' : activeRoundEnded ? 'Round Ended' : bet?.status === 'won' ? 'Cashed Out' : bet?.status === 'lost' ? 'Round Lost' : 'Bet';
  const doAction = () => { if (!canAct || busy) return; onAction(action, panel, amount, mode === 'Auto' && autoCashout ? Number(autoCashout) : null); };
  const toggleAuto = (enabled: boolean) => { setAutoEnabled(enabled); onAuto(panel, { enabled, amount, auto_cashout: autoCashout ? Number(autoCashout) : null, stop_on_win: stopOnWin ? Number(stopOnWin) : null, stop_on_loss: stopOnLoss ? Number(stopOnLoss) : null, rounds: rounds ? Number(rounds) : null }); };
  return <section className="av-panel">
    <div className="av-seg av-seg-mode">{(['Bet', 'Auto'] as const).map(x => <button key={x} className={mode === x ? 'on' : ''} onClick={() => setMode(x)}>{x}</button>)}</div>
    <div className="av-panel-row"><div className="av-stake">
      <div className="av-stepper"><button disabled={!!bet} aria-label="Decrease bet by 100" onClick={() => updateAmount(amount - 100)}>−</button><strong>{fmt(bet?.amount ?? amount)}</strong><button disabled={!!bet} aria-label="Increase bet by 100" onClick={() => updateAmount(amount + 100)}>+</button></div>
      <div className="av-quick">{[100, 500, 1000, 2000].map(v => <button key={v} disabled={!!bet} onClick={() => updateAmount(v)}>{v}</button>)}</div>
    </div><div className="av-bet-wrap">{queued && <div className="av-queued-note">Waiting for Next Round</div>}<button className={`av-bet ${action === 'bet' ? '' : `av-${action}`} ${!canAct || busy ? 'is-off' : ''}`} disabled={!canAct || busy} onClick={doAction}>
      <span>{busy && <i className="av-action-spinner" aria-hidden="true" />}{busy ? 'Processing…' : label}</span><span ref={potentialRef} className="av-potential" data-stake={active ? bet!.amount : undefined}>{active ? inr(bet!.amount) : canCancel ? inr(bet!.amount) : inr(amount)}</span>
    </button></div></div>
    {mode === 'Auto' && <div className="av-auto-controls">
      <label><input type="checkbox" checked={autoEnabled || !!auto?.enabled} onChange={e => toggleAuto(e.target.checked)} /> Auto Bet</label>
      <label>Auto Cash Out <input aria-label="Auto cashout multiplier" value={autoCashout} onChange={e => setAutoCashout(e.target.value)} onBlur={() => autoEnabled && toggleAuto(true)} inputMode="decimal" /> x</label>
      <label>Stop on win ₹<input value={stopOnWin} onChange={e => setStopOnWin(e.target.value)} onBlur={() => autoEnabled && toggleAuto(true)} inputMode="decimal" /></label>
      <label>Stop on loss ₹<input value={stopOnLoss} onChange={e => setStopOnLoss(e.target.value)} onBlur={() => autoEnabled && toggleAuto(true)} inputMode="decimal" /></label>
      <label>Rounds <input value={rounds} onChange={e => setRounds(e.target.value)} onBlur={() => autoEnabled && toggleAuto(true)} inputMode="numeric" /></label>
    </div>}
  </section>;
};

export const AviatorPage: React.FC = () => {
  const { isAuthenticated, isLoading, wallet } = useAuth();
  const navigate = useNavigate();
  const [s, setS] = useState(initial);
  const [toast, setToast] = useState('');
  const [connectionStatus, setConnectionStatus] = useState<Status>('connecting');
  const [tab, setTab] = useState('All Bets');
  const [mute, setMute] = useState(true);
  const [ping, setPing] = useState(0);
  const [busy, setBusy] = useState<Record<number, boolean>>({});
  const stageCanvasRef = useRef<HTMLCanvasElement>(null);
  const multiplierTextRef = useRef<HTMLSpanElement>(null);
  const countdownBarRef = useRef<HTMLElement>(null);
  const rootRef = useRef<HTMLElement>(null);
  const potentialRefs = useRef<Record<1 | 2, HTMLSpanElement | null>>({ 1: null, 2: null });
  const actionLocks = useRef(new Set<number>());
  const pendingActionKeys = useRef(new Map<string, string>());
  const running = s.phase === 'flying';

  const resync = useCallback(async () => {
    try {
      const state = await aviatorService.state();
      const d = state?.data || state;
      const phase = (d.phase || 'waiting') as Phase;
      setS(v => ({ ...v, ...d, phase, conn: true }));
    } catch (e: any) { setToast(e?.message || 'Could not resync Aviator state.'); }
  }, []);
  useEffect(() => { if (!isLoading && !isAuthenticated) navigate('/login', { replace: true }); }, [isAuthenticated, isLoading, navigate]);

  const { sendAction: sendSocketAction } = useAviatorGameSocket({
    enabled: isAuthenticated,
    resync,
    onState: data => setS(value => ({ ...value, ...data, phase: (data.phase || 'waiting') as Phase, conn: true })),
    onMessage: data => {
      if (data.t === 'wallet') setS(value => ({ ...value, balance: Number(data.data?.cash ?? value.balance) }));
      else if (data.t === 'event' && data.event === 'cashout') setToast('You have cashed out!');
      else if (data.t === 'me') setS(value => ({ ...value, balance: Number(data.balance ?? value.balance), mine: data.mine || value.mine, auto_bets: data.auto_bets || value.auto_bets }));
      else if (data.t === 'bets') setS(value => ({ ...value, list: data.list || [], count: data.count || 0, target: data.target || value.target, total: Number(data.total || 0) }));
      else if (data.t === 'err') { if (data.slot) setBusy(value => ({ ...value, [data.slot]: false })); setToast(data.msg || 'Aviator request failed.'); }
    },
    setStatus: setConnectionStatus,
    setConnected: connected => setS(value => ({ ...value, conn: connected })),
    setToast,
    setPing,
    onClosed: () => setBusy({}),
  });

  useEffect(() => {
    let frame = 0;
    const canvas = stageCanvasRef.current;
    const context = canvas?.getContext('2d');
    const plane = new Image();
    plane.src = '/images/games/plane.png';
    let width = 0, height = 0, dpr = 1;
    const resize = () => {
      if (!canvas) return;
      const rect = canvas.getBoundingClientRect();
      width = rect.width; height = rect.height; dpr = Math.max(1, window.devicePixelRatio || 1);
      canvas.width = Math.round(width * dpr); canvas.height = Math.round(height * dpr);
      context?.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    const observer = canvas && typeof ResizeObserver !== 'undefined' ? new ResizeObserver(resize) : null;
    if (canvas) observer?.observe(canvas);
    window.addEventListener('resize', resize);
    resize();
    const renderFrame = () => {
      if (context && canvas) context.clearRect(0, 0, width, height);
      if (s.phase === 'flying' && s.ts > 0) {
        const elapsed = Math.max(0, (aviatorServerNow() - s.ts) / 1000);
        const multiplier = Math.min(50, Math.exp(s.growth * elapsed));
        multiplierTextRef.current && (multiplierTextRef.current.textContent = `${multiplier.toFixed(2)}x`);
        rootRef.current?.classList.toggle('av-high', multiplier > 10);
        rootRef.current?.classList.toggle('av-low', multiplier <= 10);
        if (context && width > 0 && height > 0) {
          const pad = Math.max(14, width * 0.025);
          const xProgress = Math.min(0.98, elapsed / 40);
          const logMax = Math.max(Math.log(2), Math.log(multiplier) * 1.16);
          const xEnd = pad + xProgress * (width - pad * 2);
          const yEnd = height - pad - (Math.log(multiplier) / logMax) * (height - pad * 2);
          context.beginPath();
          for (let i = 0; i <= 48; i++) {
            const ratio = i / 48;
            const t = elapsed * ratio;
            const x = pad + xProgress * ratio * (width - pad * 2);
            const y = height - pad - (s.growth * t / logMax) * (height - pad * 2);
            if (i === 0) context.moveTo(x, y); else context.lineTo(x, y);
          }
          context.lineTo(xEnd, height - pad); context.lineTo(pad, height - pad); context.closePath();
          const gradient = context.createLinearGradient(0, 0, 0, height);
          gradient.addColorStop(0, 'rgba(229,5,57,.55)'); gradient.addColorStop(1, 'rgba(229,5,57,.03)');
          context.fillStyle = gradient; context.fill();
          context.beginPath();
          for (let i = 0; i <= 48; i++) {
            const ratio = i / 48, x = pad + xProgress * ratio * (width - pad * 2);
            const y = height - pad - (s.growth * elapsed * ratio / logMax) * (height - pad * 2);
            if (i === 0) context.moveTo(x, y); else context.lineTo(x, y);
          }
          context.strokeStyle = '#e50539'; context.lineWidth = 3; context.lineCap = 'round'; context.stroke();
          if (plane.complete && plane.naturalWidth) context.drawImage(plane, xEnd - 22, yEnd - 18, 44, 30);
        }
        for (const panel of [1, 2] as const) {
          const payout = potentialRefs.current[panel];
          const stake = Number(payout?.dataset.stake || 0);
          if (payout && stake > 0) payout.textContent = inr(stake * multiplier);
        }
      } else {
        multiplierTextRef.current && (multiplierTextRef.current.textContent = '1.00x');
        if (s.phase === 'waiting' && countdownBarRef.current) {
          const remaining = Math.max(0, (s.ends_ts - aviatorServerNow()) / 1000);
          const ratio = Math.max(0, Math.min(1, remaining / Math.max(s.countdown_total, 0.01)));
          countdownBarRef.current.style.width = `${ratio * 100}%`;
        }
        rootRef.current?.classList.remove('av-high');
        if (s.phase !== 'flying') rootRef.current?.classList.remove('av-low');
      }
      frame = requestAnimationFrame(renderFrame);
    };
    frame = requestAnimationFrame(renderFrame);
    return () => { cancelAnimationFrame(frame); observer?.disconnect(); window.removeEventListener('resize', resize); };
  }, [s.phase, s.ts, s.growth, s.ends_ts, s.countdown_total]);
  useEffect(() => { if (!toast) return; const id = setTimeout(() => setToast(''), 3500); return () => clearTimeout(id); }, [toast]);
  useEffect(() => { if (tab === 'Top') void aviatorService.top('day').then(r => setS(v => ({ ...v, top: (r?.data || r)?.top || [] }))).catch(() => {}); if (tab === 'Previous') void aviatorService.history().then(r => { const rows = (r?.data || r)?.rounds || []; setS(v => ({ ...v, history: rows.map((x: AnyRow) => Number(x.crash)) })); }).catch(() => {}); }, [tab]);

  const balance = s.conn ? s.balance : Number(wallet?.cash ?? wallet?.balance ?? 0);
  const idle = s.phase === 'waiting';
  const onPanelAction = async (action: 'bet' | 'cancel' | 'cashout', panel: 1 | 2, amount: number, autoCashout: number | null) => {
    if (actionLocks.current.has(panel)) return;
    actionLocks.current.add(panel); setBusy(v => ({ ...v, [panel]: true }));
    const queuedTarget = action === 'bet' && (s.phase === 'flying' || s.phase === 'crashed');
    const targetRound = action === 'bet' ? s.rid + (queuedTarget ? 1 : 0) : s.mine.find(b => b.panel === panel && ['queued', 'pending'].includes(b.status))?.round_id ?? s.rid;
    const actionIdentity = JSON.stringify([action, panel,
      action === 'bet' ? amount : null,
      action === 'bet' ? autoCashout : null,
      action === 'cashout' ? targetRound : null]);
    let idempotency_key = pendingActionKeys.current.get(actionIdentity);
    if (!idempotency_key) {
      idempotency_key = crypto.randomUUID();
      pendingActionKeys.current.set(actionIdentity, idempotency_key);
    }
    const priorBet = s.mine.find(b => b.panel === panel && b.round_id === targetRound && ['queued', 'pending', 'active'].includes(b.status));
    if (action === 'bet') {
      const optimistic = { id: `optimistic-${idempotency_key}`, panel, round_id: targetRound,
        amount, auto_cashout: autoCashout, status: queuedTarget ? 'queued' : 'pending', payout: 0 };
      setS(v => ({ ...v, balance: Number(v.balance) - amount,
        mine: [...v.mine.filter(b => !(b.panel === panel && b.round_id === targetRound)), optimistic] }));
    } else if (action === 'cancel' && priorBet) {
      setS(v => ({ ...v, balance: Number(v.balance) + Number(priorBet.amount),
        mine: v.mine.map(b => b.id === priorBet.id ? { ...b, status: 'cancelled' } : b) }));
    }
    const request = action === 'bet'
      ? { t: action, slot: panel, amount, auto_cashout: autoCashout, idempotency_key }
      : { t: action, slot: panel, ...(action === 'cashout' ? { rid: targetRound } : {}), idempotency_key };
    try {
      let result = await sendSocketAction(idempotency_key, request);
      if (!result) {
        if (action === 'bet') result = await aviatorService.bet({ slot: panel, amount, auto_cashout: autoCashout, idempotency_key });
        else if (action === 'cancel') result = await aviatorService.cancel({ slot: panel, idempotency_key });
        else result = await aviatorService.cashout({ slot: panel, rid: targetRound, idempotency_key });
      }
      if (result?.bet) {
        setS(v => ({ ...v, balance: Number(result.balance ?? v.balance),
          mine: [...v.mine.filter(b => !(b.panel === panel && b.round_id === result.bet.round_id)), result.bet] }));
      }
      if (action === 'cashout') setToast('You have cashed out!');
      pendingActionKeys.current.delete(actionIdentity);
    } catch (e: any) {
      setS(v => {
        const newerServerBet = v.mine.some(b => b.panel === panel && b.round_id === targetRound && !String(b.id).startsWith('optimistic-'));
        const mine = newerServerBet ? v.mine : [...v.mine.filter(b => !(b.panel === panel && b.round_id === targetRound)), ...(priorBet ? [priorBet] : [])];
        const balance = action === 'bet' ? Number(v.balance) + amount
          : action === 'cancel' && priorBet ? Number(v.balance) - Number(priorBet.amount) : v.balance;
        return { ...v, mine, balance,
          ...(action === 'cashout' && /too late|crashed/i.test(e?.message || '') ? { phase: 'crashed' as Phase } : {}) };
      });
      setToast(e?.message || 'Aviator action failed.');
    } finally {
      actionLocks.current.delete(panel);
      setBusy(v => ({ ...v, [panel]: false }));
    }
  };
  const onAuto = async (panel: 1 | 2, payload: AnyRow) => { try { await aviatorService.setAuto({ slot: panel, amount: Number(payload.amount ?? 100), enabled: !!payload.enabled, auto_cashout: payload.auto_cashout ?? null, stop_on_win: payload.stop_on_win ?? null, stop_on_loss: payload.stop_on_loss ?? null, rounds: payload.rounds ?? null }); await resync(); } catch (e: any) { setToast(e?.message || 'Auto bet settings could not be saved.'); } };
  if (isLoading || !isAuthenticated) return <div className="min-h-[60vh]" />;
  const names = s.list.map(b => b.u).filter(Boolean);
  return <main ref={rootRef} className="aviator-page">
    <div className="aviator-shell">
      <header className="av-header"><div className="av-logo">Aviator</div><div className="av-balance"><span className="av-ping" title="WebSocket round-trip time">{ping} ms</span><b>{inr(balance)}</b><button aria-label={mute ? 'Enable sound' : 'Mute sound'} onClick={() => setMute(v => !v)}>{mute ? '♪̸' : '♪'}</button></div></header>
      <div className="av-history" aria-label="Recent multipliers">{s.history.slice(0, 8).map((m, i) => <span key={`${s.rid}-${i}`} className={multColor(m)}>{m.toFixed(2)}x</span>)}<button className="av-history-more" aria-label="Round history" onClick={() => setTab('Previous')}>···</button></div>
      <section className={`av-stage ${running ? 'flying' : ''} ${s.phase === 'crashed' ? 'crashed' : ''}`}><div className="av-rays" />{running && <div className="av-glow" />}
        <canvas ref={stageCanvasRef} className="av-canvas" aria-label="Live Aviator flight curve" />
        {idle && <div className="av-center av-wait"><div className="av-wordmark">Aviator</div><div className="av-wait-text">WAITING FOR NEXT ROUND</div><div className="av-bar"><i ref={countdownBarRef} style={{ width: '0%' }} /></div></div>}
        {running && <div className="av-center av-mult"><span ref={multiplierTextRef}>1.00x</span></div>}{s.phase === 'crashed' && <div className="av-center av-away"><span>FLEW AWAY!</span><strong>{(s.crash || 1).toFixed(2)}x</strong></div>}
        {idle && <div className="av-plane" aria-hidden="true"><img className="f1" src="/images/games/plane.png" alt="" draggable={false} /><img className="f2" src="/images/games/plane1.png" alt="" draggable={false} /></div>}
        <div className="av-online"><Avatars names={names} /><span>{s.online}</span></div>{connectionStatus !== 'connected' && <div className={`av-conn ${connectionStatus}`} role="status">{connectionStatus === 'connecting' ? 'Connecting…' : connectionStatus === 'reconnecting' ? 'Reconnecting…' : 'Connection rejected'}</div>}
      </section>
      <div className="av-panels">{([1, 2] as const).map(panel => { const bets = s.mine.filter(b => b.panel === panel && b.round_id >= s.rid && b.status !== 'cancelled'); const bet = bets.find(b => b.round_id === s.rid && b.status === 'active') || bets.find(b => b.status === 'queued') || bets.find(b => b.round_id === s.rid && ['pending', 'active'].includes(b.status)) || bets[0]; return <BetPanel key={panel} panel={panel} state={s} potentialRef={node => { potentialRefs.current[panel] = node; }} bet={bet as PanelBet | undefined} busy={!!busy[panel]} onAction={onPanelAction} onAuto={onAuto} auto={s.auto_bets.find(b => b.slot === panel)} />; })}</div>
      <section className="av-bets"><div className="av-seg av-seg-tabs">{['All Bets', 'Previous', 'Top'].map(x => <button key={x} className={tab === x ? 'on' : ''} onClick={() => setTab(x)}>{x}</button>)}</div>
        {tab === 'All Bets' && <><div className="av-sum"><div><Avatars names={names} /><span className="av-count">{Math.min(s.count, s.target || s.count)}/{s.target || s.count} Bets</span></div><div className="av-total"><b>{inr(s.total)}</b><span>Total win INR</span></div></div><div className="av-progress"><i style={{ width: `${s.target ? Math.min(100, s.count / s.target * 100) : 0}%` }} /></div><div className="av-row av-row-head"><span>Player</span><span>Bet INR</span><span>X</span><span>Win INR</span></div>{s.list.map((b, i) => <div key={b.id || b.id === 0 ? b.id : i} className={`av-row ${b.m ? 'won' : ''} ${b.simulated ? 'simulated' : ''}`}><span className="u"><i style={{ background: avatarBg(b.u) }} />{b.u}{b.simulated ? ' · Simulated' : ''}</span><span>{inr(b.a)}</span><span>{b.m ? `${Number(b.m).toFixed(2)}x` : '—'}</span><span>{b.m ? inr(b.p) : '—'}</span></div>)}</>}
        {tab === 'Previous' && <div className="av-prev">{s.history.map((m, i) => <span key={i} className={multColor(m)}>{m.toFixed(2)}x</span>)}{s.mine.map((b, i) => <div className="av-row" key={b.id || i}><span className="u">You · Round {b.round_id}</span><span>{inr(b.amount)}</span><span>{b.cashout_multiplier ? `${Number(b.cashout_multiplier).toFixed(2)}x` : b.status}</span><span>{inr(b.payout)}</span></div>)}</div>}
        {tab === 'Top' && (s.top.length ? s.top.map((w, i) => <div key={i} className="av-row"><span className="u"><i style={{ background: avatarBg(w.u) }} />{w.u}</span><span>{inr(w.amount)}</span><span>{Number(w.m).toFixed(2)}x</span><span>{inr(w.p)}</span></div>) : <div className="av-empty">No winners yet</div>)}
      </section><footer className="av-footer">Simulated player activity · <a href="/responsible-gambling">Responsible Gambling</a></footer>
    </div>{toast && <div role="status" className="av-toast">{toast}</div>}
  </main>;
};
