import React, { FormEvent, memo, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { RotateCw, X, Minus, Plus, List } from 'lucide-react';
import { gameService } from '../services/gameService';
import {
  lotteryService,
  LotteryHistoryItem,
  LotteryMyBet,
  LotteryPeriod,
  LotteryBetReceipt,
} from '../services/lotteryService';
import { GameItem } from '../types';
import { useAuth } from '../context/AuthContext';
import { wsService } from '../services/websocketService';

/* ───────────── types & constants ───────────── */

type DataTab = 'RESULTS' | 'MINE' | 'TREND';
type Selection = { type: string; value: string };
type Family = 'WinGo' | 'K3' | '5D';
type Pick = (type: string, value: string) => void;
type ResultPayload = { dice?: number[]; digits?: number[]; sum?: number };

const COLORS = ['green', 'violet', 'red'] as const;
const BET_AMOUNTS = [10, 100, 500, 1000];
const POLL_MS = 4000;
const DIGITS = Array.from({ length: 10 }, (_, n) => n);
const K3_SUMS = Array.from({ length: 16 }, (_, i) => i + 3);
const K3_TOTAL_MULTIPLIERS: Record<number, string> = {
  3: '207.36', 4: '69.12', 5: '34.56', 6: '20.74', 7: '13.83', 8: '9.88', 9: '8.30',
  10: '7.68', 11: '7.68', 12: '8.30', 13: '9.88', 14: '13.83', 15: '20.74',
  16: '34.56', 17: '69.12', 18: '207.36',
};
const K3_SIDE_MARKETS = [
  { label: 'Small', type: 'SIZE', value: 'SMALL', tone: 'blue' },
  { label: 'Big', type: 'SIZE', value: 'BIG', tone: 'orange' },
  { label: 'Even', type: 'PARITY', value: 'EVEN', tone: 'green' },
  { label: 'Odd', type: 'PARITY', value: 'ODD', tone: 'red' },
] as const;

const HISTORY_TABS: ReadonlyArray<readonly [DataTab, string]> = [
  ['RESULTS', 'Game history'],
  ['TREND', 'Chart'],
  ['MINE', 'My History'],
];
const K3_TABS = ['Total', '2 Same', '3 Same', 'Different'].map((m) => [m, m] as const);
const FIVED_TABS = ['A', 'B', 'C', 'D', 'E', 'SUM'].map((p) => [p, p] as const);

const EMPTY_3: (number | null)[] = [null, null, null];
const EMPTY_5: (number | null)[] = [null, null, null, null, null];
const DICE_PIPS: Record<number, number[]> = {
  1: [4], 2: [0, 8], 3: [0, 4, 8], 4: [0, 2, 6, 8], 5: [0, 2, 4, 6, 8], 6: [0, 2, 3, 5, 6, 8],
};

/* ───────────── helpers ───────────── */

const errMsg = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback);
const capitalize = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const pad2 = (n: number) => String(n).padStart(2, '0');
const inr = (n: number) => n.toLocaleString('en-IN', { maximumFractionDigits: 2 });
const isVisible = () => document.visibilityState === 'visible';
const haptic = (ms = 10) => { try { navigator.vibrate?.(ms); } catch { /* unsupported */ } };

const selectionLabel = ({ type, value }: Selection) =>
  type === 'number' ? `Number ${value}` : capitalize(value);

const shortGameName = (name: string) => {
  const num = name.match(/\d+/)?.[0];
  return num ? `${num} ${/min/i.test(name) ? 'Min' : 'Sec'}` : name;
};

const resultPayload = (row?: LotteryHistoryItem): ResultPayload => {
  if (!row?.extraData) return {};
  try { return JSON.parse(row.extraData) as ResultPayload; } catch { return {}; }
};

const resultTone = (color: string) => {
  const c = color.toLowerCase();
  if (c.includes('green_violet')) return 'amber';
  if (c.includes('red')) return 'red';
  if (c.includes('green')) return 'green';
  return 'violet';
};

const sameHistory = (a: LotteryHistoryItem[], b: LotteryHistoryItem[]) =>
  a.length === b.length &&
  a.every((r, i) => r.issueNumber === b[i].issueNumber && r.number === b[i].number && r.extraData === b[i].extraData);

