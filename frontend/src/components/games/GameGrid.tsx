import { useMemo, useRef, useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import {
  ChevronRight, CircleDot, Dices, Flame, Gamepad2, Heart, LayoutGrid, LockKeyhole,
  Play, Rocket, RotateCw, Search, Spade, Timer, Wrench, X, type LucideIcon,
} from 'lucide-react';
import type { GameItem } from '../../types';
import { gamePath, lobbyCards, type LobbyCard } from './lobbyCatalog';
import './lobby.css';

const categories: Record<string, [string, LucideIcon]> = {
  ALL: ['All Games', LayoutGrid], HOT: ['Hot', Flame], LOTTERY: ['Lottery', Dices],
  CRASH: ['Crash', Rocket], TABLE: ['Table', Spade], SLOT: ['Slots', CircleDot],
  LIVE: ['Live', Play], SAVED: ['Favorites', Heart],
};
const categoryInfo = (key: string): [string, LucideIcon] =>
  categories[key] ?? [key.slice(0,1) + key.slice(1).toLowerCase(), Gamepad2];

const savedKey = 'cricx.lobby.favorites';
function readSaved(): string[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(savedKey) || '[]');
    return Array.isArray(parsed) ? parsed : [];
  } catch { return []; }
}

function RoundPicker({ card, close }: { card: LobbyCard; close: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return <dialog ref={ref} className="cx-picker" aria-label={card.name + ' rounds'}
    onCancel={close} onClick={event => { if (event.target === ref.current) close(); }}>
    <div>
      <header><Timer/> <h2>{card.name}</h2><button aria-label="Close" onClick={close}><X/></button></header>
      <p>Choose a round duration</p>
      {card.entries.map(game => {
        const to = gamePath(game);
        return to ? <Link to={to} key={game.gameId}>
          {game.gameName}<Play size={16} fill="currentColor"/>
        </Link> : <div key={game.gameId}>{game.gameName} · MAINTENANCE</div>;
      })}
    </div>
  </dialog>;
}

function GameTile({ card, saved, toggle, choose, pending, expanded }: {
  card: LobbyCard; saved: boolean; toggle: () => void; choose: () => void; pending: boolean; expanded: boolean;
}) {
  const [brokenImage, setBrokenImage] = useState<string>();
  const game = card.entries.find(gamePath);
  const path = game && gamePath(game);
  const free = game?.playMode === 'FREE_PLAY';
  const lottery = card.category === 'LOTTERY';
  const hot = card.entries.some(entry => entry.isHot);
  const badge = free ? 'FREE PLAY' : hot ? 'HOT' : game?.isNew ? 'NEW' : '';
  const details = game && !free ? game.provider + ' · ' + game.rtp + '% RTP · ₹' + game.minBet + ' – ₹' + game.maxBet : undefined;
  const contents = <>
    <span className="cx-art">
      {card.image && card.image !== brokenImage ? <img alt="" src={card.image} onError={() => setBrokenImage(card.image)}
        loading="lazy" decoding="async" width="512" height="512"/> : <Gamepad2 size={60}/>}
      {path && badge && <span className={'cx-badge ' + (hot ? 'is-hot' : '')}>
        {hot && <Flame size={12} fill="currentColor"/>}{badge}
      </span>}
      {!path && <span className="cx-maint"><Wrench size={14}/>{pending ? 'CHECKING' : 'MAINTENANCE'}</span>}
    </span>
    <span className="cx-caption">
      <span><strong>{card.name}</strong><small>{free && !expanded ? 'Free play · No stakes' : categoryInfo(card.category)[0]}</small></span>
      <span className="cx-play">{path ? <Play size={15} fill="currentColor"/> : <LockKeyhole size={15}/>}</span>
    </span>
    {expanded && game && <span className="cx-limits">
      {free ? 'Free play · No stakes' : <><span>₹{game.minBet} – ₹{game.maxBet}</span><span>{game.rtp}% RTP</span></>}
    </span>}
  </>;
  return <article className="cx-tile" data-disabled={!path}>
    {!path ? <button className="cx-cover" disabled>{contents}</button> :
      lottery && card.entries.length > 1 ?
        <button className="cx-cover" onClick={choose} title={details} aria-haspopup="dialog">{contents}</button> :
        <Link className="cx-cover" to={path} title={details}>{contents}</Link>}
    {path && <button className="cx-heart" aria-label={'Favorite ' + card.name} aria-pressed={saved} onClick={toggle}>
      <Heart size={17} fill={saved ? 'currentColor' : 'none'} />
    </button>}
  </article>;
}

interface Props {
  games: GameItem[];
  home?: boolean;
  loading: boolean;
  failed: boolean;
  retry: () => void;
}
export function GameGrid({ games, home, loading, failed, retry }: Props) {
  const [category, setCategory] = useState('ALL');
  const [provider, setProvider] = useState('ALL');
  const [query, setQuery] = useState('');
  const [saved, setSaved] = useState(readSaved);
  const [picker, setPicker] = useState<string>();
  const cards = useMemo(() => lobbyCards(games), [games]);
  const providers = [...new Set(games.map(game => game.provider.toUpperCase()))];
  const filters = [...new Set(['ALL', 'HOT', ...cards.map(card => card.category), 'SAVED'])];
  const search = query.toLowerCase().replace(/\s/g, '');
  const filtered = cards.filter(card => {
    if (category === 'HOT' && !card.entries.some(g => g.isHot)) return false;
    if (category === 'SAVED' && !saved.includes(card.key)) return false;
    if (!['ALL','HOT','SAVED'].includes(category) && card.category !== category) return false;
    if (provider !== 'ALL' && !card.entries.some(g => g.provider.toUpperCase() === provider)) return false;
    return [card.name, card.category, ...card.entries.flatMap(g => [g.gameName, g.provider])]
      .some(value => value.toLowerCase().replace(/\s/g,'').includes(search));
  });
  const featured = home && category === 'ALL' && !search && provider === 'ALL';
  const visible = featured ? filtered.slice(0, 6) : filtered;
  const selected = cards.find(card => card.key === picker);
  const toggle = (key: string) => {
    const next = saved.includes(key) ? saved.filter(item => item !== key) : [...saved, key];
    setSaved(next);
    try { localStorage.setItem(savedKey, JSON.stringify(next)); } catch { /* In-memory favorites still work. */ }
  };

  return <section className="cx-grid" aria-label="Game lobby">
    <div className="cx-tools">
      <div className="cx-filters" role="group" aria-label="Game categories">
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
    </div>
    <header className="cx-grid-heading">
      <h2><Gamepad2 size={25}/>{featured ? 'Featured Games' : category === 'ALL' ? 'All Games' : categoryInfo(category)[0]}</h2>
      {home && <Link to="/games">View all <ChevronRight size={16}/></Link>}
    </header>
    {failed && <div className="cx-error" role="alert">Game availability couldn’t be verified.
      <button onClick={retry}><RotateCw size={16}/>Retry</button>
    </div>}
    <div className="cx-tiles" aria-busy={loading}>
      {visible.map(card => <GameTile key={card.key} card={card} saved={saved.includes(card.key)}
        pending={loading} expanded={!home} choose={() => setPicker(card.key)} toggle={() => toggle(card.key)} />)}
    </div>
    {!visible.length && <div className="cx-empty" role="status">
      {category === 'SAVED' && !saved.length ? 'Tap the heart on a game to save it here.' : 'No games match these filters.'}
      <button className="cx-btn" onClick={() => { setCategory('ALL'); setProvider('ALL'); setQuery(''); }}>Show all games</button>
    </div>}
    {selected && <RoundPicker card={selected} close={() => setPicker(undefined)}/>}
  </section>;
}
