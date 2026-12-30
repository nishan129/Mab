import { useCallback, useEffect, useRef, useState } from 'react';
import { lotteryService, LotteryHistoryItem, LotteryPeriod } from '../../services/lotteryService';
import { wsService } from '../../services/websocketService';
import { errMsg, isVisible, sameHistory } from './lotteryTypes';
import { secondsUntil } from '../../services/serverClock';
import { PollingBackoff } from '../../services/pollingBackoff';

/* ───────────── hooks ───────────── */

/** Counts down from a server value using a wall-clock deadline, so it stays accurate if Android throttles timers. */
export function useCountdown(periodEnd: number | undefined, issueNumber: string | undefined, serverTimeOffset?: number, onTick?: (seconds: number) => void) {
  const [seconds, setSeconds] = useState(0);

  useEffect(() => {
    const tick = () => {
      const remaining = periodEnd === undefined ? 0 : secondsUntil(periodEnd, Date.now(), -(serverTimeOffset ?? 0));
      setSeconds(remaining);
      onTick?.(remaining);
    };
    tick();
    const id = window.setInterval(() => { if (isVisible()) tick(); }, 250);
    return () => window.clearInterval(id);
  }, [periodEnd, issueNumber, serverTimeOffset, onTick]);

  return seconds;
}

export function useLotteryRound(gameId: string) {
  const [activeGame, setActiveGame] = useState('');
  const [period, setPeriod] = useState<LotteryPeriod | null>(null);
  const [history, setHistory] = useState<LotteryHistoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const requestId = useRef(0);
  const polling = useRef(new PollingBackoff());
  const [connected, setConnected] = useState(wsService.isConnected());
  const periodOffsetRef = useRef(0);
  periodOffsetRef.current = period?.serverTimeOffset ?? 0;

  const load = useCallback(async () => {
    if (!gameId) { setLoading(false); return false; }
    const id = ++requestId.current;
    try {
      const [current, past] = await Promise.all([
        lotteryService.current(gameId),
        lotteryService.history(gameId),
      ]);
      if (id !== requestId.current) return false; // a newer request (or game switch) superseded this one
      const sorted = [...past].sort((a, b) =>
        b.issueNumber.localeCompare(a.issueNumber, undefined, { numeric: true }),
      );
      setPeriod(current);
      // Keep the same array identity when nothing changed so memoised rows skip re-rendering on every poll.
      setHistory((prev) => (sameHistory(prev, sorted) ? prev : sorted));
      setError(null);
      return true;
    } catch (e) {
      if (id === requestId.current) setError(errMsg(e, 'Could not load game data.'));
      return false;
    } finally {
      if (id === requestId.current) setLoading(false);
    }
  }, [gameId]);

  // Realtime settlement/period events advance connected clients. Poll only when disconnected.
  useEffect(() => {
    if (!period?.periodEnd || !gameId) return;
    let retryTimer: number | undefined;
    let retryInterval: number | undefined;
    const refreshUntilNextPeriod = () => {
      void load();
      retryInterval = window.setInterval(() => { void load(); }, 1500);
    };
    const untilEnd = period.periodEnd - (Date.now() + periodOffsetRef.current);
    if (untilEnd <= 0) {
      if (!connected) refreshUntilNextPeriod();
    } else {
      retryTimer = window.setTimeout(() => { if (!connected) refreshUntilNextPeriod(); }, untilEnd);
    }
    return () => {
      if (retryTimer) window.clearTimeout(retryTimer);
      if (retryInterval) window.clearInterval(retryInterval);
    };
  }, [connected, gameId, load, period?.issueNumber, period?.periodEnd]);

  // Initial fetch and foreground refreshes. Disconnected polling is managed below.
  useEffect(() => {
    setActiveGame(gameId);
    setPeriod(null);
    setHistory([]);
    setError(null);
    if (!gameId) return;
    setLoading(true);
    void load();

    const refresh = () => { if (isVisible()) void load(); };
    window.addEventListener('focus', refresh);
    document.addEventListener('visibilitychange', refresh);
    return () => {
      requestId.current++;
      window.removeEventListener('focus', refresh);
      document.removeEventListener('visibilitychange', refresh);
    };
  }, [gameId, load]);

  useEffect(() => wsService.subscribeConnection((value) => {
    setConnected(value);
    polling.current.setConnected(value);
    if (value && isVisible()) void load();
  }), [load]);

  // Keep the period and results fresh if a connected socket misses an event.
  useEffect(() => {
    if (!connected || !gameId) return;
    const timer = window.setInterval(() => {
      if (isVisible()) void load();
    }, 10_000);
    return () => window.clearInterval(timer);
  }, [connected, gameId, load]);

  useEffect(() => {
    if (connected || !gameId) return;
    polling.current.setConnected(false);
    let cancelled = false;
    let timer: number | undefined;
    let poll: () => Promise<void>;
    const schedule = (wait: number) => {
      if (!cancelled && polling.current.shouldPoll(isVisible())) timer = window.setTimeout(poll, wait);
    };
    poll = async () => {
      if (cancelled || !isVisible()) return;
      await load();
      schedule(polling.current.nextDelay());
    };
    const foreground = () => {
      if (!isVisible()) { if (timer) window.clearTimeout(timer); return; }
      if (timer) window.clearTimeout(timer);
      polling.current.reset();
      schedule(polling.current.nextDelay(0));
    };
    schedule(polling.current.nextDelay(0));
    window.addEventListener('focus', foreground);
    document.addEventListener('visibilitychange', foreground);
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
      window.removeEventListener('focus', foreground);
      document.removeEventListener('visibilitychange', foreground);
    };
  }, [connected, gameId, load]);

  // Realtime pushes
  useEffect(
    () =>
      wsService.subscribe((message: { code?: string; type?: string; data?: { gameType?: string; issueNumber?: string; number?: number; color?: string; size?: string; extraData?: string | null; seedCommitment?: string | null; serverSeed?: string | null; time?: string; result?: { gameType?: string; issueNumber?: string; number?: number; color?: string; size?: string; extraData?: string | null; seedCommitment?: string | null; serverSeed?: string | null; time?: string } } }) => {
        const type = String(message?.code || message?.type || '').toUpperCase();
        const data = message?.data;
        const result = type === 'LOTTERY_BET_SETTLED' ? data?.result : data;
        const gameType = result?.gameType;
        if ((type === 'LOTTERY_RESULT' || type === 'LOTTERY_BET_SETTLED') && result?.issueNumber && gameType === gameId) {
          const settled: LotteryHistoryItem = {
            issueNumber: result.issueNumber,
            number: result.number ?? 0,
            color: result.color ?? '',
            size: result.size ?? '',
            extraData: result.extraData,
            seedCommitment: result.seedCommitment,
            serverSeed: result.serverSeed,
            time: result.time ?? '',
          };
          setHistory((prev) => {
            const next = [settled, ...prev.filter((row) => row.issueNumber !== settled.issueNumber)]
              .sort((a, b) => b.issueNumber.localeCompare(a.issueNumber, undefined, { numeric: true }));
            return sameHistory(prev, next) ? prev : next;
          });
          void load();
        } else if ((type === 'LOTTERY_PERIOD' || type === 'ROUND_UPDATED') && data?.gameType === gameId) {
          void load();
        }
      }),
    [gameId, load],
  );

  if (!gameId || activeGame !== gameId) {
    return { period: null, history: [], loading: !!gameId, error: null, reload: load };
  }
  return { period, history, loading, error, reload: load };
}

