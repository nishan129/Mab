import React, { useState } from 'react';
import { MapPin, Clock } from 'lucide-react';
import { CricketMatch } from '../../types';
import { cricketLiveLabel, type CricketFixture } from '../../services/cricketService';
import { CricketExchangePanel, type ExchangeTarget } from './CricketExchangePanel';

interface CricketMatchCardProps {
  match: CricketFixture;
  onOpenMatch: (match: CricketMatch) => void;
  onExchangeSelect?: (target: ExchangeTarget) => void;
}

/* Team logo with a text fallback (team code) if the image is missing or fails to load */
export const TeamLogo: React.FC<{ src?: string; name: string; code?: string }> = ({ src, name, code }) => {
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
      alt=""
      loading="lazy"
      onError={() => setFailed(true)}
      className="w-9 h-9 rounded-full bg-[var(--casino-raised)] border border-[var(--casino-border)] p-0.5 object-contain shrink-0"
    />
  );
};

const StatusBadge: React.FC<{ match: CricketFixture }> = ({ match }) => {
  if (match.category === 'LIVE') {
    const label = cricketLiveLabel(match);
    return (
      <span className={`inline-flex items-center gap-1.5 text-[10px] font-bold border px-2 py-0.5 rounded ${label === 'Live' ? 'text-rose-300 bg-rose-500/10 border-rose-500/30' : 'text-amber-200 bg-amber-500/10 border-amber-500/30'}`}>
        {label === 'Live' && <span className="w-1.5 h-1.5 rounded-full bg-rose-500" aria-hidden="true" />}
        {label}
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
    <span className="inline-flex items-center gap-1 text-[10px] font-bold text-[var(--casino-gold)] px-2 py-0.5 rounded">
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
    : 'text-[var(--casino-muted)]';

  const teams = [match.home, match.away];

  const exchange = !!onExchangeSelect && !match.isDemoSimulation && !match.fixtureOnly;
  const matchMarkets = match.markets;
  const hasOpenMatchMarket = matchMarkets && Object.values(matchMarkets).some(market =>
    market.status === 'OPEN' && market.orderPlacementEnabled === true);
  const cardClass = `cricket-match-card w-full text-left flex flex-col rounded-xl ${exchange ? '' : 'h-full'}`;
  const content = (
    <>
      {/* Header: tournament + status badge */}
      <div className="cricket-card-header">
        <div className="cricket-card-competition">
          {match.matchType && <span className="cricket-card-format">{match.matchType}</span>}
          <span>{match.tournament}</span>
        </div>
        <div className="shrink-0">
          <StatusBadge match={match} />
        </div>
      </div>

      {/* Teams + scores */}
      <div className="cricket-card-teams">
        {teams.map((team, i) => (
          <div key={`${team.code ?? team.name}-${i}`} className="cricket-card-team">
            <div className="cricket-card-team-name">
              <TeamLogo src={team.logo} name={team.name} code={team.code} />
              <div className="min-w-0">
                <div className="cricket-card-name">{team.name}</div>
                {team.code && <div className="cricket-card-code">{team.code}</div>}
              </div>
            </div>
            {team.score ? (
              <div className="cricket-card-score">
                {team.score}
              </div>
            ) : null}
          </div>
        ))}
      </div>

      {/* Footer: status text, venue, start time */}
      <div className="cricket-card-details">
        {match.statusText && (
          <div className={`text-xs font-semibold ${statusColor}`}>{match.statusText}</div>
        )}
        <div className="cricket-card-meta">
          {match.stadium && match.stadium !== 'Venue unavailable' && <span className="flex items-center gap-1 min-w-0">
            <MapPin className="w-3 h-3 shrink-0" />
            <span>{match.stadium}</span>
          </span>}
          {match.startTime && <span className="flex items-center gap-1"><Clock className="h-3 w-3 shrink-0" />{match.startTime}</span>}
        </div>
        {match.fixtureOnly && !matchMarkets && !isCompleted && (
          <p className="text-[11px] text-[var(--casino-muted)]">Betting markets unavailable for this fixture.</p>
        )}
        {exchange && matchMarkets && hasOpenMatchMarket && (
          <button type="button" className="cricket-card-details-action"
            onClick={() => onOpenMatch({ ...match, markets: matchMarkets })}>
            View match betting options
          </button>
        )}
      </div>
    </>
  );
  const card = !exchange && match.markets ? (
    <button type="button" className={cardClass} onClick={() => {
      if (match.markets) onOpenMatch({ ...match, markets: match.markets });
    }}>{content}</button>
  ) : <div className={cardClass}>{content}</div>;
  return exchange && onExchangeSelect ? (
    <article className="cricket-fixture-card">
      {card}
      <CricketExchangePanel matchId={match.id} onSelect={onExchangeSelect} />
    </article>
  ) : card;
};
