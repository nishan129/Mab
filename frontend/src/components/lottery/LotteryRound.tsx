import React, { memo, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { List } from 'lucide-react';
import { GameItem } from '../../types';
import { LotteryHistoryItem, LotteryPeriod } from '../../services/lotteryService';
import { useCountdown } from './useLotteryRound';
import { DICE_PIPS, DIGITS, EMPTY_3, EMPTY_5, Family, ResultPayload, gameDurationLabel, pad2, shortGameName } from './lotteryTypes';

/* ───────────── game picker & round ───────────── */

interface GameTabsProps {
  family: Family;
  games: GameItem[];
  selectedId: string;
  loading: boolean;
  onSelect: (id: string) => void;
}

export const GameTabs = memo(function GameTabs({ family, games, selectedId, loading, onSelect }: GameTabsProps) {
  if (!games.length) {
    return (
      <section className="lt-card lt-games-empty" aria-label={`${family} game duration`}>
        {loading ? 'Loading games…' : `No ${family} games available.`}
      </section>
    );
  }
  return (
    <section className="lt-card lt-games no-scrollbar" aria-label={`${family} game duration`}>
      {games.map((game) => (
        <button
          key={game.gameId}
          type="button"
          onClick={() => onSelect(game.gameId)}
          aria-pressed={selectedId === game.gameId}
          className={`lt-game lt-pressable ${selectedId === game.gameId ? 'active' : ''}`}
        >
          <span className="lt-clock-icon" aria-hidden="true">◷</span>
          <strong>{family}</strong>
          <span>{family === 'WinGo' ? shortGameName(game.gameName) : gameDurationLabel(game.gameId, game.gameName)}</span>
        </button>
      ))}
    </section>
  );
});

// Opposite faces sum to seven. Inverting a face's rotation brings it to the front.
const dieFaces = [[0, 0], [0, 90], [90, 0], [-90, 0], [0, -90], [0, 180]] as const;
const digitStep = 360 / DIGITS.length;
const rotation = (x: number, y: number) => `rotateX(${x}deg) rotateY(${y}deg)`;
// Include each point of contact in the keyframes so the browser can run the throw on its own.
const motionSteps = Array.from({ length: 37 }, (_, i) => i / 36);

function tumble(t: number, direction: number) {
  const phase = (t * 2) % 1;
  const height = 4 * phase * (1 - phase);
  const sway = direction * Math.sin(t * 2 * Math.PI);
  return { lift: -22 * height, drift: 6 * sway, twist: 12 * sway };
}

const atRest = { lift: 0, drift: 0, twist: 0 };
const supportsSpin = typeof Element !== 'undefined' && typeof Element.prototype.animate === 'function';

const cubeFaces = dieFaces.map(([x, y], i) => (
  <div key={i} className="lt-face" style={{ transform: `${rotation(x, y)} translateZ(var(--half-die))` }}>
    {DICE_PIPS[i + 1].map(pip => (
      <i key={pip} style={{ gridRow: Math.floor(pip / 3) + 1, gridColumn: pip % 3 + 1 }} />
    ))}
  </div>
));

const reelFaces = DIGITS.map(digit => (
  <div key={digit} className="lt-reel-face" style={{ transform: rotation(-digit * digitStep, 0) }}>
    <span>{digit}</span>
  </div>
));

// Only the number of extra turns changes. The target is always the supplied face.
function landingAngle(start: number, target: number, travel: number) {
  return target + 360 * Math.round((start + travel - target) / 360);
}

interface SpinnerProps {
  kind: 'die' | 'reel';
  index: number;
  value: number | null;
  rolling: boolean;
}

const Spinner = memo(function Spinner({ kind, index, value, rolling }: SpinnerProps) {
  const die = kind === 'die';
  // A result arriving during the loop must not restart it or reset its phase.
  const target = rolling && supportsSpin ? null : value;
  const [faceX, faceY] = dieFaces[(target ?? 1) - 1] ?? dieFaces[0];
  const x = die ? -faceX : (target ?? 0) * digitStep;
  const y = die ? -faceY : 0;
  const element = useRef<HTMLDivElement>(null);
  const accent = useRef<HTMLSpanElement>(null);
  const pose = useRef({ x, y, ...atRest, rolling: false, empty: value === null });

  useLayoutEffect(() => {
    const node = element.current;
    const from = pose.current;
    pose.current = { x, y, ...atRest, rolling: false, empty: !node };
    if (!node?.animate || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return;
    if (!rolling && !from.rolling && (from.empty || (from.x === x && from.y === y))) return;

    const direction = index % 2 ? -1 : 1;
    const duration = die ? 1180 + index * 139 : 610 + index * 37;
    const stopTime = die ? 590 + index * 115 : 650 + index * 110;
    const turnX = die ? 720 : 360;
    const turnY = die ? direction * 360 : 0;
    const coast = from.rolling ? stopTime / duration : 0;
    // A cubic stop needs at least one third of its initial velocity times its duration
    // to avoid reversing. Choose a further turn when the next matching digit is too close.
    const endX = landingAngle(from.x, x, from.rolling ? 180 + turnX * coast / 3 : 0);
    const endY = landingAngle(from.y, y, turnY * coast / 2);
    const at = (t: number) => {
      if (rolling) {
        return { x: from.x + turnX * t, y: from.y + turnY * t, ...(die ? tumble(t, direction) : atRest) };
      }
      // Cubic Hermite interpolation starts at the spin velocity and ends at rest.
      const ease = t * t * (3 - 2 * t);
      const momentum = coast * t * (1 - t) ** 2;
      const rebound = die && from.rolling && t > .6 ? Math.sin((t - .6) * Math.PI / .4) : 0;
      return {
        x: from.x + (endX - from.x) * ease + turnX * momentum,
        y: from.y + (endY - from.y) * ease + turnY * momentum,
        lift: from.lift * (1 - ease) - 5 * rebound,
        drift: from.drift * (1 - ease),
        twist: from.twist * (1 - ease) + direction * 3 * rebound,
      };
    };
    const frames = (rolling && !die ? [0, 1] : motionSteps).map(at);
    // Let the first digit accelerate into the loop while the next faces are painted.
    const ramp = rolling && !die ? 200 : 0;
    const lead = turnX * ramp / (2 * duration);
    const start = ramp ? node.animate([
      { transform: rotation(from.x, 0) },
      { transform: rotation(from.x + lead, 0) },
    ], { duration: ramp, easing: 'cubic-bezier(.333, 0, .667, .333)' }) : undefined;
    const timing = rolling
      ? { duration, iterations: Infinity, delay: ramp, iterationStart: lead / turnX }
      : { duration: from.rolling ? stopTime : 360 };
    const motion = node.animate(frames.map(frame => ({
      transform: `translate(${frame.drift}%, ${frame.lift}%) rotateZ(${frame.twist}deg) ${rotation(frame.x, frame.y)}`,
    })), timing);

    let highlight: Animation | undefined;
    if (die) {
      highlight = accent.current?.animate(frames.map(({ drift, lift }) => ({
        transform: `translateX(${drift / 1.6}%) scale(${1 + lift / 75})`,
        opacity: 1 + lift / 42,
      })), timing);
    } else if (!rolling) {
      highlight = accent.current?.animate([
        { opacity: 0, transform: 'translateX(-100%)' },
        { opacity: 1, offset: .42 },
        { opacity: 0, transform: 'translateX(100%)' },
      ], { delay: timing.duration - 130, duration: 340, easing: 'ease-out' });
    }

    return () => {
      // Keep the exact in-flight orientation when the server result interrupts a spin.
      const progress = motion.effect?.getComputedTiming().progress;
      const frame = at(progress ?? (start ? (start.effect?.getComputedTiming().progress ?? 0) * lead / turnX : 1));
      pose.current = { ...frame, rolling, empty: false };
      start?.cancel();
      motion.cancel();
      highlight?.cancel();
    };
  }, [die, index, rolling, target, x, y]);

  const spinner = value === null && (!rolling || !supportsSpin) ? <span className="lt-draw-empty">—</span> : (
    <div ref={element} className={die ? 'lt-cube' : 'lt-drum'} style={{ transform: rotation(x, y) }}>
      {die ? cubeFaces : reelFaces}
    </div>
  );
  return die ? (
    <>
      <span ref={accent} className="lt-die-shadow" />
      <div className="lt-die-lift">{spinner}</div>
    </>
  ) : (
    <>
      {spinner}
      <span ref={accent} className="lt-reel-shine" />
    </>
  );
});

export const K3Dice = memo(function K3Dice({ dice, rolling }: { dice?: number[]; rolling: boolean }) {
  const values = dice?.length === 3 && dice.every(n => Number.isInteger(n) && n >= 1 && n <= 6) ? dice : EMPTY_3;
  return (
    <section className={`lt-stage${rolling ? ' rolling' : ''}`} aria-label="K3 dice">
      <span className="sr-only" role="status">
        {rolling ? 'Rolling dice' : values[0] === null ? 'Waiting for result' : `Latest dice: ${values.join(', ')}`}
      </span>
      <div className="lt-dice" aria-hidden="true">
        {values.map((value, die) => (
          <div className="lt-die" key={die}>
            <Spinner kind="die" index={die} value={value} rolling={rolling} />
          </div>
        ))}
      </div>
    </section>
  );
});

export const FiveDReels = memo(function FiveDReels({ digits, rolling }: { digits?: number[]; rolling: boolean }) {
  const values = digits?.length === 5 && digits.every(n => DIGITS.includes(n)) ? digits : EMPTY_5;
  return (
    <section className={`lt-stage${rolling ? ' rolling' : ''}`} aria-label="5D numbers">
      <span className="sr-only" role="status">
        {rolling ? 'Shuffling numbers' : values[0] === null ? 'Waiting for result' : `Latest digits: ${values.join(', ')}`}
      </span>
      <div className="lt-reels" aria-hidden="true">
        {values.map((digit, i) => (
          <div className="lt-reel-slot" key={i}>
            <div className="lt-reel">
              <Spinner kind="reel" index={i} value={digit} rolling={rolling} />
            </div>
            <span>{'ABCDE'[i]}</span>
          </div>
        ))}
      </div>
    </section>
  );
});

export const FiveDResultSummary = memo(function FiveDResultSummary({ row, digits }: { row?: LotteryHistoryItem; digits?: number[] }) {
  const values = digits?.length === 5 ? digits : EMPTY_5;
  return (
    <section className="lt-card lt-sum5d">
      <h2>Lottery results</h2>
      <div className="lt-sum5d-values">
        {values.map((digit, i) => (
          <div key={i}><span>{digit ?? '—'}</span><small>{'ABCDE'[i]}</small></div>
        ))}
        <b className="lt-sum5d-eq">=</b>
        <div className="total"><span>{row ? row.number : '—'}</span><small>SUM</small></div>
      </div>
    </section>
  );
});

interface RoundSectionProps {
  period: LotteryPeriod | null;
  loading: boolean;
  family: Family;
  payload: ResultPayload;
  onShowRules: () => void;
}

/** History can update over the socket before or after the period advances. */
function useDrawMotion(period: LotteryPeriod | null, urgent: boolean, payload: ResultPayload) {
  const [draw, setDraw] = useState<{ game: string; issue: string; previous: ResultPayload } | null>(null);
  const waiting = draw && period?.gameType === draw.game && payload === draw.previous
    && period.lastResult?.issueNumber !== draw.issue;

  useEffect(() => {
    if (!period || (draw && draw.game !== period.gameType)) {
      setDraw(null);
    } else if (urgent && !draw) {
      setDraw({ game: period.gameType, issue: period.issueNumber, previous: payload });
    } else if (!urgent && draw && !waiting) {
      setDraw(null);
    }
  }, [period, urgent, draw, payload, waiting]);

  // Do not let polling restart the deadline if the result feed stalls.
  useEffect(() => {
    if (urgent || !waiting) return;
    const timeout = window.setTimeout(() => setDraw(null), 4000);
    return () => window.clearTimeout(timeout);
  }, [urgent, waiting]);

  return !!period && (urgent || !!waiting);
}

/** Owns the 1 Hz countdown so only this subtree re-renders each tick, not the whole page. */
export const RoundSection = memo(function RoundSection({ period, loading, family, payload, onShowRules }: RoundSectionProps) {
  const secondsLeft = useCountdown(period?.periodEnd, period?.issueNumber, period?.serverTimeOffset);
  const urgent = secondsLeft >= 1 && secondsLeft <= 5;
  const rolling = useDrawMotion(family === 'WinGo' ? null : period, urgent, payload);
  const periodDeadline = (period?.periodEnd ?? 0) - (period?.serverTimeOffset ?? 0);
  const deadline = useRef(periodDeadline);
  const gameType = period?.gameType;
  const issueNumber = period?.issueNumber;
  const countdownSound = useRef<HTMLAudioElement | null>(null);

  useEffect(() => {
    deadline.current = periodDeadline;
  }, [periodDeadline]);

  useEffect(() => {
    const sound = new Audio('/sounds/countdown.mp3');
    sound.preload = 'auto';
    countdownSound.current = sound;
    return () => {
      sound.pause();
      countdownSound.current = null;
    };
  }, []);

  useEffect(() => {
    const sound = countdownSound.current;
    if (!sound || !urgent || !issueNumber || !gameType || !/^(wingo|k3|5d)_/.test(gameType)) return;

    sound.currentTime = 0;
    let starting = false;
    const play = () => {
      const remaining = (deadline.current - Date.now()) / 1000;
      if (document.visibilityState !== 'visible' || remaining <= 0 || remaining > 5
        || starting || !sound.paused || sound.ended) return;

      // Join the five-second countdown at its current position if opened late.
      sound.currentTime = 5 - remaining;
      starting = true;
      void sound.play().catch(() => undefined).finally(() => { starting = false; });
    };
    const visibilityChanged = () => {
      if (document.visibilityState === 'visible') play();
      else sound.pause();
    };
    play();
    // Browsers may require a user gesture before allowing audible playback.
    document.addEventListener('pointerdown', play);
    document.addEventListener('keydown', play);
    document.addEventListener('visibilitychange', visibilityChanged);
    return () => {
      sound.pause();
      document.removeEventListener('pointerdown', play);
      document.removeEventListener('keydown', play);
      document.removeEventListener('visibilitychange', visibilityChanged);
    };
  }, [urgent, gameType, issueNumber]);

  return (
    <>
      <section className="lt-round">
        <div className="lt-round-main">
          <p className="lt-round-label">Period</p>
          <strong className="lt-period">{period?.issueNumber || (loading ? 'Loading…' : 'No period')}</strong>
        </div>
        <div className="lt-round-time">
          <p className="lt-round-label">Time remaining</p>
          <div className={`lt-clock ${urgent ? 'urgent' : ''}`} role="timer" aria-live="off">
            <span>{pad2(Math.floor(secondsLeft / 60))}</span><i>:</i><span>{pad2(secondsLeft % 60)}</span>
          </div>
        </div>
        <div className="lt-round-foot">
          <button type="button" onClick={onShowRules} className="lt-howto lt-pressable">
            <List size={15} /> How to play
          </button>
          {family === 'WinGo' ? (
            <span className="lt-status"><em>Status</em> {period?.status || '—'}</span>
          ) : (
            <span className="lt-draw-status" aria-live="polite">
              {rolling ? (urgent ? <>
                {family === 'K3' ? 'Rolling' : 'Shuffling'}
                <b key={secondsLeft}>{secondsLeft}</b>
              </> : 'Awaiting result') : 'Last result'}
            </span>
          )}
        </div>
      </section>

      {family === 'K3' && <K3Dice dice={payload.dice} rolling={rolling} />}
      {family === '5D' && <FiveDReels digits={payload.digits} rolling={rolling} />}

      {urgent && family === 'WinGo' && (
        <div
          key={`${period?.issueNumber ?? 'round'}-${secondsLeft}`}
          className="lt-count"
          aria-live="assertive"
          aria-atomic="true"
        >
          <span>{secondsLeft}</span>
        </div>
      )}
    </>
  );
});

