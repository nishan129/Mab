import Link from 'next/link';
import { ChevronRight } from 'lucide-react';
import { TeamLogo } from '../cricket/CricketMatchCard';
import { cricketLiveLabel, type CricketFixture } from '../../services/cricketService';
import type { CricketMatch } from '../../types';

export function pickScoreboardFixture(matches: CricketFixture[], now = Date.now()): CricketFixture | undefined {
  let upcoming: CricketFixture | undefined;
  let nextStart = Infinity;
  for (const match of matches) {
    if (match.isDemoSimulation) continue;
    if (match.category === 'LIVE') return match;
    if (match.category === 'COMPLETED' || match.category === 'STALE') continue;
    const start = Date.parse(match.scheduledAt ?? '');
    if (start >= now && start < nextStart) {
      upcoming = match;
      nextStart = start;
    }
  }
  return upcoming;
}

const istStart = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit',
});

export function HomeScoreboard({ match, loading, delayed, onOpenMatch }: {
  match?: CricketFixture;
  loading: boolean;
  delayed: boolean;
  onOpenMatch: (match: CricketMatch) => void;
}) {
  const live = match?.category === 'LIVE';
  const liveLabel = live && match ? cricketLiveLabel(match) : undefined;
  const teams = match && [match.home, match.away];
  const startsAt = Date.parse(match?.scheduledAt ?? '');
  return (
    <section className="cx-ui home-scoreboard" aria-labelledby="home-scoreboard-title" aria-busy={loading}>
      <header className="home-scoreboard-header">
        <h1 id="home-scoreboard-title">Cricket scoreboard</h1>
        <Link href="/cricket">Cricket Arena <ChevronRight size={16} aria-hidden="true" /></Link>
      </header>
      {match && teams ? <>
        <div className="home-scoreboard-meta">
          <span data-live={liveLabel === 'Live' && !delayed}>{live ? (delayed && liveLabel === 'Live' ? 'Last live update' : liveLabel) : 'Next fixture'}</span>
          {match.matchType && <span>{match.matchType}</span>}
          {!live && Number.isFinite(startsAt) && <time dateTime={match.scheduledAt ?? undefined}>{istStart.format(startsAt)} IST</time>}
        </div>
        <ul className="home-scoreboard-teams">
          {teams.map((team, index) => (
            <li key={index}>
              <TeamLogo src={team.logo} name={team.name} code={team.code} />
              <span className="home-scoreboard-team">{team.name}</span>
              {live && team.score && <strong>{team.score}</strong>}
            </li>
          ))}
        </ul>
        <div className="home-scoreboard-footer">
          <p>{live ? match.statusText : match.stadium || (match.tournament === `${match.home.name} vs ${match.away.name}` ? '' : match.tournament)}</p>
          {match.markets && <button type="button" onClick={() => {
            if (match.markets) onOpenMatch({ ...match, markets: match.markets });
          }}>Match markets</button>}
        </div>
      </> : <p className="home-scoreboard-empty" role="status">
        {loading ? 'Loading scores…' : delayed ? 'Scores are temporarily unavailable.' : 'No live or upcoming fixtures.'}
      </p>}
    </section>
  );
}
