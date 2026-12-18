import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import { Search, RefreshCw, Zap, History, ShieldCheck, X, AlertTriangle } from 'lucide-react';
import { CricketMatch, CricketBetItem } from '../types';
import { cricketService } from '../services/cricketService';
import { CricketMatchCard } from '../components/cricket/CricketMatchCard';
import { CricketBettingModal } from '../components/cricket/CricketBettingModal';
import { CricketBetHistoryModal } from '../components/cricket/CricketBetHistoryModal';
import { CricketHeroBanner } from '../components/cricket/CricketHeroBanner';
import { CricketFantasyModal } from '../components/cricket/CricketFantasyModal';
import { useAuth } from '../context/AuthContext';
import { wsService } from '../services/websocketService';
import { PollingBackoff } from '../services/pollingBackoff';

type TabId = 'ALL' | 'LIVE' | 'INPLAY' | 'TODAY' | 'TOMORROW' | 'COMPLETED' | 'MY_BETS';
type MarketId = 'TOSS_WINNER' | 'MATCH_WINNER';

interface BettingTarget {
  match: CricketMatch;
  initialMarket?: MarketId;
  initialTeam?: string;
  initialOdds?: number | null;
}

const TABS: Array<{ id: TabId; label: string; icon?: React.ReactNode }> = [
  { id: 'ALL', label: 'All Matches' },
  { id: 'LIVE', label: 'Live' },
  { id: 'INPLAY', label: 'In-Play', icon: <Zap className="w-3.5 h-3.5" aria-hidden="true" /> },
  { id: 'TODAY', label: "Today's Games" },
  { id: 'TOMORROW', label: 'Tomorrow' },
  { id: 'COMPLETED', label: 'Results' },
  { id: 'MY_BETS', label: 'My Predictions', icon: <History className="w-3.5 h-3.5" aria-hidden="true" /> },
];

const money = (value?: number | null) => `₹${(Number(value) || 0).toFixed(2)}`;
const oddsText = (value?: number | null) => (Number(value) || 0).toFixed(2);

const Spinner: React.FC<{ className?: string }> = ({ className = 'w-10 h-10 border-4' }) => (
  <div
    className={`${className} border-[#D9AC52] border-t-transparent rounded-full animate-spin`}
    role="status"
    aria-label="Loading"
  />
);

