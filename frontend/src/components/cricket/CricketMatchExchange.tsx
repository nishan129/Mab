import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeft, Info, AlertTriangle } from 'lucide-react';
import { cricketService } from '../../services/cricketService';
import { wsService } from '../../services/websocketService';
import { useAuth } from '../../context/AuthContext';

/* ------------------------------------------------------------------ */
/* Types — adjust field names inside `normalize()` if your API differs */
/* ------------------------------------------------------------------ */

export type MarketStatus = 'ACTIVE' | 'SUSPENDED' | 'BALL_RUNNING' | 'CLOSED';
export type MarketKind = 'MATCH_ODDS' | 'BOOKMAKER' | 'SESSION' | 'WP' | 'ODD_EVEN';
export type Side = 'BACK' | 'LAY';

export interface PriceLevel {
  price: number | null;
  size: number | null;
}

export interface Runner {
  id: string;
  name: string;
  back: PriceLevel;
  lay: PriceLevel;
  status?: MarketStatus; // per-runner override (e.g. one team suspended)
}

export interface Market {
  id: string;
  kind: MarketKind;
  name: string;
  status: MarketStatus;
  min?: number | null;
  max?: number | null;
  cashoutEnabled?: boolean;
  notice?: string | null;
  runners: Runner[]; // for SESSION: one runner per session. lay = NO, back = YES
}

export interface TeamScore {
  name: string;
  runs: number | null;
  wickets: number | null;
  overs: string | null; // e.g. "36.3"
  crr: number | null;
  rrr: number | null;
}

export interface ExchangeSnapshot {
  matchId: string;
  title: string; // "Sri Lanka A v India A"
  startTime: string | null; // ISO string
  home: TeamScore;
  away: TeamScore;
  lastBalls?: string[]; // ["1","4","1"]
  statusText?: string | null; // "India A need 12 runs in 8 balls"
  stadiumImage?: string | null;
  markets: Market[];
}

export interface BetSelection {
  matchId: string;
  marketId: string;
  marketKind: MarketKind;
  runnerId: string;
  runnerName: string;
  side: Side;
  price: number;
  size: number | null;
}

interface Props {
  matchId: string;
  onBack?: () => void;
  /** Open your existing bet slip / modal with this selection. */
  onSelect?: (selection: BetSelection) => void;
  onCashout?: (market: Market) => void;
}

/* ----------------------------- Helpers ----------------------------- */

const num = (v: unknown): number | null => {
  const n = typeof v === 'string' ? parseFloat(v) : (v as number);
  return typeof n === 'number' && Number.isFinite(n) ? n : null;
};

const compact = (v: number | null | undefined): string => {
  const n = num(v);
  if (n === null) return '-';
  if (n >= 1_000_000) return `${+(n / 1_000_000).toFixed(2)}m`;
  if (n >= 100_000) return `${+(n / 1000).toFixed(1)}k`;
  return Number.isInteger(n) ? String(n) : n.toFixed(n < 10 ? 2 : 1);
};

const priceText = (v: number | null | undefined): string => {
  const n = num(v);
  if (n === null) return '0';
  return Number.isInteger(n) ? String(n) : String(+n.toFixed(2));
};

