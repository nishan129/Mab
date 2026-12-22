'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { ArrowLeft, CheckCircle2, CircleHelp, Clock3, RotateCcw, ShieldCheck, Trash2, Undo2 } from 'lucide-react';
import { useRouter } from 'next/navigation';
import { useAuth } from '../context/AuthContext';
import { useMiniRoulette } from './useMiniRoulette';
import type { MiniRouletteConfig, MiniRouletteRound } from '../types/miniRoulette';
import { RouletteWheel } from '../components/games/RouletteWheel';
import './MiniRoulettePage.css';

const RED = [1, 3, 5, 8, 10, 12];
const money = (value: number) => `₹${(value / 100).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const amount = (rupees: number) => `₹${rupees.toLocaleString('en-IN')}`;
const multiplier = (config: MiniRouletteConfig | null, positionId: string) => {
  const value = config?.positions[positionId]?.multiplier_milli;
  return value == null ? '—' : `${(value / 1000).toLocaleString('en-IN', { maximumFractionDigits: 3 })}×`;
};
const totalMinor = (layout: Record<string, number>) => Object.values(layout).reduce((total, rupees) => total + rupees * 100, 0);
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

type Layout = Record<string, number>;
type Board = { selection: Layout; undo: Layout[]; error?: string };

function roundLayout(round?: MiniRouletteRound, winnersOnly = false): Layout {
  return Object.fromEntries((round?.bets ?? []).filter((bet) => !winnersOnly || bet.won)
    .map((bet) => [bet.positionId, bet.stakeMinor / 100]));
}

export const MiniRoulettePage: React.FC = () => {
  const { user } = useAuth();
  return <RouletteTable key={user?.userId} />;
};

const RouletteTable: React.FC = () => {
  const router = useRouter();
  const { config, phase, history, cashMinor, syncError, notice, setNotice, refreshing, secondsRemaining,
    refresh, submit, finish } = useMiniRoulette();
  const [board, setBoard] = useState<Board>({ selection: {}, undo: [] });
  const [chip, setChip] = useState(1);
  const [selectedHistoryId, setSelectedHistoryId] = useState<string | null>(null);
  const [showProof, setShowProof] = useState(false);
  const [toast, setToast] = useState<MiniRouletteRound | null>(null);
  const [cleared, setCleared] = useState<Layout | null>(null);

  const commitment = phase.kind === 'ready' ? phase.round : null;
  const review = phase.kind === 'review';
  const pending = phase.kind === 'pending' || phase.kind === 'checking';
  const landing = phase.kind === 'landing';
  const busy = pending || landing || phase.kind === 'submitting';
  const locked = busy || review || !config;
  const preparing = phase.kind === 'loading' || phase.kind === 'preparing';
  const wageringEnabled = config?.wagering_enabled && phase.kind === 'ready' && secondsRemaining > 0 && !syncError;
  const countdown = `${Math.floor(secondsRemaining / 60)}:${String(secondsRemaining % 60).padStart(2, '0')}`;
  const selectedChip = config?.chips_rupees.includes(chip) ? chip : config?.chips_rupees[0] ?? 1;
  const redNumbers = config?.red_numbers ?? RED;
  const selection = phase.kind === 'pending' || phase.kind === 'review' || landing
    ? roundLayout(phase.round) : board.selection;
  const total = totalMinor(selection);
  const lastRound = history[0];
  const receipt = history.find((item) => item.roundId === selectedHistoryId) ?? lastRound;
  const lastLayout = lastRound?.bets?.length ? roundLayout(lastRound) : cleared ?? {};
  const splits = Object.keys(config?.positions ?? {}).filter((key) => key.startsWith('split:'));
  const corners = Object.keys(config?.positions ?? {}).filter((key) => key.startsWith('corner:'));
  const min = config?.min_bet_minor ?? 100;
  const max = config?.max_total_minor ?? 1_000_000;
  const overBalance = cashMinor != null && total > cashMinor && !busy && !review;
  const validLayout = total >= min && total <= max && Object.entries(selection).every(([id, stake]) =>
    config?.positions[id] && Number.isInteger(stake) && stake * 100 >= min);
  const canSpin = !!commitment && !!wageringEnabled && !locked && validLayout && cashMinor != null && !overBalance;
  const spinToken = phase.kind === 'submitting' || phase.kind === 'checking'
    ? phase.roundId : phase.kind === 'pending' || landing ? phase.round.roundId : null;
  const result = landing ? phase.round.winningNumber : busy || review ? null : lastRound?.winningNumber;
  const status = review ? 'Round under review' : landing ? 'Spinning…' : pending ? 'Verifying spin…'
    : phase.kind === 'submitting' ? 'Submitting spin…' : null;

  const onWheelFinished = useCallback((roundId: string) => {
    const landed = finish(roundId);
    if (!landed) return;
    setBoard({ selection: roundLayout(landed, true), undo: [] });
    setSelectedHistoryId(null);
    setShowProof(false);
    setToast(landed);
  }, [finish]);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 5200);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const edit = (change: (current: Layout) => Layout) => {
    if (locked) return;
    setNotice(null);
    setBoard((previous) => {
      const next = change(previous.selection);
      if (totalMinor(next) > max) return { ...previous, error: `The maximum total bet is ${amount(max / 100)} per spin.` };
      return { selection: next, undo: [...previous.undo.slice(-19), previous.selection] };
    });
  };

  const addChip = (id: string) => {
    if (!config?.positions[id]) return;
    edit((layout) => ({ ...layout, [id]: (layout[id] ?? 0) + selectedChip }));
  };
  const undo = () => {
    if (locked) return;
    setNotice(null);
    setBoard((previous) => previous.undo.length
      ? { selection: previous.undo.at(-1)!, undo: previous.undo.slice(0, -1) } : previous);
  };
  const clear = () => {
    if (locked || !total) return;
    setCleared(selection);
    edit(() => ({}));
  };
  const rebet = () => edit(() => lastLayout);

  const finishSpin = () => {
    if (!canSpin) return;
    setSelectedHistoryId(null);
    setShowProof(false);
    setToast(null);
    setBoard((previous) => ({ ...previous, error: undefined }));
    void submit(Object.entries(selection).map(([position_id, stake]) => ({ position_id, stake_minor: stake * 100 })));
  };

  const error = syncError || (review ? 'This round is under review. Your stake remains reserved.' : notice || board.error);
  const needsRefresh = !!syncError || review;

  return (
    <div className="mr-page">
      <div className="mr-frame">
        <header className="mr-topbar">
          <button className="mr-back-link" type="button" onClick={() => router.push('/games')} aria-label="Back to games">
            <ArrowLeft size={17} /><span>Back</span>
          </button>
          <div className="mr-brand"><span className="mr-brand__mark">12</span><span>MINI ROULETTE</span></div>
          <div className="mr-balance"><span>Main Wallet</span><b>{cashMinor == null ? '—' : money(cashMinor)}</b></div>
        </header>

        <section className="mr-main" aria-label="Mini Roulette game">
          <div className="mr-title-row">
            <div><p className="mr-eyebrow">12-number wheel</p><h1>Mini Roulette</h1></div>
            <div className="mr-title-tools">
              <details className="mr-how"
                onBlur={(event) => {
                  if (!event.currentTarget.contains(event.relatedTarget)) event.currentTarget.open = false;
                }}
                onKeyDown={(event) => { if (event.key === 'Escape') event.currentTarget.open = false; }}>
                <summary><CircleHelp size={14} />How to play?</summary>
                <div><b>Build a layout</b><span>Pick a chip and tap a number, color, even/odd, range, split, or corner.</span>
                  <b>Spin</b><span>Review your total and spin. Each round uses the verified Mini Roulette service.</span>
                  <b>Manage chips</b><span>Back undoes your last placement. Clear removes the layout; Rebet restores the last saved layout.</span>
                  <b>INR limits</b><span>Place at least ₹1 and no more than ₹10,000 in total per spin.</span>
                </div>
              </details>
              <div className={`mr-status ${wageringEnabled ? 'is-open' : 'is-paused'}`}>
                <i />{syncError ? 'UNAVAILABLE' : wageringEnabled ? 'WAGERING ON'
                  : preparing ? 'PREPARING' : 'WAGERING OFF'}
              </div>
            </div>
          </div>

          {error && <div className="mr-alert" role="alert"><span>{error}</span>
            <button type="button" disabled={needsRefresh && refreshing} onClick={() => {
              if (needsRefresh) void refresh();
              else { setNotice(null); setBoard((previous) => ({ ...previous, error: undefined })); }
            }} aria-label={needsRefresh ? 'Refresh game status' : 'Dismiss message'}>
              {needsRefresh ? refreshing ? 'Checking…' : 'Refresh' : '×'}
            </button>
          </div>}
          {phase.kind === 'paused' && !syncError && <div className="mr-notice" role="status">
            <ShieldCheck size={17} /><span>{config?.unavailable_reason || 'Roulette wagering is currently paused.'}</span>
            <button type="button" onClick={() => void refresh()} disabled={refreshing}>{refreshing ? 'Checking…' : 'Refresh'}</button>
          </div>}

          <div className="mr-game-layout">
            <section className="mr-wheel-panel" aria-label="Roulette wheel result">
              <RouletteWheel points={config?.wheel} redNumbers={redNumbers} spinToken={spinToken}
                result={result ?? null} onFinished={onWheelFinished} />
              <div className="mr-wheel-result" role="status">
                <span className="mr-wheel-result__logo"><span>12</span> MINI ROULETTE</span>
                {status ? <strong className="is-muted">{status}</strong> : lastRound?.status === 'SETTLED' && lastRound.winningNumber != null ? (
                  <strong className={lastRound.colour === 'red' ? 'is-red' : 'is-black'}>
                    {lastRound.winningNumber} {lastRound.colour?.toUpperCase()} <i>·</i> Return {money(lastRound.grossPayoutMinor || 0)}
                  </strong>
                ) : <strong className="is-muted">{lastRound?.status === 'REFUNDED' ? 'Spin refunded' : 'Place your bets'}</strong>}
              </div>
            </section>

            <section className="mr-board-panel" aria-label="Betting board">
              <div className="mr-board-heading">
                <div><span>Your bet</span><strong>{money(total)}</strong></div>
                <div><span>Max per spin</span><b>{amount(max / 100)}</b></div>
              </div>
              <div className="mr-board-help">{status ?? 'Choose a chip, then select numbers or a betting area'}</div>

              <div className="mr-number-grid" role="group" aria-label="Bet on a number">
                {POSITIONS.flatMap((row, rowIndex) => row.map((label) => {
                  const number = Number(label);
                  const id = `straight:${number}`;
                  return <button key={id} type="button" className={`mr-number-tile ${redNumbers.includes(number) ? 'is-red' : 'is-black'} ${selection[id] ? 'has-stake' : ''}`}
                    disabled={locked || !config?.positions[id]} onClick={() => addChip(id)}
                    aria-label={`Number ${number}, ${amount(selection[id] ?? 0)} staked. Add ${amount(selectedChip)}`}>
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
                  disabled={locked || !config?.positions[item.id]} onClick={() => addChip(item.id)}>
                  <span>{item.label}</span>{selection[item.id] ? <small>{amount(selection[item.id])}</small> : null}
                </button>)}
              </div>

              <details className="mr-combinations">
                <summary>Split &amp; corner bets <span>{splits.length} splits · {corners.length} corners</span></summary>
                <div className="mr-combination-group"><h3>Split bets</h3><div className="mr-combination-list">
                  {splits.map((id) => <button key={id} type="button" className={selection[id] ? 'has-stake' : ''} disabled={locked} onClick={() => addChip(id)}>
                    <span>{formatPosition(id)}</span>{selection[id] ? <small>{amount(selection[id])}</small> : null}
                  </button>)}
                </div></div>
                <div className="mr-combination-group"><h3>Corner bets</h3><div className="mr-combination-list">
                  {corners.map((id) => <button key={id} type="button" className={selection[id] ? 'has-stake' : ''} disabled={locked} onClick={() => addChip(id)}>
                    <span>{formatPosition(id)}</span>{selection[id] ? <small>{amount(selection[id])}</small> : null}
                  </button>)}
                </div></div>
              </details>

              <div className="mr-board-actions">
                <button type="button" onClick={undo} disabled={!board.undo.length || locked}><Undo2 size={15} />Back</button>
                <button type="button" onClick={clear} disabled={!total || locked}><Trash2 size={15} />Clear</button>
                <button type="button" className="mr-rebet" onClick={rebet} disabled={!Object.keys(lastLayout).length || locked}><RotateCcw size={15} />Rebet</button>
              </div>

              <p className="mr-board-note"><CheckCircle2 size={15} /> Winning stakes stay on the board. Rebet restores your saved layout.</p>
              <div className="mr-seal" title={commitment ? `Round ${commitment.roundId} · ${commitment.commitment}` : undefined}>
                <ShieldCheck size={13} />
                {commitment && wageringEnabled ? <>
                  <span title={commitment.roundId}>Round {commitment.roundId.slice(0, 8)}</span>
                  <code>{commitment.commitment?.slice(0, 18)}…</code>
                  <span aria-label="Time left to spin">{countdown}</span>
                </>
                  : <span>{status || (syncError ? 'Refresh game status' : preparing ? 'Preparing round…' : 'Wagering paused')}</span>}
              </div>
            </section>
          </div>

          <section className="mr-controls" aria-label="Spin controls">
            <div className="mr-chip-row" role="group" aria-label="Select chip value">
              <span className="mr-chip-label">CHIPS</span>
              {(config?.chips_rupees || [1, 10, 50, 100, 500, 1000, 10000]).map((chip, index) =>
                <button type="button" key={chip} className={`mr-chip mr-chip-${index} ${selectedChip === chip ? 'is-selected' : ''}`}
                  disabled={locked} onClick={() => setChip(chip)} aria-pressed={selectedChip === chip} aria-label={`Select ${amount(chip)} chip`}>
                  <span>{chip.toLocaleString('en-IN')}</span>
                </button>)}
            </div>
            <button className="mr-spin-button" type="button" onClick={finishSpin} disabled={!canSpin}
              aria-label="Spin Mini Roulette" aria-busy={busy || (preparing && refreshing)} aria-describedby="mr-stake-info">
              <RotateCcw size={27} strokeWidth={2.8} />
              <span>{busy ? 'WAIT' : review ? 'REVIEW' : syncError || phase.kind === 'paused' ? 'PAUSED' : preparing ? 'PREPARE' : 'SPIN'}</span>
            </button>
            <div className="mr-stake-summary" id="mr-stake-info" aria-live="polite">
              <span>Total stake</span><strong>{money(total)}</strong>
              {overBalance ? <span className="mr-insufficient">Insufficient cash</span>
                : <span className="mr-stake-limit">Min {amount(min / 100)} · Max {amount(max / 100)}</span>}
            </div>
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
              <p className="mr-fair-note"><ShieldCheck size={14} /> Every result is drawn server-side and returned with a verifiable fairness proof.</p>
            </div>

            <div className="mr-history">
              <div className="mr-section-heading"><h2>Recent results</h2><span><Clock3 size={13} /> 20 rounds</span></div>
              <div className="mr-history-list">
                {history.slice(0, 20).map((round) => <button key={round.roundId} type="button"
                  className={`mr-history-pill ${round.colour === 'red' ? 'is-red' : 'is-black'}`}
                  disabled={busy || review} aria-current={round === receipt ? 'true' : undefined}
                  onClick={() => { setSelectedHistoryId(round.roundId); setShowProof(false); setToast(null); }} title={`Round ${round.roundId.slice(0, 8)} · ${round.status}`}>
                  {round.winningNumber ?? '–'}
                </button>)}
                {!history.length && <p className="mr-empty-history">Your settled results will appear here.</p>}
              </div>
              {receipt && !busy && !review && <div className="mr-history-detail">
                <span>{receipt.status === 'REFUNDED' ? 'Refunded' : `${receipt.winningNumber} ${receipt.colour?.toUpperCase()}`}</span>
                <span>Stake {money(receipt.totalStakeMinor ?? 0)}</span>
                {receipt.status === 'SETTLED' && <span>Return {money(receipt.grossPayoutMinor ?? 0)}</span>}
                {receipt.proof && <button type="button" className="mr-proof-toggle" aria-expanded={showProof} onClick={() => setShowProof((open) => !open)}>
                  <CircleHelp size={14} /> {showProof ? 'Hide fairness receipt' : 'View fairness receipt'}
                </button>}
                {showProof && receipt.proof && <pre className="mr-proof">{JSON.stringify(receipt.proof, null, 2)}</pre>}
              </div>}
            </div>
          </section>

          {toast && !busy && !review && <div className="mr-round-toast" role="status">
            <span className={`mr-round-toast__number is-${toast.colour}`}>{toast.winningNumber}</span>
            <span><b>{toast.colour?.toUpperCase()} · {money(toast.grossPayoutMinor ?? 0)} returned</b>
              <small>Net {money(Math.abs(toast.netResultMinor ?? 0))} {toast.netResultMinor ? toast.netResultMinor > 0 ? 'won' : 'lost' : ''}</small></span>
            {toast.proof && <ShieldCheck size={18} />}
          </div>}
        </section>
      </div>
    </div>
  );
};