const gameSeconds = (id: string) => {
  const m = id.match(/_(\d+)(s|sec|min)/i);
  return m ? Number(m[1]) * (/s|sec/i.test(m[2]) ? 1 : 60) : 0;
};

const rulesText = (family: Family) =>
  family === 'K3'
    ? 'Choose a total from 3 to 18, or select Small/Big and Even/Odd. The displayed dice are the most recent settled result from the game history.'
    : family === '5D'
      ? 'Choose A–E to bet on that digit, or SUM for the backend-reported total. Select a digit, size, or parity. Results shown above come from the settled game history.'
      : 'Choose a color, number, or size for the current backend period. Results are settled by the game server.';

/* ───────────── hooks ───────────── */

/** Counts down from a server value using a wall-clock deadline, so it stays accurate if Android throttles timers. */
function useCountdown(remainingSeconds: number | undefined, issueNumber: string | undefined) {
  const [seconds, setSeconds] = useState(remainingSeconds ?? 0);

  useEffect(() => {
    const end = Date.now() + (remainingSeconds ?? 0) * 1000;
    const tick = () => setSeconds(Math.max(0, Math.ceil((end - Date.now()) / 1000)));
    tick();
    const id = window.setInterval(() => { if (isVisible()) tick(); }, 250);
    return () => window.clearInterval(id);
  }, [remainingSeconds, issueNumber]);

  return seconds;
}

function useLotteryRound(gameId: string) {
  const [period, setPeriod] = useState<LotteryPeriod | null>(null);
  const [history, setHistory] = useState<LotteryHistoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const requestId = useRef(0);

  const load = useCallback(async () => {
    if (!gameId) { setLoading(false); return; }
    const id = ++requestId.current;
    try {
      const [current, past] = await Promise.all([
        lotteryService.current(gameId),
        lotteryService.history(gameId),
      ]);
      if (id !== requestId.current) return; // a newer request (or game switch) superseded this one
      const sorted = [...past].sort((a, b) =>
        b.issueNumber.localeCompare(a.issueNumber, undefined, { numeric: true }),
      );
      setPeriod(current);
      // Keep the same array identity when nothing changed so memoised rows skip re-rendering on every poll.
      setHistory((prev) => (sameHistory(prev, sorted) ? prev : sorted));
      setError(null);
    } catch (e) {
      if (id === requestId.current) setError(errMsg(e, 'Could not load game data.'));
    } finally {
      if (id === requestId.current) setLoading(false);
    }
  }, [gameId]);

  // Reset + poll + refresh on focus/visibility
  useEffect(() => {
    if (!gameId) return;
    setPeriod(null);
    setHistory([]);
    setLoading(true);
    void load();

    const refresh = () => { if (isVisible()) void load(); };
    const timer = window.setInterval(refresh, POLL_MS);
    window.addEventListener('focus', refresh);
    document.addEventListener('visibilitychange', refresh);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener('focus', refresh);
      document.removeEventListener('visibilitychange', refresh);
    };
  }, [gameId, load]);

  // Realtime pushes
  useEffect(
    () =>
      wsService.subscribe((message: { code?: string; type?: string; data?: { gameType?: string } }) => {
        const type = String(message?.code || message?.type || '').toUpperCase();
        const gameType = message?.data?.gameType;
        if ((type.includes('LOTTERY') || type.includes('ROUND')) && (!gameType || gameType === gameId)) {
          void load();
        }
      }),
    [gameId, load],
  );

  return { period, history, loading, error, reload: load };
}

/* ───────────── shared UI ───────────── */

interface SegmentedProps<T extends string> {
  items: ReadonlyArray<readonly [T, string]>;
  value: T;
  onChange: (value: T) => void;
  label: string;
}

