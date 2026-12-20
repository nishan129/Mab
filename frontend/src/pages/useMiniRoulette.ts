import { useCallback, useEffect, useRef, useState } from 'react';
import { miniRouletteService as roulette } from '../services/miniRouletteService';
import { wsService } from '../services/websocketService';
import type { MiniRouletteConfig, MiniRouletteRound } from '../types/miniRoulette';

type Round = MiniRouletteRound;
type Phase =
  | { kind: 'loading' | 'paused' | 'preparing' }
  | { kind: 'ready'; round: Round; deadline: number }
  | { kind: 'pending' | 'review' | 'landing'; round: Round }
  | { kind: 'submitting' | 'checking'; roundId: string; reason?: string };

const requestKey = () => Array.from(crypto.getRandomValues(new Uint8Array(16)),
  (byte) => byte.toString(16).padStart(2, '0')).join('');

function utcTime(date?: string | null) {
  // The API serializes UTC timestamps without an offset.
  return date ? Date.parse(/[zZ]|[+-]\d\d:\d\d$/.test(date) ? date : date + 'Z') : NaN;
}

function commitmentDeadline(round: Round, receivedAt: number, serverTime?: string) {
  const serverNow = utcTime(round.serverTime ?? serverTime);
  const duration = utcTime(round.expiresAt) - (Number.isFinite(serverNow) ? serverNow : Date.now());
  return (Number.isFinite(serverNow) ? receivedAt : performance.now()) + duration;
}

function message(error: unknown) {
  if (error instanceof Error && error.name === 'AbortError') return 'Roulette timed out. Check your connection and retry.';
  return error instanceof Error ? error.message : 'Could not refresh Mini Roulette.';
}

function hasLayout(round: Round) {
  return !!round?.roundId && Number.isSafeInteger(round.totalStakeMinor)
    && Array.isArray(round.bets) && round.bets.length > 0
    && round.bets.every((bet) => !!bet?.positionId && Number.isSafeInteger(bet.stakeMinor));
}

function hasResult(round: Round) {
  return round.status === 'SETTLED' && round.winningNumber != null
    && Number.isInteger(round.winningNumber) && round.winningNumber >= 1 && round.winningNumber <= 12
    && (round.colour === 'red' || round.colour === 'black')
    && Number.isSafeInteger(round.grossPayoutMinor) && Number.isSafeInteger(round.netResultMinor);
}

