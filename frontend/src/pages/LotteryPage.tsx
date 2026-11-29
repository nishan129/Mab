import React, { FormEvent, useCallback, useEffect, useRef, useState } from 'react';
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
type Selection = { type: 'color' | 'number' | 'size'; value: string };

const COLORS = ['green', 'violet', 'red'] as const;
const BET_AMOUNTS = [10, 100, 500, 1000];
const POLL_MS = 4000;
const TABS: ReadonlyArray<readonly [DataTab, string]> = [
  ['RESULTS', 'Game history'],
  ['TREND', 'Chart'],
  ['MINE', 'My History'],
];

/* ───────────── helpers ───────────── */

const errMsg = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback);
const capitalize = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const pad2 = (n: number) => String(n).padStart(2, '0');
const inr = (n: number) => n.toLocaleString('en-IN', { maximumFractionDigits: 2 });
const isVisible = () => document.visibilityState === 'visible';

const selectionLabel = ({ type, value }: Selection) =>
  type === 'number' ? `Number ${value}` : capitalize(value);

const shortGameName = (name: string) => {
  const num = name.match(/\d+/)?.[0];
  return num ? `${num} ${/min/i.test(name) ? 'Min' : 'Sec'}` : name;
};

/* ───────────── hooks ───────────── */

function useCountdown(remainingSeconds: number | undefined, issueNumber: string | undefined) {
  const [seconds, setSeconds] = useState(remainingSeconds ?? 0);

  useEffect(() => {
    setSeconds(remainingSeconds ?? 0);
    const id = window.setInterval(() => setSeconds((s) => Math.max(0, s - 1)), 1000);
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
      setPeriod(current);
      setHistory([...past].sort((a, b) => b.issueNumber.localeCompare(a.issueNumber, undefined, { numeric: true })));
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

/* ───────────── components ───────────── */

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
    if (validAmount) onSubmit(amount, multiple);
  };

  return (
    <div className="bet-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <form onSubmit={submit} className="bet-sheet" role="dialog" aria-modal="true" aria-label="Place your bet">
        <div className="sheet-grip" />
        <header className="flex items-center justify-between border-b border-white/10 pb-3">
          <div>
            <p className="text-[10px] uppercase tracking-widest text-stone-400">Place your bet</p>
            <h2 className="mt-1 text-lg font-black">{selectionLabel(selection)}</h2>
          </div>
          <button type="button" onClick={onClose} aria-label="Close betting panel" className="rounded-full bg-white/10 p-2">
            <X size={18} />
          </button>
        </header>

        <p className="mt-4 text-xs font-bold text-stone-300">Bet amount</p>
        <div className="mt-2 grid grid-cols-4 gap-2">
          {BET_AMOUNTS.map((v) => (
            <button
              type="button"
              key={v}
              onClick={() => setAmount(String(v))}
              className={`amount-chip ${unit === v ? 'selected' : ''}`}
            >
              ₹{v}
            </button>
          ))}
        </div>

        <label className="mt-3 block text-xs text-stone-400">
          Custom amount
          <div className="amount-field">
            <span>₹</span>
            <input type="number" min="1" step="any" required value={amount} onChange={(e) => setAmount(e.target.value)} />
          </div>
        </label>

        <div className="mt-4 flex items-center justify-between">
          <div>
            <p className="text-xs font-bold">Quantity</p>
            <p className="mt-1 text-[10px] text-stone-500">Total bet amount</p>
          </div>
          <div className="quantity-control">
            <button type="button" aria-label="Decrease quantity" onClick={() => setMultiple((n) => Math.max(1, n - 1))}>
              <Minus size={15} />
            </button>
            <span>{multiple}</span>
            <button type="button" aria-label="Increase quantity" onClick={() => setMultiple((n) => n + 1)}>
              <Plus size={15} />
            </button>
          </div>
        </div>

        <div className="mt-3 flex items-center justify-between rounded-xl bg-black/25 px-3 py-2 text-sm">
          <span className="text-stone-400">Total</span>
          <strong className="text-[#f6d77c]">₹{inr(total)}</strong>
        </div>
        <div className="mt-3 flex items-center justify-between text-xs text-stone-400">
          <span>Available balance</span>
          <b>₹{inr(balance)}</b>
        </div>

        <button
          type="submit"
          disabled={busy || !canSubmit || !validAmount}
          className="mt-4 w-full rounded-xl bg-gradient-to-r from-[#f8d887] via-[#e9b949] to-[#c88924] py-3 text-sm font-black text-[#392608] shadow-lg disabled:opacity-50"
        >
          {busy ? 'Placing bet…' : `Confirm Bet · ₹${inr(total)}`}
        </button>
      </form>
    </div>
  );
};

const Empty: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <p className="p-5 text-center text-xs text-stone-400">{children}</p>
);

