'use client';

import Link from 'next/link';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { aviatorService } from '../services/aviatorService';
import { walletService } from '../services/walletService';
import { actionMessage, actionState, applyWalletSnapshot, formatWalletCash, showLoginPrompt, walletSnapshot } from '../services/aviatorWallet.mjs';
import type { MainWalletSnapshot } from '../services/aviatorWallet.mjs';
import { aviatorServerNow } from '../services/aviator_clockSync.mjs';
import { useAviatorGameSocket } from './aviator_useGameSocket';
import { AviatorPanelAction } from './AviatorPanelAction';
import { AVIATOR_MIN_BET, AviatorBetAmount, clampAviatorBetAmount } from './AviatorBetAmount';
import './AviatorPage.css';

type AnyRow = Record<string, any>;
type Phase = 'waiting' | 'flying' | 'crashed';
type GameState = { conn: boolean; phase: Phase; rid: number; phase_seq: number; server_time: number; bets_time?: number; betting_closes_at_ms: number; growth: number; ts: number; ends_ts: number; countdown: number; countdown_total: number; elapsed: number; history: number[]; online: number; mine: AnyRow[]; list: AnyRow[]; count: number; target: number; total: number; top: AnyRow[]; crash: number | null; wagering_enabled: boolean; min_bet: number; max_bet: number; bots: AnyRow[]; auto_bets: AnyRow[]; wallet_mode?: 'main' };
type Status = 'connecting' | 'connected' | 'reconnecting' | 'failed';
const initial: GameState = { conn: false, phase: 'waiting', rid: 0, phase_seq: 0, server_time: 0, betting_closes_at_ms: 0, growth: .1, ts: 0, ends_ts: 0, countdown: 0, countdown_total: 10, elapsed: 0, history: [], online: 0, mine: [], list: [], count: 0, target: 0, total: 0, top: [], crash: null, wagering_enabled: false, min_bet: AVIATOR_MIN_BET, max_bet: 5000, bots: [], auto_bets: [] };

function wageringOpen(state: GameState) {
  return state.conn && state.rid > 0 && state.phase === 'waiting' && state.phase_seq === 1
    && state.wagering_enabled === true && aviatorServerNow() < state.betting_closes_at_ms;
}

function currentPhase(state: GameState, update: AnyRow) {
  return update.rid === state.rid && update.phase_seq === state.phase_seq
    && update.server_time >= state.server_time;
}

function applySnapshot(state: GameState, snapshot: AnyRow): GameState {
  const { rid, phase_seq, server_time } = snapshot;
  if (!Number.isSafeInteger(rid) || rid <= 0 || !Number.isInteger(phase_seq)
      || phase_seq < 1 || phase_seq > 3 || !Number.isFinite(server_time)) return state;
  const samePhase = rid === state.rid && phase_seq === state.phase_seq;
  if (rid < state.rid || (rid === state.rid && phase_seq < state.phase_seq)
      || (samePhase && server_time < Math.max(state.server_time, state.bets_time ?? 0))) return state;
  // Public phase broadcasts omit private bets. Preserve them within a round only.
  const { balance: _balance, conn: _conn, ...update } = snapshot;
  return { ...state, ...(rid !== state.rid ? { mine: [], list: [], count: 0, total: 0 } : {}),
    bets_time: samePhase ? state.bets_time : 0,
    ...update, wagering_enabled: snapshot.wagering_enabled === true,
    betting_closes_at_ms: snapshot.betting_closes_at_ms ?? 0 };
}

