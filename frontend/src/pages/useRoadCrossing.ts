import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { wsService } from '../services/websocketService';
import { roadCrossingService } from '../services/roadCrossingService';
import type { FreeRoadPlayBody, RoadConfig, RoadMode, RoadPlayBody, RoadSnapshot, RoadState } from '../services/roadCrossingService';

type Action = 'advance' | 'cashout' | 'return' | 'stop';
type Intent = { key: string; roundId: string; version: number } & (
  { action: 'play'; freePlay: true; body: FreeRoadPlayBody }
  | { action: 'play'; freePlay?: false; body: RoadPlayBody }
  | { action: Action; freePlay?: boolean }
);

const errorMessage = (error: unknown) => error instanceof Error ? error.message : 'The server response could not be confirmed.';
const storageKey = (userId: number) => `sat.road.pending.${userId}`;
const unresolved = (round: RoadSnapshot | null) => round && ['ACTIVE', 'COMMITTED', 'REVIEW_REQUIRED'].includes(round.status);

function readIntent(userId: number): Intent | null {
  try {
    const raw = sessionStorage.getItem(storageKey(userId));
    if (!raw) return null;
    const intent = JSON.parse(raw) as Intent;
    if (typeof intent.key !== 'string' || typeof intent.roundId !== 'string' || !Number.isInteger(intent.version)
      || !['play', 'advance', 'cashout', 'return', 'stop'].includes(intent.action)
      || (intent.action === 'play' && (!intent.body || intent.body.expected_version !== intent.version))) return null;
    return intent;
  } catch { return null; }
}

function dispatch(intent: Intent) {
  if (intent.freePlay) {
    if (intent.action === 'play') return roadCrossingService.freePlay(intent.roundId, intent.body, intent.key);
    if (intent.action === 'advance') return roadCrossingService.freeAdvance(intent.roundId, intent.version, intent.key);
    if (intent.action === 'stop') return roadCrossingService.freeStop(intent.roundId, intent.version, intent.key);
    throw new Error('Invalid free-play action.');
  }
  if (intent.action === 'play') return roadCrossingService.play(intent.roundId, intent.body, intent.key);
  if (intent.action === 'advance') return roadCrossingService.advance(intent.roundId, intent.version, intent.key);
  if (intent.action === 'cashout') return roadCrossingService.cashout(intent.roundId, intent.version, intent.key);
  if (intent.action === 'stop') throw new Error('Invalid paid-round action.');
  return roadCrossingService.returnStake(intent.roundId, intent.version, intent.key);
}

export function initialRoadMode(userId: number): RoadMode {
  const pending = readIntent(userId);
  return pending && !pending.freePlay ? 'PAY' : 'FREE_PLAY';
}

