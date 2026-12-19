import React, { useState } from 'react';
import { MapPin, Clock } from 'lucide-react';
import { CricketMatch } from '../../types';
import type { CricketFixture } from '../../services/cricketService';
import { CricketExchangePanel, type ExchangeTarget } from './CricketExchangePanel';

interface CricketMatchCardProps {
  match: CricketFixture;
  onOpenMatch: (match: CricketMatch) => void;
  onExchangeSelect?: (target: ExchangeTarget) => void;
}

/* Team logo with a text fallback (team code) if the image is missing or fails to load */
const TeamLogo: React.FC<{ src?: string; name: string; code?: string }> = ({ src, name, code }) => {
  const [failed, setFailed] = useState(false);

  if (!src || failed) {
    return (
      <div className="w-9 h-9 rounded-full bg-[var(--casino-raised)] border border-[var(--casino-border)] flex items-center justify-center text-[10px] font-bold text-gray-300 shrink-0">
        {(code || name).slice(0, 3).toUpperCase()}
      </div>
    );
  }

  return (
    <img
      src={src}
      alt={name}
      loading="lazy"
      onError={() => setFailed(true)}
      className="w-9 h-9 rounded-full bg-[var(--casino-raised)] border border-[var(--casino-border)] p-0.5 object-contain shrink-0"
    />
  );
};

const StatusBadge: React.FC<{ match: CricketFixture }> = ({ match }) => {
  if (match.category === 'LIVE') {
    return (
      <span className="inline-flex items-center gap-1.5 text-[10px] font-bold text-rose-400 bg-rose-500/10 border border-rose-500/30 px-2 py-0.5 rounded">
        <span className="w-1.5 h-1.5 rounded-full bg-rose-500" />
        LIVE
      </span>
    );
  }
  if (match.category === 'COMPLETED') {
    return (
      <span className="text-[10px] font-bold text-gray-300 bg-gray-800 border border-gray-700 px-2 py-0.5 rounded">
        RESULT
      </span>
    );
  }
  if (match.category === 'STALE') {
    return (
      <span className="text-[10px] font-bold text-gray-400 bg-gray-800/60 border border-gray-700 px-2 py-0.5 rounded">
        {match.statusText}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 text-[10px] font-bold text-[#D9AC52] bg-[#D9AC52]/10 border border-[#D9AC52]/30 px-2 py-0.5 rounded">
      <Clock className="w-3 h-3" />
      UPCOMING
    </span>
  );
};

export const CricketMatchCard: React.FC<CricketMatchCardProps> = ({ match, onOpenMatch, onExchangeSelect }) => {
  const isLive = match.category === 'LIVE';
  const isCompleted = match.category === 'COMPLETED';

  const statusColor = isLive
    ? 'text-rose-400'
    : isCompleted
    ? 'text-emerald-400'
    : 'text-[#D9AC52]';

  const teams = [match.home, match.away];

  const exchange = !!onExchangeSelect && !match.isDemoSimulation;
  const card = (
    <button
      type="button"
      disabled={exchange || !match.markets}
      onClick={() => !exchange && match.markets && onOpenMatch({ ...match, markets: match.markets })}
      aria-label={`${match.home.name} vs ${match.away.name}`}
      className={`w-full text-left flex flex-col rounded-xl bg-[var(--casino-surface)] ${exchange ? '' : 'h-full border border-[var(--casino-border)] hover:border-[#D9AC52]/50 focus:outline-none focus-visible:border-[#D9AC52] transition-colors'}`}
    >
      {/* Header: tournament + status badge */}
      <div className="flex items-center justify-between gap-2 px-3 sm:px-4 py-2.5 border-b border-[var(--casino-border)]">
        <div className="min-w-0 flex items-center gap-1.5 text-[11px] text-gray-400">
          <span className="truncate font-semibold text-gray-200">{match.tournament}</span>
          {match.matchType && (
            <>
              <span className="text-gray-600">•</span>
              <span className="shrink-0 uppercase">{match.matchType}</span>
            </>
          )}
        </div>
        <div className="shrink-0">
          <StatusBadge match={match} />
        </div>
      </div>

      {/* Teams + scores */}
      <div className="flex-1 px-3 sm:px-4 py-3 space-y-3">
        {teams.map((team, i) => (
          <div key={`${team.code ?? team.name}-${i}`} className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <TeamLogo src={team.logo} name={team.name} code={team.code} />
              <div className="min-w-0">
                <div className="text-sm font-bold text-white truncate leading-tight">{team.name}</div>
                {team.code && <div className="text-[10px] text-gray-500 font-semibold">{team.code}</div>}
              </div>
            </div>
            {team.score ? (
              <div className={`text-sm sm:text-base font-extrabold tabular-nums shrink-0 ${isLive ? 'text-white' : 'text-gray-200'}`}>
                {team.score}
              </div>
            ) : null}
          </div>
        ))}
      </div>

      {/* Footer: status text, venue, start time */}
      <div className="px-3 sm:px-4 py-2.5 border-t border-[var(--casino-border)] space-y-1">
        {match.statusText && (
          <div className={`text-xs font-semibold truncate ${statusColor}`}>{match.statusText}</div>
        )}
        <div className="flex items-center justify-between gap-2 text-[10px] sm:text-[11px] text-gray-500">
          <span className="flex items-center gap-1 min-w-0">
            <MapPin className="w-3 h-3 shrink-0" />
            <span className="truncate">{match.stadium}</span>
          </span>
          {match.startTime && <span className="shrink-0">{match.startTime}</span>}
        </div>
      </div>
    </button>
  );
  return exchange && onExchangeSelect ? (
    <article className="h-full rounded-xl bg-[var(--casino-surface)] border border-[var(--casino-border)] overflow-hidden">
      {card}
      <CricketExchangePanel matchId={match.id} onSelect={onExchangeSelect} />
    </article>
  ) : card;
};
