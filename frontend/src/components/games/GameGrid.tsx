import { useMemo } from 'react';
import { Gamepad2 } from 'lucide-react';
import type { GameItem } from '../../types';
import { gamePath, lobbyCards, type LobbyCard } from './lobbyCatalog';
import { useGameBrowser, type GameBrowserProps } from './useGameBrowser';
import { GamingShowcase, showcaseCategories } from './GamingShowcase';
import './lobby.css';

function listingCards(games: GameItem[]): LobbyCard[] {
  const routes = new Set<string>();
  const catalog = lobbyCards(games);
  const playable = catalog.flatMap(card => {
    const entries = card.entries.filter(game => {
      const route = gamePath(game)?.toLowerCase();
      if (!route || routes.has(route)) return false;
      routes.add(route);
      return true;
    });
    if (!entries.length) return [];
    return [{ ...card, entries }];
  });

  // Alternate covers for Aviator and 7 Up 7 Down are the same titles.
  const usedImages = new Set(playable.map(card => card.image));
  const usedKeys = new Set(playable.map(card => card.key));
  const previews = catalog.flatMap(card => {
    if (!card.image?.startsWith('/images/all%20games/') || usedImages.has(card.image)
      || usedKeys.has(card.key) || card.key === 'aviator-classic' || card.key === 'seven-down') return [];
    usedImages.add(card.image);
    return [{ ...card, entries: [] }];
  });

  return [...playable, ...previews];
}

export function GameGrid(props: GameBrowserProps) {
  const cards = useMemo(() => listingCards(props.games), [props.games]);
  const { tools, tile, filtered, title, error, empty, dialog, category, selectCategory } = useGameBrowser(props, cards, showcaseCategories);
  return <section className="cx-grid cx-game-lobby" aria-label="Game lobby">
    <GamingShowcase selectCategory={selectCategory} activeCategory={category} />
    {tools}
    <header className="cx-grid-heading">
      <h2><Gamepad2 size={25}/>{title}</h2>
    </header>
    {error}
    <div className="cx-tiles" aria-busy={props.loading}>
      {filtered.map(card => tile(card))}
    </div>
    {empty}
    {dialog}
  </section>;
}
