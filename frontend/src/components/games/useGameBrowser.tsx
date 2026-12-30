import { useEffect, useState } from 'react';
import { GameTile, RoundPicker } from './GameTile';
import {
  CircleDot, Dices, Flame, Gamepad2, Heart, LayoutGrid,
  Play, Rocket, RotateCw, Search, Spade, type LucideIcon,
} from 'lucide-react';
import type { GameItem } from '../../types';
import type { LobbyCard } from './lobbyCatalog';

const categories: Record<string, [string, LucideIcon]> = {
  ALL: ['All Games', LayoutGrid], HOT: ['Hot', Flame], LOTTERY: ['Lottery', Dices],
  CRASH: ['Crash', Rocket], TABLE: ['Table', Spade], SLOT: ['Slots', CircleDot],
  LIVE: ['Live', Play], SAVED: ['Favorites', Heart],
};
const categoryInfo = (key: string): [string, LucideIcon] =>
  categories[key] ?? [key.slice(0,1) + key.slice(1).toLowerCase(), Gamepad2];

const savedKey = 'cricx.lobby.favorites';
const previousCardKeys = (card: LobbyCard) =>
  card.entries.map(game => game.gameId.toLowerCase().replace(/[^a-z0-9]/g, ''));

function readSaved(): string[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(savedKey) || '[]');
    return Array.isArray(parsed) ? parsed : [];
  } catch { return []; }
}

export interface GameBrowserProps {
  games: GameItem[];
  home?: boolean;
  loading: boolean;
  failed: boolean;
  retry: () => void;
}
// Both lobby layouts use the same filters, favorites, round selection and launch controls.
export function useGameBrowser(
  { games, home, loading, failed, retry }: GameBrowserProps,
  cards: LobbyCard[],
  bannerCategories?: readonly string[],
) {
  const [category, setCategory] = useState('ALL');
  useEffect(() => {
    if (!bannerCategories?.length) return;
    const applyCategoryLink = () => {
      const linked = window.location.hash.slice(1).toUpperCase();
      setCategory(bannerCategories.includes(linked) ? linked : 'ALL');
    };
    applyCategoryLink();
    window.addEventListener('hashchange', applyCategoryLink);
    return () => window.removeEventListener('hashchange', applyCategoryLink);
  }, [bannerCategories]);
  const [provider, setProvider] = useState('ALL');
  const [query, setQuery] = useState('');
  const [saved, setSaved] = useState<string[]>([]);
  useEffect(() => setSaved(readSaved()), []);
  const [picker, setPicker] = useState<string>();
  const listings = home ? cards.flatMap(card => card.entries) : games;
  const providers = [...new Set(listings.map(game => game.provider.toUpperCase()))];
  const filters = [...new Set(['ALL', 'HOT', ...cards.map(card => card.category), 'SAVED'])]
    .filter(key => !bannerCategories?.includes(key));
  const search = query.toLowerCase().replace(/\s/g, '');
  const isSaved = (card: LobbyCard, key = card.key) =>
    saved.includes(key) || (!home && previousCardKeys(card).some(id => saved.includes(id)));
  const filtered = cards.filter(card => {
    if (category === 'HOT' && !card.entries.some(g => g.isHot)) return false;
    if (category === 'SAVED' && !isSaved(card)) return false;
    if (!['ALL','HOT','SAVED'].includes(category) && card.category !== category) return false;
    if (provider !== 'ALL' && !card.entries.some(g => g.provider.toUpperCase() === provider)) return false;
    return [card.name, card.category, ...card.entries.flatMap(g => [g.gameName, g.provider])]
      .some(value => value.toLowerCase().replace(/\s/g,'').includes(search));
  });
  const featured = home && category === 'ALL' && !search && provider === 'ALL';
  const selected = cards.find(card => card.key === picker);
  const toggle = (card: LobbyCard, key: string) => {
    const keys = home ? [key] : [key, ...previousCardKeys(card)];
    const next = isSaved(card, key) ? saved.filter(item => !keys.includes(item)) : [...saved, key];
    setSaved(next);
    try { localStorage.setItem(savedKey, JSON.stringify(next)); } catch { /* In-memory favorites still work. */ }
  };

  const tools = home ? null : <div className="cx-tools">
      <div className="cx-filters" role="group" aria-label={bannerCategories ? 'More game filters' : 'Game categories'}>
        {filters.map(key => {
          const [name, Icon] = categoryInfo(key);
          return <button key={key} aria-pressed={category === key} onClick={() => setCategory(key)}>
            <Icon size={18}/>{home && key === 'ALL' ? 'Lobby' : name}
          </button>;
        })}
      </div>
      <div className="cx-search">
        <label><Search size={19}/><input type="search" placeholder="Search games" value={query}
          aria-label="Search games" onChange={e => setQuery(e.target.value)}/></label>
        {providers.length > 1 && <select aria-label="Provider" value={provider} onChange={e => setProvider(e.target.value)}>
          <option value="ALL">All providers</option>
          {providers.map(name => <option key={name}>{name}</option>)}
        </select>}
      </div>
    </div>;
  const tile = (card: LobbyCard, favoriteKey = card.key) => (
    <GameTile key={card.key} card={card} categoryName={categoryInfo(card.category)[0]} saved={isSaved(card, favoriteKey)}
      catalogState={loading ? 'loading' : failed ? 'error' : 'ready'} expanded={!home} showDetails={Boolean(home)}
      choose={() => setPicker(card.key)} toggle={() => toggle(card, favoriteKey)} />
  );
  const error = failed && <div className="cx-error" role="alert">Couldn’t check which games are available.
      <button onClick={retry}><RotateCw size={16}/>Retry</button>
    </div>;
  const empty = !loading && !failed && !filtered.length && <div className="cx-empty" role="status">
      {category === 'SAVED' && !saved.length ? 'Tap the heart on a game to save it here.' : 'No games match these filters.'}
      <button className="cx-btn" onClick={() => { setCategory('ALL'); setProvider('ALL'); setQuery(''); }}>Show all games</button>
    </div>;
  const dialog = selected && <RoundPicker card={selected} close={() => setPicker(undefined)}/>;
  return { tools, tile, filtered, featured, error, empty, dialog, category, selectCategory: setCategory, title: categoryInfo(category)[0] };
}
