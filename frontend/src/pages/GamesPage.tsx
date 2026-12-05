import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { ChevronRight, RotateCw, Zap } from 'lucide-react';
import { GameGrid } from '../components/games/GameGrid';
import { LotteryCard } from '../components/games/LotteryCard';
import { gameService } from '../services/gameService';
import { GameItem } from '../types';
import { orderLotteryGames } from '../utils/lotteryGameOrder';

const posterFor = (g: GameItem) => {
  const id = g.gameId.toLowerCase();
  if (id.startsWith('wingo_')) return '/images/games/wingo.png';
  if (id.startsWith('5d_')) return '/images/games/5d.png';
  if (id.startsWith('k3_')) return '/images/games/k3.png';
  return g.iconUrl || null;
};

const SkeletonGrid: React.FC = () => (
  <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 sm:gap-4" aria-hidden>
    {Array.from({ length: 10 }, (_, i) => (
      <div key={i} className="overflow-hidden rounded-2xl border border-[var(--casino-border)] bg-[var(--casino-surface)]">
        <div className="aspect-[4/5] animate-pulse bg-white/[.05]" />
        <div className="space-y-2 p-3"><div className="h-3 w-3/4 animate-pulse rounded bg-white/[.07]" /><div className="h-2.5 w-1/2 animate-pulse rounded bg-white/[.05]" /></div>
      </div>
    ))}
  </div>
);

export const GamesPage: React.FC = () => {
  const [games, setGames] = useState<GameItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const fetchGames = useCallback(async () => {
    setIsLoading(true);
    setLoadError(null);
    try {
      const res = await gameService.getGameList();
      if (!Array.isArray(res?.games)) throw new Error('The game catalog response was unavailable.');
      setGames(orderLotteryGames(res.games.filter((game) => !/^(moto_|motorace_)/i.test(game.gameId))));
    } catch (error) {
      console.error('Failed to load games:', error);
      setLoadError(error instanceof Error ? error.message : 'Could not load the game catalog.');
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => { void fetchGames(); }, [fetchGames]);

  const fastRounds = useMemo(
    () => orderLotteryGames(games.filter((g) => g.category.toUpperCase() === 'LOTTERY' && g.provider.toUpperCase() === 'INTERNAL')).slice(0, 10),
    [games]
  );
  const providerCount = useMemo(() => new Set(games.map((g) => g.provider.toUpperCase())).size, [games]);

  return (
    <div className="min-h-screen bg-[var(--casino-bg)] pb-28 text-stone-100">
      {/* ambient glow */}
      <div aria-hidden className="pointer-events-none absolute inset-x-0 top-0 h-72 bg-[radial-gradient(ellipse_at_top,rgba(245,196,81,.16),transparent_65%)]" />

      <div className="relative mx-auto max-w-7xl space-y-6 px-3 pt-5 sm:space-y-8 sm:px-6 sm:pt-8 lg:px-8">
        {/* Header */}
        <header className="flex items-end justify-between gap-4">
          <div className="min-w-0">
            <h1 className="text-3xl font-black leading-none tracking-tight sm:text-5xl">
              Play <span className="bg-gradient-to-r from-[#ffe9a8] via-[#D9AC52] to-[#ff8a3d] bg-clip-text text-transparent">now</span>
            </h1>
            <p className="mt-2 max-w-md text-sm text-stone-400">Fast rounds, crash, slots and live tables. Pick a game and place your bet.</p>
          </div>
          {!isLoading && !loadError && (
            <div className="flex shrink-0 gap-2">
              <div className="rounded-2xl border border-[var(--casino-border)] bg-white/[.04] px-3 py-2 text-center backdrop-blur">
                <p className="text-lg font-black leading-none text-[#D9AC52] sm:text-2xl">{games.length}</p>
                <p className="mt-1 text-[10px] font-semibold text-stone-400">Games</p>
              </div>
              <div className="rounded-2xl border border-[var(--casino-border)] bg-white/[.04] px-3 py-2 text-center backdrop-blur">
                <p className="text-lg font-black leading-none text-[#00B86B] sm:text-2xl">{providerCount}</p>
                <p className="mt-1 text-[10px] font-semibold text-stone-400">Providers</p>
              </div>
            </div>
          )}
        </header>

        {isLoading ? (
          <SkeletonGrid />
        ) : loadError ? (
          <section role="alert" className="mx-auto max-w-md rounded-3xl border border-rose-400/20 bg-rose-500/[.06] p-8 text-center">
            <p className="text-lg font-black text-rose-100">Games didn’t load</p>
            <p className="mt-1 text-sm text-stone-400">{loadError}</p>
            <button onClick={() => void fetchGames()} className="mt-5 inline-flex items-center gap-2 rounded-xl bg-gradient-to-b from-[#ffe497] to-[#d9a23b] px-5 py-2.5 text-sm font-black text-[#3d2a08] shadow-lg active:scale-95">
              <RotateCw size={15} /> Try again
            </button>
          </section>
        ) : (
          <>
            {/* Fast rounds rail */}
            {fastRounds.length > 0 && (
              <section aria-labelledby="fast-rounds" className="space-y-3">
                <div className="flex items-center justify-between">
                  <h2 id="fast-rounds" className="flex items-center gap-2 text-lg font-black sm:text-xl">
                    <span className="grid h-7 w-7 place-items-center rounded-lg bg-gradient-to-br from-[#ffe497] to-[#e0912f] text-[#3d2a08]"><Zap size={15} className="fill-current" /></span>
                    Fast rounds
                    <span className="flex items-center gap-1 rounded-full bg-rose-500/15 px-2 py-0.5 text-[10px] font-black text-rose-300"><span className="h-1.5 w-1.5 animate-pulse rounded-full bg-rose-400" />LIVE</span>
                  </h2>
                  <Link to="/lottery" className="flex items-center gap-0.5 text-xs font-bold text-[#D9AC52] hover:text-white">See all <ChevronRight size={14} /></Link>
                </div>
                <div className="-mx-3 flex snap-x snap-mandatory gap-3 overflow-x-auto px-3 pb-2 sm:mx-0 sm:px-0 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
                  {fastRounds.map((g) => (
                    <div key={g.gameId} className="w-[112px] shrink-0 snap-start sm:w-40">
                      <LotteryCard name={g.gameName} image={posterFor(g)} to={`/lottery?game=${encodeURIComponent(g.gameId)}`} />
                    </div>
                  ))}
                </div>
              </section>
            )}

            <GameGrid games={games} title="All games" showFilters />
          </>
        )}
      </div>
    </div>
  );
};
