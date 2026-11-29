import React, { useState } from 'react';
import { AlertCircle, CheckCircle2, Clock, Sparkles, Trophy, Users, Zap } from 'lucide-react';
import { FantasyMatchCard } from '../../types';
import { fantasyService } from '../../services/fantasyService';
import { useAuth } from '../../context/AuthContext';

interface FantasyCardProps {
  card: FantasyMatchCard;
  onJoinSuccess?: () => void;
}

export const FantasyCard: React.FC<FantasyCardProps> = ({ card, onJoinSuccess }) => {
  const { isAuthenticated, refreshAccount } = useAuth();
  const [showJoin, setShowJoin] = useState(false);
  const [showSpin, setShowSpin] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const join = async () => {
    if (!isAuthenticated) { setError('Log in to enter this contest.'); return; }
    setBusy(true);
    setError(null);
    try {
      const response = await fantasyService.joinContest({ contestId: card.mega.megaPoolId });
      setMessage(response.status || 'Contest request completed.');
      await refreshAccount();
      onJoinSuccess?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not join contest.');
    } finally { setBusy(false); }
  };

  const spin = async () => {
    if (!isAuthenticated) { setError('Log in to request a free pass.'); return; }
    setBusy(true);
    setError(null);
    try {
      const response = await fantasyService.spinFreePass();
      setMessage(response.message);
      await refreshAccount();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Free pass request failed.');
    } finally { setBusy(false); }
  };

  return (
    <div className="group relative min-w-0 overflow-hidden rounded-3xl border border-indigo-300/15 bg-gradient-to-br from-[#171b37] via-[#111629] to-[#101a24] p-4 shadow-[0_18px_50px_rgba(5,8,25,.42)] transition hover:border-indigo-300/35 sm:p-5">
      <div aria-hidden className="pointer-events-none absolute -right-16 -top-20 h-52 w-52 rounded-full bg-violet-500/15 blur-3xl" />
      <div className="relative flex flex-wrap items-center justify-between gap-2 border-b border-white/10 pb-4 text-xs">
        <span className="max-w-full truncate rounded-full border border-violet-300/20 bg-violet-400/10 px-3 py-1 font-extrabold text-violet-200">{card.match.competitionName}</span>
        <div className="flex items-center gap-1.5 rounded-full border border-cyan-300/15 bg-cyan-300/[.07] px-2.5 py-1 font-semibold text-cyan-100"><Clock className="h-3.5 w-3.5 text-cyan-300" />{card.variant}</div>
      </div>

      <div className="relative my-4 flex items-center justify-between gap-2 rounded-2xl border border-white/[.06] bg-gradient-to-r from-cyan-950/40 via-slate-900/70 to-fuchsia-950/40 px-3 py-4">
        <div className="flex min-w-0 items-center gap-2.5"><div className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl border border-cyan-200/20 bg-gradient-to-br from-cyan-300/25 to-blue-500/15 text-sm font-black text-cyan-100 shadow-lg shadow-cyan-950/30">{card.match.home.shortName}</div><div className="min-w-0"><strong className="block truncate text-base font-black text-white">{card.match.home.shortName}</strong><span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">Home</span></div></div>
        <span className="rounded-full border border-white/10 bg-white/5 px-2 py-1 text-[10px] font-black text-slate-300">VS</span>
        <div className="flex min-w-0 flex-row-reverse items-center gap-2.5 text-right"><div className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl border border-fuchsia-200/20 bg-gradient-to-br from-fuchsia-300/25 to-violet-500/15 text-sm font-black text-fuchsia-100 shadow-lg shadow-fuchsia-950/30">{card.match.away.shortName}</div><div className="min-w-0"><strong className="block truncate text-base font-black text-white">{card.match.away.shortName}</strong><span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">Away</span></div></div>
      </div>

      <div className="relative my-2 rounded-2xl border border-amber-300/15 bg-gradient-to-br from-amber-300/[.09] via-[#202032] to-emerald-400/[.07] p-3.5">
        <div className="mb-2 flex items-center justify-between gap-3">
          <div><span className="block text-[10px] font-bold uppercase tracking-wider text-amber-100/60">Prize pool</span><strong className="mt-1 flex items-center gap-1 text-xl font-black text-amber-200"><Trophy className="h-5 w-5 text-amber-300" />₹{card.mega.currentPrizePool.amount}</strong></div>
          <div className="text-right"><span className="block text-[10px] font-bold uppercase tracking-wider text-emerald-100/60">First place</span><strong className="mt-1 block text-lg font-black text-emerald-300">₹{card.mega.firstPlacePrize.amount}</strong></div>
        </div>
        <div className="flex items-center justify-between border-t border-white/[.07] pt-2 text-[10px] font-semibold text-slate-400"><span className="flex items-center gap-1"><Users className="h-3 w-3 text-cyan-300" />{card.mega.filledSpots} spots filled</span><span>{card.mega.maxSpots} total</span></div>
      </div>

      {error && <p role="alert" className="mt-3 flex items-center gap-2 text-xs text-rose-300"><AlertCircle className="h-4 w-4" />{error}</p>}
      {message && <p role="status" className="mt-3 flex items-center gap-2 text-xs text-emerald-300"><CheckCircle2 className="h-4 w-4" />{message}</p>}

      <div className="flex items-center gap-2 pt-2">
        {card.viewer.freePassAvailable && <button onClick={() => { setShowSpin(true); setMessage(null); setError(null); }} className="flex items-center gap-1.5 rounded-2xl border border-violet-300/25 bg-violet-400/10 px-3 py-2.5 text-xs font-black text-violet-100 transition hover:bg-violet-400/20"><Sparkles className="h-4 w-4 text-violet-300" /><span>Free Pass</span></button>}
        <button onClick={() => { setShowJoin(true); setMessage(null); setError(null); }} className="flex flex-1 items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-amber-300 via-amber-400 to-orange-400 px-4 py-2.5 text-sm font-extrabold text-[#251605] shadow-lg shadow-amber-500/20 transition-all hover:brightness-110 active:scale-95"><Zap className="h-4 w-4 fill-current" />Join For ₹{card.mega.entryFee.amount}</button>
      </div>

      {(showJoin || showSpin) && <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#080918]/85 p-4 backdrop-blur-md">
        <div role="dialog" aria-modal="true" className="w-full max-w-sm space-y-4 rounded-3xl border border-violet-200/20 bg-gradient-to-br from-[#202043] via-[#17192f] to-[#10222c] p-6 text-center shadow-[0_24px_100px_rgba(0,0,0,.7)]">
          <div className="mx-auto grid h-12 w-12 place-items-center rounded-2xl border border-amber-200/20 bg-gradient-to-br from-amber-300/20 to-orange-500/10 text-amber-200">{showJoin ? <Trophy className="h-5 w-5" /> : <Sparkles className="h-5 w-5" />}</div>
          <h3 className="text-lg font-black text-white">{showJoin ? 'Join contest?' : 'Request free pass?'}</h3>
          <p className="text-xs leading-relaxed text-slate-300">{showJoin ? `The backend will process entry for ${card.match.displayName}. Entry fee: ₹${card.mega.entryFee.amount}.` : 'The backend will process your free pass request.'}</p>
          {error && <p role="alert" className="text-xs text-rose-300">{error}</p>}
          {message && <p role="status" className="text-xs text-emerald-300">{message}</p>}
          <button onClick={() => void (showJoin ? join() : spin())} disabled={busy} className="w-full rounded-2xl bg-gradient-to-r from-amber-300 to-orange-400 py-3 text-sm font-black text-[#251605] shadow-lg shadow-amber-500/15 disabled:opacity-60">{busy ? 'Sending…' : showJoin ? 'Send join request' : 'Send request'}</button>
          <button onClick={() => { setShowJoin(false); setShowSpin(false); }} className="w-full pt-1 text-xs font-bold text-gray-400 hover:text-white">Close</button>
        </div>
      </div>}
    </div>
  );
};
