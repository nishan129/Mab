import { useMemo } from 'react';
import { Gamepad2 } from 'lucide-react';
import { lobbyCards } from './lobbyCatalog';
import { useGameBrowser, type GameBrowserProps } from './useGameBrowser';
import './lobby.css';

export function GameGrid(props: GameBrowserProps) {
  const cards = useMemo(() => lobbyCards(props.games), [props.games]);
  const { tools, tile, filtered, title, error, empty, dialog } = useGameBrowser(props, cards);
  return <section className="cx-grid" aria-label="Game lobby">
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
