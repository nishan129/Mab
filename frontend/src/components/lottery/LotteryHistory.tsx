import React, { memo, useEffect, useState } from 'react';
import { RotateCw } from 'lucide-react';
import { lotteryService, LotteryHistoryItem, LotteryMyBet } from '../../services/lotteryService';
import { DataTab, DIGITS, DICE_PIPS, HISTORY_TABS, resultPayload, resultTone, errMsg } from './lotteryTypes';
import { Empty, Segmented, Skeleton } from './LotteryShared';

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

const ClassBadge = ({ label, tone }: { label: string; tone: string }) => <span className={`lt-class-badge ${tone}`}>{label}</span>;

const ResultDie = memo(function ResultDie({ value }: { value?: number }) {
  const pips = value && DICE_PIPS[value] ? DICE_PIPS[value] : [];
  return <span className="lt-history-die" aria-label={value ? `Die result ${value}` : 'Dice result unavailable'}>
    {value ? Array.from({ length: 9 }, (_, i) => <i key={i} className={pips.includes(i) ? 'shown' : ''} />) : <b>—</b>}
  </span>;
});

const GameHistoryTable = memo(function GameHistoryTable({
  gameType, latestIssue,
}: { gameType: string; latestIssue?: string }) {
  const isK3 = gameType.startsWith('k3_');
  const [page, setPage] = useState(1);
  const [records, setRecords] = useState<LotteryHistoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setPage(1);
    setRecords([]);
  }, [gameType]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    lotteryService.history(gameType)
      .then((data) => {
        if (active) {
          const sorted = [...data].sort((a, b) => b.issueNumber.localeCompare(a.issueNumber, undefined, { numeric: true }));
          setRecords(sorted);
          setPage((current) => Math.min(current, Math.max(1, Math.ceil(sorted.length / 10))));
          setError(null);
        }
      })
      .catch((e) => { if (active) setError(errMsg(e, 'Could not load game history.')); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [gameType, latestIssue]);

  if (loading && !records.length) return <Skeleton />;
  if (error && !records.length) return <Empty>{error}</Empty>;
  const totalPages = Math.max(1, Math.ceil(records.length / 10));
  const items = records.slice((page - 1) * 10, page * 10);

  return <div className="lt-game-history-wrap">
    {error && <p role="alert" className="lt-history-error">{error}</p>}
    {items.length ? <div className={`lt-game-history ${isK3 ? 'k3' : 'fived'}`} role="table" aria-label={`${isK3 ? 'K3' : '5D'} game history`}>
      <div className="lt-game-history-head" role="row">{isK3 ? <><span>Period</span><span>Sum</span><span>Big/Small</span><span>Odd/Even</span><span>Results</span></> : <><span>Period</span><span>Result</span><span>Sum</span></>}</div>
      {items.map((row) => {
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
    </div> : <Empty>{loading ? 'Loading game history…' : 'No settled results yet.'}</Empty>}
    <div className="lt-history-pagination">
      <button type="button" disabled={page <= 1 || loading} onClick={() => setPage((p) => Math.max(1, p - 1))} aria-label="Previous history page">‹</button>
      <span>{page}/{totalPages}</span>
      <button type="button" disabled={page >= totalPages || loading} onClick={() => setPage((p) => Math.min(totalPages, p + 1))} aria-label="Next history page">›</button>
    </div>
  </div>;
});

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
  onRefresh: () => void;
}

export const HistoryPanel = memo(function HistoryPanel({
  tab, onTabChange, history, myBets, trend, loading, isAuthenticated, gameType, latestIssue, onRefresh,
}: HistoryPanelProps) {
  return (
    <section className="lt-card lt-history">
      <div className="lt-history-tabs">
        <Segmented items={HISTORY_TABS} value={tab} onChange={onTabChange} label="Game data" />
      </div>

      <div key={tab} className="lt-swap">
        {tab === 'RESULTS' && (gameType.startsWith('k3_') || gameType.startsWith('5d_')) && (
          <GameHistoryTable gameType={gameType} latestIssue={latestIssue} />
        )}

        {tab === 'RESULTS' && !gameType.startsWith('k3_') && !gameType.startsWith('5d_') &&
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

