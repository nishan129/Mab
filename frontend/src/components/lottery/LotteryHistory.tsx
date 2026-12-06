import React, { memo, useEffect, useRef, useState } from 'react';
import { RotateCw } from 'lucide-react';
import { lotteryService, LotteryHistoryItem, LotteryMyBet } from '../../services/lotteryService';
import { DataTab, DIGITS, DICE_PIPS, HISTORY_TABS, resultPayload, resultTone, errMsg } from './lotteryTypes';
import { Empty, Segmented, Skeleton } from './LotteryShared';
// Modern layout layer. It only adds spacing, shape and typography, no colors.
import '../../css/HistoryPanel.css';

const PAGE_SIZE = 10;

const sortDesc = (rows: LotteryHistoryItem[]) =>
  [...rows].sort((a, b) => b.issueNumber.localeCompare(a.issueNumber, undefined, { numeric: true }));

/* ───────────── trend ───────────── */

const TrendChart = memo(function TrendChart({ trend, history }: { trend: unknown; history: LotteryHistoryItem[] }) {
  const data = trend && typeof trend === 'object'
    ? (trend as { numbers?: Record<string, number>; totalRounds?: number })
    : null;
  if (!data?.numbers) return <Empty>{trend === null ? 'Loading chart data…' : 'No chart data returned.'}</Empty>;

  const values = Object.values(data.numbers).map(Number);
  const max = Math.max(1, ...values);
  return (
    <div className="lt-chart">
      <div className="lt-m-section-head">
        <p className="lt-chart-title">Number distribution</p>
        <small>{data.totalRounds ?? 0} rounds</small>
      </div>
      <div className="lt-bars">
        {DIGITS.map((n) => {
          const count = Number(data.numbers?.[String(n)] || 0);
          return (
            <div className="lt-bar" key={n} title={`${n}: ${count}`}>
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
        <div className="lt-m-draws">
          {history.slice(0, 12).map((row) => (
            <div key={row.issueNumber} className={`lt-draw ${resultTone(row.color)}`} title={`${row.issueNumber} · ${row.color} · ${row.size}`}>
              {row.number}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
});

/* ───────────── rows ───────────── */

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

const ClassBadge = ({ label, tone }: { label: string; tone: string }) => <span className={`lt-class-badge ${tone}`}>{label}</span>;

const ResultDie = memo(function ResultDie({ value }: { value?: number }) {
  const pips = value && DICE_PIPS[value] ? DICE_PIPS[value] : [];
  return <span className="lt-history-die" aria-label={value ? `Die result ${value}` : 'Dice result unavailable'}>
    {value ? Array.from({ length: 9 }, (_, i) => <i key={i} className={pips.includes(i) ? 'shown' : ''} />) : <b>—</b>}
  </span>;
});

/* ───────────── paginated history (WinGo, K3, 5D) ─────────────
 * Loads only PAGE_SIZE rows per request. The next page is requested when the
 * user clicks the arrow. Visited pages are cached until a new issue arrives
 * or the refresh button is pressed.
 */

type Variant = 'wingo' | 'k3' | 'fived';
interface PageResult { rows: LotteryHistoryItem[]; hasNext: boolean }

const GameHistoryTable = memo(function GameHistoryTable({
  gameType, variant, latestIssue, latestResult, refreshTick,
}: { gameType: string; variant: Variant; latestIssue?: string; latestResult?: LotteryHistoryItem; refreshTick: number }) {
  const [page, setPage] = useState(1);
  const [records, setRecords] = useState<LotteryHistoryItem[]>([]);
  const [hasNext, setHasNext] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const cacheRef = useRef<Map<number, PageResult>>(new Map());
  // Only used if the backend ignores paging and returns everything at once
  const allRef = useRef<LotteryHistoryItem[] | null>(null);
  const versionRef = useRef('');

  useEffect(() => {
    let active = true;

    const version = `${latestIssue ?? ''}|${refreshTick}`;
    if (versionRef.current !== version) {
      cacheRef.current.clear();
      allRef.current = null;
      versionRef.current = version;
    }

    const cached = cacheRef.current.get(page);
    if (cached) {
      setRecords(cached.rows);
      setHasNext(cached.hasNext);
      setError(null);
      setLoading(false);
      return () => { active = false; };
    }

    const fromAll = (all: LotteryHistoryItem[]): PageResult => ({
      rows: all.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE),
      hasNext: all.length > page * PAGE_SIZE,
    });

    setLoading(true);
    (async () => {
      try {
        let result: PageResult;
        if (allRef.current) {
          result = fromAll(allRef.current);
        } else {
          const data = await lotteryService.history(gameType,);
          if (!active) return;
          if (data.length > PAGE_SIZE) {
            allRef.current = sortDesc(data);
            result = fromAll(allRef.current);
          } else {
            result = { rows: sortDesc(data), hasNext: data.length === PAGE_SIZE };
          }
        }

        // The previous page claimed a next page, but there is nothing here: step back
        if (!result.rows.length && page > 1) {
          const prev = cacheRef.current.get(page - 1);
          if (prev) cacheRef.current.set(page - 1, { ...prev, hasNext: false });
          setPage(page - 1);
          return;
        }

        cacheRef.current.set(page, result);
        setRecords(result.rows);
        setHasNext(result.hasNext);
        setError(null);
      } catch (e) {
        if (active) setError(errMsg(e, 'Could not load game history.'));
      } finally {
        if (active) setLoading(false);
      }
    })();

    return () => { active = false; };
  }, [gameType, page, latestIssue, refreshTick]);

  if (loading && !records.length && !latestResult) return <Skeleton />;
  if (error && !records.length && !latestResult) return <Empty>{error}</Empty>;

  const isK3 = variant === 'k3';
  const isFiveD = variant === 'fived';
  const visibleRecords = page === 1 && latestResult
    ? [latestResult, ...records.filter((row) => row.issueNumber !== latestResult.issueNumber)].slice(0, PAGE_SIZE)
    : records;

  return <div className="lt-game-history-wrap" aria-busy={loading}>
    {error && <p role="alert" className="lt-history-error">{error}</p>}

    {records.length ? (
      variant === 'wingo' ? (
        <div className="lt-htable" role="table" aria-label="WinGo game history">
          <div className="lt-hhead" role="row">
            <span role="columnheader">Period</span>
            <span role="columnheader">Number</span>
            <span role="columnheader">Big Small</span>
            <span role="columnheader">Color</span>
          </div>
          {visibleRecords.map((row) => <HistoryRow key={row.issueNumber} row={row} />)}
        </div>
      ) : (
        <div className={`lt-game-history ${variant}`} role="table" aria-label={`${isK3 ? 'K3' : '5D'} game history`}>
          <div className="lt-game-history-head" role="row">{isK3 ? <><span>Period</span><span>Sum</span><span>Big/Small</span><span>Odd/Even</span><span>Results</span></> : <><span>Period</span><span>Result</span><span>Sum</span></>}</div>
          {visibleRecords.map((row) => {
            const data = resultPayload(row);
            const digits = data.digits?.length === 5 ? data.digits : [];
            const dice = data.dice?.length === 3 ? data.dice : [];
            const big = row.size.toLowerCase() === 'big';
            const even = row.number % 2 === 0;
            return <div className="lt-game-history-row" role="row" key={row.issueNumber}>
              <span className="lt-history-period" role="cell">{row.issueNumber}</span>
              {isK3 ? <>
                <strong className="lt-history-total" role="cell">{row.number}</strong>
                <span role="cell"><ClassBadge label={big ? 'Big' : 'Small'} tone={big ? 'big' : 'small'} /></span>
                <span role="cell"><ClassBadge label={even ? 'Even' : 'Odd'} tone={even ? 'even' : 'odd'} /></span>
                <span className="lt-history-dice" role="cell">{[0, 1, 2].map((i) => <ResultDie key={i} value={dice[i]} />)}</span>
              </> : <>
                <span className="lt-history-digits" role="cell">{[0, 1, 2, 3, 4].map((i) => <i key={i}>{digits[i] ?? '—'}</i>)}</span>
                <span className="lt-history-badges" role="cell"><ClassBadge label={big ? 'B' : 'S'} tone={big ? 'big' : 'small'} /><ClassBadge label={even ? 'E' : 'O'} tone={even ? 'even' : 'odd'} /></span>
              </>}
            </div>;
          })}
        </div>
      )
    ) : <Empty>{loading ? 'Loading game history…' : 'No settled results yet.'}</Empty>}

    <div className="lt-history-pagination">
      <button type="button" disabled={page <= 1 || loading} onClick={() => setPage((p) => Math.max(1, p - 1))} aria-label="Previous history page">‹</button>
      <span aria-live="polite">Page {page}</span>
      <button type="button" disabled={!hasNext || loading} onClick={() => setPage((p) => p + 1)} aria-label="Next history page">›</button>
    </div>
  </div>;
});

/* ───────────── panel ───────────── */

interface HistoryPanelProps {
  tab: DataTab;
  onTabChange: (t: DataTab) => void;
  history: LotteryHistoryItem[];
  myBets: LotteryMyBet[];
  trend: unknown;
  loading: boolean;
  isAuthenticated: boolean;
  gameType: string;
  latestIssue?: string;
  latestResult?: LotteryHistoryItem;
  onRefresh: () => void;
}

export const HistoryPanel = memo(function HistoryPanel({
  tab, onTabChange, history, myBets, trend, loading, isAuthenticated, gameType, latestIssue, latestResult, onRefresh,
}: HistoryPanelProps) {
  const [refreshTick, setRefreshTick] = useState(0);
  const variant: Variant = gameType.startsWith('k3_') ? 'k3' : gameType.startsWith('5d_') ? 'fived' : 'wingo';

  const handleRefresh = () => {
    setRefreshTick((t) => t + 1);
    onRefresh();
  };

  return (
    <section className="lt-card lt-history">
      <div className="lt-m-head">
        <div className="lt-history-tabs">
          <Segmented items={HISTORY_TABS} value={tab} onChange={onTabChange} label="Game data" />
        </div>
        <button type="button" onClick={handleRefresh} aria-label="Refresh game data" className="lt-refresh lt-pressable">
          <RotateCw size={16} className={loading ? 'animate-spin' : undefined} />
        </button>
      </div>

      <div key={tab} className="lt-swap">
        {tab === 'RESULTS' && (
          // key remounts the table on game change, so it starts again at page 1
          <GameHistoryTable
            key={gameType}
            gameType={gameType}
            variant={variant}
            latestIssue={latestIssue}
            latestResult={latestResult}
            refreshTick={refreshTick}
          />
        )}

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
    </section>
  );
});