/** Sliding-pill tab control. The pill moves with a GPU transform driven by CSS vars. */
function SegmentedBase<T extends string>({ items, value, onChange, label }: SegmentedProps<T>) {
  const index = Math.max(0, items.findIndex(([key]) => key === value));
  return (
    <div
      role="tablist"
      aria-label={label}
      className="lt-seg"
      style={{ '--n': items.length, '--i': index } as React.CSSProperties}
    >
      {items.map(([key, text]) => (
        <button
          key={key}
          type="button"
          role="tab"
          aria-selected={key === value}
          onClick={() => onChange(key)}
          className="lt-pressable"
        >
          {text}
        </button>
      ))}
    </div>
  );
}
const Segmented = memo(SegmentedBase) as typeof SegmentedBase;

const Empty: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <p className="lt-empty">{children}</p>
);

const Skeleton = memo(function Skeleton() {
  return (
    <div className="lt-skel" aria-hidden="true">
      {[0, 1, 2, 3].map((i) => <i key={i} />)}
    </div>
  );
});

/* ───────────── game picker & round ───────────── */

interface GameTabsProps {
  family: Family;
  games: GameItem[];
  selectedId: string;
  loading: boolean;
  onSelect: (id: string) => void;
}

const GameTabs = memo(function GameTabs({ family, games, selectedId, loading, onSelect }: GameTabsProps) {
  if (!games.length) {
    return (
      <section className="lt-card lt-games-empty" aria-label={`${family} game duration`}>
        {loading ? 'Loading games…' : `No ${family} games available.`}
      </section>
    );
  }
  return (
    <section className="lt-card lt-games no-scrollbar" aria-label={`${family} game duration`}>
      {games.map((game) => (
        <button
          key={game.gameId}
          type="button"
          onClick={() => onSelect(game.gameId)}
          aria-pressed={selectedId === game.gameId}
          className={`lt-game lt-pressable ${selectedId === game.gameId ? 'active' : ''}`}
        >
          {family === 'WinGo'
            ? <img src={game.iconUrl || '/images/games/wingo.png'} alt="" width={38} height={42} loading="lazy" decoding="async" />
            : <span className="lt-clock-icon" aria-hidden="true">◷</span>}
          <strong>{family}</strong>
          <span>{family === 'WinGo' ? shortGameName(game.gameName) : `${game.gameName.match(/\d+/)?.[0] || ''}Min`}</span>
        </button>
      ))}
    </section>
  );
});

