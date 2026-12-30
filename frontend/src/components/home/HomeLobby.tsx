import { useMemo, type ReactNode } from 'react';
import { ChevronRight, CircleDot, Flame, Gamepad2, Radio, Rocket, Spade } from 'lucide-react';
import Link from 'next/link';
import { useGameBrowser } from '../games/useGameBrowser';
import type { useLobby } from '../games/useLobby';
import { GamingShowcase } from '../games/GamingShowcase';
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
  const gameRails = !catalog.loading && inactive.length > 0 && <section aria-label="More games" className="cx-ui home-section home-game-rails">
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
      <section className="cx-grid" aria-label="Game lobby" aria-busy={catalog.loading}>
        {tools}
        {error}
        {catalog.loading && <p className="home-quiet" role="status">Checking game availability…</p>}
        {ready && active.length > 0 && <>
          <header className="home-title">
            <h2>{featured ? <><Flame aria-hidden fill="currentColor"/>Trending Games</> : <><Gamepad2 aria-hidden/>{title}</>}</h2>
            <Link href="/games">View all <ChevronRight size={16}/></Link>
          </header>
          {featured && trending.length >= 5
            ? <div className="home-trending" data-count={trending.length}>{trending.map(({ card, favoriteKey }) => tile(card, favoriteKey))}</div>
            : <div className={featured ? 'cx-tiles home-trending-fallback' : 'cx-tiles'}>{active.map(card => tile(card))}</div>}
        </>}
        {ready && empty}
        {dialog}
      </section>
    </div>
    {featured && <GamingShowcase />}
    {!featured && gameRails}
    <RecentBigWin wins={wins} cards={cards}/>
    {children}
    {featured && gameRails}
    <RecentActivity wins={wins} cards={cards}/>
    <HomeCommunity />
  </>;
}