const formatStart = (iso: string | null): string => {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const p = (x: number) => String(x).padStart(2, '0');
  return `${p(d.getDate())}/${p(d.getMonth() + 1)}/${d.getFullYear()} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
};

const scoreText = (t: TeamScore): string => {
  if (t.runs === null) return 'Yet to bat';
  const w = t.wickets === null ? '' : `/${t.wickets}`;
  const o = t.overs ? ` (${t.overs})` : '';
  return `${t.runs}${w}${o}`;
};

const effectiveStatus = (market: Market, runner?: Runner): MarketStatus => {
  if (market.status === 'CLOSED') return 'CLOSED';
  if (runner?.status && runner.status !== 'ACTIVE') return runner.status;
  return market.status;
};

/**
 * Single place to map your backend payload to the UI model.
 * Accepts either the UI shape directly or a payload wrapped in { exchange }.
 */
function normalize(raw: any): ExchangeSnapshot | null {
  const d = raw?.exchange ?? raw;
  if (!d) return null;
  // The cricket API returns the current match detail shape, where markets are
  // keyed by market name. Convert it to this exchange view's list-based model.
  if (!Array.isArray(d.markets) && d.markets?.matchWinner) {
    const status = (value: string): MarketStatus => {
      if (value === 'OPEN') return 'ACTIVE';
      if (value === 'SETTLED' || value === 'VOID') return 'CLOSED';
      return 'SUSPENDED';
    };
    const matchMarket = d.markets.matchWinner;
    const team = (side: 'home' | 'away', value: any) => ({
      id: String(value?.code ?? side),
      name: value?.name ?? '',
      back: { price: num(matchMarket.exchangeQuotes?.[side]?.back), size: num(matchMarket.liquidity) },
      lay: { price: num(matchMarket.exchangeQuotes?.[side]?.lay), size: num(matchMarket.liquidity) },
    });
    const score = (value: any): TeamScore => {
      const rawScore = String(value?.score ?? '');
      const parsed = rawScore.match(/^(\d+)(?:\/(\d+))?(?:\s*\((\d+(?:\.\d+)?)\))?/);
      return {
        name: value?.name ?? '',
        runs: parsed ? Number(parsed[1]) : null,
        wickets: parsed?.[2] ? Number(parsed[2]) : null,
        overs: parsed?.[3] ?? null,
        crr: null,
        rrr: null,
      };
    };
    raw = {
      matchId: d.id,
      title: `${d.home?.name ?? ''} v ${d.away?.name ?? ''}`,
      startTime: d.startTime ?? d.scheduledAt ?? null,
      home: score(d.home),
      away: score(d.away),
      statusText: d.liveSummary ?? d.statusText ?? null,
      markets: [{
        id: String(matchMarket.marketId ?? 'match-winner'),
        kind: 'MATCH_ODDS',
        name: matchMarket.title ?? 'Match Winner',
        status: status(matchMarket.status),
        runners: [team('home', d.home), team('away', d.away)],
      }],
    };
  }
  const data = raw?.exchange ?? raw;
  if (!Array.isArray(data.markets)) return null;
  const level = (l: any): PriceLevel => ({ price: num(l?.price), size: num(l?.size) });
  const team = (t: any): TeamScore => ({
    name: t?.name ?? '',
    runs: num(t?.runs),
    wickets: num(t?.wickets),
    overs: t?.overs != null ? String(t.overs) : null,
    crr: num(t?.crr),
    rrr: num(t?.rrr),
  });
  return {
    matchId: String(data.matchId ?? data.id),
    title: data.title ?? `${data.home?.name ?? ''} v ${data.away?.name ?? ''}`,
    startTime: data.startTime ?? null,
    home: team(data.home),
    away: team(data.away),
    lastBalls: data.lastBalls ?? [],
    statusText: data.statusText ?? null,
    stadiumImage: data.stadiumImage ?? null,
    markets: data.markets.map((m: any): Market => ({
      id: String(m.id),
      kind: m.kind,
      name: m.name,
      status: m.status ?? 'ACTIVE',
      min: num(m.min),
      max: num(m.max),
      cashoutEnabled: !!m.cashoutEnabled,
      notice: m.notice ?? null,
      runners: (m.runners ?? []).map((r: any): Runner => ({
        id: String(r.id),
        name: r.name,
        back: level(r.back),
        lay: level(r.lay),
        status: r.status,
      })),
    })),
  };
}

/** Briefly highlights a cell when its value changes. */
function useFlash(value: unknown): boolean {
  const prev = useRef(value);
  const [flash, setFlash] = useState(false);
  useEffect(() => {
    if (prev.current === value) return;
    prev.current = value;
    setFlash(true);
    const t = window.setTimeout(() => setFlash(false), 700);
    return () => window.clearTimeout(t);
  }, [value]);
  return flash;
}

/* ----------------------------- UI parts ----------------------------- */

const GRID = 'grid grid-cols-[minmax(0,1fr)_76px_76px] sm:grid-cols-[minmax(0,1fr)_132px_132px]';

const PriceCell: React.FC<{
  side: Side;
  level: PriceLevel;
  disabled: boolean;
  selected?: boolean;
  onClick: () => void;
}> = ({ side, level, disabled, selected = false, onClick }) => {
  const flash = useFlash(`${level.price}|${level.size}`);
  const tone = side === 'BACK' ? 'bg-[#3b321e]' : 'bg-[#29251c]';
  return (
    <button
      type="button"
      disabled={disabled}
      aria-pressed={selected}
      onClick={onClick}
      aria-label={`${side} ${priceText(level.price)}`}
      className={`${tone} ${selected ? 'ring-2 ring-inset ring-[#D9AC52]' : ''} ${flash ? 'ring-2 ring-inset ring-amber-300' : ''} text-amber-100 flex flex-col items-center justify-center py-1.5 min-h-[56px] border-l border-[var(--casino-border)]/30 transition-shadow disabled:cursor-not-allowed`}
    >
      <span className="text-base sm:text-lg font-extrabold leading-tight">{priceText(level.price)}</span>
      <span className="text-[11px] sm:text-xs font-medium leading-tight">{compact(level.size)}</span>
    </button>
  );
};

const StatusOverlay: React.FC<{ status: MarketStatus }> = ({ status }) => {
  if (status === 'ACTIVE') return null;
  const label = status === 'BALL_RUNNING' ? 'BALL RUNNING' : status;
  return (
    <div className="absolute inset-0 z-10 flex items-center justify-center bg-[var(--casino-surface)]/65 pointer-events-auto">
      <span className="text-[#ff3b3b] font-black text-sm sm:text-base tracking-wide text-center px-1">{label}</span>
    </div>
  );
};

const SectionBar: React.FC<{
  title: string;
  showCashout?: boolean;
  onCashout?: () => void;
  icon?: boolean;
}> = ({ title, showCashout, onCashout, icon = true }) => (
  <div className="flex items-center justify-between gap-2 bg-[var(--casino-raised)] px-2.5 py-2 text-white">
    <div className="flex items-center gap-2 min-w-0">
      <h3 className="text-sm sm:text-base font-medium truncate">{title}</h3>
      {showCashout && (
        <button
          type="button"
          onClick={onCashout}
          className="bg-[#bf913a] hover:bg-[#E7C477] text-[#18130a] text-xs sm:text-sm font-extrabold px-2.5 py-1 rounded-sm shrink-0"
        >
          CASHOUT
        </button>
      )}
    </div>
    {icon && <Info className="w-4 h-4 shrink-0" aria-hidden="true" />}
  </div>
);

const Notice: React.FC<{ text?: string | null }> = ({ text }) =>
  text ? (
    <div className="bg-[var(--casino-surface)] border border-[var(--casino-border)] px-2 py-2 text-right text-[11px] sm:text-xs font-bold text-amber-300">
      {text}
    </div>
  ) : null;

const limits = (m: Market) => `Min:${compact(m.min)} Max:${compact(m.max)}`;

/** Match Odds, Bookmaker, W/P and Odd/Even all share this back/lay table. */
const BackLayMarket: React.FC<{
  market: Market;
  matchId: string;
  onSelect?: (s: BetSelection) => void;
  onCashout?: (m: Market) => void;
}> = ({ market, matchId, onSelect, onCashout }) => {
  const [selectedCell, setSelectedCell] = useState<string | null>(null);
  const pick = (r: Runner, side: Side) => {
    const level = side === 'BACK' ? r.back : r.lay;
    if (!onSelect || !level.price) return;
    setSelectedCell(`${r.id}:${side}`);
    onSelect({
      matchId,
      marketId: market.id,
      marketKind: market.kind,
      runnerId: r.id,
      runnerName: r.name,
      side,
      price: level.price,
      size: level.size,
    });
  };

  return (
    <section className="border border-[var(--casino-border)]/60">
      <SectionBar
        title={market.name}
        showCashout={market.cashoutEnabled}
        onCashout={() => onCashout?.(market)}
      />
      <div className={`${GRID} bg-[var(--casino-surface)] border-b border-[var(--casino-border)] text-gray-100`}>
        <div className="px-2 py-2 text-xs sm:text-sm font-bold flex items-center">{limits(market)}</div>
        <div className="bg-[#3b321e] text-amber-100 text-center font-extrabold text-sm py-2 border-l border-[var(--casino-border)]/30">BACK</div>
        <div className="bg-[#29251c] text-amber-100 text-center font-extrabold text-sm py-2 border-l border-[var(--casino-border)]/30">LAY</div>
      </div>

      {market.runners.map((r) => {
        const status = effectiveStatus(market, r);
        const blocked = status !== 'ACTIVE';
        return (
          <div key={r.id} className={`${GRID} bg-[var(--casino-surface)] border-b border-[var(--casino-border)] text-gray-100`}>
            <div className="px-2 py-2 text-sm sm:text-base font-semibold self-start break-words">{r.name}</div>
            <div className="relative col-span-2 grid grid-cols-2">
              <PriceCell side="BACK" level={r.back} disabled={blocked || !r.back.price} selected={selectedCell === `${r.id}:BACK`} onClick={() => pick(r, 'BACK')} />
              <PriceCell side="LAY" level={r.lay} disabled={blocked || !r.lay.price} selected={selectedCell === `${r.id}:LAY`} onClick={() => pick(r, 'LAY')} />
              <StatusOverlay status={status} />
            </div>
          </div>
        );
      })}
      <Notice text={market.notice} />
    </section>
  );
};

const SessionMarket: React.FC<{
  markets: Market[];
  matchId: string;
  onSelect?: (s: BetSelection) => void;
}> = ({ markets, matchId, onSelect }) => {
  const [selectedCell, setSelectedCell] = useState<string | null>(null);
  const rows = markets.flatMap((m) => m.runners.map((r) => ({ m, r })));
  if (rows.length === 0) return null;

  const pick = (m: Market, r: Runner, side: Side) => {
    // Session: NO is the LAY side, YES is the BACK side.
    const level = side === 'BACK' ? r.back : r.lay;
    if (!onSelect || !level.price) return;
    setSelectedCell(`${m.id}:${r.id}:${side}`);
    onSelect({
      matchId,
      marketId: m.id,
      marketKind: m.kind,
      runnerId: r.id,
      runnerName: r.name,
      side,
      price: level.price,
      size: level.size,
    });
  };

  return (
    <section className="border border-[var(--casino-border)]/60">
      <div className={`${GRID} bg-[var(--casino-raised)] text-white`}>
        <div className="px-2.5 py-2 text-sm sm:text-base font-medium flex items-center gap-2">
          SESSIONS <Info className="w-4 h-4" aria-hidden="true" />
        </div>
        <div className="bg-[#29251c] text-amber-100 text-center font-semibold py-2 border-l border-[var(--casino-border)]/30">No</div>
        <div className="bg-[#3b321e] text-amber-100 text-center font-semibold py-2 border-l border-[var(--casino-border)]/30">Yes</div>
      </div>

      {rows.map(({ m, r }) => {
        const status = effectiveStatus(m, r);
        const blocked = status !== 'ACTIVE';
        return (
          <div key={`${m.id}-${r.id}`} className={`${GRID} bg-[var(--casino-surface)] border-b border-[var(--casino-border)] text-gray-100`}>
            <div className="px-2 py-2 flex items-center justify-between gap-2 min-w-0">
              <span className="text-sm sm:text-base font-semibold break-words">{r.name}</span>
              <span className="text-[10px] text-gray-400 shrink-0 hidden sm:inline">{limits(m)}</span>
              <Info className="w-4 h-4 text-amber-400 shrink-0" aria-hidden="true" />
            </div>
            <div className="relative col-span-2 grid grid-cols-2">
              <PriceCell side="LAY" level={r.lay} disabled={blocked || !r.lay.price} selected={selectedCell === `${m.id}:${r.id}:LAY`} onClick={() => pick(m, r, 'LAY')} />
              <PriceCell side="BACK" level={r.back} disabled={blocked || !r.back.price} selected={selectedCell === `${m.id}:${r.id}:BACK`} onClick={() => pick(m, r, 'BACK')} />
              <StatusOverlay status={status} />
            </div>
          </div>
        );
      })}
    </section>
  );
};

const ScoreBoard: React.FC<{ data: ExchangeSnapshot }> = ({ data }) => {
  const style: React.CSSProperties = data.stadiumImage
    ? { backgroundImage: `linear-gradient(rgba(0,0,0,.55), rgba(0,0,0,.55)), url(${data.stadiumImage})` }
    : { backgroundImage: 'linear-gradient(rgba(0,0,0,.35), rgba(0,0,0,.65)), linear-gradient(#0c2a14, #07120a)' };

  const Side: React.FC<{ t: TeamScore; align: 'left' | 'right' }> = ({ t, align }) => (
    <div className={`min-w-0 ${align === 'right' ? 'text-right' : 'text-left'}`}>
      <p className="text-base sm:text-xl font-extrabold text-white truncate">{t.name}</p>
      <p className="text-sm sm:text-lg font-bold text-white">{scoreText(t)}</p>
      <p className="text-xs sm:text-sm font-bold text-white/90">
        CRR : {t.crr ?? '-'} | RRR : {t.rrr ?? '-'}
      </p>
    </div>
  );

  return (
    <div>
      <div className="flex items-center justify-between gap-2 bg-[var(--casino-raised)] text-white px-2.5 py-2">
        <h2 className="text-sm sm:text-base font-bold truncate">{data.title}</h2>
        <span className="text-xs sm:text-sm font-medium shrink-0">{formatStart(data.startTime)}</span>
      </div>
      <div className="bg-cover bg-center px-3 py-4 sm:py-6 min-h-[130px]" style={style}>
        <div className="grid grid-cols-[1fr_auto_1fr] items-center gap-2">
          <Side t={data.home} align="left" />
          <div className="text-white text-xs font-bold text-center">
            {(data.lastBalls ?? []).join(' ')}
          </div>
          <Side t={data.away} align="right" />
        </div>
        {data.statusText && (
          <p className="mt-3 text-center text-xs sm:text-sm font-bold text-amber-300">{data.statusText}</p>
        )}
      </div>
    </div>
  );
};

type NavTab = 'ALL' | 'SESSIONS' | 'WP' | 'ODD_EVEN';
const NAV: Array<{ id: NavTab; label: string }> = [
  { id: 'ALL', label: 'ALL' },
  { id: 'SESSIONS', label: 'SESSIONS' },
  { id: 'WP', label: 'W/P MARKET' },
  { id: 'ODD_EVEN', label: 'ODD/EVEN' },
];

const Skeleton: React.FC = () => (
  <div className="animate-pulse space-y-2" role="status" aria-label="Loading match">
    <div className="h-9 bg-[var(--casino-raised)]/70" />
    <div className="h-36 bg-[var(--casino-surface)]" />
    <div className="h-9 bg-[var(--casino-raised)]/70" />
    <div className="h-32 bg-[var(--casino-surface)]" />
    <div className="h-9 bg-[var(--casino-raised)]/70" />
    <div className="h-32 bg-[var(--casino-surface)]" />
  </div>
);

/* ----------------------------- Page ----------------------------- */

export const CricketMatchExchange: React.FC<Props> = ({ matchId, onBack, onSelect, onCashout }) => {
  const { isAuthenticated } = useAuth();
  const [data, setData] = useState<ExchangeSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<NavTab>('ALL');
  const [wsConnected, setWsConnected] = useState(wsService.isConnected());

  const requestId = useRef(0);
  const wasConnected = useRef(wsService.isConnected());
  const matchIdRef = useRef(matchId);
  matchIdRef.current = matchId;

  const load = useCallback(
    async (visible: boolean) => {
      const id = ++requestId.current;
      if (visible) {
        setLoading(true);
        setError(null);
      }
      try {
        const res = await cricketService.getMatchById(matchId);
        if (id !== requestId.current) return;
        const snap = normalize(res);
        if (!snap) throw new Error('Unexpected response');
        setData(snap);
        setError(null);
      } catch (e) {
        console.error('Failed to load match exchange:', e);
        if (id === requestId.current && visible) setError('Could not load this match. Try again.');
      } finally {
        if (id === requestId.current) setLoading(false);
      }
    },
    [matchId]
  );

  useEffect(() => {
    setData(null);
    void load(true);
  }, [load]);

  // Reconcile once after a real reconnect.
  useEffect(
    () =>
      wsService.subscribeConnection((connected: boolean) => {
        setWsConnected(connected);
        if (connected && !wasConnected.current) void load(false);
        wasConnected.current = connected;
      }),
    [load]
  );

  // Live updates: replace the snapshot in place, no page refresh and no loading flash.
  useEffect(
    () =>
      wsService.subscribe((message: any) => {
        if (message?.code !== 'CRICKET_EXCHANGE_UPDATED') return;
        const snap = normalize(message?.data);
        if (!snap || snap.matchId !== String(matchIdRef.current)) return;
        setData(snap);
      }),
    []
  );

  // Polling fallback only while the socket is down.
  useEffect(() => {
    if (wsConnected) return;
    const t = window.setInterval(() => void load(false), 5000);
    return () => window.clearInterval(t);
  }, [wsConnected, load]);

  const markets = data?.markets ?? [];
  const byKind = useMemo(
    () => ({
      odds: markets.filter((m) => m.kind === 'MATCH_ODDS'),
      book: markets.filter((m) => m.kind === 'BOOKMAKER'),
      session: markets.filter((m) => m.kind === 'SESSION'),
      wp: markets.filter((m) => m.kind === 'WP'),
      oddEven: markets.filter((m) => m.kind === 'ODD_EVEN'),
    }),
    [markets]
  );

  const renderBackLay = (list: Market[]) =>
    list.map((m) => (
      <BackLayMarket
        key={m.id}
        market={m}
        matchId={matchId}
        onSelect={isAuthenticated ? onSelect : undefined}
        onCashout={onCashout}
      />
    ));

  const nothing =
    tab === 'SESSIONS' ? byKind.session.length === 0
    : tab === 'WP' ? byKind.wp.length === 0
    : tab === 'ODD_EVEN' ? byKind.oddEven.length === 0
    : markets.length === 0;

  return (
    <div className="min-h-screen bg-[var(--casino-bg)] text-gray-100 pb-24">
      <div className="max-w-3xl mx-auto min-w-0">
        {onBack && (
          <button
            type="button"
            onClick={onBack}
            className="flex items-center gap-1.5 px-3 py-2 text-xs font-bold text-gray-300 hover:text-white"
          >
            <ArrowLeft className="w-4 h-4" aria-hidden="true" /> All matches
          </button>
        )}

        {loading && !data ? (
          <Skeleton />
        ) : error && !data ? (
          <div className="m-3 p-8 text-center space-y-3 bg-[var(--casino-surface)] border border-rose-500/30">
            <AlertTriangle className="w-8 h-8 text-rose-400 mx-auto" aria-hidden="true" />
            <p className="text-sm text-gray-300">{error}</p>
            <button
              type="button"
              onClick={() => void load(true)}
              className="px-5 py-2 bg-[#f5b301] text-black font-extrabold text-xs"
            >
              Try again
            </button>
          </div>
        ) : data ? (
          <div className="space-y-2">
            <ScoreBoard data={data} />

            {!isAuthenticated && (
              <p className="mx-2 px-3 py-2 text-xs text-amber-300 bg-[var(--casino-surface)] border border-[var(--casino-border)]">
                Log in to place bets. Odds update live.
              </p>
            )}

            {(tab === 'ALL') && (
              <>
                {renderBackLay(byKind.odds)}
                {renderBackLay(byKind.book)}
              </>
            )}

            {/* Market navigation */}
            <div role="tablist" aria-label="Betting markets" className="grid grid-cols-4 bg-[var(--casino-raised)]">
              {NAV.map((n) => (
                <button
                  key={n.id}
                  type="button"
                  role="tab"
                  aria-selected={tab === n.id}
                  onClick={() => setTab(n.id)}
                  className={`py-3 text-[11px] sm:text-sm font-extrabold border-l first:border-l-0 border-white/70 ${
                    tab === n.id ? 'bg-[var(--casino-raised)] text-white' : 'text-white hover:bg-[#29251c]'
                  }`}
                >
                  {n.label}
                </button>
              ))}
            </div>
            <div className="bg-[var(--casino-raised)] text-white text-center text-sm font-extrabold py-3">XTRA MARKET</div>

            {(tab === 'ALL' || tab === 'SESSIONS') && (
              <SessionMarket markets={byKind.session} matchId={matchId} onSelect={isAuthenticated ? onSelect : undefined} />
            )}
            {(tab === 'ALL' || tab === 'WP') && renderBackLay(byKind.wp)}
            {(tab === 'ALL' || tab === 'ODD_EVEN') && renderBackLay(byKind.oddEven)}

            {nothing && (
              <p className="mx-2 p-6 text-center text-xs text-gray-400 bg-[var(--casino-surface)] border border-[var(--casino-border)]">
                No markets available right now.
              </p>
            )}
          </div>
        ) : null}
      </div>
    </div>
  );
};

export default CricketMatchExchange;