const K3Dice = memo(function K3Dice({ dice, rolling }: { dice?: number[]; rolling: boolean }) {
  const values = dice?.length === 3 ? dice : EMPTY_3;
  return (
    <section className="lt-stage" aria-label="Latest settled K3 dice result">
      <div className="lt-dice">
        {values.map((value, die) => (
          <div
            className={`lt-die ${rolling ? 'rolling' : ''}`}
            key={`${die}-${value}`}
            aria-label={value ? `Die ${die + 1}: ${value}` : 'Waiting for settled dice result'}
          >
            <div className="lt-cube">
              <div className="lt-face">
                {value
                  ? Array.from({ length: 9 }, (_, pip) => <i key={pip} className={DICE_PIPS[value]?.includes(pip) ? 'shown' : ''} />)
                  : <span>—</span>}
              </div>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
});

const FiveDReels = memo(function FiveDReels({ digits, rolling }: { digits?: number[]; rolling: boolean }) {
  const values = digits?.length === 5 ? digits : EMPTY_5;
  return (
    <section className="lt-stage" aria-label="Latest settled five digit result">
      <div className="lt-reels">
        {values.map((digit, i) => (
          <div
            className={`lt-reel ${rolling ? 'rolling' : ''}`}
            key={`${i}-${digit}`}
            aria-label={digit === null ? 'Waiting for settled digit' : `Digit ${'ABCDE'[i]}: ${digit}`}
          >
            <span>{digit ?? '—'}</span>
          </div>
        ))}
      </div>
    </section>
  );
});

const FiveDResultSummary = memo(function FiveDResultSummary({ row, digits }: { row?: LotteryHistoryItem; digits?: number[] }) {
  const values = digits?.length === 5 ? digits : EMPTY_5;
  return (
    <section className="lt-card lt-sum5d">
      <h2>Lottery results</h2>
      <div className="lt-sum5d-values">
        {values.map((digit, i) => (
          <div key={i}><span>{digit ?? '—'}</span><small>{'ABCDE'[i]}</small></div>
        ))}
        <b className="lt-sum5d-eq">=</b>
        <div className="total"><span>{row ? row.number : '—'}</span><small>SUM</small></div>
      </div>
    </section>
  );
});

interface RoundSectionProps {
  period: LotteryPeriod | null;
  loading: boolean;
  family: Family;
  payload: ResultPayload;
  onShowRules: () => void;
}

/** Owns the 1 Hz countdown so only this subtree re-renders each tick, not the whole page. */
const RoundSection = memo(function RoundSection({ period, loading, family, payload, onShowRules }: RoundSectionProps) {
  const secondsLeft = useCountdown(period?.remainingSeconds, period?.issueNumber);
  const urgent = secondsLeft >= 1 && secondsLeft <= 5;

  return (
    <>
      <section className="lt-round">
        <div className="lt-round-main">
          <p className="lt-round-label">Period</p>
          <strong className="lt-period">{period?.issueNumber || (loading ? 'Loading…' : 'No period')}</strong>
        </div>
        <div className="lt-round-time">
          <p className="lt-round-label">Time remaining</p>
          <div className={`lt-clock ${urgent ? 'urgent' : ''}`} role="timer" aria-live="off">
            <span>{pad2(Math.floor(secondsLeft / 60))}</span><i>:</i><span>{pad2(secondsLeft % 60)}</span>
          </div>
        </div>
        <div className="lt-round-foot">
          <button type="button" onClick={onShowRules} className="lt-howto lt-pressable">
            <List size={15} /> How to play
          </button>
          {family === 'WinGo' && (
            <span className="lt-status"><em>Status</em> {period?.status || '—'}</span>
          )}
        </div>
      </section>

      {family === 'K3' && <K3Dice dice={payload.dice} rolling={secondsLeft > 0 && secondsLeft <= 5} />}
      {family === '5D' && <FiveDReels digits={payload.digits} rolling={secondsLeft > 0 && secondsLeft <= 5} />}

      {urgent && (
        <div
          key={`${period?.issueNumber ?? 'round'}-${secondsLeft}`}
          className="lt-count"
          aria-live="assertive"
          aria-atomic="true"
        >
          <span>{secondsLeft}</span>
        </div>
      )}
    </>
  );
});

/* ───────────── bet controls ───────────── */

const WinGoControls = memo(function WinGoControls({ onPick }: { onPick: Pick }) {
  return (
    <section className="lt-card lt-panel">
      <div className="lt-colors">
        {COLORS.map((c) => (
          <button key={c} type="button" onClick={() => onPick('color', c)} className={`lt-color ${c} lt-pressable`}>
            {capitalize(c)}
          </button>
        ))}
      </div>
      <div className="lt-ball-grid">
        {DIGITS.map((n) => (
          <button
            key={n}
            type="button"
            aria-label={`Number ${n}`}
            onClick={() => onPick('number', String(n))}
            className={`lt-ball-btn lt-pressable ${n % 2 ? 'green' : 'red'} ${n === 0 || n === 5 ? 'violet-edge' : ''}`}
          >
            <span>{n}</span>
          </button>
        ))}
      </div>
      <div className="lt-pair">
        <button type="button" onClick={() => onPick('size', 'big')} className="lt-market orange lt-pressable"><span>Big</span></button>
        <button type="button" onClick={() => onPick('size', 'small')} className="lt-market blue lt-pressable"><span>Small</span></button>
      </div>
    </section>
  );
});

const K3Controls = memo(function K3Controls({ onPick }: { onPick: Pick }) {
  const [market, setMarket] = useState('Total');
  return (
    <section className="lt-card lt-panel">
      <Segmented items={K3_TABS} value={market} onChange={setMarket} label="K3 markets" />
      {market === 'Total' ? (
        <>
          <div className="lt-ball-grid cols-4">
            {K3_SUMS.map((sum) => (
              <button
                key={sum}
                type="button"
                onClick={() => onPick('TOTAL', String(sum))}
                className={`lt-ball-btn lt-pressable ${sum % 2 ? 'red' : 'green'}`}
              >
                <span>{sum}</span>
                <small>{K3_TOTAL_MULTIPLIERS[sum]}X</small>
              </button>
            ))}
          </div>
          <div className="lt-quad">
            {K3_SIDE_MARKETS.map(({ label, type, value, tone }) => (
              <button key={label} type="button" onClick={() => onPick(type, value)} className={`lt-market ${tone} lt-pressable`}>
                <span>{label}</span><small>2X</small>
              </button>
            ))}
          </div>
        </>
      ) : (
        <div className="lt-unsupported">
          <strong>{market}</strong>
          <p>This market is not accepted by the current K3 lottery betting API. Total, Big/Small, and Even/Odd remain available.</p>
        </div>
      )}
    </section>
  );
});

const FiveDControls = memo(function FiveDControls({ onPick }: { onPick: Pick }) {
  const [position, setPosition] = useState('A');
  const isSum = position === 'SUM';
  const markets = useMemo(
    () => [
      ['Big', isSum ? 'SUM_SIZE' : 'POSITION_SIZE', isSum ? 'BIG' : `${position}:HIGH`, 'orange'],
      ['Small', isSum ? 'SUM_SIZE' : 'POSITION_SIZE', isSum ? 'SMALL' : `${position}:LOW`, 'blue'],
      ['Odd', isSum ? 'SUM_PARITY' : 'POSITION_PARITY', isSum ? 'ODD' : `${position}:ODD`, 'red'],
      ['Even', isSum ? 'SUM_PARITY' : 'POSITION_PARITY', isSum ? 'EVEN' : `${position}:EVEN`, 'green'],
    ],
    [isSum, position],
  );
  return (
    <section className="lt-card lt-panel">
      <Segmented items={FIVED_TABS} value={position} onChange={setPosition} label="5D position" />
      <div className="lt-quad">
        {markets.map(([label, type, value, tone]) => (
          <button key={label} type="button" onClick={() => onPick(type, value)} className={`lt-market ${tone} lt-pressable`}>
            <span>{label}</span><small>2X</small>
          </button>
        ))}
      </div>
      <div className="lt-ball-grid">
        {DIGITS.map((digit) => (
          <button
            key={digit}
            type="button"
            disabled={isSum}
            onClick={() => onPick('POSITION_NUMBER', `${position}:${digit}`)}
            className="lt-ball-btn neutral lt-pressable"
          >
            <span>{digit}</span><small>9X</small>
          </button>
        ))}
      </div>
      {isSum && <p className="lt-note">Choose Big, Small, Odd, or Even for the backend reported sum.</p>}
    </section>
  );
});

/* ───────────── bet sheet & rules ───────────── */

interface BetSheetProps {
  selection: Selection;
  balance: number;
  canSubmit: boolean;
  busy: boolean;
  onClose: () => void;
  onSubmit: (amount: string, multiple: number) => void;
}

const BetSheet: React.FC<BetSheetProps> = ({ selection, balance, canSubmit, busy, onClose, onSubmit }) => {
  const [amount, setAmount] = useState('10');
  const [multiple, setMultiple] = useState(1);

  const unit = Number(amount);
  const validAmount = Number.isFinite(unit) && unit > 0;
  const total = validAmount ? unit * multiple : 0;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
      document.body.style.overflow = prevOverflow;
    };
  }, [onClose]);

  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (validAmount) { haptic(15); onSubmit(amount, multiple); }
  };

  return (
    <div className="lt-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <form onSubmit={submit} className="lt-sheet" role="dialog" aria-modal="true" aria-label="Place your bet">
        <div className="lt-grip" />
        <header className="lt-sheet-head">
          <div>
            <p>Place your bet</p>
            <h2>{selectionLabel(selection)}</h2>
          </div>
          <button type="button" onClick={onClose} aria-label="Close betting panel" className="lt-icon-btn lt-pressable">
            <X size={18} />
          </button>
        </header>

        <p className="lt-field-label">Bet amount</p>
        <div className="lt-chips">
          {BET_AMOUNTS.map((v) => (
            <button
              type="button"
              key={v}
              onClick={() => setAmount(String(v))}
              className={`lt-chip lt-pressable ${unit === v ? 'selected' : ''}`}
            >
              ₹{v}
            </button>
          ))}
        </div>

        <label className="lt-field-label lt-custom">
          Custom amount
          <div className="lt-amount">
            <span>₹</span>
            <input
              type="number"
              inputMode="decimal"
              min="1"
              step="any"
              required
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
            />
          </div>
        </label>

        <div className="lt-qty-row">
          <div>
            <p className="lt-field-label">Quantity</p>
            <p className="lt-hint">Total bet amount</p>
          </div>
          <div className="lt-qty">
            <button type="button" aria-label="Decrease quantity" className="lt-pressable" onClick={() => setMultiple((n) => Math.max(1, n - 1))}>
              <Minus size={16} />
            </button>
            <span>{multiple}</span>
            <button type="button" aria-label="Increase quantity" className="lt-pressable" onClick={() => setMultiple((n) => n + 1)}>
              <Plus size={16} />
            </button>
          </div>
        </div>

        <div className="lt-total"><span>Total</span><strong>₹{inr(total)}</strong></div>
        <div className="lt-balance"><span>Available balance</span><b>₹{inr(balance)}</b></div>

        <button type="submit" disabled={busy || !canSubmit || !validAmount} className="lt-confirm lt-pressable">
          {busy ? 'Placing bet…' : `Confirm Bet · ₹${inr(total)}`}
        </button>
      </form>
    </div>
  );
};

