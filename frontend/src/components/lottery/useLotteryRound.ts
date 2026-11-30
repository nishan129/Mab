import { useCallback, useEffect, useRef, useState } from 'react';
import { lotteryService, LotteryHistoryItem, LotteryPeriod } from '../../services/lotteryService';
import { wsService } from '../../services/websocketService';
import { errMsg, isVisible, POLL_MS, sameHistory } from './lotteryTypes';

/* ───────────── hooks ───────────── */

/** Counts down from a server value using a wall-clock deadline, so it stays accurate if Android throttles timers. */
export function useCountdown(remainingSeconds: number | undefined, issueNumber: string | undefined) {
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

export function useLotteryRound(gameId: string) {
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

