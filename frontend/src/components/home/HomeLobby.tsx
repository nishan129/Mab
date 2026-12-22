import { useMemo, type ReactNode } from 'react';
import { ChevronRight, CircleDot, Flame, Gamepad2, Radio, Rocket, Spade, Wrench } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useGameBrowser } from '../games/useGameBrowser';
import type { useLobby } from '../games/useLobby';
import { HeroBanner } from './HeroBanner';
import { HomeCommunity } from './HomeCommunity';
import { HomeRail } from './HomeRail';
import { RecentActivity, RecentBigWin } from './WinnerTicker';
import { homeCards, isPreview, playable, trendingCards } from './homeCatalog';
import { useHomeWins } from './useHomeWins';
import '../games/lobby.css';
import './homeLobby.css';

const groups = [
  { category: 'TABLE', title: 'Table Games', icon: Spade },
  { category: 'SLOT', title: 'Slots', icon: CircleDot },
  { category: 'LIVE', title: 'Live Games', icon: Radio },
  { category: 'CRASH', title: 'Crash Games', icon: Rocket },
  { category: 'OTHER', title: 'More Games', icon: Gamepad2 },
];

export function HomeLobby({ children, ...catalog }: ReturnType<typeof useLobby> & { children: ReactNode }) {
  const cards = useMemo(() => homeCards(catalog.games), [catalog.games]);
  const { tools, filtered, featured, title, tile, error, empty, dialog } = useGameBrowser({ ...catalog, home: true }, cards);
  const wins = useHomeWins();
  const active = filtered.filter(playable);
  const inactive = filtered.filter(card => !playable(card) && (!catalog.failed || isPreview(card)));
  const trending = trendingCards(active);
  const ready = !catalog.failed && !catalog.loading;
  const maintenance = !catalog.loading && inactive.length > 0 && <section aria-label="Maintenance" className="cx-ui home-section home-maintenance">
    <header><Wrench size={20} aria-hidden/><h2>Maintenance</h2><span>{inactive.length}</span></header>
    {groups.map(({ category, title: heading, icon }) => {
      const games = inactive.filter(card => category === 'OTHER'
        ? !groups.some(group => group.category !== 'OTHER' && group.category === card.category)
        : category === card.category);
      return games.length > 0 && <HomeRail key={category} className={'home-' + category.toLowerCase()} title={heading} icon={icon} expandable={category === 'TABLE'}>
        {games.map(card => tile(card))}
      </HomeRail>;
    })}
  </section>;

  return <>
    <div className="cx-ui cx-discover">
      <HeroBanner games={catalog.games} />
      <section className="cx-grid" aria-label="Game lobby" aria-busy={catalog.loading}>
        {tools}
        {error}
        {catalog.loading && <p className="home-quiet" role="status">Checking game availability…</p>}
        {ready && active.length > 0 && <>
          <header className="home-title">
            <h2>{featured ? <><Flame aria-hidden fill="currentColor"/>Trending Games</> : <><Gamepad2 aria-hidden/>{title}</>}</h2>
            <Link to="/games">View all <ChevronRight size={16}/></Link>
          </header>
          {featured && trending.length >= 5
            ? <div className="home-trending" data-count={trending.length}>{trending.map(({ card, favoriteKey }) => tile(card, favoriteKey))}</div>
            : <div className="cx-tiles">{active.map(card => tile(card))}</div>}
        </>}
        {ready && empty}
        {dialog}
      </section>
    </div>
    {!featured && maintenance}
    <RecentBigWin wins={wins} cards={cards}/>
    {children}
    {featured && maintenance}
    <RecentActivity wins={wins} cards={cards}/>
    <HomeCommunity />
  </>;
}