const RulesDialog = memo(function RulesDialog({ family, onClose }: { family: Family; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <div className="lt-backdrop center" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <section className="lt-rules" role="dialog" aria-modal="true" aria-label={`${family} rules`}>
        <div className="lt-rules-head">
          <h2>How to play · {family}</h2>
          <button type="button" onClick={onClose} aria-label="Close rules" className="lt-icon-btn lt-pressable"><X size={18} /></button>
        </div>
        <p>{rulesText(family)}</p>
      </section>
    </div>
  );
});

/* ───────────── history ───────────── */

const TrendChart = memo(function TrendChart({ trend, history }: { trend: unknown; history: LotteryHistoryItem[] }) {
  const data = trend && typeof trend === 'object'
    ? (trend as { numbers?: Record<string, number>; totalRounds?: number })
    : null;
  if (!data?.numbers) return <Empty>{trend === null ? 'Loading chart data…' : 'No chart data returned.'}</Empty>;

  const values = Object.values(data.numbers).map(Number);
  const max = Math.max(1, ...values);
  return (
    <div className="lt-chart">
      <p className="lt-chart-title">Number distribution · {data.totalRounds ?? 0} rounds</p>
      <div className="lt-bars">
        {DIGITS.map((n) => {
          const count = Number(data.numbers?.[String(n)] || 0);
          return (
            <div className="lt-bar" key={n}>
              <span>{count}</span>
              <div className="lt-bar-track">
                <i style={{ '--v': Math.max(0.04, count / max) } as React.CSSProperties} />
              </div>
              <b>{n}</b>
            </div>
          );
        })}
      </div>
      <div className="lt-recent">
        <h3>Recent draws</h3>
        {history.slice(0, 12).map((row) => (
          <div key={row.issueNumber} className={`lt-draw ${resultTone(row.color)}`} title={`${row.issueNumber} · ${row.color} · ${row.size}`}>
            {row.number}
          </div>
        ))}
      </div>
    </div>
  );
});