const resultTone = (color: string) => {
  const normalized = color.toLowerCase();
  if (normalized.includes('green_violet')) return 'amber';
  if (normalized.includes('red')) return 'red';
  if (normalized.includes('green')) return 'green';
  return 'violet';
};

const TrendChart: React.FC<{ trend: unknown; history: LotteryHistoryItem[] }> = ({ trend, history }) => {
  const data = trend && typeof trend === 'object' ? trend as { numbers?: Record<string, number>; totalRounds?: number } : null;
  if (!data?.numbers) return <Empty>{trend === null ? 'Loading chart data…' : 'No chart data returned.'}</Empty>;
  const values = Object.values(data.numbers).map(Number);
  const max = Math.max(1, ...values);
  return <div className="chart-panel">
    <p className="mb-3 text-xs text-stone-400">Number distribution · {data.totalRounds ?? 0} rounds</p>
    <div className="number-chart">{Array.from({ length: 10 }, (_, n) => {
      const count = Number(data.numbers?.[String(n)] || 0);
      return <div className="chart-column" key={n}><span>{count}</span><div className="chart-bar-track"><i style={{ height: `${Math.max(4, count / max * 100)}%` }} /></div><b>{n}</b></div>;
    })}</div>
    <div className="chart-latest"><h3>Recent draws</h3>{history.slice(0, 12).map((row) => <div key={row.issueNumber} className={`chart-draw ${resultTone(row.color)}`} title={`${row.issueNumber} · ${row.color} · ${row.size}`}>{row.number}</div>)}</div>
  </div>;
};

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

const HistoryPanel: React.FC<HistoryPanelProps> = ({
  tab, onTabChange, history, myBets, trend, loading, isAuthenticated, onRefresh,
}) => (
  <section className="wingo-history">
    <nav className="flex border-b border-white/10">
      {TABS.map(([key, label]) => (
        <button
          key={key}
          onClick={() => onTabChange(key)}
          className={`flex-1 py-3 text-xs font-bold ${
            tab === key ? 'border-b-2 border-[#f2c65e] text-[#f2c65e]' : 'text-stone-400'
          }`}
        >
          {label}
        </button>
      ))}
    </nav>

    {tab === 'RESULTS' &&
      (history.length ? (
        <div className="history-table" role="table" aria-label="WinGo game history">
          <div className="history-table-head" role="row"><span role="columnheader">Period</span><span role="columnheader">Number</span><span role="columnheader">Big Small</span><span role="columnheader">Color</span></div>
          {history.map((row) => (
            <div className="history-table-row" role="row" key={row.issueNumber}>
              <span className="period-cell" role="cell">{row.issueNumber}</span>
              <strong className={`winning-number ${resultTone(row.color)}`} role="cell">{row.number}</strong>
              <span role="cell">{row.size.toLowerCase() === 'big' ? 'Big' : 'Small'}</span>
              <span className="color-cell" role="cell"><i className={`history-color ${resultTone(row.color)}`} title={row.color} aria-label={row.color} /></span>
            </div>
          ))}
        </div>
      ) : (
        <Empty>{loading ? 'Loading results…' : 'No settled results.'}</Empty>
      ))}

    {tab === 'MINE' &&
      (!isAuthenticated ? (
        <Empty>Log in to view your bets.</Empty>
      ) : myBets.length ? (
        myBets.map((bet) => (
          <div className="result-row" key={bet.betId}>
            <span>{bet.issueNumber}</span>
            <b>{bet.betType} · {bet.betSelect}</b>
            <span>₹{bet.betAmount}</span>
            <span>{bet.status}</span>
          </div>
        ))
      ) : (
        <Empty>No bets returned.</Empty>
      ))}

    {tab === 'TREND' && <TrendChart trend={trend} history={history} />}

    <div className="flex justify-end border-t border-white/5 p-2">
      <button onClick={onRefresh} aria-label="Refresh game data" className="p-2 text-amber-200">
        <RotateCw size={15} />
      </button>
    </div>
  </section>
);

/* ───────────── page ───────────── */

