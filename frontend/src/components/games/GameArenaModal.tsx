import React from 'react';
import { Coins, X } from 'lucide-react';
import { GameItem } from '../../types';
import { useAuth } from '../../context/AuthContext';

interface GameArenaModalProps {
  game: GameItem;
  onClose: () => void;
}

export const GameArenaModal: React.FC<GameArenaModalProps> = ({ game, onClose }) => {
  const { wallet } = useAuth();

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-[var(--casino-bg)]/90 p-0 backdrop-blur-xl sm:items-center sm:p-4">
      <section role="dialog" aria-modal="true" aria-labelledby="game-title" className="relative my-auto flex min-h-screen w-full max-w-3xl flex-col overflow-hidden border border-[var(--casino-border)] bg-gradient-to-br from-[#19251D] via-[#151F19] to-[#101713] shadow-[0_24px_100px_rgba(0,0,0,.7)] sm:min-h-0 sm:max-h-[94vh] sm:rounded-[2rem]">
        <header className="flex items-center justify-between gap-3 border-b border-[var(--casino-border)] bg-gradient-to-r from-amber-400/[.08] via-transparent to-emerald-400/[.07] px-4 py-4 sm:px-6">
          <div className="min-w-0">
            <h2 id="game-title" className="truncate text-lg font-black text-white">{game.gameName}</h2>
            <p className="mt-1 text-xs font-medium text-slate-300">{game.provider} <span className="px-1 text-amber-300">·</span> {game.category}</p>
          </div>
          <div className="flex items-center gap-3">
            <div className="flex items-center gap-2 text-xs font-bold text-emerald-200"><Coins className="h-4 w-4" /><span>Cash ₹{wallet?.cash ?? '—'} · Bonus ₹{wallet?.bonus ?? '—'}</span></div>
            <button type="button" aria-label="Close game" onClick={onClose} className="grid h-10 w-10 place-items-center rounded-xl border border-[var(--casino-border)] text-gray-300 hover:text-white"><X className="h-4 w-4" /></button>
          </div>
        </header>
        <div className="flex flex-1 items-center justify-center p-6 sm:p-10">
          <div className="max-w-md text-center">
            <h3 className="text-2xl font-black text-white">Coming soon</h3>
            <p className="mt-3 text-sm leading-6 text-slate-300">{game.gameName} is not available to play yet. Check back later.</p>
          </div>
        </div>
      </section>
    </div>
  );
};
