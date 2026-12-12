import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { aviatorService } from '../services/aviatorService';
import { walletService } from '../services/walletService';
import { actionMessage, actionState, applyWalletSnapshot, formatWalletCash, showLoginPrompt, walletSnapshot } from '../services/aviatorWallet.mjs';
import type { MainWalletSnapshot } from '../services/aviatorWallet.mjs';
import { aviatorServerNow } from '../services/aviator_clockSync.mjs';
import { useAviatorGameSocket } from './aviator_useGameSocket';
import './AviatorPage.css';

type AnyRow = Record<string, any>;
type Phase = 'waiting' | 'flying' | 'crashed';
type GameState = { conn: boolean; phase: Phase; rid: number; growth: number; ts: number; ends_ts: number; countdown: number; countdown_total: number; elapsed: number; history: number[]; online: number; mine: AnyRow[]; list: AnyRow[]; count: number; target: number; total: number; top: AnyRow[]; crash: number | null; wagering_enabled: boolean; bots: AnyRow[]; auto_bets: AnyRow[]; wallet_mode?: 'legacy' | 'main' };
type Status = 'connecting' | 'connected' | 'reconnecting' | 'failed';
const initial: GameState = { conn: false, phase: 'waiting', rid: 0, growth: .1, ts: 0, ends_ts: 0, countdown: 6, countdown_total: 6, elapsed: 0, history: [], online: 0, mine: [], list: [], count: 0, target: 0, total: 0, top: [], crash: null, wagering_enabled: true, bots: [], auto_bets: [] };
const fmt = (n: number) => Number(n || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const inr = (n: number) => `₹${fmt(n)}`;
const multColor = (n: number) => n < 2 ? 'm-blue' : n < 10 ? 'm-violet' : 'm-pink';
const avatarColors = ['#3b4a5a', '#2f6fa8', '#d9a21b', '#8a3b3b', '#3b8a5a'];
const avatarBg = (name = '') => avatarColors[[...name].reduce((a, c) => a + c.charCodeAt(0), 0) % avatarColors.length];

/* ------------------------------------------------------------------ */
/* Flight path model                                                   */
/*                                                                     */
/* The path is defined by its heading angle θ(u), where u = ln(mult).  */
/* It starts at 20° and bends smoothly upward as the multiplier grows  */
/* (~53° at 50x). The path is integrated from θ so the plane's         */
/* rotation is always the tangent of the drawn curve.                  */
/* Tune the look with the constants below.                             */
/* ------------------------------------------------------------------ */
const MAX_MULTIPLIER = 50;                      // unchanged display cap from the original code
const LN_MAX = Math.log(MAX_MULTIPLIER);
const THETA_START = (20 * Math.PI) / 180;       // initial climb angle
const THETA_GAIN = (38 * Math.PI) / 180;        // extra bend (20° -> ~58° asymptote)
const THETA_TAU = 2.0;                          // how quickly it bends (in ln-multiplier units)
const PLANE_ROTATION_OFFSET = 0;                // radians; adjust if plane.png is not drawn nose-right
const PATH_STEPS = 56;
const RAY_WEDGE = Math.PI / 12;                 // 15° light / 15° dark wedges
const RAY_PERIOD = RAY_WEDGE * 2;               // pattern repeats every 30°, so wrapping is seamless
const RAY_SPEED = (9 * Math.PI) / 180;          // background rotation, radians per second
const PROP_FRAME_MS = 40;                       // propeller sprite swap interval while flying
const smoothstep = (t: number) => { const x = Math.max(0, Math.min(1, t)); return x * x * (3 - 2 * x); };
const thetaAt = (u: number) => THETA_START + THETA_GAIN * (1 - Math.exp(-u / THETA_TAU));
const multiplierAt = (st: GameState) => st.phase === 'flying' && st.ts > 0
  ? Math.min(MAX_MULTIPLIER, Math.exp(st.growth * Math.max(0, (aviatorServerNow() - st.ts) / 1000)))
  : 1;

const dedupeRows = (rows: AnyRow[]) => {
  const seen = new Set<string>();
  return rows.filter(r => {
    if (r?.id == null) return true;
    const key = String(r.id);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
};

const Avatars: React.FC<{ names?: string[] }> = ({ names = ['a', 'b', 'c'] }) => <span className="av-avatars">{names.slice(0, 3).map((n, i) => <i key={i} style={{ background: avatarBg(n) }}>{(n[0] || '?').toUpperCase()}</i>)}</span>;

type PanelBet = { id?: string | number; panel: number; round_id: number; amount: number; auto_cashout?: number | null; cashout_multiplier?: number | null; payout?: number; status: string };
type PanelKind = 'bet' | 'cancel' | 'cashout' | 'done';
type PanelProps = { panel: 1 | 2; phase: Phase; rid: number; wagering: boolean; bet?: PanelBet; potentialRef: React.Ref<HTMLSpanElement>; onAction: (action: 'bet' | 'cancel' | 'cashout', panel: 1 | 2, amount: number, auto: number | null) => void; onAuto: (panel: 1 | 2, payload: AnyRow) => void; auto?: AnyRow };
const BetPanel = React.memo(function BetPanel({ panel, phase, rid, wagering, bet, potentialRef, onAction, onAuto, auto }: PanelProps) {
  const [amount, setAmount] = useState(panel === 1 ? 1000 : 100);
  const [mode, setMode] = useState<'Bet' | 'Auto'>('Bet');
  const [autoCashout, setAutoCashout] = useState('2.00');
  const [autoEnabled, setAutoEnabled] = useState(false);
  const [stopOnWin, setStopOnWin] = useState('');
  const [stopOnLoss, setStopOnLoss] = useState('');
  const [rounds, setRounds] = useState('');
  const updateAmount = (v: number) => setAmount(Math.max(1, Math.min(5000, Math.round(v * 100) / 100)));

  // The button is a pure function of (bet status, round, phase) so colour and label can never disagree.
  const status = bet?.status;
  const flying = phase === 'flying';
  const inCurrentRound = !!bet && bet.round_id === rid;
  // A bet that is still "pending" when its round takes off is treated as live so Cash Out appears instantly.
  const cashable = flying && inCurrentRound && (status === 'active' || status === 'pending');
  const cancellable = !cashable && (status === 'pending' || status === 'queued');
  const kind: PanelKind = cashable ? 'cashout' : cancellable ? 'cancel' : bet ? 'done' : 'bet';
  const label = kind === 'cashout' ? 'Cash Out' : kind === 'cancel' ? 'Cancel' : kind === 'bet' ? 'Bet'
    : status === 'won' ? 'Cashed Out' : status === 'lost' ? 'Round Lost' : 'Round Ended';
  const canAct = wagering && kind !== 'done';
  const potential = kind === 'done'
    ? inr(status === 'won' ? Number(bet?.payout ?? 0) : Number(bet?.amount ?? 0))
    : kind === 'bet' ? inr(amount) : inr(Number(bet?.amount ?? 0));
  const doAction = () => { if (!canAct ) return; onAction(kind, panel, amount, mode === 'Auto' && autoCashout ? Number(autoCashout) : null); };
  const toggleAuto = (enabled: boolean) => { setAutoEnabled(enabled); onAuto(panel, { enabled, amount, auto_cashout: autoCashout ? Number(autoCashout) : null, stop_on_win: stopOnWin ? Number(stopOnWin) : null, stop_on_loss: stopOnLoss ? Number(stopOnLoss) : null, rounds: rounds ? Number(rounds) : null }); };
  return <section className="av-panel">
    <div className="av-seg av-seg-mode">{(['Bet', 'Auto'] as const).map(x => <button key={x} className={mode === x ? 'on' : ''} onClick={() => setMode(x)}>{x}</button>)}</div>
    <div className="av-panel-row"><div className="av-stake">
      <div className="av-stepper"><button disabled={!!bet} aria-label="Decrease bet by 100" onClick={() => updateAmount(amount - 100)}>−</button><strong>{fmt(bet?.amount ?? amount)}</strong><button disabled={!!bet} aria-label="Increase bet by 100" onClick={() => updateAmount(amount + 100)}>+</button></div>
      <div className="av-quick">{[100, 500, 1000, 2000].map(v => <button key={v} disabled={!!bet} onClick={() => updateAmount(v)}>{v}</button>)}</div>
    </div><div className="av-bet-wrap">{status === 'queued' && <div className="av-queued-note">Waiting for Next Round</div>}<button className={`av-bet av-bet--${kind}`} disabled={!canAct} onClick={doAction}>
      <span>{label}</span><span ref={potentialRef} className="av-potential" data-stake={kind === 'cashout' ? bet!.amount : undefined}>{potential}</span>
    </button></div></div>
    {mode === 'Auto' && <div className="av-auto-controls">
      <label><input type="checkbox" checked={autoEnabled || !!auto?.enabled} onChange={e => toggleAuto(e.target.checked)} /> Auto Bet</label>
      <label>Auto Cash Out <input aria-label="Auto cashout multiplier" value={autoCashout} onChange={e => setAutoCashout(e.target.value)} onBlur={() => autoEnabled && toggleAuto(true)} inputMode="decimal" /> x</label>
      <label>Stop on win ₹<input value={stopOnWin} onChange={e => setStopOnWin(e.target.value)} onBlur={() => autoEnabled && toggleAuto(true)} inputMode="decimal" /></label>
      <label>Stop on loss ₹<input value={stopOnLoss} onChange={e => setStopOnLoss(e.target.value)} onBlur={() => autoEnabled && toggleAuto(true)} inputMode="decimal" /></label>
      <label>Rounds <input value={rounds} onChange={e => setRounds(e.target.value)} onBlur={() => autoEnabled && toggleAuto(true)} inputMode="numeric" /></label>
    </div>}
  </section>;
});

type TableProps = { list: AnyRow[]; count: number; target: number; total: number; rid: number; connected: boolean };
const BetsTable = React.memo(function BetsTable({ list, count, target, total, rid, connected }: TableProps) {
  const names = list.map(b => b.u).filter(Boolean);
  return <>
    <div className="av-sum"><div><Avatars names={names} /><span className="av-count">{Math.min(count, target || count)}/{target || count} Bets{rid > 0 ? ` · Round #${rid}` : ''}</span></div><div className="av-total"><b>{inr(total)}</b><span>Total win INR</span></div></div>
    <div className="av-progress"><i style={{ width: `${target ? Math.min(100, count / target * 100) : 0}%` }} /></div>
    <div className="av-row av-row-head"><span>Player</span><span>Bet INR</span><span>X</span><span>Win INR</span></div>
    {list.length === 0 && <div className="av-empty">{connected ? 'No bets in this round yet' : 'Loading bets…'}</div>}
    {list.map((b, i) => <div key={b.id != null ? b.id : `${b.u}-${i}`} className={`av-row ${b.m ? 'won' : ''} ${b.simulated ? 'simulated' : ''}`}><span className="u"><i style={{ background: avatarBg(b.u) }} />{b.u ?? '—'}{b.simulated ? ' · Simulated' : ''}</span><span>{inr(Number(b.a))}</span><span>{b.m ? `${Number(b.m).toFixed(2)}x` : '—'}</span><span>{b.m ? inr(Number(b.p)) : '—'}</span></div>)}
  </>;
});

export const AviatorPage: React.FC = () => {
  const { isAuthenticated, isLoading } = useAuth();
  const [s, setS] = useState(initial);
  const [mainWallet, setMainWallet] = useState<MainWalletSnapshot | null>(null);
  const [cashoutCreditPending, setCashoutCreditPending] = useState(false);
  const [toast, setToast] = useState('');
  const [connectionStatus, setConnectionStatus] = useState<Status>('connecting');
  const [tab, setTab] = useState('All Bets');
  const [mute, setMute] = useState(true);
  const [ping, setPing] = useState(0);
  const [topLoading, setTopLoading] = useState(false);
  const stageCanvasRef = useRef<HTMLCanvasElement>(null);
  const multiplierTextRef = useRef<HTMLSpanElement>(null);
  const countdownBarRef = useRef<HTMLElement>(null);
  const rootRef = useRef<HTMLElement>(null);
  const potentialRefs = useRef<Record<1 | 2, HTMLSpanElement | null>>({ 1: null, 2: null });
  const actionLocks = useRef(new Set<number>());
  const pendingActionKeys = useRef(new Map<string, string>());
  // Latest state for the animation loop and action handlers (avoids restarting the RAF loop on every update).
  const sRef = useRef(s);
  sRef.current = s;
  const mainWalletRef = useRef<MainWalletSnapshot | null>(null);
  const pendingCashoutVersion = useRef<number | null>(null);
  const acceptWalletSnapshot = useCallback((incoming: MainWalletSnapshot | null) => {
    if (!incoming) return;
    const current = mainWalletRef.current;
    const next = applyWalletSnapshot(current, incoming);
    if (next !== current) {
      mainWalletRef.current = next;
      setMainWallet(next);
    }
    if (pendingCashoutVersion.current != null && incoming.version > pendingCashoutVersion.current) {
      pendingCashoutVersion.current = null;
      setCashoutCreditPending(false);
      setToast('Cashout credit confirmed in your main wallet.');
    }
  }, []);
  // Wins applied locally (own cash-out) that a slightly older server "bets" broadcast must not revert.
  const localWins = useRef(new Map<string, { m: number; p: number }>());
  const running = s.phase === 'flying';
  const potentialSetters = useMemo(() => ({
    1: (node: HTMLSpanElement | null) => { potentialRefs.current[1] = node; },
    2: (node: HTMLSpanElement | null) => { potentialRefs.current[2] = node; },
  }), []);

  const resync = useCallback(async () => {
    try {
      const state = await aviatorService.state();
      const d = state?.data || state;
      const { balance: _aviatorBalance, ...stateWithoutAviatorBalance } = d;
      const phase = (d.phase || 'waiting') as Phase;
      setS(v => ({ ...v, ...stateWithoutAviatorBalance, phase, conn: true }));
    } catch (e: any) { setToast(e?.message || 'Could not resync Aviator state.'); }
  }, []);
  const refreshMainWallet = useCallback(async () => {
    const snapshot = walletSnapshot(await walletService.getBalanceSnapshot());
    if (!snapshot) throw new Error('Main wallet balance could not be verified.');
    acceptWalletSnapshot(snapshot);
  }, [acceptWalletSnapshot]);
  useEffect(() => {
    if (!isAuthenticated) return;
    void refreshMainWallet().catch((error: any) => setToast(error?.message || 'Could not load the main wallet balance.'));
  }, [isAuthenticated, refreshMainWallet]);
  // Reconcile at every round boundary as well as on actions. Losses do not post a
  // second debit (the stake was debited at placement), but the next round must
  // still start from the latest committed main-wallet snapshot.
  useEffect(() => {
    if (!isAuthenticated || s.rid <= 0) return;
    void refreshMainWallet().catch(() => {});
  }, [isAuthenticated, s.rid, refreshMainWallet]);
  useEffect(() => { localWins.current.clear(); }, [s.rid]);

  const { sendAction: sendSocketAction } = useAviatorGameSocket({
    enabled: isAuthenticated,
    resync,
    onState: data => {
      const { balance: _aviatorBalance, ...stateWithoutAviatorBalance } = data;
      setS(value => ({ ...value, ...stateWithoutAviatorBalance, phase: (data.phase || 'waiting') as Phase, conn: true }));
    },
    onMessage: data => {
      if (data.t === 'wallet') {
        const incoming = walletSnapshot(data.data);
        if (incoming) acceptWalletSnapshot(incoming);
        else void refreshMainWallet().catch(() => {});
      }
      else if (data.t === 'event' && data.event === 'cashout') setToast('You have cashed out!');
      else if (data.t === 'me') setS(value => ({ ...value, mine: data.mine || value.mine, auto_bets: data.auto_bets || value.auto_bets }));
      else if (data.t === 'bets') {
        // Authoritative list from the server: de-duplicate by id and keep a just-made local win
        // until the server list catches up, so the row never flickers back to "no win".
        const rows = dedupeRows(data.list || []).map(r => {
          const key = r.id != null ? String(r.id) : '';
          const w = key ? localWins.current.get(key) : undefined;
          if (!w) return r;
          if (r.m) { localWins.current.delete(key); return r; }
          return { ...r, m: w.m, p: w.p };
        });
        setS(value => ({ ...value, list: rows, count: data.count || 0, target: data.target || value.target, total: Number(data.total || 0) }));
      }
    },
    setStatus: setConnectionStatus,
    setConnected: connected => setS(value => ({ ...value, conn: connected })),
    setToast,
    setPing,
    onClosed: () => {},
  });

  /* ------------------ stage canvas: rays + flight + plane ------------------ */
  // One requestAnimationFrame loop for the whole page lifetime. It reads the latest round state from a ref,
  // so it is never restarted by state updates and can never be duplicated.
  useEffect(() => {
    const canvas = stageCanvasRef.current;
    const context = canvas?.getContext('2d');
    if (!canvas || !context) return;
    const planeA = new Image(); planeA.src = '/images/games/plane.png';    // propeller frame A (also the parked frame)
    const planeB = new Image(); planeB.src = '/images/games/plane1.png';   // propeller frame B
    const reduceMotion = typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const wx = new Float64Array(PATH_STEPS + 1);
    const wy = new Float64Array(PATH_STEPS + 1);
    let width = 0, height = 0, frame = 0;
    let lastNow = performance.now();
    let prevPhase: Phase | null = null;
    let crashAt = 0, waitAt = 0;
    let camScale = 0;
    let rayPhase = 0;                         // persists across rounds: the background never "restarts"
    let last: { u: number; scale: number; pitch: number } | null = null;

    const resize = () => {
      const rect = canvas.getBoundingClientRect();
      width = rect.width; height = rect.height;
      const dpr = Math.max(1, window.devicePixelRatio || 1);
      canvas.width = Math.round(width * dpr); canvas.height = Math.round(height * dpr);
      context.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    const observer = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(resize) : null;
    observer?.observe(canvas);
    window.addEventListener('resize', resize);
    resize();

    const metrics = () => {
      const planeW = Math.max(60, Math.min(112, width * 0.2));
      const pad = planeW * 0.55;
      return { planeW, pad, availW: Math.max(1, width - pad * 2), availH: Math.max(1, height - pad * 2) };
    };
    // Sunburst anchored at the bottom-left corner. Radius exceeds the stage diagonal and the pattern period
    // is 30°, so the whole stage is always covered and the rotation wraps without any visible seam.
    const drawRays = () => {
      const radius = Math.hypot(width, height) * 1.05;
      context.fillStyle = 'rgba(255,255,255,0.05)';
      for (let k = -1; k <= 3; k++) {
        const a0 = -Math.PI / 2 + rayPhase + k * RAY_PERIOD;
        context.beginPath();
        context.moveTo(0, height);
        context.arc(0, height, radius, a0, a0 + RAY_WEDGE);
        context.closePath();
        context.fill();
      }
    };
    // Integrate the heading angle (midpoint rule) into world-space points.
    const integrate = (u: number) => {
      const du = u / PATH_STEPS;
      let x = 0, y = 0;
      wx[0] = 0; wy[0] = 0;
      for (let i = 1; i <= PATH_STEPS; i++) {
        const th = thetaAt(du * (i - 0.5));
        x += Math.cos(th) * du; y += Math.sin(th) * du;
        wx[i] = x; wy[i] = y;
      }
    };
    const drawFlight = (now: number, u: number, scale: number, curveAlpha: number, planeAlpha: number, shift: number, pitch: number, spin: boolean, slideX: number) => {
      const { planeW, pad } = metrics();
      const ox = pad, oy = height - pad;
      const line = new Path2D();
      line.moveTo(ox, oy);
      for (let i = 1; i <= PATH_STEPS; i++) line.lineTo(ox + wx[i] * scale, oy - wy[i] * scale);
      const ex = ox + wx[PATH_STEPS] * scale, ey = oy - wy[PATH_STEPS] * scale;
      if (u > 0.0005 && curveAlpha > 0) {
        context.save();
        context.globalAlpha = curveAlpha;
        const area = new Path2D(line);
        area.lineTo(ex, oy); area.closePath();
        const gradient = context.createLinearGradient(0, ey, 0, oy);
        gradient.addColorStop(0, 'rgba(229,5,57,.55)'); gradient.addColorStop(1, 'rgba(229,5,57,.04)');
        context.fillStyle = gradient; context.fill(area);
        context.strokeStyle = '#e50539'; context.lineWidth = 3.5; context.lineCap = 'round'; context.lineJoin = 'round';
        context.shadowColor = 'rgba(229,5,57,.75)'; context.shadowBlur = 10;
        context.stroke(line);
        context.restore();
      }
      if (planeAlpha <= 0) return;
      const useB = spin && Math.floor(now / PROP_FRAME_MS) % 2 === 1 && planeB.complete && planeB.naturalWidth > 0;
      const img = useB ? planeB : planeA;
      if (!img.complete || !img.naturalWidth) return;
      const ang = thetaAt(u);
      const forward = planeW * 0.18 + shift;
      const px = ex + Math.cos(ang) * forward + slideX, py = ey - Math.sin(ang) * forward;
      const ph = planeW * img.naturalHeight / img.naturalWidth;
      context.save();
      context.globalAlpha = planeAlpha;
      context.shadowColor = 'rgba(0,0,0,.55)'; context.shadowBlur = 8; context.shadowOffsetY = 3;
      context.translate(px, py);
      context.rotate(-pitch + PLANE_ROTATION_OFFSET);
      context.drawImage(img, -planeW / 2, -ph / 2, planeW, ph);
      context.restore();
    };

    const tick = (now: number) => {
      const dt = Math.min(0.1, Math.max(0, (now - lastNow) / 1000));
      lastNow = now;
      const st = sRef.current;
      if (st.phase !== prevPhase) {
        if (st.phase === 'crashed') crashAt = now;
        if (st.phase === 'flying') camScale = 0;
        if (st.phase === 'waiting') { last = null; waitAt = now; }
        prevPhase = st.phase;
      }
      const flying = st.phase === 'flying' && st.ts > 0 && width > 0 && height > 0;
      // Background spins only while a round is actually flying; it freezes on crash/waiting and resumes
      // from the same angle on the next round.
      if (flying && !reduceMotion) rayPhase = (rayPhase + dt * RAY_SPEED) % RAY_PERIOD;
      context.clearRect(0, 0, width, height);
      drawRays();

      if (flying) {
        const elapsed = Math.max(0, (aviatorServerNow() - st.ts) / 1000);
        const u = Math.min(LN_MAX, st.growth * elapsed);
        const multiplier = Math.exp(u);
        const text = `${multiplier.toFixed(2)}x`;
        if (multiplierTextRef.current && multiplierTextRef.current.textContent !== text) multiplierTextRef.current.textContent = text;
        rootRef.current?.classList.toggle('av-high', multiplier > 10);
        rootRef.current?.classList.toggle('av-low', multiplier <= 10);

        integrate(u);
        const { availW, availH } = metrics();
        const fit = 0.98 * Math.min(availW / Math.max(wx[PATH_STEPS], 1e-3), availH / Math.max(wy[PATH_STEPS], 1e-3));
        const base = availW * 0.3;                    // pixels per ln-unit before any zoom-out
        if (camScale <= 0 || camScale > base) camScale = base;
        // Camera eases (frame-rate independent) so zooming out as the plane climbs never jumps.
        camScale += (Math.min(base, fit) - camScale) * (1 - Math.exp(-dt * 6));
        const scale = Math.min(camScale, fit);        // hard guarantee the plane stays inside the stage
        // Plane levels in from its parked (flat) pose over the first 0.6s of flight, then follows the tangent exactly.
        const pitch = thetaAt(u) * smoothstep(elapsed / 0.6);
        last = { u, scale, pitch };
        drawFlight(now, u, scale, 1, 1, 0, pitch, true, 0);

        for (const panel of [1, 2] as const) {
          const payout = potentialRefs.current[panel];
          const stake = Number(payout?.dataset.stake || 0);
          if (payout && stake > 0) payout.textContent = inr(stake * multiplier);
        }
      } else if (st.phase === 'crashed' && last && width > 0) {
        // Propeller stops; plane accelerates away along its last heading and fades; curve stays faintly visible.
        const t = Math.min(1, (now - crashAt) / 900);
        integrate(last.u);
        drawFlight(now, last.u, last.scale, 1 - 0.55 * t, 1 - t, t * t * Math.max(width, height) * 0.9, last.pitch, false, 0);
        rootRef.current?.classList.remove('av-high');
      } else {
        // Waiting / preparing: plane is parked on the "runway", propeller still, sliding in after a crash.
        if (multiplierTextRef.current) multiplierTextRef.current.textContent = '1.00x';
        if (st.phase === 'waiting' && countdownBarRef.current) {
          const remaining = Math.max(0, (st.ends_ts - aviatorServerNow()) / 1000);
          const ratio = Math.max(0, Math.min(1, remaining / Math.max(st.countdown_total, 0.01)));
          countdownBarRef.current.style.width = `${ratio * 100}%`;
        }
        rootRef.current?.classList.remove('av-high');
        rootRef.current?.classList.remove('av-low');
        if (width > 0 && height > 0 && st.phase !== 'crashed') {
          const e = smoothstep((now - waitAt) / 600);
          integrate(0);
          drawFlight(now, 0, 0, 0, e, 0, 0, false, -(1 - e) * metrics().planeW * 1.2);
        }
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => { cancelAnimationFrame(frame); observer?.disconnect(); window.removeEventListener('resize', resize); };
  }, []);

  useEffect(() => { if (!toast || cashoutCreditPending) return; const id = setTimeout(() => setToast(''), 3500); return () => clearTimeout(id); }, [toast, cashoutCreditPending]);
  // Top / Previous refresh when opened and again whenever a round ends or restarts, so they never go stale.
  const crashed = s.phase === 'crashed';
  useEffect(() => { if (tab === 'Top') { setTopLoading(true); void aviatorService.top('day').then(r => setS(v => ({ ...v, top: (r?.data || r)?.top || [] }))).catch(() => {}).finally(() => setTopLoading(false)); } if (tab === 'Previous') void aviatorService.history().then(r => { const rows = (r?.data || r)?.rounds || []; setS(v => ({ ...v, history: rows.map((x: AnyRow) => Number(x.crash)) })); }).catch(() => {}); }, [tab, crashed]);

  const balance = mainWallet?.cash;
  const balanceText = balance == null ? '—' : formatWalletCash(balance) ?? '—';
  const idle = s.phase === 'waiting';

  // Reflect (or roll back) a win on the live winners table. Only touches a row that already exists
  // in the server-provided list (matched by bet id); it never invents a row.
  const patchWin = useCallback((id: any, mult: number | null, payout: number) => {
    if (id == null) return;
    const key = String(id);
    if (mult == null) localWins.current.delete(key); else localWins.current.set(key, { m: mult, p: payout });
    setS(v => {
      let delta = 0, hit = false;
      const list = v.list.map(r => {
        if (r.id == null || String(r.id) !== key) return r;
        hit = true;
        const prev = r.m ? Number(r.p || 0) : 0;
        delta = (mult == null ? 0 : payout) - prev;
        return { ...r, m: mult, p: mult == null ? 0 : payout };
      });
      return hit ? { ...v, list, total: Math.max(0, Number(v.total) + delta) } : v;
    });
  }, []);

  const onPanelAction = useCallback(async (action: 'bet' | 'cancel' | 'cashout', panel: 1 | 2, amount: number, autoCashout: number | null) => {
    if (actionLocks.current.has(panel)) return;          // silently ignore double-clicks while a request is in flight
    actionLocks.current.add(panel);
    const st = sRef.current;
    const queuedTarget = action === 'bet' && (st.phase === 'flying' || st.phase === 'crashed');
    const priorBet = action === 'bet' ? undefined : st.mine.find(b => b.panel === panel && (action === 'cashout'
      ? b.round_id === st.rid && ['active', 'pending'].includes(b.status)
      : ['queued', 'pending'].includes(b.status) && b.round_id >= st.rid));
    const targetRound = action === 'bet' ? st.rid + (queuedTarget ? 1 : 0) : priorBet?.round_id ?? st.rid;
    const actionIdentity = JSON.stringify([action, panel,
      action === 'bet' ? amount : null,
      action === 'bet' ? autoCashout : null,
      action === 'cashout' ? targetRound : null]);
    let idempotency_key = pendingActionKeys.current.get(actionIdentity);
    if (!idempotency_key) {
      idempotency_key = crypto.randomUUID();
      pendingActionKeys.current.set(actionIdentity, idempotency_key);
    }
    const optimisticId = `optimistic-${idempotency_key}`;
    // Bet state may update optimistically, but the displayed wallet balance never does.
    if (action === 'bet') {
      const optimistic = { id: optimisticId, panel, round_id: targetRound,
        amount, auto_cashout: autoCashout, status: queuedTarget ? 'queued' : 'pending', payout: 0 };
      setS(v => ({ ...v,
        mine: [...v.mine.filter(b => !(b.panel === panel && b.round_id === targetRound)), optimistic] }));
    } else if (action === 'cancel' && priorBet) {
      setS(v => ({ ...v,
        mine: v.mine.map(b => b.id === priorBet.id ? { ...b, status: 'cancelled', _opt: 'cancel' } : b) }));
    } else if (action === 'cashout' && priorBet) {
      setS(v => ({ ...v,
        mine: v.mine.map(b => b.id === priorBet.id ? { ...b, _opt: 'cashout' } : b) }));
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
      const disposition = actionState(result);
      if (disposition === 'pending') {
        if (action === 'cashout') {
          pendingCashoutVersion.current = mainWalletRef.current?.version ?? 0;
          setCashoutCreditPending(true);
        }
        setToast(actionMessage(result, action));
        void resync();
        void refreshMainWallet().catch(() => {});
        return;
      }
      if (disposition === 'rejected') {
        setS(v => ({ ...v, mine: v.mine.filter(b => b.id !== optimisticId).map(b =>
          priorBet && b.id === priorBet.id ? priorBet : b) }));
        setToast(actionMessage(result, action));
        void resync();
        void refreshMainWallet().catch(() => {});
        pendingActionKeys.current.delete(actionIdentity);
        return;
      }
      if (result?.bet) {
        setS(v => ({ ...v,
          mine: [...v.mine.filter(b => !(b.panel === panel && b.round_id === result.bet.round_id) && b.id !== optimisticId), result.bet] }));
        if (action === 'cashout' && result.bet.status === 'won') patchWin(result.bet.id ?? priorBet?.id, Number(result.bet.cashout_multiplier), Number(result.bet.payout));
      } else void resync();
      setToast(actionMessage(result, action));
      await refreshMainWallet().catch((error: any) => {
        setToast(`Action completed, but the main wallet could not be refreshed: ${error?.message || 'try again shortly.'}`);
      });
      pendingActionKeys.current.delete(actionIdentity);
    } catch (e: any) {
      // Roll back only the local bet row; the wallet amount always comes from the wallet endpoint/events.
      setS(v => {
        let { mine } = v;
        if (action === 'bet') {
          if (mine.some(b => b.id === optimisticId)) mine = mine.filter(b => b.id !== optimisticId);
        } else if (priorBet) {
          const cur = mine.find(b => b.id === priorBet.id);
          if (cur && cur._opt === action) {
            mine = mine.map(b => b.id === priorBet.id ? priorBet : b);
          }
        }
        return { ...v, mine,
          ...(action === 'cashout' && /too late|crashed/i.test(e?.message || '') ? { phase: 'crashed' as Phase } : {}) };
      });
      void resync();
      void refreshMainWallet().catch(() => {});
      if (action === 'cashout' && /decided.*credit pending|credit pending/i.test(e?.message || '')) {
        pendingCashoutVersion.current = mainWalletRef.current?.version ?? 0;
        setCashoutCreditPending(true);
        setToast(actionMessage({ state: 'credit_pending' }, action));
      } else {
        setToast(e?.message || 'Aviator action failed.');
      }
    } finally {
      actionLocks.current.delete(panel);
    }
  }, [sendSocketAction, patchWin, resync, refreshMainWallet]);
  const onAuto = useCallback(async (panel: 1 | 2, payload: AnyRow) => { try { await aviatorService.setAuto({ slot: panel, amount: Number(payload.amount ?? 100), enabled: !!payload.enabled, auto_cashout: payload.auto_cashout ?? null, stop_on_win: payload.stop_on_win ?? null, stop_on_loss: payload.stop_on_loss ?? null, rounds: payload.rounds ?? null }); await resync(); } catch (e: any) { setToast(e?.message || 'Auto bet settings could not be saved.'); } }, [resync]);
  if (isLoading) return <div className="min-h-[60vh]" />;
  if (showLoginPrompt(isLoading, isAuthenticated)) return <main className="aviator-page"><div className="aviator-shell"><section className="av-stage"><div className="av-center"><strong>Log in to play Aviator</strong><p>Sign in to see your wallet and place bets.</p><a href="/login">Log in</a></div></section></div></main>;
  const names = s.list.map(b => b.u).filter(Boolean);
  return <main ref={rootRef} className="aviator-page">
    <div className="aviator-shell">
      <header className="av-header"><div className="av-logo">Aviator</div><div className="av-balance"><span className="av-ping" title="WebSocket round-trip time">{ping} ms</span><b>{balanceText}</b><button aria-label={mute ? 'Enable sound' : 'Mute sound'} onClick={() => setMute(v => !v)}>{mute ? '♪̸' : '♪'}</button></div></header>
      <div className="av-history" aria-label="Recent multipliers">{s.history.slice(0, 8).map((m, i) => <span key={`${s.rid}-${i}`} className={multColor(m)}>{m.toFixed(2)}x</span>)}<button className="av-history-more" aria-label="Round history" onClick={() => setTab('Previous')}>···</button></div>
      <section className={`av-stage ${running ? 'flying' : ''} ${s.phase === 'crashed' ? 'crashed' : ''}`}>{running && <div className="av-glow" />}
        <canvas ref={stageCanvasRef} className="av-canvas" aria-label="Live Aviator flight curve" />
        {idle && <div className="av-center av-wait"><div className="av-wordmark">Aviator</div><div className="av-wait-text">WAITING FOR NEXT ROUND</div><div className="av-bar"><i ref={countdownBarRef} style={{ width: '0%' }} /></div></div>}
        {running && <div className="av-center av-mult"><span ref={multiplierTextRef}>1.00x</span></div>}{s.phase === 'crashed' && <div className="av-center av-away"><span>FLEW AWAY!</span><strong>{(s.crash || 1).toFixed(2)}x</strong></div>}
        <div className="av-online"><Avatars names={names} /><span>{s.online}</span></div>{connectionStatus !== 'connected' && <div className={`av-conn ${connectionStatus}`} role="status">{connectionStatus === 'connecting' ? 'Connecting…' : connectionStatus === 'reconnecting' ? 'Reconnecting…' : 'Connection rejected'}</div>}
      </section>
      <div className="av-panels">{([1, 2] as const).map(panel => { const bets = s.mine.filter(b => b.panel === panel && b.round_id >= s.rid && b.status !== 'cancelled'); const bet = bets.find(b => b.round_id === s.rid && b.status === 'active') || bets.find(b => b.status === 'queued') || bets.find(b => b.round_id === s.rid && ['pending', 'active'].includes(b.status)) || bets[0]; return <BetPanel key={panel} panel={panel} phase={s.phase} rid={s.rid} wagering={s.wagering_enabled} potentialRef={potentialSetters[panel]} bet={bet as PanelBet | undefined} onAction={onPanelAction} onAuto={onAuto} auto={s.auto_bets.find(b => b.slot === panel)} />; })}</div>
      {cashoutCreditPending && <div className="av-toast" role="status">Cashout decided; wallet credit pending. Waiting for the confirmed main wallet update.</div>}
      <section className="av-bets"><div className="av-seg av-seg-tabs">{['All Bets', 'Previous', 'Top'].map(x => <button key={x} className={tab === x ? 'on' : ''} onClick={() => setTab(x)}>{x}</button>)}</div>
        {tab === 'All Bets' && <BetsTable list={s.list} count={s.count} target={s.target} total={s.total} rid={s.rid} connected={s.conn} />}
        {tab === 'Previous' && <div className="av-prev">{s.history.map((m, i) => <span key={i} className={multColor(m)}>{m.toFixed(2)}x</span>)}{s.mine.map((b, i) => <div className="av-row" key={b.id || i}><span className="u">You · Round {b.round_id}</span><span>{inr(b.amount)}</span><span>{b.cashout_multiplier ? `${Number(b.cashout_multiplier).toFixed(2)}x` : b.status}</span><span>{inr(b.payout)}</span></div>)}</div>}
        {tab === 'Top' && (s.top.length ? s.top.map((w, i) => <div key={i} className="av-row"><span className="u"><i style={{ background: avatarBg(w.u) }} />{w.u}</span><span>{inr(w.amount)}</span><span>{Number(w.m).toFixed(2)}x</span><span>{inr(w.p)}</span></div>) : <div className="av-empty">{topLoading ? 'Loading winners…' : 'No winners yet'}</div>)}
      </section><footer className="av-footer">Simulated player activity · <a href="/responsible-gambling">Responsible Gambling</a></footer>
    </div>{toast && <div role="status" className="av-toast">{toast}</div>}
  </main>;
};