export const CricketPage: React.FC = () => {
  const { isAuthenticated, isAdmin } = useAuth();

  const [matches, setMatches] = useState<CricketMatch[]>([]);
  const [activeTab, setActiveTab] = useState<TabId>('ALL');
  const [searchQuery, setSearchQuery] = useState('');
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [isSyncing, setIsSyncing] = useState(false);
  const [syncFeedback, setSyncFeedback] = useState<string | null>(null);
  const [wsConnected, setWsConnected] = useState(wsService.isConnected());

  const [activeMatchBetting, setActiveMatchBetting] = useState<BettingTarget | null>(null);
  const [historyModalOpen, setHistoryModalOpen] = useState(false);
  const [fantasyMatch, setFantasyMatch] = useState<CricketMatch | null>(null);

  const [myBets, setMyBets] = useState<CricketBetItem[]>([]);
  const [loadingBets, setLoadingBets] = useState(false);
  const [betsError, setBetsError] = useState<string | null>(null);

  // Refs: guard against stale responses, stale closures and leaked timers.
  const matchesRequestId = useRef(0);
  const betsRequestId = useRef(0);
  const activeTabRef = useRef<TabId>(activeTab);
  const feedbackTimer = useRef<number | undefined>(undefined);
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
    };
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
        const category = activeTab === 'ALL' || activeTab === 'MY_BETS' ? undefined : activeTab === 'INPLAY' ? 'LIVE' : activeTab;
        const [matchesResult, demoResult] = await Promise.allSettled([
          cricketService.getMatches(category),
          activeTab === 'ALL' || activeTab === 'LIVE' || activeTab === 'INPLAY' ? cricketService.getDemoMatch() : Promise.resolve(null),
        ]);
        if (requestId !== matchesRequestId.current) return; // a newer request superseded this one
        const demoMatch = demoResult.status === 'fulfilled' ? demoResult.value : null;
        if (matchesResult.status === 'fulfilled') {
          const nextMatches = matchesResult.value.matches || [];
          if (demoMatch && (activeTab === 'ALL' || (activeTab === 'INPLAY' ? demoMatch.category === 'LIVE' : demoMatch.category === activeTab))) nextMatches.unshift(demoMatch);
          setMatches(nextMatches);
        } else if (demoMatch && (activeTab === 'ALL' || (activeTab === 'INPLAY' ? demoMatch.category === 'LIVE' : demoMatch.category === activeTab))) {
          setMatches((current) => [...current.filter((match) => !match.isDemoSimulation), demoMatch]);
        } else {
          throw matchesResult.reason;
        }
        setLoadError(null);
      } catch (e) {
        console.error('Failed to load cricket matches:', e);
        if (requestId !== matchesRequestId.current) return;
        // Keep existing data on background refresh failures; only surface errors on a visible load.
        if (showLoading) setLoadError('Could not load matches. Check your connection and try again.');
      } finally {
        if (requestId === matchesRequestId.current) setIsLoading(false);
      }
    },
    [activeTab]
  );

  const loadMyBets = useCallback(async () => {
    const requestId = ++betsRequestId.current;
    if (!isAuthenticated) {
      setMyBets([]);
      setLoadingBets(false);
      return;
    }
    setLoadingBets(true);
    setBetsError(null);
    try {
      const res = await cricketService.getMyBets();
      if (requestId !== betsRequestId.current) return;
      setMyBets(res.bets || []);
    } catch (e) {
      console.error('Failed to load my bets:', e);
      if (requestId === betsRequestId.current) setBetsError('Could not load your predictions. Try again.');
    } finally {
      if (requestId === betsRequestId.current) setLoadingBets(false);
    }
  }, [isAuthenticated]);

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

  // Subscribe once; read the current tab from a ref so we never resubscribe or use a stale tab.
  useEffect(
    () =>
      wsService.subscribe((message: any) => {
        if (message?.code !== 'CRICKET_MATCH_UPDATED' || !message?.data?.match) return;
        const updated = message.data.match as CricketMatch;
        const tab = activeTabRef.current;
        if (tab === 'MY_BETS') return;

        setMatches((current) => {
          // Tabs are strict views: a match that no longer belongs is removed immediately.
          const category = tab === 'INPLAY' ? 'LIVE' : tab;
          if (tab !== 'ALL' && updated.category !== category) {
            return current.filter((m) => m.id !== updated.id);
          }
          const exists = current.some((m) => m.id === updated.id);
          if (!exists) return [updated, ...current];
          return current.map((m) => (m.id === updated.id ? updated : m));
        });
      }),
    []
  );

  // Poll the active data only while disconnected; pause in background tabs.
  useEffect(() => {
    if (wsConnected) return;
    pollingBackoff.current.setConnected(false);
    let timer: number | undefined;
    let cancelled = false;
    const poll = async () => {
      if (cancelled || !pollingBackoff.current.shouldPoll(document.visibilityState === 'visible')) return;
      if (activeTabRef.current === 'MY_BETS') await loadMyBets();
      else await loadMatches(false);
      if (!cancelled && pollingBackoff.current.shouldPoll(document.visibilityState === 'visible'))
        timer = window.setTimeout(poll, pollingBackoff.current.nextDelay());
    };
    const onVisible = () => {
      if (timer) window.clearTimeout(timer);
      if (document.visibilityState === 'visible') {
        pollingBackoff.current.reset();
        timer = window.setTimeout(poll, pollingBackoff.current.nextDelay(0));
      }
    };
    timer = window.setTimeout(poll, pollingBackoff.current.nextDelay(0));
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
      window.removeEventListener('visibilitychange', onVisible);
    };
  }, [activeTab, wsConnected, loadMatches, loadMyBets]);

  useEffect(() => {
    if (activeTab !== 'ALL' && activeTab !== 'LIVE' && activeTab !== 'INPLAY') return;
    let active = true;
    const refreshDemoMatch = async () => {
      if (document.visibilityState !== 'visible') return;
      try {
        const demoMatch = await cricketService.getDemoMatch();
        if (!active || !demoMatch) return;
        setMatches((current) => {
          if (!['ALL', 'LIVE', 'INPLAY'].includes(activeTabRef.current)) return current;
          const exists = current.some((match) => match.id === demoMatch.id);
          if (['LIVE', 'INPLAY'].includes(activeTabRef.current) && demoMatch.category !== 'LIVE') {
            return current.filter((match) => match.id !== demoMatch.id);
          }
          return exists
            ? current.map((match) => match.id === demoMatch.id ? demoMatch : match)
            : [demoMatch, ...current];
        });
      } catch {
        // Keep the last backend snapshot visible if a poll fails.
      }
    };
    const timer = window.setInterval(() => void refreshDemoMatch(), 3000);
    return () => { active = false; window.clearInterval(timer); };
  }, [activeTab]);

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
      await loadMatches(false);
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

  const featuredMatch = useMemo(
    () => matches.find((m) => m.category === 'LIVE') || matches[0],
    [matches]
  );

  /* ---------------------------------- Render ---------------------------------- */

  const renderMatches = () => {
    if (isLoading) {
      return (
        <div className="py-20 flex flex-col items-center justify-center gap-3">
          <Spinner />
          <p className="text-xs text-gray-400 font-bold tracking-wider uppercase">
            Loading cricket fixtures & odds...
          </p>
        </div>
      );
    }

    if (loadError) {
      return (
        <div className="py-14 text-center space-y-3 bg-[var(--casino-surface)] rounded-3xl border border-rose-500/30 p-8">
          <AlertTriangle className="w-8 h-8 text-rose-400 mx-auto" aria-hidden="true" />
          <h4 className="text-base font-extrabold text-white">Couldn't load matches</h4>
          <p className="text-xs text-gray-400 max-w-sm mx-auto">{loadError}</p>
          <button
            type="button"
            onClick={() => void loadMatches(true)}
            className="px-5 py-2.5 rounded-xl bg-gradient-to-r from-[#D9AC52] to-[#bf913a] text-black font-black text-xs"
          >
            Try again
          </button>
        </div>
      );
    }

    if (filteredMatches.length === 0) {
      return (
        <div className="py-16 text-center space-y-3 bg-[var(--casino-surface)] rounded-3xl border border-[var(--casino-border)] p-8">
          <div className="w-12 h-12 rounded-full bg-[var(--casino-raised)] mx-auto flex items-center justify-center text-xl" aria-hidden="true">
            🏏
          </div>
          <h4 className="text-base font-extrabold text-white">No matches found</h4>
          <p className="text-xs text-gray-400 max-w-sm mx-auto">
            {trimmedQuery
              ? `Nothing matches "${trimmedQuery}". Try another team, tournament or venue.`
              : 'There are no fixtures in this tab right now. Check another tab or sync the latest data.'}
          </p>
          {trimmedQuery && (
            <button
              type="button"
              onClick={() => setSearchQuery('')}
              className="px-4 py-2 rounded-xl bg-[var(--casino-raised)] border border-[var(--casino-border)] text-white font-bold text-xs hover:bg-[var(--casino-raised)]"
            >
              Clear search
            </button>
          )}
        </div>
      );
    }

    return (
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4 sm:gap-6">
        {filteredMatches.map((match) => (
          <CricketMatchCard
            key={match.id}
            match={match}
            onOpenMatch={handleOpenMatchBetting}
          />
        ))}
      </div>
    );
  };

  const renderMyBets = () => (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-lg font-black text-white flex items-center gap-2 min-w-0">
          <History className="w-5 h-5 text-amber-400 shrink-0" aria-hidden="true" />
          <span className="truncate">My Cricket Predictions</span>
        </h3>
        {isAuthenticated && <span className="text-xs text-gray-400 shrink-0">Total: {myBets.length}</span>}
      </div>

      {!isAuthenticated ? (
        <div className="py-14 text-center space-y-2 bg-[var(--casino-surface)] rounded-2xl border border-[var(--casino-border)] p-8">
          <h4 className="text-base font-black text-white">Log in to see your predictions</h4>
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
            className="px-5 py-2.5 rounded-xl bg-gradient-to-r from-[#D9AC52] to-[#bf913a] text-black font-black text-xs"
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
                    <strong className="text-[#D9AC52] break-words">{b.selectedTeam}</strong>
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
                    {won && <span className="text-base font-black text-[#bf913a]">+{money(b.winAmount)}</span>}
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      ) : (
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
            className="px-5 py-2.5 rounded-xl bg-gradient-to-r from-[#D9AC52] to-[#bf913a] text-black font-black text-xs"
          >
            Browse matches
          </button>
        </div>
      )}
    </div>
  );

  return (
    <div className="min-h-screen bg-[var(--casino-bg)] text-gray-100 pb-24 pt-3 sm:pt-6 overflow-x-hidden">
      <div className="max-w-7xl mx-auto px-3 sm:px-6 lg:px-8 space-y-5 sm:space-y-8 min-w-0">
        {/* Hero spotlight */}
        {activeTab !== 'MY_BETS' && !isLoading && featuredMatch && (
          <CricketHeroBanner featuredMatch={featuredMatch} onOpenMatch={handleOpenMatchBetting} />
        )}

        {/* Header, search & actions */}
        <div className="space-y-3.5 sm:space-y-4">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 sm:gap-4">
            <div className="min-w-0">
              <div className="flex items-center gap-2 min-w-0">
                <div className="w-8 h-8 sm:w-9 sm:h-9 rounded-2xl bg-gradient-to-tr from-[#D9AC52] via-[#D9AC52] to-[#bf913a] flex items-center justify-center text-black font-black text-xs shadow-md shadow-[#D9AC52]/25 shrink-0">
                  CX
                </div>
                <h2 className="text-xl sm:text-3xl font-black text-white tracking-tight flex flex-wrap items-center gap-x-2 gap-y-1 min-w-0">
                  <span>Cricket Arena</span>
                  <span className="text-[9px] sm:text-[10px] bg-[#bf913a]/15 text-[#bf913a] font-black px-2 py-0.5 rounded-full border border-[#bf913a]/30 whitespace-nowrap">
                    TOSS & MATCH
                  </span>
                </h2>
              </div>
              <p className="text-[11px] sm:text-xs text-gray-400 mt-1">
                Predict the coin toss (50:50) and full match winners for today and tomorrow.
              </p>
            </div>

            <div className="flex items-center gap-2 w-full md:w-auto">
              <div className="relative flex-1 md:w-60 min-w-0">
                <Search
                  className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-gray-400 pointer-events-none"
                  aria-hidden="true"
                />
                <input
                  type="text"
                  inputMode="search"
                  aria-label="Search matches"
                  placeholder="Search team, series or venue"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] focus:border-[#D9AC52] rounded-2xl pl-8 pr-8 py-2 text-xs text-white placeholder-gray-500 font-medium focus:outline-none transition-colors"
                />
                {searchQuery && (
                  <button
                    type="button"
                    onClick={() => setSearchQuery('')}
                    aria-label="Clear search"
                    className="absolute right-2 top-1/2 -translate-y-1/2 p-1 text-gray-400 hover:text-white"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>

              {isAdmin && <button
                type="button"
                onClick={handleSyncData}
                disabled={isSyncing}
                aria-label="Sync live cricket scores"
                title="Sync live cricket scores"
                className="px-3 py-2 rounded-2xl bg-[var(--casino-raised)] hover:bg-[var(--casino-raised)] border border-[var(--casino-border)] hover:border-amber-500/40 text-gray-300 hover:text-white text-xs font-bold flex items-center gap-1.5 transition-colors shrink-0 disabled:opacity-60 disabled:cursor-not-allowed"
              >
                <RefreshCw className={`w-3.5 h-3.5 text-amber-400 ${isSyncing ? 'animate-spin' : ''}`} aria-hidden="true" />
                <span className="hidden min-[380px]:inline text-[11px]">{isSyncing ? 'Syncing' : 'Sync'}</span>
              </button>}

              <button
                type="button"
                onClick={() => setHistoryModalOpen(true)}
                aria-label="View your prediction history"
                title="View your prediction history"
                className="px-3 py-2 rounded-2xl bg-gradient-to-r from-[#D9AC52]/15 to-[#bf913a]/15 border border-amber-500/30 text-white text-xs font-black flex items-center gap-1.5 transition-colors hover:border-amber-400/60 shrink-0"
              >
                <History className="w-3.5 h-3.5 text-[#bf913a]" aria-hidden="true" />
                <span className="hidden min-[380px]:inline text-[11px]">My Bets</span>
              </button>
            </div>
          </div>

          {/* Sync feedback */}
          {syncFeedback && (
            <div
              role="status"
              aria-live="polite"
              className="p-2.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-300 text-xs font-bold flex items-start gap-2"
            >
              <Zap className="w-3.5 h-3.5 text-[#D9AC52] mt-0.5 shrink-0" aria-hidden="true" />
              <span className="break-words min-w-0">{syncFeedback}</span>
            </div>
          )}

          {/* Tabs */}
          <div
            role="tablist"
            aria-label="Match categories"
            className="flex items-center gap-2 overflow-x-auto no-scrollbar py-2 border-b border-[var(--casino-border)]"
          >
            {TABS.map((tab) => {
              const selected = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  onClick={() => setActiveTab(tab.id)}
                  className={`px-4 py-2 rounded-xl text-xs font-black transition-colors whitespace-nowrap flex items-center gap-1.5 shrink-0 ${
                    selected
                      ? 'bg-gradient-to-r from-[#D9AC52] to-[#b98b3c] text-[#101713] shadow-lg shadow-[#D9AC52]/20 ring-1 ring-[#f2d993]/30'
                      : 'bg-[var(--casino-raised)] text-[var(--casino-muted)] hover:text-white hover:bg-white/[.06] border border-[var(--casino-border)]'
                  }`}
                >
                  {tab.icon}
                  {tab.id === 'LIVE' && (
                    <span className="w-2 h-2 rounded-full bg-rose-500 animate-pulse" aria-hidden="true" />
                  )}
                  <span>{tab.label}</span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Content */}
        {activeTab === 'MY_BETS' ? renderMyBets() : renderMatches()}

        {/* Responsible gaming notice */}
        <div className="p-4 rounded-2xl bg-[var(--casino-surface)] border border-[var(--casino-border)] flex items-start gap-3 text-gray-400">
          <ShieldCheck className="w-5 h-5 text-[#bf913a] shrink-0 mt-0.5" aria-hidden="true" />
          <p className="text-[11px] leading-relaxed">
            CRICX operates certified provably fair RNG toss simulations and real-time sportsbook markets under Indian
            skill gaming regulations. Strictly 18+ only. Participation from restricted territories (Andhra Pradesh,
            Telangana, Assam, Nagaland, Sikkim, Odisha) is legally prohibited.
          </p>
        </div>
      </div>

      {/* Match betting modal */}
      {activeMatchBetting && (
        <CricketBettingModal
          match={matches.find((m) => m.id === activeMatchBetting.match.id) || activeMatchBetting.match}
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
