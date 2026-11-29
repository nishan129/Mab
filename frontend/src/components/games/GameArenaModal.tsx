import React, { FormEvent, useState } from 'react';
import { AlertCircle, Coins, X } from 'lucide-react';
import { GameItem } from '../../types';
import { gameService } from '../../services/gameService';
import { useAuth } from '../../context/AuthContext';

interface GameArenaModalProps {
  game: GameItem;
  onClose: () => void;
}

export const GameArenaModal: React.FC<GameArenaModalProps> = ({ game, onClose }) => {
  const { wallet, refreshAccount } = useAuth();
  const [amount, setAmount] = useState('');
  const [response, setResponse] = useState<unknown>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setResponse(null);
    try {
      const result = await gameService.playGame({ gameId: game.gameId, betAmount: Number(amount) });
      setResponse(result);
      void refreshAccount().catch((refreshError) => console.error('Account refresh after game action failed:', refreshError));
    } catch (submitError) {
      setError(submitError instanceof Error ? submitError.message : 'The backend could not process this game action.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-[var(--casino-bg)]/90 p-0 backdrop-blur-xl sm:items-center sm:p-4">
      <section role="dialog" aria-modal="true" aria-labelledby="game-title" className="relative my-auto flex min-h-screen w-full max-w-3xl flex-col overflow-hidden border border-violet-200/15 bg-gradient-to-br from-[#171a30] via-[#111827] to-[#10202b] shadow-[0_24px_100px_rgba(0,0,0,.7)] sm:min-h-0 sm:max-h-[94vh] sm:rounded-[2rem]">
        <header className="flex items-center justify-between gap-3 border-b border-violet-200/10 bg-gradient-to-r from-violet-400/[.08] via-transparent to-cyan-300/[.07] px-4 py-4 sm:px-6">
          <div className="min-w-0">
            <h2 id="game-title" className="truncate text-lg font-black text-white">{game.gameName}</h2>
            <p className="mt-1 text-xs font-medium text-cyan-100/60">{game.provider} <span className="px-1 text-violet-300">·</span> {game.category}</p>
          </div>
          <div className="flex items-center gap-3">
            <div className="flex items-center gap-2 text-xs font-bold text-emerald-200">
              <Coins className="h-4 w-4" />
              <span>Cash ₹{wallet?.cash ?? '—'} · Bonus ₹{wallet?.bonus ?? '—'}</span>
            </div>
            <button type="button" aria-label="Close game" onClick={onClose} className="grid h-10 w-10 place-items-center rounded-xl border border-[var(--casino-border)] text-gray-300 hover:text-white"><X className="h-4 w-4" /></button>
          </div>
        </header>

        <div className="flex-1 space-y-5 overflow-y-auto p-4 sm:p-6">
          <section className="rounded-2xl border border-violet-200/10 bg-gradient-to-br from-violet-400/[.07] via-black/10 to-cyan-300/[.05] p-4">
            <div className="mb-3 flex items-center gap-3"><span className="grid h-10 w-10 place-items-center rounded-xl border border-amber-200/15 bg-amber-300/[.09] text-amber-200"><Coins className="h-5 w-5" /></span><div><h3 className="font-bold text-white">Backend game action</h3><p className="mt-0.5 text-xs text-slate-400">Game rules, validation, processing, and results are handled by the game service.</p></div></div>
            <p className="inline-flex rounded-lg border border-cyan-200/10 bg-cyan-300/[.05] px-2.5 py-1.5 text-xs text-cyan-100/80">Backend stake range: ₹{game.minBet}–₹{game.maxBet}</p>
            <form onSubmit={(event) => void submit(event)} className="mt-4 flex flex-col gap-3 sm:flex-row">
              <label className="flex-1 text-xs font-semibold text-gray-300">
                Bet amount
                <input type="number" inputMode="decimal" step="any" required value={amount} onChange={(event) => setAmount(event.target.value)} className="mt-1.5 h-11 w-full rounded-xl border border-violet-200/10 bg-[#0d1422] px-3 text-sm text-white outline-none transition focus:border-cyan-300/50 focus:ring-2 focus:ring-cyan-300/10" />
              </label>
              <button type="submit" disabled={busy} className="mt-auto min-h-11 rounded-xl bg-gradient-to-r from-cyan-300 via-sky-300 to-violet-300 px-6 text-sm font-black text-[#101525] shadow-lg shadow-cyan-950/20 transition hover:brightness-110 disabled:opacity-50">{busy ? 'Processing…' : 'Send to game service'}</button>
            </form>
          </section>

          {error && <p role="alert" className="flex items-center gap-2 rounded-xl border border-rose-400/25 bg-rose-500/10 p-3 text-xs text-rose-200"><AlertCircle className="h-4 w-4 shrink-0" />{error}</p>}
          {response !== null && <section className="rounded-2xl border border-emerald-200/15 bg-gradient-to-br from-emerald-300/[.08] to-cyan-300/[.04] p-4">
            <h3 className="mb-3 font-bold text-emerald-100">Backend response</h3>
            <pre className="overflow-x-auto whitespace-pre-wrap break-words text-xs text-emerald-100/80">{JSON.stringify(response, null, 2)}</pre>
          </section>}
        </div>
      </section>
    </div>
  );
};
