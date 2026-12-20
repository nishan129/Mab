import React, { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Flame, Sparkles, Play, Search, X } from 'lucide-react';
import { GameItem } from '../../types';
import { useAuth } from '../../context/AuthContext';
import { GameArenaModal } from './GameArenaModal';
import { LotteryCard } from './LotteryCard';
import { orderLotteryGames } from '../../utils/lotteryGameOrder';

interface GameGridProps {
  games: GameItem[];
  title?: string;
  showFilters?: boolean;
}

const CAT_ICON: Record<string, string> = { ALL: '🎮', HOT: '🔥', LOTTERY: '🎟️', CRASH: '🚀', SLOT: '🎰', LIVE: '♠️', TABLE: '🃏' };

const getGameImage = (game: GameItem) => {
  const name = game.gameName.toLowerCase();
  const id = game.gameId.toLowerCase();
  if (id === 'mini_roulette') return '/images/games/mini-roulette.svg';
  if (id === 'road_crossing') return '/images/games/road-crossing.svg';
  if (id.startsWith('wingo_') || name.includes('win go')) return '/images/games/wingo.png';
  if (id.startsWith('5d_') || name.startsWith('5d ')) return '/images/games/5d.png';
  if (id.startsWith('k3_') || name.startsWith('k3 ')) return '/images/games/k3.png';
  if (name.includes('aviator') || id.includes('aviator')) return '/images/games/Aviator.webp';
  if (name.includes('7up') || name.includes('7 up') || id.includes('7up')) return '/images/games/7down.webp';
  return game.iconUrl || null;
};

const PosterImage: React.FC<{ src: string | null; alt: string; fallback: string }> = ({ src, alt, fallback }) => {
  const [failed, setFailed] = useState(false);
  if (!src || failed) {
    return <div className="grid h-full w-full place-items-center text-5xl" aria-hidden>{fallback}</div>;
  }
  return (
    <img
      src={src} alt={alt} loading="lazy" decoding="async" draggable={false}
      onError={() => setFailed(true)}
      className="h-full w-full select-none object-cover object-center transition-transform duration-500 ease-out group-hover:scale-105"
    />
  );
};