export function useRoadCrossing(userId: number, refreshAccount: () => Promise<void>, mode: RoadMode) {
  const [config, setConfig] = useState<RoadConfig | null>(null);
  const [state, setState] = useState<RoadState | null>(null);
  const [round, setRound] = useState<RoadSnapshot | null>(null);
  const [pending, setPending] = useState<Intent | null>(() => readIntent(userId));
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [synced, setSynced] = useState(false);
  const [error, setError] = useState('');
  const [serverOffset, setServerOffset] = useState(0);
  const [wallet, setWallet] = useState<{ minor: number; version: number } | null>(null);
  const [effect, setEffect] = useState<{ roundId: string; version: number; outcome: 'safe' | 'loss' | 'win' } | null>(null);
  const roundRef = useRef<RoadSnapshot | null>(null);
  const pendingRef = useRef(pending);
  const busyRef = useRef(false);
  const alive = useRef(true);
  const latestTime = useRef(0);
  const mutationGeneration = useRef(0);
  const syncFlight = useRef<Promise<void> | null>(null);
  const syncAgain = useRef(false);
  const refreshConfig = useRef(false);
  const configRef = useRef<RoadConfig | null>(null);

  const storeIntent = useCallback((intent: Intent | null) => {
    pendingRef.current = intent;
    if (alive.current) setPending(intent);
    try {
      if (intent) sessionStorage.setItem(storageKey(userId), JSON.stringify(intent));
      else sessionStorage.removeItem(storageKey(userId));
    } catch { /* In-memory recovery remains available. */ }
  }, [userId]);

  const acceptWallet = useCallback((minor: number | null, version: number | null) => {
    if (minor == null || version == null || !alive.current) return;
    setWallet(previous => previous && previous.version > version ? previous : { minor, version });
  }, []);

  const acceptRound = useCallback((next: RoadSnapshot | null, fromCommand = false) => {
    if (!alive.current) return;
    const current = roundRef.current;
    if (next && current?.roundId === next.roundId && next.version < current.version) return;
    if (fromCommand && current && next && current.roundId !== next.roundId && unresolved(current)
      && Date.parse(next.serverTime) <= latestTime.current) return;
    if (next && fromCommand && document.visibilityState === 'visible' && current?.roundId === next.roundId
      && next.version > current.version) {
      const outcome = next.status === 'LOST' ? 'loss' : ['FINISHED', 'CASHED_OUT'].includes(next.status) ? 'win'
        : next.status === 'ACTIVE' && next.lastSafeLane > current.lastSafeLane ? 'safe' : null;
      if (outcome) setEffect({ roundId: next.roundId, version: next.version, outcome });
    }
    roundRef.current = next;
    setRound(next);
    if (next) acceptWallet(next.availableCashMinor, next.walletVersion);
  }, [acceptWallet]);

  const sync = useCallback((reloadConfig = false): Promise<void> => {
    if (reloadConfig) refreshConfig.current = true;
    if (syncFlight.current) {
      syncAgain.current = true;
      return syncFlight.current;
    }
    const load = async () => {
      do {
        syncAgain.current = false;
        const generation = mutationGeneration.current;
        const next = await roadCrossingService.state(mode);
        if (!alive.current) return;
        if (generation !== mutationGeneration.current) { syncAgain.current = true; continue; }
        if (next.mode !== mode) throw new Error('This game mode is unavailable. Please refresh.');
        const stamp = Date.parse(next.serverTime);
        if (stamp < latestTime.current) continue;
        let game = configRef.current;
        if (refreshConfig.current || !game || game.wageringEnabled !== next.wageringEnabled
          || (next.mode === 'FREE_PLAY') !== (game.mode === 'FREE_PLAY')
          || (next.activeRound && game.ruleset?.hash !== next.activeRound.rulesHash && next.activeRound.status === 'COMMITTED')) {
          refreshConfig.current = false;
          game = await roadCrossingService.config(mode);
          if (!alive.current) return;
          if (generation !== mutationGeneration.current) { syncAgain.current = true; continue; }
          if (game.mode !== mode) throw new Error('The game mode changed. Please refresh.');
          configRef.current = game;
          setConfig(game);
        }
        latestTime.current = stamp;
        setServerOffset(stamp - Date.now());
        setState(next);
        acceptWallet(next.cashBalanceMinor, next.walletVersion);
        const current = roundRef.current;
        let candidate = next.activeRound ?? next.recentRounds[0] ?? null;
        const intent = pendingRef.current;
        if (intent && !!intent.freePlay !== (game.mode === 'FREE_PLAY')) {
          throw new Error('Resume the pending action in its original mode.');
        }
        if (intent) {
          const observed = [next.activeRound, ...next.recentRounds].find(item => item?.roundId === intent.roundId)
            ?? await roadCrossingService.round(intent.roundId).catch(reason => {
              if ((reason as { status?: number })?.status === 404) return null;
              throw reason;
            });
          if (!alive.current) return;
          if (generation !== mutationGeneration.current) { syncAgain.current = true; continue; }
          if (!observed || observed.version > intent.version || !unresolved(observed)) {
            storeIntent(null);
            setError('');
            if (!intent.freePlay) void refreshAccount();
          }
          if (!next.activeRound && observed && observed.roundId === current?.roundId) candidate = observed;
        }
        if (current && !unresolved(current) && (!candidate || (candidate.roundId === current.roundId && candidate.version < current.version))) {
          candidate = current;
        }
        acceptRound(candidate);
        setSynced(true);
      } while (syncAgain.current && alive.current);
    };
    const task = load().catch(reason => {
      if (alive.current) { setSynced(false); setError(errorMessage(reason)); }
      throw reason;
    }).finally(() => {
      syncFlight.current = null;
      if (alive.current) setLoading(false);
    });
    syncFlight.current = task;
    return task;
  }, [acceptRound, acceptWallet, mode, refreshAccount, storeIntent]);

  const recover = useCallback(() => {
    if (!busyRef.current) void sync().catch(() => undefined);
  }, [sync]);
  const subscribeConnection = useCallback((notify: () => void) => wsService.subscribeConnection(value => {
    notify();
    if (value) recover();
  }), [recover]);
  const connected = useSyncExternalStore(subscribeConnection, () => wsService.isConnected());

  useEffect(() => {
    alive.current = true;
    try {
      for (let index = sessionStorage.length - 1; index >= 0; index--) {
        const key = sessionStorage.key(index);
        if (key?.startsWith('sat.road.pending.') && key !== storageKey(userId)) sessionStorage.removeItem(key);
      }
    } catch { /* Storage may be unavailable. */ }
    recover();
    const event = wsService.subscribe(message => {
      const type = message?.type ?? message?.code;
      if (['ROAD_ROUND_CHANGED', 'ROAD_WALLET_CHANGED', 'UPD_BALANCE'].includes(type)) recover();
    });
    const foreground = () => {
      if (document.visibilityState === 'visible') { setSynced(false); recover(); }
    };
    const offline = () => setSynced(false);
    window.addEventListener('realtime-resync', recover);
    window.addEventListener('online', foreground);
    window.addEventListener('offline', offline);
    document.addEventListener('visibilitychange', foreground);
    return () => {
      alive.current = false;
      event();
      window.removeEventListener('realtime-resync', recover);
      window.removeEventListener('online', foreground);
      window.removeEventListener('offline', offline);
      document.removeEventListener('visibilitychange', foreground);
    };
  }, [recover, userId]);

  // Poll while a round is unresolved, and periodically discover changes from other devices.
  useEffect(() => {
    let cancelled = false;
    let timer: number;
    let attempt = 0;
    const tick = () => {
      if (cancelled) return;
      if (document.visibilityState === 'visible') recover();
      const delay = !connected && unresolved(roundRef.current) ? [1000, 2000, 4000][attempt++] : undefined;
      timer = window.setTimeout(tick, delay ?? (unresolved(roundRef.current) ? 5000 : 15000) + Math.random() * 2000);
    };
    timer = window.setTimeout(tick, connected ? 5000 : 1000);
    return () => { cancelled = true; window.clearTimeout(timer); };
  }, [recover, connected, round?.roundId, round?.status]);

  useEffect(() => {
    if (!unresolved(round) || !round?.expiresAt || round.status === 'REVIEW_REQUIRED') return;
    const delay = Math.max(0, Date.parse(round.expiresAt) - Date.now() - serverOffset);
    const deadline = window.setTimeout(recover, delay + 100);
    return () => window.clearTimeout(deadline);
  }, [recover, round, serverOffset]);

  const submit = async (intent: Intent) => {
    storeIntent(intent);
    try {
      const result = await dispatch(intent);
      mutationGeneration.current += 1;
      if (pendingRef.current?.key === intent.key) storeIntent(null);
      latestTime.current = Math.max(latestTime.current, Date.parse(result.serverTime));
      acceptRound(result, true);
      if (!intent.freePlay && (intent.action !== 'advance' || result.status !== 'ACTIVE')) void refreshAccount();
    } catch (reason) {
      const { status, messageCode } = (reason ?? {}) as { status?: number; messageCode?: string };
      if (messageCode === 'ROAD_WAGERING_PAUSED' || (status && status >= 400 && status < 500 && status !== 408 && status !== 429)) storeIntent(null);
      if (alive.current) setError(errorMessage(reason));
    }
    if (alive.current) {
      setSynced(false);
      await sync(true).catch(() => undefined);
    }
  };

  const run = async (operation: () => Promise<void>) => {
    if (busyRef.current) return;
    busyRef.current = true; setBusy(true); setError('');
    mutationGeneration.current += 1;
    try { await operation(); }
    catch (reason) { if (alive.current) setError(errorMessage(reason)); await sync(true).catch(() => undefined); }
    finally { busyRef.current = false; if (alive.current) setBusy(false); }
  };

  const start = (stake: number, difficulty: string) => void run(async () => {
    if (!synced || pendingRef.current || !config?.ruleset || config.mode !== mode || state?.mode !== mode) return;
    const free = config.mode === 'FREE_PLAY';
    const rule = free ? config.ruleset : config.rulesets?.find(item => item.difficulty === difficulty);
    if (!rule || (free ? !state.freePlayEnabled : !config.wageringEnabled || !state.wageringEnabled || rule.approvalStatus !== 'ACTIVE')) return;
    const commitment = free ? await roadCrossingService.freeCommitment(crypto.randomUUID())
      : await roadCrossingService.commitment(difficulty, crypto.randomUUID());
    if (!alive.current) return;
    if (commitment.rulesetId !== rule.id || commitment.rulesHash !== rule.hash) throw new Error('The rules changed. Review the updated terms before playing.');
    const body = { expected_version: commitment.version, rules_hash: commitment.rulesHash, client_seed: crypto.randomUUID().replaceAll('-', '') };
    const intent = { key: crypto.randomUUID(), action: 'play' as const, roundId: commitment.roundId, version: commitment.version };
    await submit(free ? { ...intent, freePlay: true, body } : { ...intent, body: { ...body, stake_minor: stake } });
  });

  const act = (action: Action) => void run(async () => {
    const current = roundRef.current;
    if (!synced || pendingRef.current || !current || current.status !== 'ACTIVE' || current.mode !== mode) return;
    const free = current.mode === 'FREE_PLAY';
    if (free ? !['advance', 'stop'].includes(action) : action === 'stop') return;
    await submit({ key: crypto.randomUUID(), action, roundId: current.roundId, version: current.version, freePlay: free });
  });

  const retry = () => void run(async () => {
    await sync(true);
    const intent = pendingRef.current;
    if (intent) await submit(intent);
  });

  return { config, state, round, pending, busy, loading, synced, connected, error, setError, serverOffset,
    balance: wallet?.minor ?? null, effect, sync, start, act, retry };
}
