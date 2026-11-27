import React from 'react';
import { Link } from 'react-router-dom';
import { ChevronRight, Zap } from 'lucide-react';
import { LotteryCard } from '../games/LotteryCard';

const IMG = { wingo: '/images/games/wingo.png', '5d': '/images/games/5d.png', k3: '/images/games/k3.png', moto: '/images/games/motorace.png' };

const ROUNDS = [
  { name: 'Win Go 30s', image: IMG.wingo, game: 'wingo_30s' },
  { name: 'Win Go 1Min', image: IMG.wingo, game: 'wingo_1min' },
  { name: 'Win Go 3Min', image: IMG.wingo, game: 'wingo_3min' },
  { name: 'Win Go 5Min', image: IMG.wingo, game: 'wingo_5min' },
  { name: '5D 1Min', image: IMG['5d'], game: '5d_1min' },
  { name: '5D 3Min', image: IMG['5d'], game: '5d_3min' },
  { name: 'K3 1Min', image: IMG.k3, game: 'k3_1min' },
  { name: 'K3 3Min', image: IMG.k3, game: 'k3_3min' },
  { name: 'MotoRace 1Min', image: IMG.moto, game: 'motorace_1min' },
];

/** Drop-in replacement for the "Lottery games" <section> in HomePage. */
export const LotteryShowcase: React.FC = () => (
  <section aria-labelledby="lottery-title" className="rounded-3xl border border-[var(--casino-border)] bg-gradient-to-b from-[#2a261e] to-[#1a1814] p-3 sm:p-6">
    <div className="mb-3 flex items-center justify-between gap-3 px-1">
      <h2 id="lottery-title" className="flex items-center gap-2 text-lg font-black text-white sm:text-2xl">
        <span className="grid h-7 w-7 place-items-center rounded-lg bg-gradient-to-br from-[#ffe497] to-[#e0912f] text-[#3d2a08]"><Zap size={15} className="fill-current" /></span>
        Lottery games
      </h2>
      <Link to="/lottery" className="flex shrink-0 items-center gap-0.5 text-xs font-black text-[#f6c25b] active:scale-95">
        View all <ChevronRight size={14} />
      </Link>
    </div>
    <div className="grid grid-cols-3 gap-2 sm:grid-cols-4 sm:gap-3 lg:grid-cols-5">
      {ROUNDS.map((g) => (
        <LotteryCard key={g.game} name={g.name} image={g.image} to={`/lottery?game=${g.game}`} />
      ))}
    </div>
  </section>
);