import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { aviatorService } from '../services/aviatorService';
import './AviatorPage.css';

type AnyRow = Record<string, any>;
type Phase = 'waiting' | 'flying' | 'crashed';
type GameState = { conn: boolean; phase: Phase; rid: number; growth: number; countdown: number; countdown_total: number; elapsed: number; history: number[]; online: number; balance: number; mine: AnyRow[]; list: AnyRow[]; count: number; target: number; total: number; top: AnyRow[]; crash: number | null; wagering_enabled: boolean; bots: AnyRow[]; auto_bets: AnyRow[] };
type Status = 'connecting' | 'connected' | 'reconnecting' | 'failed';
const initial: GameState = { conn: false, phase: 'waiting', rid: 0, growth: .1, countdown: 6, countdown_total: 6, elapsed: 0, history: [], online: 0, balance: 0, mine: [], list: [], count: 0, target: 0, total: 0, top: [], crash: null, wagering_enabled: true, bots: [], auto_bets: [] };
const fmt = (n: number) => Number(n || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const inr = (n: number) => `₹${fmt(n)}`;
const multColor = (n: number) => n < 2 ? 'm-blue' : n < 10 ? 'm-violet' : 'm-pink';
const avatarColors = ['#3b4a5a', '#2f6fa8', '#d9a21b', '#8a3b3b', '#3b8a5a'];
const avatarBg = (name = '') => avatarColors[[...name].reduce((a, c) => a + c.charCodeAt(0), 0) % avatarColors.length];
const curvePoint = (p: number) => ({ x: 8 + p * 300, y: 292 - Math.pow(p, .75) * 190 });
const curvePath = (p: number) => Array.from({ length: 25 }, (_, i) => { const c = curvePoint((p * i) / 24); return `${i ? 'L' : 'M'}${c.x.toFixed(1)} ${c.y.toFixed(1)}`; }).join(' ');

const Avatars: React.FC<{ names?: string[] }> = ({ names = ['a', 'b', 'c'] }) => <span className="av-avatars">{names.slice(0, 3).map((n, i) => <i key={i} style={{ background: avatarBg(n) }}>{(n[0] || '?').toUpperCase()}</i>)}</span>;

type PanelBet = { panel: number; round_id: number; amount: number; auto_cashout?: number | null; cashout_multiplier?: number | null; payout?: number; status: string };
type PanelProps = { panel: 1 | 2; state: GameState; multiplier: number; bet?: PanelBet; busy: boolean; onAction: (action: 'bet' | 'cancel' | 'cashout', panel: 1 | 2, amount: number, auto: number | null) => void; onAuto: (panel: 1 | 2, payload: AnyRow) => void; auto?: AnyRow };
const BetPanel: React.FC<PanelProps> = ({ panel, state, multiplier, bet, busy, onAction, onAuto, auto }) => {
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
      <span>{busy && <i className="av-action-spinner" aria-hidden="true" />}{busy ? 'Processing…' : label}</span><span>{active ? inr(bet!.amount * multiplier) : canCancel ? inr(bet!.amount) : inr(amount)}</span>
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
  const ws = useRef<WebSocket | null>(null);
  const sync = useRef({ elapsed: 0, at: 0 });
  const [now, setNow] = useState(0);
  const [busy, setBusy] = useState<Record<number, boolean>>({});
  const phaseRef = useRef<Phase>('waiting');
  const actionLocks = useRef(new Set<number>());
  const actionWaiters = useRef(new Map<string, { resolve: (value: AnyRow | null) => void; reject: (error: Error) => void; timer: ReturnType<typeof setTimeout> }>());
  const running = s.phase === 'flying';
  const multiplier = running ? Math.exp(s.growth * (sync.current.elapsed + Math.max(0, now - sync.current.at) / 1000)) : s.phase === 'crashed' ? s.crash || 1 : 1;

  const resync = useCallback(async () => {
    try {
      const [state, previous] = await Promise.all([aviatorService.state(), aviatorService.myBets()]);
      const d = state?.data || state;
      const rows = previous?.data?.bets || previous?.bets || [];
      const phase = (d.phase || 'waiting') as Phase;
      phaseRef.current = phase;
      sync.current = { elapsed: Number(d.elapsed || 0), at: performance.now() };
      setS(v => ({ ...v, ...d, mine: d.mine || rows.slice(0, 2), phase, conn: true }));
    } catch (e: any) { setToast(e?.message || 'Could not resync Aviator state.'); }
  }, []);
  useEffect(() => { if (!isLoading && !isAuthenticated) navigate('/login', { replace: true }); }, [isAuthenticated, isLoading, navigate]);

  useEffect(() => {
    if (!isAuthenticated) return;
    let stopped = false, retries = 0;
    let retryTimer: ReturnType<typeof setTimeout>, connectTimer: ReturnType<typeof setTimeout>, stableTimer: ReturnType<typeof setTimeout>;
    const connect = async () => {
      if (stopped) return;
      setConnectionStatus(retries ? 'reconnecting' : 'connecting');
      let endpoint: URL;
      try {
        const { ticket } = await aviatorService.wsTicket();
        if (stopped) return;
        endpoint = new URL(import.meta.env.VITE_WS_URL || 'wss://mab-7lc3.onrender.com/ws');
        endpoint.pathname = '/api/v1/aviator/ws';
        endpoint.search = new URLSearchParams({ ticket }).toString();
        endpoint.protocol = endpoint.protocol === 'https:' ? 'wss:' : endpoint.protocol === 'http:' ? 'ws:' : endpoint.protocol;
      } catch (error: any) {
        if (stopped) return;
        setConnectionStatus('reconnecting');
        setToast(error?.message || 'Could not authorize the Aviator connection.');
        const delay = Math.min(30000, 500 * 2 ** Math.min(retries, 6)); retries++;
        retryTimer = setTimeout(() => void connect(), delay);
        return;
      }
      const socket = new WebSocket(endpoint.toString()); ws.current = socket;
      connectTimer = setTimeout(() => { if (socket.readyState === WebSocket.CONNECTING) socket.close(); }, 10000);
      socket.onopen = () => { clearTimeout(connectTimer); retries = 0; setConnectionStatus('connected'); setS(v => ({ ...v, conn: true })); void resync(); stableTimer = setTimeout(() => { retries = 0; }, 10000); };
      socket.onclose = event => {
        clearTimeout(connectTimer); clearTimeout(stableTimer); setS(v => ({ ...v, conn: false })); setBusy({});
        if (stopped) return;
        if ([1008, 4401, 4403].includes(event.code)) { setConnectionStatus('failed'); setToast('Aviator connection rejected. Check sign-in and account eligibility.'); return; }
        setConnectionStatus('reconnecting'); const delay = Math.min(30000, 500 * 2 ** Math.min(retries, 6)) + Math.floor(Math.random() * 500); retries++; retryTimer = setTimeout(() => void connect(), delay);
      };
      socket.onerror = () => { setConnectionStatus('reconnecting'); socket.close(); };
      socket.onmessage = event => {
        let d: AnyRow; try { d = JSON.parse(event.data); } catch { return; }
        if (d.code === 'AVIATOR_ME') d = { ...d.data, t: 'me' };
        if (d.code === 'AVIATOR_BETS') d = { ...d.data, t: 'bets' };
        if (d.code === 'UPD_BALANCE') { setS(v => ({ ...v, balance: Number(d.data?.cash ?? v.balance) })); return; }
        if (d.code === 'AVIATOR_EVENT') { if (d.data?.event === 'cashout' && d.data.user_id) setToast('You have cashed out!'); return; }
        if (d.request_id && (d.t === 'ack' || d.t === 'err')) {
          const pending = actionWaiters.current.get(d.request_id);
          if (pending) {
            clearTimeout(pending.timer);
            actionWaiters.current.delete(d.request_id);
            if (d.t === 'ack') pending.resolve(d.data || null);
            else pending.reject(new Error(d.msg || 'Aviator action failed.'));
          }
          return;
        }
        if (d.t === 'state') {
          const phase = (d.phase || 'waiting') as Phase; phaseRef.current = phase;
          sync.current = { elapsed: Number(d.elapsed || 0), at: performance.now() };
          setS(v => ({ ...v, ...d, phase, conn: true }));
        } else if (d.t === 'tick' && phaseRef.current === 'flying') {
          const at = performance.now(); const predicted = sync.current.elapsed + Math.max(0, at - sync.current.at) / 1000;
          sync.current = { elapsed: Math.max(Number(d.t_seconds || 0), predicted), at };
        } else if (d.t === 'me') setS(v => ({ ...v, balance: Number(d.balance ?? v.balance), mine: d.mine || v.mine, auto_bets: d.auto_bets || v.auto_bets }));
        else if (d.t === 'bets') setS(v => ({ ...v, list: d.list || [], count: d.count || 0, target: d.target || v.target, total: Number(d.total || 0) }));
        else if (d.t === 'err') { if (d.slot) setBusy(v => ({ ...v, [d.slot]: false })); setToast(d.msg || 'Aviator request failed.'); }
      };
    };
    void resync(); void connect();
    return () => { stopped = true; clearTimeout(retryTimer); clearTimeout(connectTimer); clearTimeout(stableTimer); ws.current?.close(); ws.current = null; };
  }, [isAuthenticated, resync]);

  useEffect(() => { if (!running) return; let frame = 0; const loop = () => { setNow(performance.now()); frame = requestAnimationFrame(loop); }; frame = requestAnimationFrame(loop); return () => cancelAnimationFrame(frame); }, [running]);
  useEffect(() => { if (!toast) return; const id = setTimeout(() => setToast(''), 3500); return () => clearTimeout(id); }, [toast]);
  useEffect(() => { if (tab === 'Top') void aviatorService.top('day').then(r => setS(v => ({ ...v, top: (r?.data || r)?.top || [] }))).catch(() => {}); if (tab === 'Previous') void aviatorService.history().then(r => { const rows = (r?.data || r)?.rounds || []; setS(v => ({ ...v, history: rows.map((x: AnyRow) => Number(x.crash)) })); }).catch(() => {}); }, [tab]);

  const progress = running ? Math.min(1, Math.log(Math.max(multiplier, 1)) / Math.log(10)) : 0;
  const tip = useMemo(() => curvePoint(progress), [progress]); const path = useMemo(() => curvePath(progress), [progress]);
  const balance = s.conn ? s.balance : Number(wallet?.cash ?? wallet?.balance ?? 0);
  const idle = s.phase === 'waiting';
  const sendSocketAction = (requestId: string, data: AnyRow): Promise<AnyRow | null> => {
    const socket = ws.current;
    if (!socket || socket.readyState !== WebSocket.OPEN) return Promise.resolve(null);
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => { actionWaiters.current.delete(requestId); resolve(null); }, 700);
      actionWaiters.current.set(requestId, { resolve, reject, timer });
      try { socket.send(JSON.stringify({ ...data, request_id: requestId })); }
      catch { clearTimeout(timer); actionWaiters.current.delete(requestId); resolve(null); }
    });
  };
  const onPanelAction = async (action: 'bet' | 'cancel' | 'cashout', panel: 1 | 2, amount: number, autoCashout: number | null) => {
    if (actionLocks.current.has(panel)) return;
    actionLocks.current.add(panel); setBusy(v => ({ ...v, [panel]: true }));
    const idempotency_key = crypto.randomUUID();
    const queuedTarget = action === 'bet' && (s.phase === 'flying' || s.phase === 'crashed');
    const targetRound = action === 'bet' ? s.rid + (queuedTarget ? 1 : 0) : s.mine.find(b => b.panel === panel && ['queued', 'pending'].includes(b.status))?.round_id ?? s.rid;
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
      : { t: action, slot: panel, idempotency_key };
    try {
      let result = await sendSocketAction(idempotency_key, request);
      if (!result) {
        if (action === 'bet') result = await aviatorService.bet({ slot: panel, amount, auto_cashout: autoCashout, idempotency_key });
        else if (action === 'cancel') result = await aviatorService.cancel({ slot: panel, idempotency_key });
        else result = await aviatorService.cashout({ slot: panel, idempotency_key });
      }
      if (result?.bet) {
        setS(v => ({ ...v, balance: Number(result.balance ?? v.balance),
          mine: [...v.mine.filter(b => !(b.panel === panel && b.round_id === result.bet.round_id)), result.bet] }));
      }
      if (action === 'cashout') setToast('You have cashed out!');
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
  return <main className={`aviator-page ${running ? (multiplier > 10 ? 'av-high' : 'av-low') : ''}`}>
    <div className="aviator-shell">
      <header className="av-header"><div className="av-logo">Aviator</div><div className="av-balance"><b>{inr(balance)}</b><button aria-label={mute ? 'Enable sound' : 'Mute sound'} onClick={() => setMute(v => !v)}>{mute ? '♪̸' : '♪'}</button></div></header>
      <div className="av-history" aria-label="Recent multipliers">{s.history.slice(0, 8).map((m, i) => <span key={`${s.rid}-${i}`} className={multColor(m)}>{m.toFixed(2)}x</span>)}<button className="av-history-more" aria-label="Round history" onClick={() => setTab('Previous')}>···</button></div>
      <section className={`av-stage ${running ? 'flying' : ''} ${s.phase === 'crashed' ? 'crashed' : ''}`}><div className="av-rays" />{running && <div className="av-glow" />}
        <svg className="av-curve" viewBox="0 0 360 300" preserveAspectRatio="none" aria-hidden="true">{running && <><path d={`${path} L${tip.x.toFixed(1)} 300 L8 300 Z`} className="fill" /><path d={path} className="line" /></>}</svg>
        {idle && <div className="av-center av-wait"><div className="av-wordmark">Aviator</div><div className="av-wait-text">WAITING FOR NEXT ROUND</div><div className="av-bar"><i style={{ width: `${Math.max(0, Math.min(100, (s.countdown / Math.max(s.countdown_total, .01)) * 100))}%` }} /></div></div>}
        {running && <div className="av-center av-mult">{multiplier.toFixed(2)}x</div>}{s.phase === 'crashed' && <div className="av-center av-away"><span>FLEW AWAY!</span><strong>{(s.crash || 1).toFixed(2)}x</strong></div>}
        <div className={`av-plane ${s.phase === 'crashed' ? 'gone' : ''}`} aria-hidden="true" style={running ? { left: `${tip.x / 360 * 100}%`, bottom: `${(300 - tip.y) / 300 * 100}%` } : idle ? { left: '1%', bottom: '2%' } : undefined}><img className="f1" src="/images/games/plane.png" alt="" draggable={false} /><img className="f2" src="/images/games/plane1.png" alt="" draggable={false} /></div>
        <div className="av-online"><Avatars names={names} /><span>{s.online}</span></div>{connectionStatus !== 'connected' && <div className={`av-conn ${connectionStatus}`} role="status">{connectionStatus === 'connecting' ? 'Connecting…' : connectionStatus === 'reconnecting' ? 'Reconnecting…' : 'Connection rejected'}</div>}
      </section>
      <div className="av-panels">{([1, 2] as const).map(panel => { const bets = s.mine.filter(b => b.panel === panel && b.round_id >= s.rid && b.status !== 'cancelled'); const bet = bets.find(b => b.round_id === s.rid && b.status === 'active') || bets.find(b => b.status === 'queued') || bets.find(b => b.round_id === s.rid && ['pending', 'active'].includes(b.status)) || bets[0]; return <BetPanel key={panel} panel={panel} state={s} multiplier={multiplier} bet={bet as PanelBet | undefined} busy={!!busy[panel]} onAction={onPanelAction} onAuto={onAuto} auto={s.auto_bets.find(b => b.slot === panel)} />; })}</div>
      <section className="av-bets"><div className="av-seg av-seg-tabs">{['All Bets', 'Previous', 'Top'].map(x => <button key={x} className={tab === x ? 'on' : ''} onClick={() => setTab(x)}>{x}</button>)}</div>
        {tab === 'All Bets' && <><div className="av-sum"><div><Avatars names={names} /><span className="av-count">{Math.min(s.count, s.target || s.count)}/{s.target || s.count} Bets</span></div><div className="av-total"><b>{inr(s.total)}</b><span>Total win INR</span></div></div><div className="av-progress"><i style={{ width: `${s.target ? Math.min(100, s.count / s.target * 100) : 0}%` }} /></div><div className="av-row av-row-head"><span>Player</span><span>Bet INR</span><span>X</span><span>Win INR</span></div>{s.list.map((b, i) => <div key={b.id || b.id === 0 ? b.id : i} className={`av-row ${b.m ? 'won' : ''} ${b.simulated ? 'simulated' : ''}`}><span className="u"><i style={{ background: avatarBg(b.u) }} />{b.u}{b.simulated ? ' · Simulated' : ''}</span><span>{inr(b.a)}</span><span>{b.m ? `${Number(b.m).toFixed(2)}x` : '—'}</span><span>{b.m ? inr(b.p) : '—'}</span></div>)}</>}
        {tab === 'Previous' && <div className="av-prev">{s.history.map((m, i) => <span key={i} className={multColor(m)}>{m.toFixed(2)}x</span>)}{s.mine.map((b, i) => <div className="av-row" key={b.id || i}><span className="u">You · Round {b.round_id}</span><span>{inr(b.amount)}</span><span>{b.cashout_multiplier ? `${Number(b.cashout_multiplier).toFixed(2)}x` : b.status}</span><span>{inr(b.payout)}</span></div>)}</div>}
        {tab === 'Top' && (s.top.length ? s.top.map((w, i) => <div key={i} className="av-row"><span className="u"><i style={{ background: avatarBg(w.u) }} />{w.u}</span><span>{inr(w.amount)}</span><span>{Number(w.m).toFixed(2)}x</span><span>{inr(w.p)}</span></div>) : <div className="av-empty">No winners yet</div>)}
      </section><footer className="av-footer">Simulated player activity · <a href="/responsible-gambling">Responsible Gambling</a></footer>
    </div>{toast && <div role="status" className="av-toast">{toast}</div>}
  </main>;
};
