'use client';

import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import { Search, RefreshCw, Zap, History, ShieldCheck, X, AlertTriangle, CalendarDays } from 'lucide-react';
import { CricketMatch, CricketBetItem } from '../types';
import { cricketFixtureDay, cricketService, exchangeBetLabel, exchangeErrorMessage, type CricketFixture, type CricketExchangeHistory } from '../services/cricketService';
import { CricketMatchCard } from '../components/cricket/CricketMatchCard';
import { CricketBettingModal } from '../components/cricket/CricketBettingModal';
import { CricketBetHistoryModal } from '../components/cricket/CricketBetHistoryModal';
import { CricketFantasyModal } from '../components/cricket/CricketFantasyModal';
import { useAuth } from '../context/AuthContext';
import { wsService } from '../services/websocketService';
import { PollingBackoff } from '../services/pollingBackoff';
import { CricketExchangeBetSlip, type ExchangeTarget } from '../components/cricket/CricketExchangePanel';

type TabId = 'ALL' | 'LIVE' | 'TODAY' | 'TOMORROW' | 'COMPLETED' | 'MY_BETS';
type MarketId = 'TOSS_WINNER' | 'MATCH_WINNER';

interface BettingTarget {
  match: CricketMatch;
  initialMarket?: MarketId;
  initialTeam?: string;
  initialOdds?: number | null;
}

const TABS: Array<{ id: TabId; label: string; icon?: React.ReactNode }> = [
  { id: 'ALL', label: 'All Matches' },
  { id: 'TODAY', label: 'Today' },
  { id: 'TOMORROW', label: 'Tomorrow' },
  { id: 'LIVE', label: 'Live' },
  { id: 'COMPLETED', label: 'Results' },
  { id: 'MY_BETS', label: 'My Predictions', icon: <History className="w-3.5 h-3.5" aria-hidden="true" /> },
];

const money = (value?: number | null) => `₹${(Number(value) || 0).toFixed(2)}`;
const oddsText = (value?: number | null) => (Number(value) || 0).toFixed(2);

const Spinner: React.FC<{ className?: string }> = ({ className = 'w-10 h-10 border-4' }) => (
  <div
    className={`${className} border-[var(--cx-accent)] border-t-transparent rounded-full animate-spin`}
    role="status"
    aria-label="Loading"
  />
);

