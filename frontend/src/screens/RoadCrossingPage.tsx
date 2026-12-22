'use client';

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeft, ArrowRight, CheckCircle2, ChevronDown, CircleHelp, Clock3, Flag, History, LoaderCircle, LockKeyhole,
  Play, RefreshCw, ShieldCheck, Star, Trophy, Volume2, VolumeX, Wallet, X, Zap,
} from 'lucide-react';
import { RoadScene } from '../components/games/roadCrossing/RoadScene';
import Link from 'next/link';
import { useAuth } from '../context/AuthContext';
import { roadCrossingService } from '../services/roadCrossingService';
import type { RoadHistory, RoadMode, RoadSnapshot } from '../services/roadCrossingService';
import { initialRoadMode, useRoadCrossing } from './useRoadCrossing';
import './RoadCrossingPage.css';

const emptyBoard: number[] = [];
const money = (minor: number | null | undefined) => `₹${((minor ?? 0) / 100).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const multiplier = (bps: number | null | undefined) => bps == null ? '—' : `${(bps / 10000).toFixed(2)}×`;
const terminal = (status?: RoadSnapshot['status']) => Boolean(status && ['LOST', 'FINISHED', 'CASHED_OUT', 'REFUNDED'].includes(status));

export const RoadCrossingPage: React.FC = () => {
  const { user, refreshAccount } = useAuth();
  return user ? <RoadSession key={user.userId} userId={user.userId} refreshAccount={refreshAccount} /> : null;
};

type SessionProps = { userId: number; refreshAccount: () => Promise<void> };

function RoadSession(props: SessionProps) {
  const [mode, setMode] = useState(() => initialRoadMode(props.userId));
  // Remount the controller so an old request cannot overwrite another mode's
  // wallet, draft stake, or score.
  return <RoadCrossingGame {...props} key={mode} mode={mode} setMode={setMode} />;
}

const RoadCrossingGame: React.FC<SessionProps & { mode: RoadMode; setMode: (mode: RoadMode) => void }> = ({ userId, refreshAccount, mode, setMode }) => {
  const { wallet: mainWallet, updateBalanceLocally } = useAuth();
  const syncMainWallet = (cash: number, bonus: number) => {
    if (!mainWallet || Math.round(mainWallet.cash * 100) !== Math.round(cash * 100)
      || Math.round(mainWallet.bonus * 100) !== Math.round(bonus * 100)
      || Math.round(mainWallet.balance * 100) !== Math.round((cash + bonus) * 100)) {
      updateBalanceLocally(cash, bonus);
    }
  };
  const { config, state, round, pending, busy, loading, synced, connected, error, syncError, setError,
    serverOffset, balance, walletTotal, effect, sync, start, act, retry } = useRoadCrossing(userId, refreshAccount, mode, syncMainWallet);
  const totalBalance = mainWallet ? Math.round(mainWallet.balance * 100) : walletTotal;
  // The main wallet total already includes bonus. Cash is only a fallback for older snapshots.
  const stakeBalance = totalBalance ?? balance;
  const [stakeDraft, setStakeInput] = useState<string | null>(null);
  const [selectedDifficulty, setDifficulty] = useState('');
  const [drawer, setDrawer] = useState<'help' | 'history' | null>(null);
  const [history, setHistory] = useState<RoadHistory | null>(null);
  const [drawerLoading, setDrawerLoading] = useState(false);
  const [drawerError, setDrawerError] = useState('');
  const dialogRef = useRef<HTMLElement>(null);
  const drawerFocus = useRef<HTMLElement | null>(null);
  const [wins, setWins] = useState<Array<{ id: string; username: string; amount: number; settledAt: string }>>([]);
  const [muted, setMuted] = useState(() => localStorage.getItem('sat.road.sound') === 'off');
  const audio = useRef<AudioContext | null>(null);
  const music = useRef<HTMLAudioElement | null>(null);
  const musicRound = useRef<string | null>(null);
  const [now, setNow] = useState(Date.now);
  const freePlay = mode === 'FREE_PLAY';
  const showPaid = mode === 'PAY';
  const active = round?.status === 'ACTIVE';
  const activeRoundId = active ? round.roundId : null;
  const final = terminal(round?.status);
  const modeLocked = busy || !!pending || active || round?.status === 'REVIEW_REQUIRED' || round?.status === 'COMMITTED';
  const options = config?.rulesets?.length ? config.rulesets : config?.ruleset ? [config.ruleset] : [];
  const terms = options.find(item => active ? item.id === round.rulesetId : item.difficulty === selectedDifficulty) ?? config?.ruleset;
  const difficulty = terms?.difficulty ?? '';
  const minimum = terms?.minimum_stake_minor ?? 0;
  const stakeInput = stakeDraft ?? (terms && showPaid ? String(minimum / 100) : '');
  const schedule = freePlay ? (round?.laneScores ?? terms?.lane_scores ?? emptyBoard)
    : round?.multipliersBps?.length && (active || final || round.status === 'REVIEW_REQUIRED')
      ? round.multipliersBps : terms?.multipliers_bps ?? emptyBoard;
  const scheduleKey = schedule.join(',');
  const multipliers = useMemo(() => scheduleKey ? scheduleKey.split(',').map(Number) : emptyBoard, [scheduleKey]);
  const laneLabels = useMemo(() => multipliers.map((value, index) =>
    freePlay ? `Lane ${index + 1}` : multiplier(value)), [multipliers, freePlay]);
  const quickStakes = terms?.quick_stakes_minor ?? [];
  const stake = /^\d+(?:\.\d{0,2})?$/.test(stakeInput) ? Math.round(Number(stakeInput) * 100) : NaN;
  const setStake = (minor: number) => setStakeInput(String(minor / 100));
  const increment = terms?.stake_increment_minor ?? 1;
  const maximum = Math.max(0, Math.floor(Math.min(terms?.maximum_stake_minor ?? 0, stakeBalance ?? 0) / increment) * increment);
  const currentOffer = round?.cashoutMinor ?? 0;
  const secondsLeft = round?.expiresAt ? Math.max(0, Math.ceil((Date.parse(round.expiresAt) - (now + serverOffset)) / 1000)) : null;
  const available = freePlay ? config?.freePlayEnabled === true && state?.freePlayEnabled === true
    : config?.wageringEnabled === true && state?.wageringEnabled === true && terms?.approvalStatus === 'ACTIVE';
  const disableStakes = !available || !synced || busy || !!pending || !terms || stakeBalance == null || round?.status === 'REVIEW_REQUIRED';
  const insufficient = stakeBalance != null && (stakeBalance < minimum || stake > stakeBalance);
  const validStake = Number.isSafeInteger(stake) && stake >= minimum && stake <= maximum && stake % increment === 0;
  const canStart = available && synced && !busy && !pending && !active && round?.status !== 'REVIEW_REQUIRED' && !!terms && (freePlay || validStake);
  const canAct = synced && !busy && !pending && active && (secondsLeft ?? 0) > 0;

  useEffect(() => {
    if (!busy && !pending && state?.activeMode && state.activeMode !== mode) setMode(state.activeMode);
  }, [busy, pending, state?.activeMode, mode, setMode]);

  useEffect(() => {
    if (!showPaid || !available) return;
    let alive = true;
    const load = () => {
      if (document.visibilityState !== 'visible') return;
      void roadCrossingService.liveWins().then(data => { if (alive) setWins(data.wins); }).catch(() => undefined);
    };
    load();
    const timer = window.setInterval(load, 15000);
    return () => { alive = false; window.clearInterval(timer); };
  }, [round?.settledAt, showPaid, available]);

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    if (!drawer) return;
    drawerFocus.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    dialogRef.current?.querySelector('button')?.focus();
    const keydown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setDrawer(null);
      if (event.key !== 'Tab') return;
      const buttons = Array.from(dialogRef.current?.querySelectorAll<HTMLElement>('button:not(:disabled),a[href]') ?? []);
      const first = buttons[0], last = buttons.at(-1);
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
    };
    document.addEventListener('keydown', keydown);
    return () => { document.removeEventListener('keydown', keydown); drawerFocus.current?.focus(); };
  }, [drawer]);

  const syncMusic = useCallback((soundEnabled = !muted) => {
    const track = music.current;
    if (!track) return;
    if (!activeRoundId || !soundEnabled || drawer || document.visibilityState !== 'visible' || !document.hasFocus()) {
      track.pause();
      return;
    }
    if (track.paused) void track.play().catch(() => undefined);
  }, [activeRoundId, muted, drawer]);

  useEffect(() => {
    const track = music.current;
    if (!track) return;
    track.volume = 0.25;
    if (musicRound.current !== activeRoundId) {
      track.pause();
      track.currentTime = 0;
      musicRound.current = activeRoundId;
    }
    const resumeIfPlaying = () => syncMusic();
    const pauseMusic = () => track.pause();
    resumeIfPlaying();
    document.addEventListener('visibilitychange', resumeIfPlaying);
    window.addEventListener('focus', resumeIfPlaying);
    window.addEventListener('blur', pauseMusic);
    window.addEventListener('pagehide', pauseMusic);
    window.addEventListener('pageshow', resumeIfPlaying);
    return () => {
      document.removeEventListener('visibilitychange', resumeIfPlaying);
      window.removeEventListener('focus', resumeIfPlaying);
      window.removeEventListener('blur', pauseMusic);
      window.removeEventListener('pagehide', pauseMusic);
      window.removeEventListener('pageshow', resumeIfPlaying);
      pauseMusic();
    };
  }, [activeRoundId, syncMusic]);

  const unlockAudio = () => {
    // A user gesture can retry playback if the browser blocked autoplay.
    syncMusic();
    if (!muted && window.AudioContext) {
      audio.current ??= new AudioContext();
      void audio.current.resume().catch(() => undefined);
    }
  };

  const toggleSound = () => {
    const next = !muted;
    setMuted(next);
    localStorage.setItem('sat.road.sound', next ? 'off' : 'on');
    syncMusic(!next);
    if (next) void audio.current?.suspend();
    if (!next && window.AudioContext) {
      audio.current ??= new AudioContext();
      void audio.current.resume();
    }
  };
  useEffect(() => () => { void audio.current?.close(); audio.current = null; }, []);
  useEffect(() => {
    if (muted || !effect || !audio.current || document.visibilityState !== 'visible') return;
    const context = audio.current;
    const tones = effect.outcome === 'safe' ? [480, 660] : effect.outcome === 'loss' ? [190] : [580, 740, 880];
    tones.forEach((frequency, index) => {
      const oscillator = context.createOscillator();
      const gain = context.createGain();
      const time = context.currentTime + index * .09;
      oscillator.frequency.value = frequency;
      gain.gain.setValueAtTime(.0001, time);
      gain.gain.exponentialRampToValueAtTime(.055, time + .025);
      gain.gain.exponentialRampToValueAtTime(.0001, time + .12);
      oscillator.connect(gain); gain.connect(context.destination);
      oscillator.start(time); oscillator.stop(time + .13);
      oscillator.onended = () => { oscillator.disconnect(); gain.disconnect(); };
    });
  }, [effect, muted]);

  const loadHistory = async (cursor?: string) => {
    setDrawerLoading(true); setDrawerError('');
    try {
      const result = await roadCrossingService.history(mode, cursor);
      setHistory(previous => cursor && previous ? { ...result, items: [...previous.items, ...result.items.filter(item => !previous.items.some(old => old.roundId === item.roundId))] } : result);
    } catch (reason) { setDrawerError(reason instanceof Error ? reason.message : 'History could not load.'); }
    finally { setDrawerLoading(false); }
  };
  const openHistory = () => { setDrawer('history'); setHistory(null); setDrawerLoading(true); setDrawerError(''); };
  useEffect(() => {
    if (drawer !== 'history') return;
    let cancelled = false;
    void roadCrossingService.history(mode)
      .then(result => { if (!cancelled) { setHistory(result); setDrawerError(''); } })
      .catch(reason => { if (!cancelled) setDrawerError(reason instanceof Error ? reason.message : 'History could not load.'); })
      .finally(() => { if (!cancelled) setDrawerLoading(false); });
    return () => { cancelled = true; };
  }, [drawer, mode, round?.settledAt]);

  const statusText = useMemo(() => {
    if (!round) return available ? 'Ready to cross' : freePlay ? 'Free play unavailable' : 'Game unavailable';
    if (round.status === 'ACTIVE') return `Lane ${round.lastSafeLane} · Round active`;
    if (round.status === 'COMMITTED') return 'Ready to start';
    if (round.status === 'REVIEW_REQUIRED') return 'Round under review';
    if (round.status === 'LOST') return 'Crossing ended';
    if (round.status === 'FINISHED') return freePlay && round.reason !== 'FINISH' ? 'Score saved' : 'Finish reached';
    if (round.status === 'CASHED_OUT') return round.reason === 'TIMEOUT' ? 'Automatically collected' : 'Collected';
    if (round.status === 'REFUNDED') return 'Stake returned';
    return 'Round complete';
  }, [available, round, freePlay]);

  const doRefresh = () => { setError(''); void sync(true).catch(() => undefined); };

  return <div className="road-page" onPointerDown={unlockAudio} onKeyDown={unlockAudio}>
    <audio ref={music} src="/sounds/road_crose.mp3" loop preload="auto" hidden aria-hidden="true" />
    <div className="road-frame">
      <header className="road-topbar">
        <Link className="road-icon-button" href="/games" aria-label="Back to games"><ArrowLeft size={20} /></Link>
        <Link className="road-brand" href="/games">
          <svg viewBox="0 0 48 48" width="42" height="42" fill="none" aria-hidden="true">
            <rect x="24" y="1" width="32.5" height="32.5" rx="5" transform="rotate(45 24 1)" fill="#ffca36" stroke="#ffe994" strokeWidth="2"/>
            <path d="M12 19l6 3c2-3 6-1 7-6q-2-5 2-3 2-4 3 1 5-1 2 3l4 3-4 1q0 8-7 9l3 4h-4l-2-4-3 4h-4l4-5q-6-2-7-10" fill="#172034"/>
            <circle cx="29" cy="18" r="1" fill="#ffca36" />
          </svg>
          <span>Road <b>Crossing</b></span>
        </Link>
        <div className="road-modes" role="group" aria-label="Play mode">
          <button type="button" data-mode="FREE_PLAY" aria-pressed={freePlay} disabled={modeLocked}
            onClick={() => setMode('FREE_PLAY')}>FREE PLAY</button>
          <button type="button" data-mode="PAY" aria-pressed={showPaid} disabled={modeLocked}
            onClick={() => setMode('PAY')}>Pay Mode</button>
        </div>
        {showPaid && <div className="road-header-tools">
          <span className="road-balance" title={balance == null ? 'Main wallet balance' : `Main wallet balance · ${money(balance)} cash available for stakes`} aria-label="Main wallet balance"><Wallet size={16} />{totalBalance == null ? '—' : money(totalBalance)}</span>
          {available && <Link href="/deposit" className="road-deposit">Deposit</Link>}
        </div>}
        <div className="road-tools">
          <button type="button" className="road-icon-button" onClick={doRefresh} aria-label="Refresh round state" title="Refresh"><RefreshCw size={17} /></button>
          <button type="button" className="road-icon-button" onClick={openHistory} aria-label="Open round history" title="History"><History size={19} /></button>
          <button type="button" className="road-icon-button" onClick={toggleSound} aria-label={muted ? 'Enable game sounds' : 'Mute game sounds'} title={muted ? 'Enable sounds' : 'Mute sounds'}>{muted ? <VolumeX size={19} /> : <Volume2 size={19} />}</button>
          <button type="button" className="road-icon-button" onClick={() => setDrawer('help')} aria-label="Game help" title="How to play"><CircleHelp size={19} /></button>
        </div>
      </header>

      {showPaid && available && <div className="road-social"><strong>Live wins</strong>{wins.length ? <span>{wins[0].username} <b>+{money(Math.round(wins[0].amount * 100))}</b></span> : <span>Recent settled results</span>}</div>}
      <div className="road-main">
        <section className="road-stage" aria-label="Road Crossing game board">
          <RoadScene labels={laneLabels} round={round} animate={!!effect && effect.roundId === round?.roundId && effect.version === round?.version} />
          {loading && <div className="road-stage-loading" role="status"><LoaderCircle className="road-spinner" />Loading game state…</div>}
        </section>

        <section className="road-controls" aria-label="Game controls">
          <div className="road-progress">
            <div className="road-stage-caption" role="status">
              <span className={`road-live-dot ${!synced || !available ? '' : round?.status === 'LOST' ? 'is-lost' : 'is-ready'}`} />
              {loading ? 'Loading' : !synced ? 'Syncing' : statusText}
            </div>
            <div className="road-track" aria-hidden="true">
              {multipliers.map((_, i) => <span key={i} className={i < (round?.lastSafeLane ?? 0) ? 'is-cleared' : ''} />)}
            </div>
            <span className="road-distance"><Flag size={15} />{round?.lastSafeLane ?? 0} / {multipliers.length}</span>
            {active && <div className={`road-countdown ${(secondsLeft ?? 0) <= 15 ? 'is-urgent' : ''}`}><Clock3 size={15} />{secondsLeft ?? 0}s</div>}
          </div>
          {error && <div className="road-alert" role="alert">{error}<button type="button" onClick={() => setError('')}>Dismiss</button></div>}
          {!synced && !loading && !busy && <div className="road-alert" role="status">{syncError || 'Waiting for server confirmation.'}<button type="button" onClick={doRefresh}>Retry sync</button></div>}
          {pending && !busy && <div className="road-alert" role="status">Previous action awaiting confirmation.<button type="button" onClick={retry}>Check / retry</button></div>}
          {!available && !loading && synced && <div className="road-paused" role="status"><LockKeyhole size={18} /><div><b>{freePlay ? "Free play unavailable" : "Pay Mode locked"}</b><small>{state?.availabilityReason || config?.availabilityReason || "Refresh the game to check availability."}</small></div></div>}
          {round?.status === 'COMMITTED' && !busy && !pending && <p className="road-fairness-note">Round reserved for {secondsLeft ?? 0}s. Switch modes after it expires or finishes.</p>}

          <div className={`road-console ${freePlay ? 'is-arcade' : active ? 'is-paid' : 'is-paid is-entry'}`}>
            {freePlay ? <div className="road-arcade-summary">
              <div>
                <Star size={30} strokeWidth={2.5} aria-hidden="true" />
                <div><small>Score</small><strong key={round?.score ?? 0}>{round?.score ?? 0}</strong></div>
              </div>
              <div>
                <Trophy size={30} strokeWidth={2.5} aria-hidden="true" />
                <div><small>Best score</small><strong>{Math.max(state?.bestScore ?? 0, round?.score ?? 0)}</strong></div>
              </div>
            </div> : showPaid && (active ? <div className="road-active-summary">
              <div><small>Held stake</small><strong>{money(round?.stakeMinor)}</strong></div>
              <div><small>Last safe lane</small><strong>{round?.lastSafeLane} / {multipliers.length}</strong></div>
              <div><small>Next multiplier</small><strong>{multiplier(round?.nextMultiplierBps)}</strong></div>
              <div><small>Gross cash out</small><strong>{money(currentOffer)}</strong></div>
            </div> : <div className="road-stakes">
              <div className="road-stake-line">
                <button type="button" onClick={() => setStake(minimum)} disabled={disableStakes}>MIN</button>
                <label className="sr-only" htmlFor="road-stake">Stake in rupees</label>
                <input id="road-stake" inputMode="decimal" type="number" min={minimum / 100} max={maximum / 100}
                  step={increment / 100} value={stakeInput} disabled={disableStakes} aria-invalid={available && !validStake}
                  aria-describedby={available && !validStake ? 'road-stake-hint' : undefined}
                  onChange={(event) => setStakeInput(event.target.value)} />
                <button type="button" onClick={() => setStake(maximum)} disabled={disableStakes || maximum < minimum}>MAX</button>
              </div>
              <div className="road-quick-stakes">
                {quickStakes.map((value) => <button type="button" key={value} className={stake === value ? 'is-selected' : ''}
                  disabled={disableStakes} aria-label={`Stake ${money(value)}`} onClick={() => setStake(value)}>
                  {value / 100}<span aria-hidden="true">₹</span></button>)}
              </div>
              <label className="road-difficulty"><span className="sr-only">Difficulty</span>
                <select value={difficulty} disabled={disableStakes} onChange={event => {
                  setDifficulty(event.target.value);
                  setStakeInput(null);
                }}>
                  {options.map(rule => <option key={rule.id} value={rule.difficulty}>
                    {rule.difficulty.charAt(0).toUpperCase() + rule.difficulty.slice(1)}
                  </option>)}
                </select>
                <ChevronDown size={21} strokeWidth={3} aria-hidden="true" />
              </label>
            </div>)}

            {active ? <div className="road-action-row">
              {freePlay ? <button type="button" className="road-secondary-action" disabled={!canAct || !round.availableActions.includes('STOP')} onClick={() => act('stop')}>Finish run</button> : round?.lastSafeLane === 0 ? <button type="button" className="road-secondary-action" disabled={!canAct || !round.availableActions.includes('RETURN')} onClick={() => act('return')}>Return {money(round.stakeMinor)}</button> :
                <button type="button" className="road-cashout" disabled={!canAct || !round.availableActions.includes('CASH_OUT')} onClick={() => act('cashout')}>Cash out {money(currentOffer)}</button>}
              <button type="button" className="road-play" disabled={!canAct || !available || !round.availableActions.includes('ADVANCE')} onClick={() => act('advance')}>
                {busy ? 'Checking…' : `Cross lane ${round.lastSafeLane + 1}`}
                {busy ? <LoaderCircle className="road-spinner" size={20} /> : <ArrowRight strokeWidth={3} size={22} />}
              </button>
            </div> : <button type="button" className="road-play road-start" disabled={!canStart} onClick={() => start(freePlay ? 0 : stake, difficulty)}>
              {busy || loading ? <LoaderCircle className="road-spinner" size={22} /> : freePlay && <Play fill="currentColor" size={21} />}
              {loading ? 'Loading…' : busy ? 'Starting…' : !synced ? 'Syncing…' : showPaid ? 'Play' : available ? 'Start free run' : 'Unavailable'}
            </button>}
          </div>

          {showPaid && available && !active && balance != null && totalBalance != null && totalBalance !== balance && <p className="road-fairness-note">Cash available for stakes {money(balance)}</p>}
          {showPaid && available && !active && terms && !validStake && <p className="road-stake-error" id="road-stake-hint" role="status">{insufficient ? 'Insufficient main wallet cash for this stake.' : `Enter ${money(minimum)}–${money(maximum)} in ${money(increment)} increments.`}</p>}
          {round?.status === 'REVIEW_REQUIRED' && <div className="road-review-note">This round is preserved for review.</div>}
          {final && <div className={`road-result ${round?.status === 'LOST' ? 'is-loss' : 'is-win'}`}>
            {round?.status === 'LOST' ? <Zap size={19} /> : <CheckCircle2 size={19} />}<div><b>{statusText}</b><small>{freePlay ? `Final score: ${round?.score ?? 0} · ${multipliers.length} lanes` : <>Stake {money(round?.stakeMinor)} · Gross {money(round?.grossPaidMinor)} · Refund {money(round?.refundMinor)} · Net {money(round?.netMinor)}</>}</small></div>
          </div>}
        </section>
      </div>
      <div className="road-footer">
        <span className="road-connection"><span className={`road-live-dot ${connected ? 'is-ready' : ''}`} />{connected ? 'Live connection' : 'HTTP sync'}</span>
        <p className="road-fairness-note"><ShieldCheck size={14} /> {freePlay ? "Free arcade play. Scores have no monetary value." : "Traffic is decorative. Each lane is decided by the server."}</p>
        <span className="road-save-info">{freePlay ? 'Scores saved to your account' : terms?.target_rtp_bps ? `Target RTP ${(terms.target_rtp_bps / 100).toFixed(2)}%` : 'Check the rules before playing'}</span>
      </div>
    </div>

    {drawer && <div className="road-overlay" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setDrawer(null); }}>
      <section ref={dialogRef} className="road-dialog" role="dialog" aria-modal="true" aria-labelledby="road-dialog-title">
        <div className="road-dialog-head"><h2 id="road-dialog-title">{drawer === 'help' ? 'How Road Crossing works' : 'Round history'}</h2>
          <button type="button" onClick={() => setDrawer(null)} aria-label="Close"><X size={20} /></button></div>
        {drawer === 'help' && <div className="road-help-copy">{freePlay ? <>
          <p>Start a free run and cross one lane at a time. Each safe crossing adds one point to your score. A collision ends the run, and reaching the far curb completes it.</p>
          <p>Finish a run at any time to save your score. If you leave the game, your run resumes until its timeout. The server saves your completed score in history.</p>
          <p>Traffic is decorative. Lane outcomes are determined by the server. The game is free, and scores cannot be exchanged for cash or prizes.</p>
          </> : showPaid && <>
          <p>Choose a stake and select Play. The server reserves the stake from your Main Wallet before the round begins.</p>
          <p>Cross one lane at a time. On a safe crossing, choose whether to collect the displayed gross return or risk another lane. A collision ends the round and loses the held stake. Reaching the finish collects the final displayed return.</p>
          <p>Lane labels show the gross return including the original stake. Amounts are rounded down to one paise. The traffic animation does not change the outcome.</p>
          <p>At lane zero, you can return the unplayed stake. After a safe crossing, cash out or continue. An idle round is automatically returned before the first crossing, or cashed out at the last safe offer.</p>
          <p>Only a separately approved ruleset and server launch flag can enable paid play. Read the current limits and return target before wagering.</p>
          {terms && <dl><div><dt>Stake range</dt><dd>{money(terms.minimum_stake_minor)} – {money(terms.maximum_stake_minor)}</dd></div>
            <div><dt>Ruleset</dt><dd>{terms.id} · {terms.approvalStatus}</dd></div><div><dt>Target RTP</dt><dd>{((terms.target_rtp_bps || 0) / 100).toFixed(2)}%</dd></div></dl>}
          {terms && <details><summary>Lane multipliers and conditional chances</summary><ul className="road-odds-list">
            {terms.multipliers_bps.map((value, index) => <li key={index}><span>Lane {index + 1}</span><b>{multiplier(value)}</b><span>{(terms.conditional_survival[index].probability_bps / 100).toFixed(2)}% safe</span></li>)}
          </ul></details>}
          <Link href="/responsible-gambling">Responsible play and account limits</Link>
          </>}
        </div>}
        {drawerLoading && <p role="status" className="road-empty-history">Loading…</p>}
        {drawerError && <p role="alert" className="road-alert">{drawerError}</p>}
        {drawer === 'history' && <div className="road-history-list">
          {history?.items.map(item => <div key={item.roundId} className="road-history-item">
            <div><b>{item.status === 'CASHED_OUT' ? 'Collected' : item.status === 'FINISHED' ? (item.mode === 'FREE_PLAY' && item.reason !== 'FINISH' ? 'Score saved' : 'Finish') : item.status === 'LOST' ? 'Collision' : item.status === 'REFUNDED' ? 'Returned' : item.status}</b>
              <small>{item.difficulty} · lane {item.lastSafeLane} · {item.settledAt ? new Date(item.settledAt).toLocaleString() : 'Pending'}</small>
              {item.mode !== 'FREE_PLAY' && <small>Stake {money(item.stakeMinor)} · Gross {money(item.grossPaidMinor)} · Refund {money(item.refundMinor)}</small>}</div>
            <strong>{item.mode === 'FREE_PLAY' ? `${item.score ?? 0} pts` : item.netMinor == null ? '—' : `${item.netMinor > 0 ? '+' : ''}${money(item.netMinor)}`}</strong>
          </div>)}
          {history && !history.items.length && <p className="road-empty-history">No rounds yet.</p>}
          {history?.hasMore && history.nextCursor && <button type="button" disabled={drawerLoading} onClick={() => void loadHistory(history.nextCursor!)}>Load more</button>}
          {drawerError && <button type="button" onClick={() => void loadHistory()}>Retry history</button>}
        </div>}
      </section>
    </div>}
  </div>;
};