export const GameGrid: React.FC<GameGridProps> = ({ games, title = 'All games', showFilters = true }) => {
  const { isAuthenticated } = useAuth();
  const navigate = useNavigate();
  const [category, setCategory] = useState('ALL');
  const [provider, setProvider] = useState('ALL');
  const [query, setQuery] = useState('');
  const [activeGame, setActiveGame] = useState<GameItem | null>(null);
  const availableGames = useMemo(() => games.filter((g) => !/^(moto_|motorace_)/i.test(g.gameId)), [games]);

  const categories = useMemo(
    () => ['ALL', 'HOT', ...Array.from(new Set(availableGames.map((g) => g.category.toUpperCase()).filter((c) => c !== 'HOT')))],
    [availableGames]
  );
  const providers = useMemo(() => ['ALL', ...Array.from(new Set(availableGames.map((g) => g.provider.toUpperCase())))], [availableGames]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const matching = availableGames.filter((g) => {
      const okCat = category === 'ALL' || (category === 'HOT' ? g.isHot : g.category.toUpperCase() === category);
      const okProv = provider === 'ALL' || g.provider.toUpperCase() === provider;
      const okSearch = !q || g.gameName.toLowerCase().includes(q) || g.provider.toLowerCase().includes(q);
      return okCat && okProv && okSearch;
    });
    return category === 'LOTTERY' ? orderLotteryGames(matching) : matching;
  }, [availableGames, category, provider, query]);

  const reset = () => { setCategory('ALL'); setProvider('ALL'); setQuery(''); };

  const handlePlay = (game: GameItem) => {
    if (!isAuthenticated) return navigate('/login');
    if (game.category.toUpperCase() === 'LOTTERY' && game.provider.toUpperCase() === 'INTERNAL') {
      return navigate(`/lottery?game=${encodeURIComponent(game.gameId)}`);
    }
    if (game.gameId.toLowerCase() === 'mini_roulette') return navigate('/mini-roulette');
    if (game.gameId.toLowerCase() === 'road_crossing') return navigate('/road-crossing');
    if (game.gameId.toLowerCase() === 'aviator') return navigate('/aviator');
    setActiveGame(game);
  };

  return (
    <div className="space-y-4">
      {/* Sticky filter bar */}
      <div className={showFilters ? 'sticky top-0 z-30 -mx-3 space-y-3 border-b border-[var(--casino-border)] bg-[var(--casino-surface)]/90 px-3 pb-3 pt-2 backdrop-blur-xl sm:mx-0 sm:rounded-2xl sm:border sm:px-4 sm:pt-3' : ''}>
        <div className="flex items-center gap-2">
          <h2 className="mr-auto flex items-center gap-2 text-lg font-black text-white sm:text-xl">
            {title}
            <span className="rounded-full bg-[#00B86B]/10 px-2 py-0.5 text-[11px] font-black text-[#00B86B]">{filtered.length}</span>
          </h2>
          {showFilters && (
            <>
              <div className="relative w-40 sm:w-64">
                <Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-stone-500" />
                <input
                  type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search games"
                  aria-label="Search games"
                  className="h-10 w-full rounded-xl border border-[var(--casino-border)] bg-white/[.05] pl-9 pr-8 text-xs font-medium text-white placeholder-stone-500 outline-none transition focus:border-[#D9AC52]/60 focus:bg-white/[.08]"
                />
                {query && <button aria-label="Clear search" onClick={() => setQuery('')} className="absolute right-2 top-1/2 -translate-y-1/2 rounded-full p-1 text-stone-400 hover:text-white"><X size={13} /></button>}
              </div>
              <select
                aria-label="Provider" value={provider} onChange={(e) => setProvider(e.target.value)}
                className="hidden h-10 rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-3 text-xs font-bold text-stone-200 outline-none focus:border-[#D9AC52]/60 sm:block"
              >
                {providers.map((p) => <option key={p} value={p}>{p === 'ALL' ? 'All providers' : p}</option>)}
              </select>
            </>
          )}
        </div>

        {showFilters && (
          <>
            <div role="tablist" aria-label="Game categories" className="-mx-3 flex gap-2 overflow-x-auto px-3 [scrollbar-width:none] sm:mx-0 sm:px-0 [&::-webkit-scrollbar]:hidden">
              {categories.map((cat) => {
                const on = category === cat;
                return (
                  <button key={cat} role="tab" aria-selected={on} onClick={() => setCategory(cat)}
                    className={`flex h-10 shrink-0 items-center gap-1.5 rounded-full px-4 text-xs font-black capitalize transition active:scale-95 ${on ? 'bg-gradient-to-b from-[#ffe497] to-[#d9a23b] text-[#3d2a08] shadow-[0_6px_18px_rgba(245,196,81,.25)]' : 'border border-[var(--casino-border)] bg-white/[.04] text-stone-300 hover:bg-white/[.09]'}`}>
                    <span aria-hidden>{CAT_ICON[cat] || '🎲'}</span>{cat.toLowerCase()}
                  </button>
                );
              })}
            </div>
            <select
              aria-label="Provider" value={provider} onChange={(e) => setProvider(e.target.value)}
              className="h-10 w-full rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-3 text-xs font-bold text-stone-200 outline-none focus:border-[#D9AC52]/60 sm:hidden"
            >
              {providers.map((p) => <option key={p} value={p}>{p === 'ALL' ? 'All providers' : p}</option>)}
            </select>
          </>
        )}
      </div>

      {filtered.length === 0 ? (
        <div className="rounded-3xl border border-[var(--casino-border)] bg-white/[.03] p-12 text-center">
          <p className="text-4xl" aria-hidden>🎰</p>
          <p className="mt-3 font-black text-white">No games match</p>
          <p className="mt-1 text-xs text-stone-400">Try a different search or clear your filters.</p>
          <button onClick={reset} className="mt-4 rounded-xl border border-[#D9AC52]/40 px-4 py-2 text-xs font-black text-[#D9AC52] hover:bg-[#D9AC52]/10">Clear filters</button>
        </div>
      ) : (
        <div className={`grid gap-2.5 sm:gap-4 ${category === 'LOTTERY' ? 'grid-cols-3 sm:grid-cols-4 lg:grid-cols-6' : 'grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6'}`}>
          {filtered.map((game) => {
            const img = getGameImage(game);
            if (/^(wingo_|5d_|k3_)/i.test(game.gameId)) {
              return <LotteryCard key={game.gameId} name={game.gameName} image={img} onClick={() => handlePlay(game)} selected={activeGame?.gameId === game.gameId} />;
            }
            return (
              <button
                type="button" key={game.gameId} onClick={() => handlePlay(game)} aria-pressed={activeGame?.gameId === game.gameId}
                className={`group relative flex w-full flex-col overflow-hidden rounded-2xl border bg-[var(--casino-surface)] text-left shadow-lg shadow-black/30 transition duration-200 hover:-translate-y-1 hover:shadow-[0_12px_30px_rgba(217,172,82,.12)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#D9AC52] active:scale-[.97] ${activeGame?.gameId === game.gameId ? 'border-[#D9AC52] ring-2 ring-[#D9AC52]/50' : 'border-[var(--casino-border)] hover:border-[#D9AC52]/50'}`}
              >
                <div className="relative aspect-[4/5] overflow-hidden bg-[var(--casino-surface)]">
                  <PosterImage
                    src={img} alt={game.gameName}
                    fallback={game.category === 'CRASH' ? '🚀' : game.category === 'SLOT' ? '🎰' : game.category === 'LIVE' || game.category === 'TABLE' ? '♠️' : game.category === 'LOTTERY' ? '🎟️' : '🎲'}
                  />
                  {/* edge fade so badges stay readable on any artwork */}
                  <div aria-hidden className="pointer-events-none absolute inset-0 bg-gradient-to-b from-black/45 via-transparent to-black/35" />
                  <div aria-hidden className="pointer-events-none absolute inset-0 rounded-t-2xl ring-1 ring-inset ring-white/10" />

                  <div className="absolute left-2 top-2 z-10 flex gap-1">
                    {game.isHot && <span className="flex items-center gap-0.5 rounded-full bg-gradient-to-r from-rose-600 to-orange-500 px-2 py-0.5 text-[9px] font-black text-white shadow"><Flame size={10} className="fill-white" />HOT</span>}
                    {game.isNew && <span className="flex items-center gap-0.5 rounded-full bg-[#00B86B] px-2 py-0.5 text-[9px] font-black text-black shadow"><Sparkles size={10} />NEW</span>}
                  </div>
                  <span className="absolute right-2 top-2 z-10 rounded-full bg-black/60 px-2 py-0.5 text-[9px] font-black text-[#00B86B] backdrop-blur">{game.playMode === 'FREE_PLAY' ? 'FREE PLAY' : `${game.rtp}% RTP`}</span>

                  {/* Desktop hover play; always-visible bottom fade for name legibility */}
                  <div className="absolute inset-0 z-20 hidden items-center justify-center bg-black/55 opacity-0 transition-opacity group-hover:opacity-100 sm:flex">
                    <span className="grid h-12 w-12 scale-75 place-items-center rounded-full bg-gradient-to-b from-[#ffe497] to-[#d9a23b] text-[#3d2a08] shadow-xl transition-transform group-hover:scale-100"><Play size={20} className="ml-0.5 fill-current" /></span>
                  </div>
                </div>

                <div className="space-y-2 p-3">
                  <div className="min-w-0">
                    <h3 className="truncate text-[13px] font-black leading-tight text-white group-hover:text-[#D9AC52]">{game.gameName}</h3>
                    <p className="truncate text-[10px] font-semibold text-stone-500">{game.provider}</p>
                  </div>
                  <div className="flex items-center justify-between rounded-lg bg-black/25 px-2 py-1.5 text-[10px] font-bold">
                    {game.playMode === 'FREE_PLAY' ? <span className="text-stone-300">Arcade · No stakes</span> : <>
                      <span className="text-stone-400">Min ₹{game.minBet}</span>
                      <span className="text-[#D9AC52]">Max ₹{game.maxBet}</span>
                    </>}
                  </div>
                </div>
              </button>
            );
          })}
        </div>
      )}

      {activeGame && <GameArenaModal game={activeGame} onClose={() => setActiveGame(null)} />}
    </div>
  );
};