export const CricketPage: React.FC = () => {
  const { isAuthenticated, isAdmin, user } = useAuth();

  const [matches, setMatches] = useState<CricketFixture[]>([]);
  const [activeTab, setActiveTab] = useState<TabId>('ALL');
  const [searchQuery, setSearchQuery] = useState('');
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [isSyncing, setIsSyncing] = useState(false);
  const [syncFeedback, setSyncFeedback] = useState<string | null>(null);
  const [wsConnected, setWsConnected] = useState(wsService.isConnected());

  const [activeMatchBetting, setActiveMatchBetting] = useState<BettingTarget | null>(null);
  const [exchangeTarget, setExchangeTarget] = useState<ExchangeTarget | null>(null);
  const [toast, setToast] = useState<{ message: string; error: boolean } | null>(null);
  const [historyModalOpen, setHistoryModalOpen] = useState(false);
  const [fantasyMatch, setFantasyMatch] = useState<CricketMatch | null>(null);

  const [myBets, setMyBets] = useState<CricketBetItem[]>([]);
  const [loadingBets, setLoadingBets] = useState(false);
  const [betsError, setBetsError] = useState<string | null>(null);
  const [exchangeHistory, setExchangeHistory] = useState<CricketExchangeHistory>({ bets: [], nextCursor: null });
  const [exchangeHistoryError, setExchangeHistoryError] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);

  // Refs: guard against stale responses, stale closures and leaked timers.
  const matchesRequestId = useRef(0);
  const betsRequestId = useRef(0);
  const historyOwner = useRef<number | undefined>(undefined);
  const activeTabRef = useRef<TabId>(activeTab);
  const feedbackTimer = useRef<number | undefined>(undefined);
  const toastTimer = useRef<number | undefined>(undefined);
  const mountedRef = useRef(true);
  const pollingBackoff = useRef(new PollingBackoff());

  useEffect(() => {
    activeTabRef.current = activeTab;
  }, [activeTab]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      window.clearTimeout(feedbackTimer.current);
      window.clearTimeout(toastTimer.current);
    };
  }, []);

  const showToast = useCallback((message: string, error = false) => {
    window.clearTimeout(toastTimer.current);
    setToast({ message, error });
    toastTimer.current = window.setTimeout(() => { if (mountedRef.current) setToast(null); }, 4000);
  }, []);

  const showFeedback = useCallback((text: string) => {
    window.clearTimeout(feedbackTimer.current);
    setSyncFeedback(text);
    feedbackTimer.current = window.setTimeout(() => {
      if (mountedRef.current) setSyncFeedback(null);
    }, 4000);
  }, []);

  /* ---------------------------------- Data ---------------------------------- */

  const loadMatches = useCallback(
    async (showLoading = false) => {
      const requestId = ++matchesRequestId.current;
      if (showLoading) {
        setIsLoading(true);
        setLoadError(null);
      }
      try {
        const result = await cricketService.getMatches(activeTab);
        if (requestId !== matchesRequestId.current) return;
        // A cold instance can have no fallback during an outage. Keep this tab's
        // last successful response until a complete empty response arrives.
        if (!result.stale || result.matches.length) setMatches(result.matches);
        setLoadError(result.stale ? result.error || 'CricketData is delayed. Showing cached matches.' : null);
      } catch (e) {
        console.error('Failed to load cricket matches:', e);
        if (requestId !== matchesRequestId.current) return;
        setLoadError('Could not refresh matches. Check your connection and try again.');
      } finally {
        if (requestId === matchesRequestId.current) setIsLoading(false);
      }
    },
    [activeTab]
  );

  const loadMyBets = useCallback(async () => {
    const requestId = ++betsRequestId.current;
    if (historyOwner.current !== user?.userId) {
      historyOwner.current = user?.userId;
      setMyBets([]);
      setExchangeHistory({ bets: [], nextCursor: null });
    }
    if (!isAuthenticated) {
      setMyBets([]);
      setExchangeHistory({ bets: [], nextCursor: null });
      setExchangeHistoryError(null);
      setLoadingBets(false);
      return;
    }
    setLoadingBets(true);
    setBetsError(null);
    setExchangeHistoryError(null);
    try {
      const [legacy, exchange] = await Promise.allSettled([
        cricketService.getMyBets(), cricketService.getMyExchangeBets(),
      ]);
      if (requestId !== betsRequestId.current) return;
      if (legacy.status === 'fulfilled') setMyBets(legacy.value.bets || []);
      else setBetsError('Could not load older predictions. Try again.');
      if (exchange.status === 'fulfilled') setExchangeHistory(exchange.value);
      else {
        setExchangeHistoryError(exchangeErrorMessage(exchange.reason));
      }
    } catch (e) {
      console.error('Failed to load my bets:', e);
      if (requestId === betsRequestId.current) setBetsError('Could not load your predictions. Try again.');
    } finally {
      if (requestId === betsRequestId.current) setLoadingBets(false);
    }
  }, [isAuthenticated, user?.userId]);

  const loadMoreExchange = async () => {
    if (!exchangeHistory.nextCursor || loadingMore) return;
    const requestId = betsRequestId.current;
    setLoadingMore(true);
    try {
      const next = await cricketService.getMyExchangeBets(exchangeHistory.nextCursor);
      if (requestId === betsRequestId.current) setExchangeHistory(current => ({
        bets: [...current.bets, ...next.bets.filter(bet => !current.bets.some(old => old.id === bet.id))],
        nextCursor: next.nextCursor,
      }));
    } catch (error) {
      if (requestId === betsRequestId.current) setExchangeHistoryError(exchangeErrorMessage(error));
    } finally {
      setLoadingMore(false);
    }
  };

  // Tab change: clear old list (no flash of the previous tab's matches) and load fresh data.
  useEffect(() => {
    if (activeTab === 'MY_BETS') {
      matchesRequestId.current++; // invalidate in-flight match requests
      void loadMyBets();
    } else {
      setMatches([]);
      void loadMatches(true);
    }
  }, [activeTab, loadMatches, loadMyBets]);

  /* -------------------------------- WebSocket -------------------------------- */

  // Reconcile only on a real disconnected -> connected transition (avoids duplicate fetches).
  useEffect(() => {
    let previousConnected = wsService.isConnected();
    return wsService.subscribeConnection((connected: boolean) => {
      const reconnected = connected && !previousConnected;
      previousConnected = connected;
      setWsConnected(connected);
      pollingBackoff.current.setConnected(connected);
      if (reconnected) {
        if (activeTabRef.current === 'MY_BETS') void loadMyBets();
        else void loadMatches(false);
      }
    });
  }, [loadMatches, loadMyBets]);

  // Lifecycle changes do not determine day membership. Coalesce a worker's batch
  // into one re-read of the selected view instead of removing live rows from Today.
  useEffect(() => {
    if (activeTab === 'MY_BETS') return;
    let timer: number | undefined;
    const unsubscribe = wsService.subscribe((message: any) => {
      const fixtureUpdate = message?.code === 'CRICKET_FIXTURES_UPDATED';
      const matchUpdate = message?.code === 'CRICKET_MATCH_UPDATED' && message.data?.match &&
        !message.data.match.isDemoSimulation;
      if ((!fixtureUpdate && !matchUpdate) || timer !== undefined) return;
      timer = window.setTimeout(() => {
        timer = undefined;
        if (document.visibilityState === 'visible') void loadMatches(false);
      }, 500);
    });
    return () => { unsubscribe(); window.clearTimeout(timer); };
  }, [activeTab, loadMatches]);

  // Predictions still use disconnected-only backoff. Fixtures have their own cadence.
  useEffect(() => {
    if (wsConnected || activeTab !== 'MY_BETS') return;
    pollingBackoff.current.setConnected(false);
    let timer: number | undefined;
    let cancelled = false;
    const poll = async () => {
      if (cancelled || !pollingBackoff.current.shouldPoll(document.visibilityState === 'visible')) return;
      await loadMyBets();
      if (!cancelled && pollingBackoff.current.shouldPoll(document.visibilityState === 'visible'))
        timer = window.setTimeout(poll, pollingBackoff.current.nextDelay());
    };
    timer = window.setTimeout(poll, pollingBackoff.current.nextDelay(0));
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [activeTab, wsConnected, loadMyBets]);

  useEffect(() => {
    if (activeTab === 'MY_BETS') return;
    const activeSchedule = activeTab !== 'COMPLETED';
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void loadMatches(false);
    }, activeSchedule ? 60_000 : 600_000);
    return () => window.clearInterval(timer);
  }, [activeTab, loadMatches]);

  useEffect(() => {
    const refresh = () => {
      if (document.visibilityState === 'hidden') return;
      if (activeTabRef.current === 'MY_BETS') void loadMyBets();
      else void loadMatches(false);
    };
    // A day change alone produces no match event. Re-read the tab at 00:00 IST (18:30 UTC).
    let midnightTimer: number;
    const scheduleMidnight = () => {
      const now = Date.now();
      const next = new Date(now);
      next.setUTCHours(18, 30, 0, 0);
      if (next.getTime() <= now) next.setUTCDate(next.getUTCDate() + 1);
      midnightTimer = window.setTimeout(() => {
        scheduleMidnight();
        refresh();
      }, next.getTime() - now);
    };
    if (activeTab !== 'MY_BETS') scheduleMidnight();
    window.addEventListener('focus', refresh);
    document.addEventListener('visibilitychange', refresh);
    return () => {
      window.clearTimeout(midnightTimer);
      window.removeEventListener('focus', refresh);
      document.removeEventListener('visibilitychange', refresh);
    };
  }, [activeTab, loadMatches, loadMyBets]);

  /* -------------------------------- Handlers -------------------------------- */

  const handleSyncData = async () => {
    if (isSyncing) return;
    setIsSyncing(true);
    try {
      const res = await cricketService.syncMatches();
      const usage =
        res.providerInfo?.hitsToday != null && res.providerInfo?.hitsLimit != null
          ? ` · ${res.providerInfo.hitsToday}/${res.providerInfo.hitsLimit} provider quota units used`
          : '';
      showFeedback(
        res.fromCache
          ? `Showing ${res.syncedCount} cached provider matches. ${res.message}`
          : `Synced ${res.syncedCount} provider matches${usage}.`
      );
      if (activeTabRef.current !== 'MY_BETS') await loadMatches(false);
    } catch (e: any) {
      showFeedback(e?.message || 'CricketData sync failed');
    } finally {
      if (mountedRef.current) setIsSyncing(false);
    }
  };

  const handleOpenMatchBetting = (
    match: CricketMatch,
    initialMarket?: MarketId,
    initialTeam?: string,
    initialOdds?: number | null
  ) => {
    setActiveMatchBetting({ match, initialMarket, initialTeam, initialOdds });
  };

  /* -------------------------------- Derived data -------------------------------- */

  const trimmedQuery = searchQuery.trim();

  const filteredMatches = useMemo(() => {
    if (!trimmedQuery) return matches;
    const q = trimmedQuery.toLowerCase();
    return matches.filter(
      (m) =>
        m.home.name.toLowerCase().includes(q) ||
        m.away.name.toLowerCase().includes(q) ||
        m.home.code.toLowerCase().includes(q) ||
        m.away.code.toLowerCase().includes(q) ||
        m.tournament.toLowerCase().includes(q) ||
        m.stadium.toLowerCase().includes(q)
    );
  }, [matches, trimmedQuery]);

  const liveMatchCount = matches.reduce((count, match) => count + Number(match.category === 'LIVE'), 0);

  /* ---------------------------------- Render ---------------------------------- */

  const renderMatchGrid = (fixtures: CricketFixture[]) => (
    <div className="cricket-fixture-grid">
      {fixtures.map(match => (
        <CricketMatchCard
          key={match.id}
          match={match}
          onOpenMatch={handleOpenMatchBetting}
          onExchangeSelect={setExchangeTarget}
        />
      ))}
    </div>
  );

  const renderMatches = () => {
    if (isLoading) {
      return (
        <div role="status" aria-label="Loading cricket fixtures" className="space-y-4 py-5">
          <div className="cricket-fixture-grid">
            {[0, 1, 2].map(index => <div key={index} className="animate-pulse overflow-hidden rounded-2xl border border-[var(--casino-border)] bg-[var(--casino-surface)] p-4">
              <div className="mb-5 flex items-center justify-between">
                <div className="h-3 w-32 rounded-full bg-white/10" />
                <div className="h-5 w-16 rounded-full bg-white/10" />
              </div>
              <div className="space-y-4">
                {[0, 1].map(team => <div key={team} className="flex items-center gap-3">
                  <div className="h-10 w-10 rounded-full bg-white/10" />
                  <div className="h-3 w-28 rounded-full bg-white/10" />
                </div>)}
              </div>
              <div className="mt-5 h-9 rounded-xl bg-white/[.05]" />
            </div>)}
          </div>
          <div className="flex items-center justify-center gap-2 text-xs font-bold uppercase tracking-wider text-gray-400">
            <Spinner className="h-4 w-4 border-2" />
            Loading saved cricket fixtures
          </div>
        </div>
      );
    }

    if (loadError && !matches.length) {
      return (
        <div className="py-10 text-center space-y-3 bg-[var(--casino-surface)] rounded-xl border border-rose-500/30 px-5 sm:px-8">
          <AlertTriangle className="w-8 h-8 text-rose-400 mx-auto" aria-hidden="true" />
          <h4 className="text-base font-extrabold text-white">Couldn't load matches</h4>
          <p className="text-xs text-gray-400 max-w-sm mx-auto">{loadError}</p>
          <button
            type="button"
            onClick={() => void loadMatches(true)}
            className="cricket-browse-action mx-auto"
          >
            Try again
          </button>
        </div>
      );
    }

    if (activeTab === 'ALL' && !trimmedQuery) {
      const fixturesByDay = { TODAY: [] as CricketFixture[], TOMORROW: [] as CricketFixture[], OTHER: [] as CricketFixture[] };
      const now = Date.now();
      for (const fixture of filteredMatches) {
        fixturesByDay[cricketFixtureDay(fixture, now) ?? 'OTHER'].push(fixture);
      }
      const sections = [
        { id: 'today-fixtures', title: 'Today', fixtures: fixturesByDay.TODAY, empty: 'No fixtures scheduled for today.' },
        { id: 'tomorrow-fixtures', title: 'Tomorrow', fixtures: fixturesByDay.TOMORROW, empty: 'No fixtures scheduled for tomorrow.' },
        { id: 'other-fixtures', title: 'Other fixtures and results', fixtures: fixturesByDay.OTHER },
      ];
      return (
        <div className="space-y-6 sm:space-y-8">
          {sections.map(({ id, title, fixtures, empty }) => (fixtures.length > 0 || empty) && (
            <section key={id} aria-labelledby={id} className="space-y-3">
              <h2 id={id} className="cricket-section-title">
                {title}
                <span aria-hidden="true">{fixtures.length}</span>
              </h2>
              {fixtures.length > 0 ? renderMatchGrid(fixtures) : (
                <p className="rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-4 py-3 text-sm text-[var(--cx-soft)]">
                  {empty}
                </p>
              )}
            </section>
          ))}
        </div>
      );
    }

    if (filteredMatches.length === 0) {
      return (
        <div className="rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-5 py-8 text-center sm:px-8">
          <h4 className="text-lg font-bold text-white">
            {trimmedQuery ? 'No matches for this search' : activeTab === 'TODAY' ? 'No matches today' : activeTab === 'TOMORROW' ? 'No matches tomorrow' : 'No matches in this view'}
          </h4>
          {trimmedQuery && <p className="mx-auto mt-2 max-w-md text-sm text-[var(--cx-soft)]">
            Try a different team, tournament or venue.
          </p>}
          <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
            {trimmedQuery ? (
              <button
                type="button"
                onClick={() => setSearchQuery('')}
                className="cricket-browse-action"
              >
                Clear search
              </button>
            ) : <>
              {activeTab !== 'ALL' && <button
                type="button"
                onClick={() => setActiveTab('ALL')}
                className="cricket-browse-action"
              >
                Browse all matches
              </button>}
              <button
                type="button"
                onClick={() => void loadMatches(true)}
                className="cricket-browse-action"
              >
                <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                Refresh fixtures
              </button>
            </>}
          </div>
        </div>
      );
    }

    return renderMatchGrid(filteredMatches);
  };

  const renderMyBets = () => (
    <div className="space-y-4">
      <h2 className="cricket-section-title">
        My Cricket Predictions
        {isAuthenticated && <span>{myBets.length + exchangeHistory.bets.length} shown</span>}
      </h2>

      {isAuthenticated && !loadingBets && <>
        {exchangeHistoryError && <p role="alert" className="text-xs text-amber-300">{exchangeHistoryError}</p>}
        {exchangeHistory.bets.length > 0 && <ul className="space-y-3">
          {exchangeHistory.bets.map(bet => <li key={bet.id} className="p-4 rounded-2xl border border-[var(--casino-border)] bg-[var(--casino-surface)] space-y-2">
            <div className="flex justify-between gap-3">
              <span className={`text-xs font-bold ${bet.side === 'BACK' ? 'text-sky-300' : 'text-pink-300'}`}>{bet.side} · {exchangeBetLabel(bet.selectionId)} @ {bet.odds}</span>
              <span className={`text-xs font-bold ${bet.status === 'WON' ? 'text-emerald-300' : 'text-slate-300'}`}>{bet.status}</span>
            </div>
            <p className="text-xs text-gray-400">{new Date(bet.createdAt).toLocaleString()} · Stake ₹{bet.stake} · Debit ₹{bet.liability}</p>
            <p className="text-xs text-gray-300">{bet.payout == null ? `Potential payout ₹${bet.potentialPayout}` : `${bet.status === 'VOID' ? 'Refund' : 'Payout'} ₹${bet.payout}`}</p>
          </li>)}
        </ul>}
        {exchangeHistory.nextCursor && <button type="button" disabled={loadingMore} onClick={() => void loadMoreExchange()}
          className="rounded-xl border border-[var(--casino-border)] px-4 py-2 text-xs font-bold text-slate-200">
          {loadingMore ? 'Loading…' : 'Load more exchange predictions'}
        </button>}
      </>}
      {!isAuthenticated ? (
        <div className="py-10 text-center space-y-2 bg-[var(--casino-surface)] rounded-xl border border-[var(--casino-border)] px-5 sm:px-8">
          <h3 className="text-base font-semibold text-white">Log in to see your predictions</h3>
          <p className="text-xs text-gray-400 max-w-sm mx-auto">
            Your toss and match predictions are saved to your account.
          </p>
        </div>
      ) : loadingBets ? (
    <div className="py-16 flex flex-col items-center justify-center gap-2">
          <Spinner className="w-8 h-8 border-[3px]" />
          <p className="text-xs text-gray-400">Loading your predictions...</p>
        </div>
      ) : betsError ? (
        <div className="py-14 text-center space-y-3 bg-[var(--casino-surface)] rounded-2xl border border-rose-500/30 p-8">
          <p className="text-xs text-gray-300">{betsError}</p>
          <button
            type="button"
            onClick={() => void loadMyBets()}
            className="cricket-browse-action mx-auto"
          >
            Try again
          </button>
        </div>
      ) : myBets.length > 0 ? (
        <ul className="space-y-3">
          {myBets.map((b) => {
            const won = b.status === 'WON';
            const lost = b.status === 'LOST';
            return (
              <li
                key={b.id}
                className={`p-4 sm:p-5 rounded-2xl border flex flex-col sm:flex-row sm:items-center justify-between gap-4 ${
                  won ? 'bg-emerald-950/25 border-emerald-500/40' : 'bg-[var(--casino-surface)] border-[var(--casino-border)]'
                }`}
              >
                <div className="space-y-1.5 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`text-[10px] font-black px-2.5 py-0.5 rounded-full border ${
                        b.marketType === 'TOSS_WINNER'
                          ? 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                          : 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                      }`}
                    >
                      {b.marketType === 'TOSS_WINNER' ? '🪙 Toss Winner' : '🏆 Match Winner'}
                    </span>
                    {b.placedAt && (
                      <span className="text-xs text-gray-400">{new Date(b.placedAt).toLocaleString()}</span>
                    )}
                  </div>

                  <h4 className="text-base font-black text-white flex flex-wrap items-baseline gap-x-2">
                    <span>Predicted:</span>
                    <strong className="text-[var(--cx-accent)] break-words">{b.selectedTeam}</strong>
                    <span className="text-gray-400 text-xs font-normal">(@ {oddsText(b.odds)}x)</span>
                  </h4>

                  {b.winningTeam && (
                    <p className="text-xs text-gray-300">
                      Winner declared: <strong className="text-white">{b.winningTeam}</strong>
                    </p>
                  )}
                </div>

                <div className="flex sm:flex-col items-center sm:items-end justify-between w-full sm:w-auto gap-2 shrink-0">
                  <span
                    className={`text-[11px] font-black px-3 py-1 rounded-full ${
                      won
                        ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                        : lost
                        ? 'bg-gray-800 text-gray-400 border border-gray-700'
                        : 'bg-amber-500/20 text-amber-300 border border-amber-500/30'
                    }`}
                  >
                    {won ? '✓ WON' : lost ? 'LOST' : 'PENDING'}
                  </span>

                  <div className="text-right">
                    <span className="text-xs text-gray-400 block">Stake: {money(b.betAmount)}</span>
                    {won && <span className="text-base font-black text-emerald-300">+{money(b.winAmount)}</span>}
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      ) : exchangeHistory.bets.length || exchangeHistoryError ? null : (
        <div className="py-16 text-center space-y-3 bg-[var(--casino-surface)] rounded-2xl border border-[var(--casino-border)] p-8">
          <div className="w-12 h-12 rounded-full bg-[var(--casino-raised)] mx-auto flex items-center justify-center text-xl" aria-hidden="true">
            🏏
          </div>
          <h4 className="text-base font-black text-white">No predictions yet</h4>
          <p className="text-xs text-gray-400 max-w-sm mx-auto">
            Pick an upcoming or live match to place your first Toss Winner or Match Winner prediction.
          </p>
          <button
            type="button"
            onClick={() => setActiveTab('ALL')}
            className="cricket-browse-action mx-auto"
          >
            Browse matches
          </button>
        </div>
      )}
    </div>
  );

  return (
    <div className="cx-ui cricket-browse min-h-screen bg-[var(--casino-bg)] pb-24 text-gray-100">
      <div className="cricket-browse-inner">
        <div className="cricket-browse-controls">
          <header className="cricket-browse-header">
            <div>
              <h1>Cricket Arena</h1>
              <p><CalendarDays size={14} aria-hidden="true" /> All times IST</p>
            </div>
            {activeTab !== 'MY_BETS' && !isLoading && matches.length > 0 && (
              <div className="cricket-browse-count">
                <span>{matches.length} {matches.length === 1 ? 'fixture' : 'fixtures'}</span>
                {liveMatchCount > 0 && <span className="cricket-live-count">{liveMatchCount} live</span>}
              </div>
            )}
          </header>

          {activeTab !== 'MY_BETS' && <div className="cricket-browse-toolbar">
              <div className="relative flex-1 min-w-0">
                <Search
                  className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-gray-400 pointer-events-none"
                  aria-hidden="true"
                />
                <input
                  type="text"
                  inputMode="search"
                  aria-label="Search matches"
                  placeholder="Search matches"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="cricket-browse-search"
                />
                {searchQuery && (
                  <button
                    type="button"
                    onClick={() => setSearchQuery('')}
                    aria-label="Clear search"
                    className="cricket-search-clear"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>

              <button
                type="button"
                onClick={() => void loadMatches(true)}
                disabled={isLoading}
                aria-label="Refresh saved cricket fixtures"
                title="Refresh saved cricket fixtures"
                className="cricket-browse-action"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${isLoading ? 'animate-spin' : ''}`} aria-hidden="true" />
                <span className="hidden min-[440px]:inline text-[11px]">{isLoading ? 'Loading' : 'Refresh'}</span>
              </button>

              {isAdmin && <button
                type="button"
                onClick={handleSyncData}
                disabled={isSyncing}
                aria-label="Check cricket feed status"
                title="Check cricket feed status"
                className="cricket-browse-action"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isSyncing ? 'animate-spin' : ''}`} aria-hidden="true" />
                <span className="hidden min-[440px]:inline text-[11px]">{isSyncing ? 'Checking' : 'Feed status'}</span>
              </button>}

          </div>}

          {/* Sync feedback */}
          {syncFeedback && (
            <div
              role="status"
              aria-live="polite"
              className="p-2.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-300 text-xs font-bold flex items-start gap-2"
            >
              <Zap className="w-3.5 h-3.5 mt-0.5 shrink-0" aria-hidden="true" />
              <span className="break-words min-w-0">{syncFeedback}</span>
            </div>
          )}

          {/* Tabs */}
          <div
            role="group"
            aria-label="Match categories"
            className="cricket-browse-tabs"
          >
            {TABS.map((tab) => {
              const selected = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => setActiveTab(tab.id)}
                >
                  {tab.icon}
                  {tab.id === 'LIVE' && liveMatchCount > 0 && (
                    <span className="cricket-live-dot" aria-hidden="true" />
                  )}
                  <span>{tab.label}</span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Content */}
        {activeTab !== 'MY_BETS' && loadError && matches.length > 0 && (
          <p role="alert" className="text-sm text-amber-300">{loadError}</p>
        )}
        {activeTab === 'MY_BETS' ? renderMyBets() : renderMatches()}

        {/* Responsible gaming notice */}
        <div className="cricket-browse-notice">
          <ShieldCheck className="w-5 h-5 text-[var(--cx-accent)] shrink-0 mt-0.5" aria-hidden="true" />
          <p className="text-[11px] leading-relaxed">
            For adults 18 and older. Access is restricted in certain regions.
            {' '}<a className="underline" href="/responsible-gambling">Responsible gaming and limits</a>
          </p>
        </div>
      </div>

      {/* Match betting modal */}
      {exchangeTarget && <CricketExchangeBetSlip
        key={`${exchangeTarget.marketId}:${exchangeTarget.selectionId}:${exchangeTarget.side}`}
        target={exchangeTarget} onClose={() => setExchangeTarget(null)}
        onBetPlaced={() => void loadMyBets()} onToast={showToast}
      />}
      {toast && <div role={toast.error ? 'alert' : 'status'} className={`fixed top-16 left-1/2 -translate-x-1/2 z-[130] max-w-[90vw] rounded-xl border px-4 py-3 text-sm font-bold shadow-xl ${toast.error ? 'bg-rose-950 border-rose-400/50 text-rose-100' : 'bg-emerald-950 border-emerald-400/50 text-emerald-100'}`}>{toast.message}</div>}
      {activeMatchBetting && (
        <CricketBettingModal
          match={matches.find((m): m is CricketMatch => m.id === activeMatchBetting.match.id && !!m.markets) || activeMatchBetting.match}
          initialMarket={activeMatchBetting.initialMarket}
          initialTeam={activeMatchBetting.initialTeam}
          initialOdds={activeMatchBetting.initialOdds}
          onClose={() => setActiveMatchBetting(null)}
          onBetPlaced={() => {
            if (activeTab === 'MY_BETS') void loadMyBets();
            else void loadMatches(false);
          }}
          onOpenHistory={() => {
            setActiveMatchBetting(null);
            setHistoryModalOpen(true);
          }}
        />
      )}

      {historyModalOpen && <CricketBetHistoryModal onClose={() => setHistoryModalOpen(false)} />}
      {fantasyMatch && <CricketFantasyModal match={fantasyMatch} onClose={() => setFantasyMatch(null)} />}
    </div>
  );
};
