import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ChevronRight, Zap } from 'lucide-react';
import { LotteryCard } from '../games/LotteryCard';
import { gameService } from '../../services/gameService';
import { GameItem } from '../../types';
import { orderLotteryGames } from '../../utils/lotteryGameOrder';

const imageFor = (game: GameItem) => {
  const name = game.gameName.toLowerCase();
  const id = game.gameId.toLowerCase();
  if (id.startsWith('wingo_') || name.includes('win go')) return '/images/games/wingo.png';
  if (id.startsWith('5d_') || name.startsWith('5d ')) return '/images/games/5d.png';
  if (id.startsWith('k3_') || name.startsWith('k3 ')) return '/images/games/k3.png';
  return game.iconUrl || null;
};

/** Home lottery cards are populated from the backend game catalog. */
export const LotteryShowcase: React.FC = () => {
  const [games, setGames] = useState<GameItem[]>([]);

  useEffect(() => {
    let active = true;
    gameService.getGameList({ category: 'LOTTERY' })
      .then((response) => { if (active) setGames(orderLotteryGames((response.games || []).filter((game) => !/^(moto_|motorace_)/i.test(game.gameId)))); })
      .catch(() => { if (active) setGames([]); });
    return () => { active = false; };
  }, []);

  if (games.length === 0) return null;

  return (
    <section aria-labelledby="lottery-title" className="relative overflow-hidden rounded-3xl border border-[var(--casino-border)] bg-gradient-to-br from-[#19251D] via-[#151F19] to-[#101713] p-3 shadow-[0_20px_60px_rgba(0,0,0,.28)] sm:p-6">
      <div aria-hidden className="pointer-events-none absolute -right-16 -top-20 h-56 w-56 rounded-full bg-emerald-500/10 blur-3xl" />
      <div className="mb-3 flex items-center justify-between gap-3 px-1">
        <h2 id="lottery-title" className="relative flex items-center gap-2 text-lg font-black text-white sm:text-2xl">
          <span className="grid h-8 w-8 place-items-center rounded-xl border border-amber-200/20 bg-gradient-to-br from-amber-300 to-orange-500 text-[#3d2a08] shadow-lg shadow-orange-900/20"><Zap size={15} className="fill-current" /></span>
          Lottery games
        </h2>
        <Link to="/lottery" className="relative flex shrink-0 items-center gap-0.5 rounded-xl border border-amber-300/20 bg-amber-300/[.07] px-3 py-2 text-xs font-black text-amber-200 transition hover:bg-amber-300/[.13] active:scale-95">
          View all <ChevronRight size={14} />
        </Link>
      </div>
      <div className="grid grid-cols-3 gap-2 sm:grid-cols-4 sm:gap-3 lg:grid-cols-5">
        {games.map((game) => (
          <LotteryCard key={game.gameId} name={game.gameName} image={imageFor(game)} to={`/lottery?game=${encodeURIComponent(game.gameId)}`} />
        ))}
      </div>
    </section>
  );
};