export function useMiniRoulette() {
  const [config, setConfig] = useState<MiniRouletteConfig | null>(null);
  const [cash, setCash] = useState<{ minor: number; version: number } | null>(null);
  const [history, setHistory] = useState<Round[]>([]);
  const [phase, setPhase] = useState<Phase>({ kind: 'loading' });
  const [syncError, setSyncError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [clock, setClock] = useState(() => performance.now());
  // The click lock and network handlers must see a transition before React renders it.
  const current = useRef(phase);
  const walletGateActive = useRef(false);
  const mounted = useRef(false);
  const reading = useRef(false);
  const queued = useRef(false);

  const transition = useCallback((next: Phase) => {
    const holdWalletDisplay = next.kind === 'submitting' || next.kind === 'pending'
      || next.kind === 'checking' || next.kind === 'landing';
    if (walletGateActive.current !== holdWalletDisplay) {
      walletGateActive.current = holdWalletDisplay;
      window.dispatchEvent(new CustomEvent('mini-roulette-wallet-gate', {
        detail: { active: holdWalletDisplay, refresh: !holdWalletDisplay },
      }));
    }
    current.current = next;
    setPhase(next);
  }, []);

  const updateCash = useCallback((value: string | number, version: number) => {
    if (walletGateActive.current) return;
    const minor = Math.round(Number(value) * 100);
    if (!Number.isSafeInteger(minor) || !Number.isSafeInteger(version)) return;
    setCash((previous) => previous && previous.version >= version ? previous : { minor, version });
  }, []);

  const receive = useCallback((round: Round) => {
    if (!hasLayout(round)) throw new Error('The roulette layout is incomplete. Checking the round again.');
    if (round.status === 'ACCEPTED' || round.status === 'REVIEW_REQUIRED') {
      const kind = round.status === 'ACCEPTED' ? 'pending' : 'review';
      transition({ kind, round });
    } else if (hasResult(round)) {
      transition({ kind: 'landing', round });
    } else if (round.status === 'REFUNDED') {
      setHistory((past) => [round, ...past.filter((item) => item.roundId !== round.roundId)].slice(0, 20));
      setNotice('This spin was refunded to your Main Wallet.');
      transition({ kind: 'preparing' });
    } else {
      throw new Error('The roulette result is incomplete. Checking the round again.');
    }
  }, [transition]);

  const refresh = useCallback(async function synchronize() {
    let before = current.current;
    if (!mounted.current || before.kind === 'landing') return;
    if (reading.current) {
      queued.current = true;
      return;
    }
    reading.current = true;
    setRefreshing(true);
    const stale = () => !mounted.current || before !== current.current;
    try {
      if (before.kind === 'submitting') {
        // A socket notification may beat a delayed or lost POST. Only a verified
        // terminal state can take over that request, never an old commitment.
        const round = await roulette.getRound(before.roundId);
        if (!stale() && round.roundId === before.roundId &&
            (round.status === 'SETTLED' || round.status === 'REFUNDED')) {
          receive(round);
          if (round.status === 'REFUNDED') queued.current = true;
        }
        return;
      }
      // /state also recovers ACCEPTED rounds, expires commitments and returns the
      // wallet and history. Never create another commitment for an unresolved spin.
      const [configRead, stateRead] = await Promise.allSettled([
        roulette.getConfig(),
        roulette.getState().then((state) => ({ state, receivedAt: performance.now() })),
      ]);
      if (stale()) return;
      if (configRead.status === 'rejected') throw configRead.reason;
      const rules = configRead.value;
      if (!rules?.positions || !Array.isArray(rules.chips_rupees) || !rules.chips_rupees.length
          || !Array.isArray(rules.wheel) || rules.wheel.length !== 12 || new Set(rules.wheel).size !== 12
          || !rules.wheel.every((number) => Number.isInteger(number) && number >= 1 && number <= 12)
          || !Array.isArray(rules.red_numbers)
          || rules.currency !== 'INR' || !rules.config_hash
          || rules.fairness?.outcome_algorithm !== 'HMAC-SHA256/REJECTION-SAMPLING-v1'
          || rules.fairness?.signature_algorithm !== 'Ed25519'
          || !rules.fairness.public_key || !rules.fairness.key_id) {
        throw new Error('Incomplete roulette rules. Please refresh.');
      }
      setConfig(rules);
      if (stateRead.status === 'rejected') throw stateRead.reason;
      const { state, receivedAt } = stateRead.value;
      if (!Array.isArray(state?.history) || state.history.some((round) =>
          !hasLayout(round) || (round.status !== 'REFUNDED' && !hasResult(round)))
          || state.currency !== 'INR' || state.cash_balance == null
          || !Number.isFinite(Number(state.cash_balance)) || !Number.isSafeInteger(state.wallet_version)) {
        throw new Error('Incomplete roulette state. Please refresh.');
      }
      if (!state.wagering_enabled) {
        setConfig({ ...rules, wagering_enabled: false, availability: 'PAUSED',
          unavailable_reason: state.unavailable_reason ?? rules.unavailable_reason });
      }
      setSyncError(null);
      const active = state.active_round;
      const tracked = before.kind === 'checking' ? before.roundId
        : before.kind === 'pending' || before.kind === 'review' || before.kind === 'ready' ? before.round.roundId : null;
      const completed = state.history.find((round) => round.roundId === tracked);
      if (completed) {
        receive(completed);
        if (completed.status === 'REFUNDED') queued.current = true;
        return;
      }
      if (tracked && before.kind !== 'ready' && active?.roundId !== tracked) {
        const found = await roulette.getRound(tracked);
        if (stale()) return;
        if (found.roundId !== tracked) throw new Error('Could not verify the submitted round.');
        if (found.status !== 'COMMITTED' && found.status !== 'EXPIRED') {
          receive(found);
          if (found.status === 'REFUNDED') queued.current = true;
          return;
        }
      }
      setHistory(state.history);
      // A refresh can be the first indication that a round has settled.
      // Resolve the round before exposing the balance from that same snapshot.
      if (active && active.status !== 'COMMITTED') {
        receive(active);
        if (active.status === 'REVIEW_REQUIRED') updateCash(state.cash_balance, state.wallet_version);
        return;
      }
      updateCash(state.cash_balance, state.wallet_version);
      if (before.kind === 'checking') setNotice(before.reason || 'Spin was not accepted. Check your layout and retry.');
      if (!rules.wagering_enabled || !state.wagering_enabled || rules.availability !== 'OPEN') {
        transition({ kind: 'paused' });
        return;
      }
      if (!active && before.kind !== 'preparing') {
        // The last commitment is closed. Disable Spin before requesting a new one,
        // even if the RNG commitment request takes time or fails.
        const preparing: Phase = { kind: 'preparing' };
        transition(preparing);
        before = preparing;
      }
      const next = active ?? await roulette.createCommitment(requestKey());
      const commitmentReceivedAt = active ? receivedAt : performance.now();
      if (stale()) return;
      if (!next || next.status === 'EXPIRED') throw new Error('The roulette round expired. Refresh to prepare another.');
      if (next.status !== 'COMMITTED') {
        receive(next);
        if (next.status === 'REFUNDED') queued.current = true;
        return;
      }
      const deadline = commitmentDeadline(next, commitmentReceivedAt, active ? state.server_time : undefined);
      if (!next.commitmentId || !next.roundId || !next.commitment || next.configHash !== rules.config_hash
          || !Number.isFinite(deadline) || deadline <= performance.now()) {
        throw new Error('The roulette commitment is no longer valid. Refresh to prepare another.');
      }
      setClock(performance.now());
      transition({ kind: 'ready', round: next, deadline });
    } catch (error) {
      if (!stale() && before.kind !== 'submitting') setSyncError(message(error));
    } finally {
      reading.current = false;
      if (mounted.current) {
        setRefreshing(false);
        if (queued.current) {
          queued.current = false;
          void synchronize();
        }
      }
    }
  }, [receive, transition, updateCash]);

  useEffect(() => {
    mounted.current = true;
    // Skip the discarded Strict Mode mount before any commitment can be issued.
    const initial = window.setTimeout(refresh, 0);
    const unsubscribe = wsService.subscribe((event) => {
      const code = event?.code || event?.type;
      const data = event?.data ?? event;
      if (code === 'UPD_BALANCE') {
        if (data.cash != null && Number.isSafeInteger(data.version)) updateCash(data.cash, data.version);
        else void refresh();
      } else if (code === 'MR_ROUND_SETTLED' || code === 'MR_ROUND_REFUNDED') {
        void refresh();
      }
    });
    const reconnect = wsService.subscribeConnection((connected) => { if (connected) void refresh(); });
    const resume = () => { if (!document.hidden) void refresh(); };
    document.addEventListener('visibilitychange', resume);
    window.addEventListener('online', resume);
    return () => {
      mounted.current = false;
      if (walletGateActive.current) {
        walletGateActive.current = false;
        window.dispatchEvent(new CustomEvent('mini-roulette-wallet-gate', {
          detail: { active: false, refresh: true },
        }));
      }
      window.clearTimeout(initial);
      unsubscribe();
      reconnect();
      document.removeEventListener('visibilitychange', resume);
      window.removeEventListener('online', resume);
    };
  }, [refresh, updateCash]);

  useEffect(() => {
    if (phase.kind !== 'ready') return;
    const updateClock = () => {
      if (current.current !== phase) return;
      const now = performance.now();
      setClock(now);
      if (now >= phase.deadline) {
        transition({ kind: 'preparing' });
        void refresh();
      }
    };
    const tick = window.setInterval(updateClock, 1000);
    const expiry = window.setTimeout(updateClock, Math.max(0, phase.deadline - performance.now()));
    document.addEventListener('visibilitychange', updateClock);
    return () => {
      window.clearInterval(tick);
      window.clearTimeout(expiry);
      document.removeEventListener('visibilitychange', updateClock);
    };
  }, [phase, refresh, transition]);

  useEffect(() => {
    if (refreshing || phase.kind === 'submitting' || phase.kind === 'landing') return;
    const delay = syncError ? 10000 : phase.kind === 'pending' || phase.kind === 'checking' ? 2000
      : phase.kind === 'ready' ? Math.min(15000, Math.max(1000, phase.deadline - performance.now()))
      : 15000;
    const timer = window.setTimeout(() => { if (!document.hidden) void refresh(); }, delay);
    return () => window.clearTimeout(timer);
  }, [phase, refreshing, syncError, refresh]);

  const submit = async (bets: { position_id: string; stake_minor: number }[]) => {
    if (phase !== current.current || phase.kind !== 'ready' || !phase.round.commitmentId || syncError) return;
    const { roundId, commitmentId } = phase.round;
    if (phase.deadline <= performance.now()) {
      setNotice('Round expired. Check your bets and spin again when ready.');
      transition({ kind: 'preparing' });
      void refresh();
      return;
    }
    const submission: Phase = { kind: 'submitting', roundId };
    transition(submission);
    setNotice(null);
    try {
      const key = requestKey();
      const payload = { round_id: roundId, commitment_id: commitmentId, client_seed: requestKey(), bets };
      let round: Round;
      try {
        round = await roulette.spin(payload, key);
      } catch (error) {
        // Replay only a lost transport response, always with the same request.
        if (!mounted.current || current.current !== submission || (error as { status?: number })?.status != null) throw error;
        round = await roulette.spin(payload, key);
      }
      if (!mounted.current || current.current !== submission) return;
      if (round?.roundId !== roundId) throw new Error('Checking the submitted round.');
      receive(round);
    } catch (error) {
      if (!mounted.current || current.current !== submission) return;
      transition({ kind: 'checking', roundId, reason: message(error) });
    }
    void refresh();
  };

  const finish = useCallback((roundId: string) => {
    const play = current.current;
    if (play.kind !== 'landing' || play.round.roundId !== roundId) return;
    setHistory((past) => [play.round, ...past.filter((item) => item.roundId !== roundId)].slice(0, 20));
    transition({ kind: 'preparing' });
    void refresh();
    return play.round;
  }, [refresh, transition]);

  const secondsRemaining = phase.kind === 'ready' ? Math.max(0, Math.ceil((phase.deadline - clock) / 1000)) : 0;
  return { config, phase, history, cashMinor: cash?.minor, syncError, notice, setNotice, secondsRemaining,
    refreshing, refresh, submit, finish };
}
