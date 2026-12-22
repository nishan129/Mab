import { useEffect, useState } from 'react';
import { Activity, Gamepad2, Trophy } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { resolveApiUrl } from '../../services/endpointConfig';
import type { LobbyCard } from '../games/lobbyCatalog';
import { HomeRail } from './HomeRail';
import { winThumbnail } from './homeCatalog';
import { biggestWins, dailyCashouts, WIN_LIMIT, type LiveWin, type WinCard } from './homeWins';

const rupees = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 });

function WinImage({ game, cards }: { game: string; cards: LobbyCard[] }) {
  const src = winThumbnail(game, cards);
  return src ? <img alt="" loading="lazy" src={src}/> : <Gamepad2 aria-hidden/>;
}

interface ResultsProps { wins: LiveWin[]; cards: LobbyCard[] }

export function RecentBigWin({ wins, cards }: ResultsProps) {
  const { isAuthenticated } = useAuth();
  const [cashouts, setCashouts] = useState<WinCard[]>([]);
  useEffect(() => {
    if (!isAuthenticated) return;
    const controller = new AbortController();
    let refreshTimer: number;
    // The Aviator leaderboard can return its own unwrapped payload.
    async function refreshCashouts() {
      try {
        if (!document.hidden) {
          const response = await fetch(resolveApiUrl('/api/aviator/top?period=day'), {
            credentials: 'include', signal: controller.signal, cache: 'no-store',
          });
          if (response.ok) {
            const result = await response.json();
            if (!controller.signal.aborted) setCashouts(dailyCashouts(result?.top ?? result?.data?.top));
          }
        }
      } catch { /* Keep the last successful snapshot during a temporary network error. */ }
      if (!controller.signal.aborted) refreshTimer = window.setTimeout(refreshCashouts, 15000);
    }
    void refreshCashouts();
    return () => { controller.abort(); window.clearTimeout(refreshTimer); setCashouts([]); };
  }, [isAuthenticated]);

  // The public stream is already ordered by settlement time. Keep it visible
  // for all users, with real Aviator multipliers supplementing the live results.
  const byId = new Map(biggestWins(wins).map(win => [win.id, win]));
  const highlights = [...wins.map(win => byId.get(win.id)!), ...(isAuthenticated ? cashouts : [])];
  return <section className="cx-ui home-section">
    <HomeRail title="Recent Big Win" icon={Trophy} className="home-wins" autoScroll={highlights.length > 1}>
      {highlights.map(win => <article className="home-win" key={win.id} data-win-id={win.id}>
        <WinImage game={win.gameName} cards={cards}/>
        <div><span>{win.gameName}</span>
          <strong>{win.multiplier ? win.multiplier + '×' : '₹' + rupees.format(win.amount!)}</strong>
        </div>
      </article>)}
      {!highlights.length && <p className="home-quiet">No recent wins to show.</p>}
    </HomeRail>
  </section>;
}

const displayTime = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });

export function RecentActivity({ wins, cards }: ResultsProps) {
  const [expanded, setExpanded] = useState(false);
  return <section className="cx-ui home-section">
    <header className="home-title">
      <h2><Activity aria-hidden size={22}/>Recent Game Activity</h2>
      {wins.length > 5 && <button className="home-all" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
        {expanded ? 'Less' : 'All'}
      </button>}
    </header>
    {wins.length ? <div className="home-activity">
      <table aria-label="Recent settled wins">
        <thead><tr><th>Game</th><th>Player</th><th className="home-time">Settled</th><th>Net win</th></tr></thead>
        <tbody>{wins.slice(0, expanded ? WIN_LIMIT : 5).map(win => <tr key={win.id}>
          <td><div><WinImage game={win.gameName} cards={cards}/><span>{win.gameName}</span></div></td>
          <td>{win.username}</td>
          <td className="home-time"><time dateTime={win.settledAt}>{displayTime.format(new Date(win.settledAt))}</time></td>
          <td>+₹{rupees.format(win.amount)}</td>
        </tr>)}</tbody>
      </table>
    </div> : <p className="home-quiet">Settled wins will appear here.</p>}
  </section>;
}