export const LotteryPage: React.FC = () => {
  const { isAuthenticated, refreshAccount, wallet } = useAuth();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const [games, setGames] = useState<GameItem[]>([]);
  const [gamesLoading, setGamesLoading] = useState(true);
  const [selectedGame, setSelectedGame] = useState(searchParams.get('game') || '');

  const { period, history, loading: roundLoading, error: roundError, reload } = useLotteryRound(selectedGame);
  const secondsLeft = useCountdown(period?.remainingSeconds, period?.issueNumber);

  const [tab, setTab] = useState<DataTab>('RESULTS');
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

  /* actions */
  const openBet = (type: Selection['type'], value: string) => {
    setSelection({ type, value });
    setReceipt(null);
    setBetError(null);
  };
  const closeBet = useCallback(() => setSelection(null), []);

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

  const selectGame = (id: string) => { setSelectedGame(id); setSelection(null); setReceipt(null); };

  const recent = history.slice(0, 5);
  const gameName = games.find((g) => g.gameId === selectedGame)?.gameName || 'WinGo 30 Sec';

  return (
    <main className="wingo-page min-h-screen px-3 pb-28 pt-3 text-white sm:px-5">
      <div className="wingo-shell mx-auto max-w-[720px] space-y-4">
        {/* game picker */}
        <section className="wingo-games" aria-label="WinGo games">
          {games.map((game) => (
            <button
              key={game.gameId}
              onClick={() => selectGame(game.gameId)}
              className={`wingo-game ${selectedGame === game.gameId ? 'active' : ''}`}
            >
              <img src={game.iconUrl || '/images/games/wingo.png'} alt="" />
              <strong>WinGo</strong>
              <span>{shortGameName(game.gameName)}</span>
            </button>
          ))}
          {!games.length && (
            <div className="p-5 text-sm text-stone-400">{gamesLoading ? 'Loading games…' : 'No WinGo games available.'}</div>
          )}
        </section>

        {/* round info */}
        <section className="wingo-round">
          <div className="flex items-center justify-between gap-3">
            <button type="button" onClick={() => setTab('RESULTS')} className="round-info">
              <List size={14} /> Round information
            </button>
            <div className="text-right">
              <p className="text-sm font-medium text-[#735622]">Time remaining</p>
              <div className="wingo-clock">
                <span>{pad2(Math.floor(secondsLeft / 60))}</span><i>:</i><span>{pad2(secondsLeft % 60)}</span>
              </div>
            </div>
          </div>
          <div className="mt-3 flex items-end justify-between gap-3">
            <div>
              <p className="font-semibold text-[#674d1c]">{gameName}</p>
              <div className="mt-2 flex gap-2">
                {recent.map((row) => (
                  <span key={row.issueNumber} className={`recent-ball ${row.color.toLowerCase()}`}>{row.number}</span>
                ))}
              </div>
            </div>
            <strong className="pb-1 text-xs text-[#725821]">
              {period?.issueNumber || (loading ? 'Loading…' : 'No period')}
            </strong>
          </div>
          <div className="mt-3 flex items-center justify-between border-t border-[#a77925]/25 pt-3 text-xs">
            <span className="font-medium text-[#765b24]">Period ID</span>
            <span className="font-bold text-rose-700">{period?.status || '—'}</span>
          </div>
        </section>

        {/* bet controls */}
        <section className="wingo-controls">
          <div className="grid grid-cols-3 gap-3">
            {COLORS.map((c) => (
              <button key={c} onClick={() => openBet('color', c)} className={`color-bet ${c}`}>{capitalize(c)}</button>
            ))}
          </div>
          <div className="number-grid">
            {Array.from({ length: 10 }, (_, n) => (
              <button
                key={n}
                onClick={() => openBet('number', String(n))}
                className={`number-bet ${n % 2 ? 'green' : 'red'} ${n === 0 || n === 5 ? 'violet-edge' : ''}`}
              >
                <span>{n}</span>
              </button>
            ))}
          </div>
          <div className="grid grid-cols-2 gap-3">
            <button onClick={() => openBet('size', 'big')} className="size-bet">Big</button>
            <button onClick={() => openBet('size', 'small')} className="size-bet">Small</button>
          </div>
        </section>

        {error && (
          <p role="alert" className="rounded-xl border border-rose-400/25 bg-rose-500/10 p-3 text-xs text-rose-200">{error}</p>
        )}
        {receipt && (
          <p role="status" className="rounded-xl border border-emerald-300/20 bg-emerald-300/10 p-3 text-xs text-emerald-100">
            Bet placed for {receipt.issueNumber}. Amount ₹{receipt.netAmount}; balance ₹{receipt.balance}.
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
          onRefresh={() => void reload()}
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

      {secondsLeft >= 1 && secondsLeft <= 5 && (
        <div
          key={`${period?.issueNumber ?? 'round'}-${secondsLeft}`}
          className="wingo-countdown"
          aria-live="assertive"
          aria-atomic="true"
        >
          <span>{secondsLeft}</span>
        </div>
      )}
    </main>
  );
};
