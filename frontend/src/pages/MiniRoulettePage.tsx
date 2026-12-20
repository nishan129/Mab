import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeft, CheckCircle2, CircleHelp, Clock3, RotateCcw, ShieldCheck, Trash2, Undo2 } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { miniRouletteService } from '../services/miniRouletteService';
import { wsService } from '../services/websocketService';
import type { MiniRouletteConfig, MiniRouletteRound, MiniRouletteState } from '../types/miniRoulette';
import { RouletteWheel } from '../components/games/RouletteWheel';
import './MiniRoulettePage.css';

const RED = new Set([1, 3, 5, 8, 10, 12]);
const MAX_TOTAL_MINOR = 1_000_000;
const wait = (ms: number) => new Promise((resolve) => window.setTimeout(resolve, ms));
const money = (value: number) => `₹${(value / 100).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const amount = (rupees: number) => `₹${rupees.toLocaleString('en-IN')}`;
const multiplier = (config: MiniRouletteConfig | null, positionId: string) => {
  const value = config?.positions[positionId]?.multiplier_milli;
  return value == null ? '—' : `${(value / 1000).toLocaleString('en-IN', { maximumFractionDigits: 3 })}×`;
};
const cloneLayout = (layout: Record<string, number>) => ({ ...layout });
const totalMinor = (layout: Record<string, number>) => Object.values(layout).reduce((total, rupees) => total + rupees * 100, 0);
const requestKey = () => Array.from(crypto.getRandomValues(new Uint8Array(16)),
  (byte) => byte.toString(16).padStart(2, '0')).join('');
const POSITIONS = [
  ['2', '4', '6', '8', '10', '12'],
  ['1', '3', '5', '7', '9', '11'],
];

const formatPosition = (key: string) => {
  if (key.startsWith('straight:')) return key.split(':')[1];
  if (key.startsWith('split:')) return key.split(':')[1].replace('-', ' / ');
  if (key.startsWith('corner:')) return key.split(':')[1].replaceAll('-', ' · ');
  return ({ low: '1–6', high: '7–12' } as Record<string, string>)[key] || key;
};

type StateResponse = MiniRouletteState;

export const MiniRoulettePage: React.FC = () => {
  const navigate = useNavigate();
  const { wallet, refreshAccount } = useAuth();
  const [config, setConfig] = useState<MiniRouletteConfig | null>(null);
  const [snapshot, setSnapshot] = useState<StateResponse | null>(null);
  const [configError, setConfigError] = useState<string | null>(null);
  const [selection, setSelection] = useState<Record<string, number>>({});
  const [undoStack, setUndoStack] = useState<Record<string, number>[]>([]);
  const [lastLayout, setLastLayout] = useState<Record<string, number>>({});
  const [selectedChip, setSelectedChip] = useState(1);
  const [busy, setBusy] = useState(false);
  const [commitmentLoading, setCommitmentLoading] = useState(false);
  const [wheelAnimating, setWheelAnimating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [commitment, setCommitment] = useState<MiniRouletteRound | null>(null);
  const [spinToken, setSpinToken] = useState<string | null>(null);
  const [resultNumber, setResultNumber] = useState<number | null>(null);
  const [lastRound, setLastRound] = useState<MiniRouletteRound | null>(null);
  const [showResultToast, setShowResultToast] = useState(false);
  const [showProof, setShowProof] = useState(false);
  const recoveryRef = useRef<string | null>(null);
  const [recoveryRoundId, setRecoveryRoundId] = useState<string | null>(null);
  const commitmentRequestRef = useRef(false);
  const commitmentAttemptedRef = useRef(false);
  const activeRoundRef = useRef<string | null>(null);
  const completedRoundRef = useRef<string | null>(null);
  const submittingRef = useRef(false);

  const wageringEnabled = config?.wagering_enabled === true && snapshot?.wagering_enabled === true;
  const roundNeedsReview = snapshot?.active_round?.status === 'REVIEW_REQUIRED';
  const roundPending = snapshot?.active_round?.status === 'ACCEPTED';
  const total = useMemo(() => totalMinor(selection), [selection]);
  const totalRupees = total / 100;
  const balance = wallet?.cash ?? Number(snapshot?.cash_balance || 0);
  const splits = useMemo(() => Object.keys(config?.positions || {}).filter((key) => key.startsWith('split:')),
    [config]);
  const corners = useMemo(() => Object.keys(config?.positions || {}).filter((key) => key.startsWith('corner:')),
    [config]);

  const applyRound = useCallback((round: MiniRouletteRound) => {
    if (completedRoundRef.current === round.roundId) return true;
    setLastRound(round);
    if (round.status === 'SETTLED' && round.winningNumber != null) {
      completedRoundRef.current = round.roundId;
      activeRoundRef.current = null;
      setRecoveryRoundId(null);
      setResultNumber(round.winningNumber);
      setSpinToken(round.roundId);
      setWheelAnimating(true);
      setShowResultToast(true);
      setSnapshot((current) => current ? {
        ...current,
        active_round: null,
        history: [round, ...current.history.filter((item) => item.roundId !== round.roundId)].slice(0, 20),
      } : current);
      setCommitment(null);
      commitmentAttemptedRef.current = false;
      setError(null);
      void refreshAccount();
      return true;
    }
    if (round.status === 'REFUNDED') {
      completedRoundRef.current = round.roundId;
      activeRoundRef.current = null;
      setRecoveryRoundId(null);
      setError('This spin was refunded to your Main Wallet. You can place a new layout.');
      setCommitment(null);
      commitmentAttemptedRef.current = false;
      setSpinToken(null);
      setResultNumber(null);
      setWheelAnimating(false);
      setSnapshot((current) => current ? { ...current, active_round: null,
        history: [round, ...current.history.filter((item) => item.roundId !== round.roundId)].slice(0, 20) } : current);
      void refreshAccount();
      return true;
    }
    if (round.status === 'REVIEW_REQUIRED') {
      setRecoveryRoundId(null);
      setError('This round is being reviewed. Your reserved stake remains protected. Please check the round again shortly.');
      setSnapshot((current) => current ? { ...current, active_round: round } : current);
      setCommitment(null);
      setSpinToken(null);
      setResultNumber(null);
      setWheelAnimating(false);
      return true;
    }
    if (round.status === 'ACCEPTED') {
      activeRoundRef.current = round.roundId;
      setCommitment(null);
      setSnapshot((current) => current ? { ...current, active_round: round } : current);
    }
    return false;
  }, [refreshAccount]);

  const recoverRound = useCallback(async (roundId: string) => {
    if (completedRoundRef.current === roundId || recoveryRef.current === roundId) return;
    recoveryRef.current = roundId;
    activeRoundRef.current = roundId;
    setRecoveryRoundId(roundId);
    setBusy(true);
    setWheelAnimating(true);
    setSpinToken(roundId);
    setError(null);
    try {
      const deadline = Date.now() + 90000;
      while (Date.now() < deadline) {
        if (completedRoundRef.current === roundId) return;
        try {
          const round = await miniRouletteService.getRound(roundId);
          if (applyRound(round)) return;
          if (round.status === 'COMMITTED' || round.status === 'EXPIRED') {
            activeRoundRef.current = null;
            setRecoveryRoundId(null);
            setCommitment(round.status === 'COMMITTED' ? round : null);
            commitmentAttemptedRef.current = false;
            setSnapshot((current) => current ? { ...current, active_round: null } : current);
            setError('The spin was not accepted. Check your bet and try again.');
            return;
          }
        } catch {
          // Retry temporary HTTP and network failures within the recovery window.
        }
        await wait(1000);
      }
      setError('The verified result is taking longer than expected. This page will keep your round available; retry in a moment.');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not recover the active round.');
    } finally {
      recoveryRef.current = null;
      setBusy(false);
      if (completedRoundRef.current !== roundId) {
        setSpinToken(null);
        setWheelAnimating(false);
      }
    }
  }, [applyRound]);

  const requestCommitment = useCallback(async () => {
    if (commitmentRequestRef.current) return;
    commitmentRequestRef.current = true;
    setCommitmentLoading(true);
    try {
      const next = await miniRouletteService.createCommitment(requestKey());
      if (next.status === 'COMMITTED') {
        setCommitment(next);
        setError(null);
      } else if (next.status === 'ACCEPTED') {
        setSnapshot((current) => current ? { ...current, active_round: next } : current);
        await recoverRound(next.roundId);
      } else if (next.status === 'REVIEW_REQUIRED') {
        setSnapshot((current) => current ? { ...current, active_round: next } : current);
        setLastRound(next);
        setCommitment(null);
        setError('This round is under RNG review. The reserved amount remains in your Main Wallet hold.');
      } else {
        setError('The roulette commitment has expired. Refresh the game to create another.');
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not prepare a verified roulette round.');
    } finally {
      commitmentRequestRef.current = false;
      setCommitmentLoading(false);
    }
  }, [recoverRound]);

  const loadGame = useCallback(async () => {
    setConfigError(null);
    setError(null);
    try {
      const [nextConfig, nextState] = await Promise.all([
        miniRouletteService.getConfig(),
        miniRouletteService.getState(),
      ]);
      setConfig(nextConfig);
      setSnapshot(nextState);
      setCommitment(nextState.active_round?.status === 'COMMITTED' ? nextState.active_round : null);
      if (!nextState.active_round) commitmentAttemptedRef.current = false;
      setLastRound(nextState.history[0] || null);
      const active = nextState.active_round;
      activeRoundRef.current = active && active.status !== 'COMMITTED' ? active.roundId : null;
      if (active?.status === 'ACCEPTED') void recoverRound(active.roundId);
      if (active?.status === 'REVIEW_REQUIRED') {
        setLastRound(active);
        setError('This round is under RNG review. The reserved amount remains in your Main Wallet hold until an administrator resolves it.');
      }
    } catch (e) {
      setConfigError(e instanceof Error ? e.message : 'Mini Roulette could not be loaded.');
    }
  }, [recoverRound]);

  useEffect(() => { void loadGame(); }, [loadGame]);

  useEffect(() => {
    const unsubscribe = wsService.subscribe((message) => {
      const type = message?.type || message?.code;
      const round = message?.data as MiniRouletteRound | undefined;
      if ((type === 'MR_ROUND_SETTLED' || type === 'MR_ROUND_REFUNDED')
          && round?.roundId === activeRoundRef.current) {
        // Read the authoritative final round. Polling remains the fallback.
        void miniRouletteService.getRound(round.roundId).then((result) => {
          if (activeRoundRef.current === result.roundId) applyRound(result);
        }).catch(() => {});
      }
    });
    const reconnect = wsService.subscribeConnection((connected) => {
      if (connected && activeRoundRef.current && !submittingRef.current) {
        const roundId = activeRoundRef.current;
        void miniRouletteService.getRound(roundId).then((result) => {
          if (activeRoundRef.current === result.roundId) applyRound(result);
        }).catch(() => {});
      }
    });
    return () => { unsubscribe(); reconnect(); };
  }, [applyRound]);

  useEffect(() => {
    if (!wageringEnabled || !snapshot || snapshot.active_round || commitment || commitmentLoading || busy || wheelAnimating
        || commitmentAttemptedRef.current) return;
    commitmentAttemptedRef.current = true;
    void requestCommitment();
  }, [wageringEnabled, snapshot, commitment, commitmentLoading, busy, wheelAnimating, requestCommitment]);

  useEffect(() => {
    if (!showResultToast) return;
    const timeout = window.setTimeout(() => setShowResultToast(false), 5200);
    return () => window.clearTimeout(timeout);
  }, [showResultToast, lastRound?.roundId]);

  const pushUndo = (next: Record<string, number>) => {
    setUndoStack((past) => [...past.slice(-19), cloneLayout(selection)]);
    setSelection(next);
    if (commitment) setError(null);
  };

  const addChip = (positionId: string) => {
    if (busy || wheelAnimating || !config?.positions[positionId]) return;
    const existing = selection[positionId] || 0;
    const nextPosition = existing + selectedChip;
    const nextTotal = total + selectedChip * 100;
    if (nextTotal > MAX_TOTAL_MINOR) {
      setError('The maximum total bet is ₹10,000 per spin.');
      return;
    }
    if (nextPosition * 100 > MAX_TOTAL_MINOR) {
      setError('The maximum stake on a position is ₹10,000.');
      return;
    }
    pushUndo({ ...selection, [positionId]: nextPosition });
  };

  const undo = () => {
    if (busy || wheelAnimating || !undoStack.length) return;
    setSelection(undoStack[undoStack.length - 1]);
    setUndoStack(undoStack.slice(0, -1));
    if (commitment) setError(null);
  };

  const clear = () => {
    if (busy || wheelAnimating || !Object.keys(selection).length) return;
    setLastLayout(cloneLayout(selection));
    setUndoStack((past) => [...past.slice(-19), cloneLayout(selection)]);
    setSelection({});
    if (commitment) setError(null);
  };

  const rebet = () => {
    if (busy || wheelAnimating || !Object.keys(lastLayout).length) return;
    if (totalMinor(lastLayout) > MAX_TOTAL_MINOR) {
      setError('The saved layout is above the current ₹10,000 spin limit.');
      return;
    }
    pushUndo(cloneLayout(lastLayout));
  };

  const finishSpin = async () => {
    if (!config || !wageringEnabled || busy || wheelAnimating || roundPending || roundNeedsReview || recoveryRoundId || submittingRef.current) return;
    if (total < 100) {
      setError('Select at least ₹1 in chips before spinning.');
      return;
    }
    if (total > MAX_TOTAL_MINOR) {
      setError('The maximum total bet is ₹10,000 per spin.');
      return;
    }
    if (totalRupees > balance) {
      setError('Your Main Wallet cash balance is lower than this layout.');
      return;
    }

    submittingRef.current = true;
    setBusy(true);
    setWheelAnimating(true);
    setError(null);
    setResultNumber(null);
    setLastRound(null);
    setShowProof(false);
    setShowResultToast(false);
    setLastLayout(cloneLayout(selection));
    const roundCommitment = commitment;
    try {
      if (!roundCommitment) {
        throw new Error('A verified round commitment is being prepared. Please wait and try again.');
      }
      if (roundCommitment.status === 'ACCEPTED') {
        const acceptedRound = roundCommitment;
        setSnapshot((current) => current ? { ...current, active_round: acceptedRound } : current);
        await recoverRound(acceptedRound.roundId);
        return;
      }
      if (roundCommitment.status !== 'COMMITTED') throw new Error('The roulette commitment has expired. Please try again.');
      if (!roundCommitment.commitmentId) throw new Error('The secure roulette commitment is unavailable.');
      activeRoundRef.current = roundCommitment.roundId;
      setSpinToken(roundCommitment.roundId);
      const spinKey = requestKey();
      const clientSeed = requestKey();
      const bets = Object.entries(selection).map(([positionId, rupees]) => ({
        position_id: positionId,
        stake_minor: rupees * 100,
      }));
      const payload = {
        round_id: roundCommitment.roundId,
        commitment_id: roundCommitment.commitmentId,
        client_seed: clientSeed,
        bets,
      };
      let round: MiniRouletteRound;
      try {
        round = await miniRouletteService.spin(payload, spinKey);
      } catch (e) {
        // A lost transport response can hide an accepted spin. Replay the
        // same request key and client seed, so the wallet cannot be charged again.
        if (typeof (e as { status?: number }).status === 'number') throw e;
        round = await miniRouletteService.spin(payload, spinKey);
      }
      if (round.status === 'SETTLED' || round.status === 'REFUNDED' || round.status === 'REVIEW_REQUIRED') {
        applyRound(round);
        setBusy(false);
        return;
      }
      if (!applyRound(round)) await recoverRound(round.roundId);
    } catch (e) {
      if (roundCommitment && completedRoundRef.current === roundCommitment.roundId) return;
      const message = e instanceof Error ? e.message : 'Could not confirm the roulette spin.';
      // Check the submitted round by ID before requesting any new commitment.
      if (roundCommitment && activeRoundRef.current === roundCommitment.roundId) {
        try {
          const round = await miniRouletteService.getRound(roundCommitment.roundId);
          if (applyRound(round)) return;
          if (round.status === 'ACCEPTED') {
            await recoverRound(round.roundId);
            return;
          }
        } catch {
          await recoverRound(roundCommitment.roundId);
          return;
        }
      }
      activeRoundRef.current = null;
      setSpinToken(null);
      setResultNumber(null);
      setWheelAnimating(false);
      await loadGame();
      setError(message);
      void refreshAccount();
    } finally {
      submittingRef.current = false;
      setBusy(false);
    }
  };

  const openNumber = (number: number) => addChip(`straight:${number}`);
  const onWheelFinished = useCallback(() => setWheelAnimating(false), []);

  return (
    <div className="mr-page">
      <div className="mr-frame">
        <header className="mr-topbar">
          <button className="mr-back-link" type="button" onClick={() => navigate('/games')} aria-label="Back to games">
            <ArrowLeft size={17} /><span>Back</span>
          </button>
          <div className="mr-brand"><span className="mr-brand__mark">12</span><span>MINI ROULETTE</span></div>
          <div className="mr-balance"><span>Main Wallet</span><b>{money(Math.round(balance * 100))}</b></div>
        </header>

        <section className="mr-main" aria-label="Mini Roulette game">
          <div className="mr-title-row">
            <div><p className="mr-eyebrow">12-number wheel</p><h1>Mini Roulette</h1></div>
            <div className="mr-title-tools">
              <details className="mr-how"><summary><CircleHelp size={14} />How to play?</summary>
                <div><b>Build a layout</b><span>Pick a chip and tap a number, color, even/odd, range, split, or corner.</span>
                  <b>Spin</b><span>Review your total and spin. Each round uses the verified Mini Roulette service.</span>
                  <b>Manage chips</b><span>Back undoes your last placement. Clear removes the layout; Rebet restores the last saved layout.</span>
                  <b>INR limits</b><span>Place at least ₹1 and no more than ₹10,000 in total per spin.</span>
                </div>
              </details>
              <div className={`mr-status ${wageringEnabled ? 'is-open' : 'is-paused'}`}>
                <i />{wageringEnabled ? 'LIVE · INR' : 'WAGERING OFF'}
              </div>
            </div>
          </div>

          {configError && <div className="mr-alert" role="alert"><span>{configError}</span><button type="button" onClick={() => void loadGame()}>Retry</button></div>}
          {error && <div className="mr-alert" role="alert"><span>{error}</span><button type="button"
            onClick={() => {
              if (recoveryRoundId) void recoverRound(recoveryRoundId);
              else if (roundPending && snapshot?.active_round) void recoverRound(snapshot.active_round.roundId);
              else if (roundNeedsReview || (wageringEnabled && !commitment)) void loadGame();
              else setError(null);
            }}
            aria-label={recoveryRoundId || roundPending || roundNeedsReview || (wageringEnabled && !commitment) ? 'Refresh game status' : 'Dismiss message'}>
            {recoveryRoundId || roundPending || roundNeedsReview || (wageringEnabled && !commitment) ? 'Refresh' : '×'}
          </button></div>}
          {config && !wageringEnabled && <div className="mr-notice"><ShieldCheck size={17} /> {config.unavailable_reason || 'Roulette wagering is currently paused.'}</div>}

          <div className="mr-game-layout">
            <section className="mr-wheel-panel" aria-label="Roulette wheel result">
              <RouletteWheel spinToken={spinToken} result={resultNumber} onFinished={onWheelFinished} />
              <div className="mr-wheel-result">
                <span className="mr-wheel-result__logo"><span>12</span> MINI ROULETTE</span>
                {lastRound?.status === 'SETTLED' && lastRound.winningNumber != null ? (
                  <strong className={lastRound.colour === 'red' ? 'is-red' : 'is-black'}>
                    {lastRound.winningNumber} {lastRound.colour?.toUpperCase()} <i>·</i> Return {money(lastRound.grossPayoutMinor || 0)}
                  </strong>
                ) : <strong className="is-muted">{busy ? 'Verifying spin…' : 'Place your bets'}</strong>}
              </div>
            </section>

            <section className="mr-board-panel" aria-label="Betting board">
              <div className="mr-board-heading">
                <div><span>Your bet</span><strong>{money(total)}</strong></div>
                <div><span>Max per spin</span><b>₹10,000</b></div>
              </div>
              <div className="mr-board-help">Choose a chip, then select numbers or a betting area</div>

              <div className="mr-number-grid" role="group" aria-label="Bet on a number">
                {POSITIONS.flatMap((row, rowIndex) => row.map((label) => {
                  const number = Number(label);
                  const id = `straight:${number}`;
                  return <button key={id} type="button" className={`mr-number-tile ${RED.has(number) ? 'is-red' : 'is-black'} ${selection[id] ? 'has-stake' : ''}`}
                    onClick={() => openNumber(number)} aria-label={`Bet ${amount(selection[id] || 0)} on number ${number}`} aria-pressed={!!selection[id]}>
                    <span>{number}</span>{selection[id] ? <small>{amount(selection[id])}</small> : null}
                    <i className="mr-number-row-label">{rowIndex === 0 ? 'EVEN' : 'ODD'}</i>
                  </button>;
                }))}
              </div>

              <div className="mr-outside-grid" role="group" aria-label="Outside bets">
                {[
                  { id: 'low', label: '1–6' }, { id: 'even', label: 'EVEN' },
                  { id: 'black', label: 'BLACK', color: 'black' }, { id: 'red', label: 'RED', color: 'red' },
                  { id: 'odd', label: 'ODD' }, { id: 'high', label: '7–12' },
                ].map((item) => <button type="button" key={item.id}
                  className={`mr-outside-tile ${item.color ? `is-${item.color}` : ''} ${selection[item.id] ? 'has-stake' : ''}`}
                  onClick={() => addChip(item.id)} aria-pressed={!!selection[item.id]}>
                  <span>{item.label}</span>{selection[item.id] ? <small>{amount(selection[item.id])}</small> : null}
                </button>)}
              </div>

              <details className="mr-combinations">
                <summary>Split &amp; corner bets <span>{splits.length} splits · {corners.length} corners</span></summary>
                <div className="mr-combination-group"><h3>Split bets</h3><div className="mr-combination-list">
                  {splits.map((id) => <button key={id} type="button" className={selection[id] ? 'has-stake' : ''} onClick={() => addChip(id)}>
                    <span>{formatPosition(id)}</span>{selection[id] ? <small>{amount(selection[id])}</small> : null}
                  </button>)}
                </div></div>
                <div className="mr-combination-group"><h3>Corner bets</h3><div className="mr-combination-list">
                  {corners.map((id) => <button key={id} type="button" className={selection[id] ? 'has-stake' : ''} onClick={() => addChip(id)}>
                    <span>{formatPosition(id)}</span>{selection[id] ? <small>{amount(selection[id])}</small> : null}
                  </button>)}
                </div></div>
              </details>

              <div className="mr-board-actions">
                <button type="button" onClick={undo} disabled={!undoStack.length || busy || wheelAnimating}><Undo2 size={15} />Back</button>
                <button type="button" onClick={clear} disabled={!Object.keys(selection).length || busy || wheelAnimating}><Trash2 size={15} />Clear</button>
                <button type="button" className="mr-rebet" onClick={rebet} disabled={!Object.keys(lastLayout).length || busy || wheelAnimating}><RotateCcw size={15} />Rebet</button>
              </div>

              <p className="mr-board-note"><CheckCircle2 size={15} /> Winning stakes stay on the board. Rebet restores your saved layout.</p>
              {commitment?.status === 'COMMITTED' && <div className="mr-seal" title={commitment.commitment}>
                <ShieldCheck size={13} /><span>Server commitment</span><code>{commitment.commitment?.slice(0, 18)}…</code>
              </div>}
            </section>
          </div>

          <section className="mr-controls" aria-label="Spin controls">
            <div className="mr-chip-row" role="group" aria-label="Select chip value">
              <span className="mr-chip-label">CHIPS</span>
              {(config?.chips_rupees || [1, 10, 50, 100, 500, 1000, 10000]).map((chip, index) =>
                <button type="button" key={chip} className={`mr-chip mr-chip-${index} ${selectedChip === chip ? 'is-selected' : ''}`}
                  onClick={() => setSelectedChip(chip)} aria-pressed={selectedChip === chip} aria-label={`Select ${amount(chip)} chip`}>
                  <span>{chip >= 1000 ? `${chip / 1000},000` : chip}</span>
                </button>)}
            </div>
            <button className="mr-spin-button" type="button" onClick={() => void finishSpin()}
              disabled={!wageringEnabled || busy || wheelAnimating || commitmentLoading || !commitment || !!recoveryRoundId || roundPending || roundNeedsReview || total < 100 || total > MAX_TOTAL_MINOR}
              aria-label="Spin Mini Roulette">
              <RotateCcw size={27} strokeWidth={2.8} /><span>{busy ? 'WAIT' : commitmentLoading ? 'PREPARE' : 'SPIN'}</span>
            </button>
            <div className="mr-stake-summary"><span>Total stake</span><strong>{money(total)}</strong><span className="mr-stake-limit">Min ₹1 · Max ₹10,000</span></div>
          </section>

          <section className="mr-bottom-grid">
            <div className="mr-paytable">
              <div className="mr-section-heading"><h2>Paytable</h2><span>Gross return · includes stake</span></div>
              <div className="mr-paytable-grid">
                {[
                  ['Straight number', multiplier(config, 'straight:1')], ['Split', multiplier(config, splits[0] || '')],
                  ['Corner', multiplier(config, corners[0] || '')], ['Red / black · odd / even · range', multiplier(config, 'red')],
                ].map(([label, value]) => <div key={label}><span>{label}</span><b>{value}</b></div>)}
              </div>
              <p className="mr-fair-note"><ShieldCheck size={14} /> Every result is drawn and verified by the private RNG service.</p>
            </div>

            <div className="mr-history">
              <div className="mr-section-heading"><h2>Recent results</h2><span><Clock3 size={13} /> 20 rounds</span></div>
              <div className="mr-history-list">
                {(snapshot?.history || []).slice(0, 20).map((round) => <button key={round.roundId} type="button"
                  className={`mr-history-pill ${round.colour === 'red' ? 'is-red' : 'is-black'}`}
                  onClick={() => { setLastRound(round); setShowProof(false); setShowResultToast(false); }} title={`Round ${round.roundId.slice(0, 8)} · ${round.status}`}>
                  {round.winningNumber ?? '–'}
                </button>)}
                {!snapshot?.history.length && <p className="mr-empty-history">Your settled results will appear here.</p>}
              </div>
              {lastRound?.status === 'SETTLED' && lastRound.proof && <button type="button" className="mr-proof-toggle" onClick={() => setShowProof((open) => !open)}>
                <CircleHelp size={14} /> {showProof ? 'Hide fairness receipt' : 'View fairness receipt'}
              </button>}
              {showProof && lastRound?.proof && <pre className="mr-proof">{JSON.stringify(lastRound.proof, null, 2)}</pre>}
            </div>
          </section>

          {showResultToast && lastRound?.status === 'SETTLED' && <div className="mr-round-toast" role="status">
            <span className="mr-round-toast__number">{lastRound.winningNumber}</span>
            <span><b>{lastRound.colour?.toUpperCase()} · {money(lastRound.grossPayoutMinor || 0)} returned</b><small>Net {money(Math.abs(lastRound.netResultMinor || 0))} {Number(lastRound.netResultMinor || 0) >= 0 ? 'won' : 'lost'}</small></span>
            {lastRound.proof && <ShieldCheck size={18} />}
          </div>}
        </section>
      </div>
    </div>
  );
};