const fmt = (n: number) => Number(n || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const inr = (n: number) => `₹${fmt(n)}`;
const multColor = (n: number) => n < 2 ? 'm-blue' : n < 10 ? 'm-violet' : 'm-pink';
const avatarColors = ['#3b4a5a', '#2f6fa8', '#d9a21b', '#8a3b3b', '#3b8a5a'];
const avatarBg = (name = '') => avatarColors[[...name].reduce((a, c) => a + c.charCodeAt(0), 0) % avatarColors.length];

/* ------------------------------------------------------------------ */
/* Flight path model                                                   */
/*                                                                     */
/* The trail ends at the tail, with its tangent set by the pitch.     */
/* ------------------------------------------------------------------ */
const MAX_MULTIPLIER = 50;                      // unchanged display cap from the original code
const LN_MAX = Math.log(MAX_MULTIPLIER);
const THETA_START = (20 * Math.PI) / 180;       // initial climb angle
const THETA_GAIN = (38 * Math.PI) / 180;        // extra bend (20° -> ~58° asymptote)
const THETA_TAU = 2.0;                          // how quickly it bends (in ln-multiplier units)
const SPRITE_WIDTH = 1709;
const SPRITE_HEIGHT = 920;
const TAIL_X = 285, TAIL_Y = 690;
const HUB_X = 1622, HUB_Y = 438;
const PARKED_PITCH = Math.atan2(TAIL_Y - HUB_Y, HUB_X - TAIL_X);
const TAU = Math.PI * 2;
const PROP_SPEED = 5.4 * TAU;                  // radians per second
const RAY_WEDGE = Math.PI / 12;                 // 15° light / 15° dark wedges
const RAY_PERIOD = RAY_WEDGE * 2;               // pattern repeats every 30°, so wrapping is seamless
const RAY_SPEED = (9 * Math.PI) / 180;          // background rotation, radians per second
const smoothstep = (t: number) => { const x = Math.max(0, Math.min(1, t)); return x * x * (3 - 2 * x); };
const thetaAt = (u: number) => THETA_START + THETA_GAIN * (1 - Math.exp(-u / THETA_TAU));
const multiplierAt = (st: GameState) => st.phase === 'flying' && st.ts > 0
  ? Math.min(MAX_MULTIPLIER, Math.exp(st.growth * Math.max(0, (aviatorServerNow() - st.ts) / 1000)))
  : 1;

function createPlaneRenderer(ctx: CanvasRenderingContext2D) {
  // Keep all pivots in plane.png coordinates. Cache the body without its painted blades.
  const body = document.createElement('canvas');
  body.width = 512;
  body.height = Math.round(body.width * SPRITE_HEIGHT / SPRITE_WIDTH);
  const sprite = new Image();
  let ready = false;
  sprite.onload = () => {
    const layer = body.getContext('2d');
    if (!layer) return;
    layer.scale(body.width / SPRITE_WIDTH, body.height / SPRITE_HEIGHT);
    layer.clip(new Path2D('M0 0 H1540 V300 L1588 398 V920 H0 Z'));
    layer.imageSmoothingQuality = 'high';
    layer.drawImage(sprite, 0, 0, SPRITE_WIDTH, SPRITE_HEIGHT);
    ready = true;
  };
  sprite.src = '/images/games/plane.png';

  const blade = new Path2D('M-24 0 Q-104 -184 -57 -285 C-35 -343 44 -326 60 -259 Q87 -126 25 0Z');
  const paint = ctx.createLinearGradient(0, -320, 0, 0);
  paint.addColorStop(0, '#ff4c50');
  paint.addColorStop(.12, '#ff2545');
  paint.addColorStop(.13, '#ffe6bf');
  paint.addColorStop(.26, '#fff2d6');
  paint.addColorStop(.27, '#ff123c');
  paint.addColorStop(1, '#be0028');
  const spinner = new Path2D('M-49 -26 Q-7 -79 88 0 Q-6 81 -49 28Z');
  const metal = ctx.createLinearGradient(0, -43, 0, 43);
  metal.addColorStop(0, '#ff9781');
  metal.addColorStop(.38, '#ff173e');
  metal.addColorStop(1, '#a80022');

  return (size: number, pitch: number, angle: number, power: number) => {
    if (!ready) return;
    ctx.save();
    ctx.rotate(PARKED_PITCH - pitch);
    ctx.scale(size / SPRITE_WIDTH, size / SPRITE_WIDTH);
    ctx.translate(-TAIL_X, -TAIL_Y);
    ctx.shadowColor = 'rgba(0,0,0,.5)';
    ctx.shadowBlur = 6;
    ctx.shadowOffsetY = 3;
    ctx.drawImage(body, 0, 0, SPRITE_WIDTH, SPRITE_HEIGHT);
    ctx.shadowColor = 'transparent';

    ctx.translate(HUB_X, HUB_Y);
    ctx.rotate(-.11);
    ctx.save();
    // Project a rotating disc into the side view of the airplane.
    ctx.scale(.38, 1.04);
    const opacity = ctx.globalAlpha;
    if (power > 0) {
      ctx.globalAlpha = opacity * power * .19;
      ctx.fillStyle = '#ff2850';
      ctx.beginPath();
      ctx.arc(0, 0, 317, 0, TAU);
      ctx.fill();
    }
    ctx.rotate(angle);
    ctx.fillStyle = paint;
    for (let side = 0; side < 2; side++) {
      if (power > 0) {
        ctx.save();
        ctx.rotate(-.36 * power);
        ctx.globalAlpha = opacity * power * .3;
        ctx.fill(blade);
        ctx.restore();
      }
      ctx.globalAlpha = opacity;
      ctx.fill(blade);
      ctx.rotate(Math.PI);
    }
    ctx.restore();
    ctx.fillStyle = metal;
    ctx.fill(spinner);
    ctx.restore();
  };
}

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
type PanelProps = { panel: 1 | 2; phase: Phase; rid: number; wagering: boolean; balance: number | null; minBet: number; maxBet: number; bet?: PanelBet; potentialRef: React.Ref<HTMLSpanElement>; onAction: (action: 'bet' | 'cancel' | 'cashout', panel: 1 | 2, amount: number) => void };
export function BetPanelContent({ panel, phase, rid, wagering, balance, minBet, maxBet, bet, potentialRef, onAction }: PanelProps) {
  const [amount, setAmount] = useState(AVIATOR_MIN_BET);
  const betAmount = clampAviatorBetAmount(amount, minBet, maxBet);
  const updateAmount = (v: number) => setAmount(clampAviatorBetAmount(v, minBet, maxBet));
  const displayAmount = bet?.status === 'won' ? minBet : Number(bet?.amount ?? betAmount);
  return <section className="av-panel">
    <div className="av-panel-row"><AviatorBetAmount amount={displayAmount} balance={balance}
      minAmount={minBet} maxAmount={maxBet} disabled={!!bet} onChange={updateAmount} /><AviatorPanelAction panel={panel} phase={phase} rid={rid}
      wagering={wagering} canBet={balance != null && betAmount <= balance && betAmount <= maxBet} bet={bet}
      amount={betAmount}
      potential={inr(displayAmount)} potentialRef={potentialRef} onAction={onAction} /></div>
  </section>;
}
export const BetPanel = React.memo(BetPanelContent);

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
  const [countdownSeconds, setCountdownSeconds] = useState(0);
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
      setS(current => applySnapshot(current, state?.data || state));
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
    onState: data => setS(current => applySnapshot(current, data)),
    onMessage: data => {
      if (data.t === 'wallet') {
        const incoming = walletSnapshot(data.data);
        if (incoming) acceptWalletSnapshot(incoming);
        else void refreshMainWallet().catch(() => {});
      }
      else if (data.t === 'event' && data.event === 'cashout' && currentPhase(sRef.current, data)) setToast('You have cashed out!');
      else if (data.t === 'me') setS(value => currentPhase(value, data) ? {
        ...value, server_time: data.server_time, mine: data.mine ?? value.mine,
        auto_bets: data.auto_bets ?? value.auto_bets,
        wagering_enabled: value.wagering_enabled && data.wagering_enabled !== false,
      } : value);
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
        setS(value => currentPhase(value, data) && data.server_time >= (value.bets_time ?? 0)
          ? { ...value, bets_time: data.server_time, list: rows, count: data.count || 0,
            target: data.target || value.target, total: Number(data.total || 0) } : value);
      }
    },
    setStatus: setConnectionStatus,
    setConnected: connected => setS(value => ({ ...value, conn: connected,
      wagering_enabled: connected && value.wagering_enabled })),
    setToast,
    setPing,
    onClosed: () => {},
  });

  /* ------------------ stage canvas: rays + flight + plane ------------------ */
  // The canvas mounts after authentication. Keep one loop for its mounted lifetime.
  useEffect(() => {
    const canvas = stageCanvasRef.current;
    const context = canvas?.getContext('2d');
    if (!canvas || !context) return;
    const drawPlane = createPlaneRenderer(context);
    const motionPreference = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    let width = 0, height = 0, frame = 0;
    let lastNow = performance.now();
    let prevPhase: Phase | null = null;
    let crashAt = 0, waitAt = 0, flightAt = 0;
    let propAngle = 0, propPower = 0;
    let rayPhase = 0;                         // persists across rounds: the background never "restarts"
    type FlightPose = { progress: number; pitch: number; lift: number; drift: number };
    const parked: FlightPose = { progress: 0, pitch: PARKED_PITCH, lift: 0, drift: 0 };
    let last: FlightPose | null = null;

    const resize = () => {
      const rect = canvas.getBoundingClientRect();
      width = rect.width; height = rect.height;
      if (!width || !height) return;
      const dpr = Math.min(2.5, Math.max(1, window.devicePixelRatio || 1));
      const w = Math.round(width * dpr), h = Math.round(height * dpr);
      if (canvas.width !== w) canvas.width = w;
      if (canvas.height !== h) canvas.height = h;
      context.setTransform(w / width, 0, 0, h / height, 0, 0);
    };
    const observer = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(resize) : null;
    observer?.observe(canvas);
    window.addEventListener('resize', resize);
    resize();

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
    const drawFlight = (pose: FlightPose, exit = 0, entry = 1) => {
      const { progress, lift, drift } = pose;
      const parkedSize = Math.min(116, height * .31, Math.max(76, width * .22));
      const ox = parkedSize * .33, oy = height - parkedSize * .34;
      // On narrow stages bank up the right side, clear of the centred multiplier.
      const narrow = 1 - smoothstep((width - 335) / 270);
      const bank = narrow * smoothstep((progress - .28) / .57);
      const pitch = pose.pitch + .29 * bank;
      const size = parkedSize * (1 - (.28 - .12 * smoothstep((width - 318) / 24)) * bank);
      const travel = progress + (1 - progress) * .97 * bank;
      const run = Math.max(0, width - ox - size * (.82 - .21 * bank) - 5);
      const climb = Math.max(0, oy - size * .92 - 6);
      const rise = run * Math.tan(PARKED_PITCH) * progress;
      const ex = ox + run * travel + size * drift;
      const ey = oy - rise - (climb * progress - rise) * progress ** 4 - size * lift;
      const cos = Math.cos(pitch), sin = Math.sin(pitch);

      if (progress > .001) {
        const dx = ex - ox, dy = oy - ey;
        const handle = Math.min(.36 * Math.hypot(dx, dy), .75 * dy / sin);
        const line = new Path2D();
        line.moveTo(ox, oy);
        line.bezierCurveTo(ox + dx * .42, oy - dy * .08, ex - handle * cos, ey + handle * sin, ex, ey);
        context.save();
        context.globalAlpha = 1 - .55 * exit;
        const area = new Path2D(line);
        area.lineTo(ex, oy); area.closePath();
        const gradient = context.createLinearGradient(0, ey, 0, oy);
        gradient.addColorStop(0, 'rgba(229,5,57,.55)'); gradient.addColorStop(1, 'rgba(229,5,57,.04)');
        context.fillStyle = gradient; context.fill(area);
        context.strokeStyle = '#e50539'; context.lineWidth = 3.5; context.lineCap = 'round';
        context.shadowColor = 'rgba(229,5,57,.75)'; context.shadowBlur = 10;
        context.stroke(line);
        context.restore();
      }

      if (exit >= 1) return;
      const shift = exit * (.12 + .88 * exit) * Math.max(width, height);
      context.save();
      context.globalAlpha = entry * (1 - smoothstep(exit));
      context.translate(ex + shift * cos - (1 - entry) * size * 1.2, ey - shift * sin);
      drawPlane(size, pitch, propAngle, propPower);
      context.restore();
    };

    const tick = (now: number) => {
      const dt = Math.min(0.1, Math.max(0, (now - lastNow) / 1000));
      lastNow = now;
      const st = sRef.current;
      const reduceMotion = motionPreference?.matches;
      if (st.phase !== prevPhase) {
        if (st.phase === 'crashed') crashAt = now;
        if (st.phase === 'flying') { last = null; flightAt = now; }
        if (st.phase === 'waiting') { last = null; waitAt = now; propAngle = propPower = 0; }
        prevPhase = st.phase;
      }
      const flying = st.phase === 'flying' && st.ts > 0 && width > 0 && height > 0;
      // Rotor speed follows real frame time, independently of flight position and multiplier.
      const throttle = flying ? (reduceMotion ? .18 : 1) : 0;
      propPower += (throttle - propPower) * (1 - Math.exp(-dt * (flying ? 9 : 3)));
      propAngle = (propAngle + PROP_SPEED * propPower * dt) % TAU;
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

        // Ease the camera towards the current position. Leave space to keep moving at altitude.
        const target = (1 - Math.exp(-u)) * (1 - .8 * Math.exp(-elapsed * 3.5));
        const progress = last ? last.progress + (target - last.progress) * (1 - Math.exp(-dt * 12)) : target;
        const takeoff = smoothstep(elapsed / .95);
        const t = (now - flightAt) / 1000;
        const air = reduceMotion ? 0 : smoothstep(progress / .35);
        const lift = air * (.038 * Math.sin(2.2 * t) + .014 * Math.sin(3.5 * t));
        const drift = air * .022 * Math.sin(1.45 * t);
        const pitch = PARKED_PITCH + (thetaAt(u) - PARKED_PITCH) * takeoff
          + air * (.026 * Math.cos(2.2 * t) + .009 * Math.cos(3.5 * t));
        last = { progress, pitch, lift, drift };
        drawFlight(last);

        for (const panel of [1, 2] as const) {
          const payout = potentialRefs.current[panel];
          const stake = Number(payout?.dataset.stake || 0);
          if (payout && stake > 0) payout.textContent = inr(stake * multiplier);
        }
      } else if (st.phase === 'crashed' && last && width > 0) {
        // Coast away from the last visible point while the rotor winds down.
        drawFlight(last, reduceMotion ? 1 : Math.min(1, (now - crashAt) / 820));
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
          drawFlight(parked, 0, reduceMotion ? 1 : smoothstep((now - waitAt) / 560));
        }
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => { cancelAnimationFrame(frame); observer?.disconnect(); window.removeEventListener('resize', resize); };
  }, [isLoading, isAuthenticated]);

  useEffect(() => { if (!toast || cashoutCreditPending) return; const id = setTimeout(() => setToast(''), 3500); return () => clearTimeout(id); }, [toast, cashoutCreditPending]);
  // Top / Previous refresh when opened and again whenever a round ends or restarts, so they never go stale.
  const crashed = s.phase === 'crashed';
  useEffect(() => {
    if (s.phase !== 'waiting' || !s.wagering_enabled || !s.betting_closes_at_ms) return;
    const timer = window.setTimeout(() => setS(current =>
      current.rid === s.rid && current.phase_seq === s.phase_seq &&
      current.betting_closes_at_ms === s.betting_closes_at_ms
        ? { ...current, wagering_enabled: false } : current),
      Math.max(0, s.betting_closes_at_ms - aviatorServerNow()));
    return () => window.clearTimeout(timer);
  }, [s.rid, s.phase_seq, s.phase, s.wagering_enabled, s.betting_closes_at_ms]);
  useEffect(() => {
    const refresh = () => setCountdownSeconds(Math.ceil(Math.max(0,
      (Number(s.ends_ts || 0) - aviatorServerNow()) / 1000)));
    refresh();
    const timer = window.setInterval(refresh, 100);
    return () => window.clearInterval(timer);
  }, [s.ends_ts, s.phase]);
  useEffect(() => { if (tab === 'Top') { setTopLoading(true); void aviatorService.top('day').then(r => setS(v => ({ ...v, top: (r?.data || r)?.top || [] }))).catch(() => {}).finally(() => setTopLoading(false)); } if (tab === 'Previous') void aviatorService.history().then(r => { const rows = (r?.data || r)?.rounds || []; setS(v => ({ ...v, history: rows.map((x: AnyRow) => Number(x.crash)) })); }).catch(() => {}); }, [tab, crashed]);

  const balance = mainWallet?.cash;
  const balanceText = balance == null ? '—' : formatWalletCash(balance) ?? '—';
  const idle = s.phase === 'waiting' && s.conn;
  const wagering = wageringOpen(s);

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

  const onPanelAction = useCallback(async (action: 'bet' | 'cancel' | 'cashout', panel: 1 | 2, amount: number) => {
    if (actionLocks.current.has(panel)) return;          // silently ignore double-clicks while a request is in flight
    const st = sRef.current;
    if (action !== 'cashout' && (st.rid !== s.rid || !wageringOpen(st))) {
      setToast('Betting is closed. Place your bet in the next betting window.');
      return;
    }
    const currentBalance = mainWalletRef.current?.cash;
    if (action === 'bet' && currentBalance == null) {
      setToast('Aviator game temporarily unavailable. Main wallet balance is not verified.');
      return;
    }
    if (action === 'bet' && amount > Number(currentBalance)) {
      setToast('Insufficient main wallet balance.');
      return;
    }
    actionLocks.current.add(panel);
    // Bind the click and any HTTP retry to the round rendered by this panel.
    const targetRound = s.rid;
    const priorBet = action === 'bet' ? undefined : st.mine.find(b =>
      b.panel === panel && b.round_id === targetRound && b.status === 'active');
    const actionIdentity = JSON.stringify([action, panel, action === 'bet' ? amount : null, targetRound]);
    let idempotency_key = pendingActionKeys.current.get(actionIdentity);
    if (!idempotency_key) {
      idempotency_key = crypto.randomUUID();
      pendingActionKeys.current.set(actionIdentity, idempotency_key);
    }
    // Only a server snapshot or an accepted action may create an active bet.
    const slot = { slot: panel, idempotency_key };
    const request = action === 'bet'
      ? { t: action, payload: { ...slot, round_id: targetRound, amount } }
      : action === 'cancel'
        ? { t: action, payload: { ...slot, round_id: targetRound } }
        : { t: action, payload: { ...slot, rid: targetRound } };
    try {
      let result = await sendSocketAction(idempotency_key, { t: request.t, ...request.payload });
      if (!result) {
        if (request.t === 'bet') result = await aviatorService.bet(request.payload);
        else if (request.t === 'cancel') result = await aviatorService.cancel(request.payload);
        else result = await aviatorService.cashout(request.payload);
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
        setToast(actionMessage(result, action));
        void resync();
        void refreshMainWallet().catch(() => {});
        pendingActionKeys.current.delete(actionIdentity);
        return;
      }
      if (result?.bet) {
        setS(v => currentPhase(v, result) ? { ...v, server_time: result.server_time,
          mine: [...v.mine.filter(b => !(b.panel === panel && b.round_id === result.bet.round_id)), result.bet] } : v);
        if (targetRound === sRef.current.rid && result.phase_seq < sRef.current.phase_seq) void resync();
        if (action === 'cashout' && result.bet.status === 'won' && sRef.current.rid === targetRound)
          patchWin(result.bet.id ?? priorBet?.id, Number(result.bet.cashout_multiplier), Number(result.bet.payout));
      } else void resync();
      setToast(actionMessage(result, action));
      const responseWallet = walletSnapshot(result?.wallet_snapshot ?? result?.data?.wallet_snapshot);
      if (responseWallet) acceptWalletSnapshot(responseWallet);
      await refreshMainWallet().catch((error: any) => {
        setToast(`Action completed, but the main wallet could not be refreshed: ${error?.message || 'try again shortly.'}`);
      });
      pendingActionKeys.current.delete(actionIdentity);
    } catch (e: any) {
      // A late error for a previous round cannot change the current flight phase.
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
  }, [s.rid, sendSocketAction, patchWin, resync, refreshMainWallet, acceptWalletSnapshot]);
  if (isLoading) return <div className="min-h-[60vh]" />;
  if (showLoginPrompt(isLoading, isAuthenticated)) return <main className="aviator-page"><div className="aviator-shell"><section className="av-stage"><div className="av-center"><strong>Log in to play Aviator</strong><p>Sign in to see your wallet and place bets.</p><Link href="/login">Log in</Link></div></section></div></main>;
  const names = s.list.map(b => b.u).filter(Boolean);
  return <main ref={rootRef} className="aviator-page">
    <div className="aviator-shell">
      <div className="av-history" aria-label="Recent multipliers">{s.history.slice(0, 8).map((m, i) => <span key={`${s.rid}-${i}`} className={multColor(m)}>{m.toFixed(2)}x</span>)}<button className="av-history-more" aria-label="Round history" onClick={() => setTab('Previous')}>···</button></div>
      <section className={`av-stage ${running ? 'flying' : ''} ${s.phase === 'crashed' ? 'crashed' : ''}`}>{running && <div className="av-glow" />}
        <canvas ref={stageCanvasRef} className="av-canvas" aria-label="Live Aviator flight curve" />
        {idle && <div className="av-center av-wait"><div className="av-wordmark">Aviator</div><div className="av-wait-text">{wagering ? `Betting open, takeoff in ${countdownSeconds} s` : 'Takeoff in progress'}</div><div className="av-bar"><i ref={countdownBarRef} style={{ width: '0%' }} /></div></div>}
        {running && <div className="av-center av-mult"><span ref={multiplierTextRef}>1.00x</span></div>}{s.phase === 'crashed' && <div className="av-center av-away"><span>FLEW AWAY!</span><strong>{(s.crash || 1).toFixed(2)}x</strong><small>Next betting window in {countdownSeconds} s</small></div>}
        <div className="av-online"><Avatars names={names} /><span>{s.online}</span></div>{connectionStatus !== 'connected' && <div className={`av-conn ${connectionStatus}`} role="status">{connectionStatus === 'connecting' ? 'Connecting…' : connectionStatus === 'reconnecting' ? 'Reconnecting…' : 'Connection rejected'}</div>}
      </section>
      <div className="av-panels">
        <div className="av-game-tools" role="group" aria-label="Aviator game controls">
          <span className="av-ping" title="WebSocket round-trip time">{ping} ms</span>
          <div className="av-balance"><span>Cash</span><b>{balanceText}</b></div>
          <button className="av-sound-toggle" type="button" aria-label={mute ? 'Enable sound' : 'Mute sound'} onClick={() => setMute(v => !v)}>{mute ? '♪̸' : '♪'}</button>
        </div>
        {([1, 2] as const).map(panel => {
          const bet = s.mine.find(b => b.panel === panel && b.round_id === s.rid);
          // Discard this panel's stake selection on cash-out or a new round.
          return <BetPanel key={`${s.rid}:${panel}:${bet?.status === 'won'}`} panel={panel} phase={s.phase} rid={s.rid}
            wagering={wagering} balance={balance == null ? null : Number(balance)}
            minBet={Math.max(AVIATOR_MIN_BET, s.min_bet)} maxBet={s.max_bet}
            potentialRef={potentialSetters[panel]} bet={bet as PanelBet | undefined} onAction={onPanelAction} />;
        })}
      </div>
      {cashoutCreditPending && <div className="av-toast" role="status">Cashout decided; wallet credit pending. Waiting for the confirmed main wallet update.</div>}
      <section className="av-bets"><div className="av-seg av-seg-tabs">{['All Bets', 'Previous', 'Top'].map(x => <button key={x} className={tab === x ? 'on' : ''} onClick={() => setTab(x)}>{x}</button>)}</div>
        {tab === 'All Bets' && <BetsTable list={s.list} count={s.count} target={s.target} total={s.total} rid={s.rid} connected={s.conn} />}
        {tab === 'Previous' && <div className="av-prev">{s.history.map((m, i) => <span key={i} className={multColor(m)}>{m.toFixed(2)}x</span>)}{s.mine.map((b, i) => <div className="av-row" key={b.id || i}><span className="u">You · Round {b.round_id}</span><span>{inr(b.amount)}</span><span>{b.cashout_multiplier ? `${Number(b.cashout_multiplier).toFixed(2)}x` : b.status}</span><span>{inr(b.payout)}</span></div>)}</div>}
        {tab === 'Top' && (s.top.length ? s.top.map((w, i) => <div key={i} className="av-row"><span className="u"><i style={{ background: avatarBg(w.u) }} />{w.u}</span><span>{inr(w.amount)}</span><span>{Number(w.m).toFixed(2)}x</span><span>{inr(w.p)}</span></div>) : <div className="av-empty">{topLoading ? 'Loading winners…' : 'No winners yet'}</div>)}
      </section><footer className="av-footer">Simulated player activity · <Link href="/responsible-gambling">Responsible Gambling</Link></footer>
    </div>{toast && <div role="status" className="av-toast">{toast}</div>}
  </main>;
};