const HistoryRow = memo(function HistoryRow({ row }: { row: LotteryHistoryItem }) {
  const tone = resultTone(row.color);
  return (
    <div className="lt-hrow" role="row">
      <span className="period" role="cell">{row.issueNumber}</span>
      <strong className={`num ${tone}`} role="cell">{row.number}</strong>
      <span role="cell">{row.size.toLowerCase() === 'big' ? 'Big' : 'Small'}</span>
      <span className="dot-cell" role="cell"><i className={`lt-dot ${tone}`} title={row.color} aria-label={row.color} /></span>
    </div>
  );
});

interface HistoryPanelProps {
  tab: DataTab;
  onTabChange: (t: DataTab) => void;
  history: LotteryHistoryItem[];
  myBets: LotteryMyBet[];
  trend: unknown;
  loading: boolean;
  isAuthenticated: boolean;
  onRefresh: () => void;
}

const HistoryPanel = memo(function HistoryPanel({
  tab, onTabChange, history, myBets, trend, loading, isAuthenticated, onRefresh,
}: HistoryPanelProps) {
  return (
    <section className="lt-card lt-history">
      <div className="lt-history-tabs">
        <Segmented items={HISTORY_TABS} value={tab} onChange={onTabChange} label="Game data" />
      </div>

      <div key={tab} className="lt-swap">
        {tab === 'RESULTS' &&
          (history.length ? (
            <div className="lt-htable" role="table" aria-label="WinGo game history">
              <div className="lt-hhead" role="row">
                <span role="columnheader">Period</span>
                <span role="columnheader">Number</span>
                <span role="columnheader">Big Small</span>
                <span role="columnheader">Color</span>
              </div>
              {history.map((row) => <HistoryRow key={row.issueNumber} row={row} />)}
            </div>
          ) : loading ? <Skeleton /> : <Empty>No settled results.</Empty>)}

        {tab === 'MINE' &&
          (!isAuthenticated ? (
            <Empty>Log in to view your bets.</Empty>
          ) : myBets.length ? (
            <div className="lt-bets">
              {myBets.map((bet) => (
                <div className="lt-bet-row" key={bet.betId}>
                  <div>
                    <b>{bet.betType} · {bet.betSelect}</b>
                    <small>{bet.issueNumber}</small>
                  </div>
                  <div className="end">
                    <b>₹{bet.betAmount}</b>
                    <small data-status={String(bet.status).toLowerCase()}>{bet.status}</small>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <Empty>No bets returned.</Empty>
          ))}

        {tab === 'TREND' && <TrendChart trend={trend} history={history} />}
      </div>

      <div className="lt-history-foot">
        <button type="button" onClick={onRefresh} aria-label="Refresh game data" className="lt-refresh lt-pressable">
          <RotateCw size={16} />
        </button>
      </div>
    </section>
  );
});

/* ───────────── page ───────────── */

export const LotteryPage: React.FC = () => {
  const { isAuthenticated, refreshAccount, wallet } = useAuth();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const [games, setGames] = useState<GameItem[]>([]);
  const [gamesLoading, setGamesLoading] = useState(true);
  const [selectedGame, setSelectedGame] = useState(searchParams.get('game') || '');

  const { period, history, loading: roundLoading, error: roundError, reload } = useLotteryRound(selectedGame);

  const [tab, setTab] = useState<DataTab>('RESULTS');
  const [showRules, setShowRules] = useState(false);
  const [myBets, setMyBets] = useState<LotteryMyBet[]>([]);
  const [trend, setTrend] = useState<unknown>(null);

  const [selection, setSelection] = useState<Selection | null>(null);
  const [receipt, setReceipt] = useState<LotteryBetReceipt | null>(null);
  const [betError, setBetError] = useState<string | null>(null);
  const [tabError, setTabError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [listError, setListError] = useState<string | null>(null);

  const loading = gamesLoading || roundLoading;
  const error = betError || tabError || listError || roundError;
  const isK3 = selectedGame.startsWith('k3_');
  const isFiveD = selectedGame.startsWith('5d_');
  const family: Family = isK3 ? 'K3' : isFiveD ? '5D' : 'WinGo';

  /* load game list once */
  useEffect(() => {
    let active = true;
    gameService
      .getGameList({ category: 'LOTTERY' })
      .then(({ games: list }) => {
        if (!active) return;
        setGames(list);
        const has = (id: string) => list.some((g) => g.gameId === id);
        const requested = searchParams.get('game') || '';
        setSelectedGame((cur) => (has(cur) ? cur : has(requested) ? requested : list[0]?.gameId || ''));
      })
      .catch((e) => active && setListError(errMsg(e, 'Could not load games.')))
      .finally(() => active && setGamesLoading(false));
    return () => { active = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /* keep URL in sync */
  useEffect(() => {
    if (selectedGame) setSearchParams({ game: selectedGame }, { replace: true });
  }, [selectedGame, setSearchParams]);

  /* tab data */
  const loadMyBets = useCallback(async () => {
    if (!isAuthenticated || !selectedGame) return;
    try { setMyBets(await lotteryService.myBets(selectedGame)); setTabError(null); }
    catch (e) { setTabError(errMsg(e, 'Could not load bets.')); }
  }, [isAuthenticated, selectedGame]);

  useEffect(() => {
    let active = true;
    if (tab === 'MINE') void loadMyBets();
    if (tab === 'TREND' && selectedGame) {
      lotteryService.trend(selectedGame)
        .then((t) => { if (active) { setTrend(t); setTabError(null); } })
        .catch((e) => active && setTabError(errMsg(e, 'Could not load trend.')));
    }
    return () => { active = false; };
  }, [tab, selectedGame, loadMyBets]);

  /* actions (stable identities so memoised children don't re-render) */
  const openBet = useCallback<Pick>((type, value) => {
    haptic(8);
    setSelection({ type, value });
    setReceipt(null);
    setBetError(null);
  }, []);
  const closeBet = useCallback(() => setSelection(null), []);
  const openRules = useCallback(() => setShowRules(true), []);
  const closeRules = useCallback(() => setShowRules(false), []);
  const refresh = useCallback(() => { void reload(); }, [reload]);
  const selectGame = useCallback((id: string) => {
    setSelectedGame(id);
    setSelection(null);
    setReceipt(null);
  }, []);

  const placeBet = async (amount: string, multiple: number) => {
    if (!isAuthenticated) { navigate('/login'); return; }
    if (!period || !selectedGame || !selection) return;

    setBusy(true);
    setBetError(null);
    try {
      const result = await lotteryService.placeBet({
        gameType: selectedGame,
        issueNumber: period.issueNumber,
        betType: selection.type,
        betSelect: selection.value.toLowerCase(),
        amount,
        multiple: String(multiple),
      });
      setReceipt(result);
      setSelection(null);
      void reload();
      void loadMyBets();
      void refreshAccount().catch(() => undefined);
    } catch (e) {
      setBetError(errMsg(e, 'The backend could not place this bet.'));
    } finally {
      setBusy(false);
    }
  };

  const familyGames = useMemo(() => {
    const prefix = isK3 ? 'k3_' : isFiveD ? '5d_' : 'wingo_';
    return games
      .filter((game) => game.gameId.startsWith(prefix))
      .sort((a, b) => gameSeconds(a.gameId) - gameSeconds(b.gameId));
  }, [games, isK3, isFiveD]);

  const latestResult = history[0];
  const latestPayload = useMemo(() => resultPayload(latestResult), [latestResult]);

  return (
    <main className="lt-page">
      <div className="lt-shell">
        <GameTabs family={family} games={familyGames} selectedId={selectedGame} loading={gamesLoading} onSelect={selectGame} />

        {isFiveD && <FiveDResultSummary row={latestResult} digits={latestPayload.digits} />}

        <RoundSection period={period} loading={loading} family={family} payload={latestPayload} onShowRules={openRules} />

        <div key={family} className="lt-swap">
          {isK3 ? <K3Controls onPick={openBet} /> : isFiveD ? <FiveDControls onPick={openBet} /> : <WinGoControls onPick={openBet} />}
        </div>

        {error && <p role="alert" className="lt-banner error">{error}</p>}
        {receipt && (
          <p role="status" className="lt-banner ok">
            <span>Bet placed for {receipt.issueNumber}. Amount ₹{receipt.netAmount}; balance ₹{receipt.balance}.</span>
            <button type="button" onClick={() => setReceipt(null)} aria-label="Dismiss"><X size={14} /></button>
          </p>
        )}

        <HistoryPanel
          tab={tab}
          onTabChange={setTab}
          history={history}
          myBets={myBets}
          trend={trend}
          loading={loading}
          isAuthenticated={isAuthenticated}
          onRefresh={refresh}
        />
      </div>

      {selection && (
        <BetSheet
          key={`${selection.type}-${selection.value}`}
          selection={selection}
          balance={wallet?.balance ?? 0}
          canSubmit={!!period}
          busy={busy}
          onClose={closeBet}
          onSubmit={(amount, multiple) => void placeBet(amount, multiple)}
        />
      )}

      {showRules && <RulesDialog family={family} onClose={closeRules} />}
    </main>
  );
};