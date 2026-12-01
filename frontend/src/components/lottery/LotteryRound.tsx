import React, { memo } from 'react';
import { List } from 'lucide-react';
import { GameItem } from '../../types';
import { LotteryHistoryItem, LotteryPeriod } from '../../services/lotteryService';
import { useCountdown } from './useLotteryRound';
import { DICE_PIPS, EMPTY_3, EMPTY_5, Family, ResultPayload, gameDurationLabel, pad2, shortGameName } from './lotteryTypes';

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
          {family === 'WinGo'
            ? <img src={game.iconUrl || '/images/games/wingo.png'} alt="" width={38} height={42} loading="lazy" decoding="async" />
            : <span className="lt-clock-icon" aria-hidden="true">◷</span>}
          <strong>{family}</strong>
          <span>{family === 'WinGo' ? shortGameName(game.gameName) : gameDurationLabel(game.gameId, game.gameName)}</span>
        </button>
      ))}
    </section>
  );
});

export const K3Dice = memo(function K3Dice({ dice, rolling }: { dice?: number[]; rolling: boolean }) {
  const values = dice?.length === 3 ? dice : EMPTY_3;
  return (
    <section className="lt-stage" aria-label="Latest settled K3 dice result">
      <div className="lt-dice">
        {values.map((value, die) => (
          <div
            className={`lt-die ${rolling ? 'rolling' : ''}`}
            key={`${die}-${value}`}
            aria-label={value ? `Die ${die + 1}: ${value}` : 'Waiting for settled dice result'}
          >
            <div className="lt-cube">
              <div className="lt-face">
                {value
                  ? Array.from({ length: 9 }, (_, pip) => <i key={pip} className={DICE_PIPS[value]?.includes(pip) ? 'shown' : ''} />)
                  : <span>—</span>}
              </div>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
});

export const FiveDReels = memo(function FiveDReels({ digits, rolling }: { digits?: number[]; rolling: boolean }) {
  const values = digits?.length === 5 ? digits : EMPTY_5;
  return (
    <section className="lt-stage" aria-label="Latest settled five digit result">
      <div className="lt-reels">
        {values.map((digit, i) => (
          <div
            className={`lt-reel ${rolling ? 'rolling' : ''}`}
            key={`${i}-${digit}`}
            aria-label={digit === null ? 'Waiting for settled digit' : `Digit ${'ABCDE'[i]}: ${digit}`}
          >
            <span>{digit ?? '—'}</span>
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

/** Owns the 1 Hz countdown so only this subtree re-renders each tick, not the whole page. */
export const RoundSection = memo(function RoundSection({ period, loading, family, payload, onShowRules }: RoundSectionProps) {
  const secondsLeft = useCountdown(period?.periodEnd, period?.issueNumber, period?.serverTimeOffset);
  const urgent = secondsLeft >= 1 && secondsLeft <= 5;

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
          {family === 'WinGo' && (
            <span className="lt-status"><em>Status</em> {period?.status || '—'}</span>
          )}
        </div>
      </section>

      {family === 'K3' && <K3Dice dice={payload.dice} rolling={secondsLeft > 0 && secondsLeft <= 5} />}
      {family === '5D' && <FiveDReels digits={payload.digits} rolling={secondsLeft > 0 && secondsLeft <= 5} />}

      {urgent && (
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

