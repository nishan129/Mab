import React, { useState, useEffect } from 'react';
import { motion } from 'framer-motion';
import { 
  X, 
  History, 
  Coins, 
  Trophy, 
  CheckCircle2, 
  XCircle, 
  Clock, 
  RotateCcw,
  ShieldCheck,
  TrendingUp,
  Filter
} from 'lucide-react';
import { CricketBetItem } from '../../types';
import { cricketService } from '../../services/cricketService';

interface CricketBetHistoryModalProps {
  onClose: () => void;
}

export const CricketBetHistoryModal: React.FC<CricketBetHistoryModalProps> = ({ onClose }) => {
  const [bets, setBets] = useState<CricketBetItem[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [marketFilter, setMarketFilter] = useState<'ALL' | 'TOSS_WINNER' | 'MATCH_WINNER'>('ALL');
  const [statusFilter, setStatusFilter] = useState<'ALL' | 'WON' | 'LOST' | 'PENDING'>('ALL');

  const loadHistory = async () => {
    setIsLoading(true);
    try {
      const res = await cricketService.getMyBets(
        marketFilter === 'ALL' ? undefined : marketFilter,
        statusFilter === 'ALL' ? undefined : statusFilter
      );
      setBets(res.bets || []);
    } catch (e) {
      console.error('Failed to load bet history:', e);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadHistory();
  }, [marketFilter, statusFilter]);

  // Summary Metrics
  const totalWagered = bets.reduce((acc, b) => acc + b.betAmount, 0);
  const totalWon = bets.reduce((acc, b) => acc + b.winAmount, 0);
  const netProfit = totalWon - totalWagered;

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/85 backdrop-blur-md p-0 sm:p-4 overflow-y-auto animate-in fade-in duration-200">
      <motion.div
        initial={{ y: 50, opacity: 0 }}
        animate={{ y: 0, opacity: 1 }}
        exit={{ y: 50, opacity: 0 }}
        className="relative w-full max-w-2xl bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-t-3xl sm:rounded-3xl shadow-2xl overflow-hidden flex flex-col max-h-[92vh]"
      >
        {/* Header */}
        <div className="p-5 sm:p-6 bg-[var(--casino-raised)] border-b border-[var(--casino-border)] flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-2xl bg-gradient-to-tr from-[#f5c451] to-[#e9b949] text-black font-black flex items-center justify-center text-sm shadow-lg shadow-[#f5c451]/20">
              <History className="w-5 h-5 stroke-[2.5]" />
            </div>
            <div>
              <span className="text-[10px] font-black tracking-widest text-[#e9b949] uppercase">
                CRICX VERIFIED LEDGER
              </span>
              <h3 className="text-lg font-black text-white">
                My Cricket Predictions & Bet History
              </h3>
            </div>
          </div>

          <button
            onClick={onClose}
            className="w-9 h-9 rounded-full bg-[var(--casino-raised)] hover:bg-[var(--casino-raised)] text-gray-400 hover:text-white flex items-center justify-center transition-colors border border-[var(--casino-border)]"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Stats Highlights Bar */}
        <div className="grid grid-cols-3 gap-2 p-4 bg-[var(--casino-surface)] border-b border-[var(--casino-border)] text-xs">
          <div className="p-2.5 rounded-xl bg-[var(--casino-raised)] border border-[var(--casino-border)] text-center">
            <span className="text-[10px] text-gray-400 font-bold block">Total Staked</span>
            <strong className="text-white font-black text-sm">₹{totalWagered.toFixed(2)}</strong>
          </div>
          <div className="p-2.5 rounded-xl bg-[var(--casino-raised)] border border-[var(--casino-border)] text-center">
            <span className="text-[10px] text-gray-400 font-bold block">Total Returns</span>
            <strong className="text-[#e9b949] font-black text-sm">₹{totalWon.toFixed(2)}</strong>
          </div>
          <div className="p-2.5 rounded-xl bg-[var(--casino-raised)] border border-[var(--casino-border)] text-center">
            <span className="text-[10px] text-gray-400 font-bold block">Net Profit</span>
            <strong className={`font-black text-sm ${netProfit >= 0 ? 'text-[#f5c451]' : 'text-rose-400'}`}>
              {netProfit >= 0 ? `+₹${netProfit.toFixed(2)}` : `-₹${Math.abs(netProfit).toFixed(2)}`}
            </strong>
          </div>
        </div>

        {/* Filter Pills */}
        <div className="px-5 py-3 bg-[var(--casino-surface)] border-b border-[var(--casino-border)] flex flex-wrap items-center justify-between gap-3 text-xs">
          {/* Market Filter */}
          <div className="flex items-center gap-1.5 overflow-x-auto no-scrollbar">
            {(['ALL', 'TOSS_WINNER', 'MATCH_WINNER'] as const).map((m) => (
              <button
                key={m}
                onClick={() => setMarketFilter(m)}
                className={`px-3 py-1 rounded-xl text-[11px] font-bold transition-all whitespace-nowrap ${
                  marketFilter === m
                    ? 'bg-[#f5c451] text-black shadow-md'
                    : 'bg-[var(--casino-raised)] text-gray-400 hover:text-white border border-[var(--casino-border)]'
                }`}
              >
                {m === 'ALL' ? 'All Markets' : m === 'TOSS_WINNER' ? '🪙 Toss' : '🏆 Match'}
              </button>
            ))}
          </div>

          {/* Status Filter */}
          <div className="flex items-center gap-1.5">
            {(['ALL', 'WON', 'LOST'] as const).map((s) => (
              <button
                key={s}
                onClick={() => setStatusFilter(s)}
                className={`px-3 py-1 rounded-xl text-[11px] font-bold transition-all ${
                  statusFilter === s
                    ? 'bg-[#e9b949] text-black shadow-md'
                    : 'bg-[var(--casino-raised)] text-gray-400 hover:text-white border border-[var(--casino-border)]'
                }`}
              >
                {s === 'ALL' ? 'All' : s}
              </button>
            ))}
          </div>
        </div>

        {/* Bets List */}
        <div className="p-5 space-y-3 overflow-y-auto flex-1">
          {isLoading ? (
            <div className="py-16 flex flex-col items-center justify-center gap-2">
              <div className="w-8 h-8 border-3 border-[#f5c451] border-t-transparent rounded-full animate-spin" />
              <p className="text-xs text-gray-400">Loading bet history...</p>
            </div>
          ) : bets.length > 0 ? (
            bets.map((b) => {
              const isWon = b.status === 'WON';
              const isLost = b.status === 'LOST';
              const isToss = b.marketType === 'TOSS_WINNER';

              return (
                <div
                  key={b.id}
                  className={`p-4 rounded-2xl border transition-all ${
                    isWon
                      ? 'bg-emerald-950/20 border-emerald-500/30'
                      : 'bg-[var(--casino-raised)] border-[var(--casino-border)]'
                  }`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="space-y-1">
                      <div className="flex items-center gap-2">
                        <span className={`text-[10px] font-black px-2 py-0.5 rounded-full border ${
                          isToss
                            ? 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                            : 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                        }`}>
                          {isToss ? '🪙 Toss Winner' : '🏆 Match Winner'}
                        </span>
                        <span className="text-[11px] text-gray-400">
                          {b.placedAt ? new Date(b.placedAt).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : ''}
                        </span>
                      </div>

                      <h4 className="font-extrabold text-sm text-white flex items-center gap-1.5">
                        <span>Selected:</span>
                        <strong className="text-[#f5c451]">{b.selectedTeam}</strong>
                        <span className="text-gray-400 text-xs font-normal">(@ {b.odds.toFixed(2)}x)</span>
                      </h4>

                      {b.winningTeam && (
                        <p className="text-[11px] text-gray-400">
                          Result Winner: <strong className="text-white">{b.winningTeam}</strong>
                        </p>
                      )}
                    </div>

                    <div className="text-right space-y-1">
                      <span className={`inline-flex items-center gap-1 text-[10px] font-black px-2.5 py-0.5 rounded-full ${
                        isWon
                          ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/40'
                          : isLost
                          ? 'bg-gray-800 text-gray-400 border border-gray-700'
                          : 'bg-amber-500/20 text-amber-400'
                      }`}>
                        {isWon ? <CheckCircle2 className="w-3 h-3" /> : isLost ? <XCircle className="w-3 h-3" /> : <Clock className="w-3 h-3" />}
                        <span>{b.status}</span>
                      </span>

                      <div className="text-xs">
                        <span className="text-gray-400">Stake: ₹{b.betAmount.toFixed(2)}</span>
                      </div>

                      {isWon && (
                        <div className="text-sm font-black text-[#e9b949]">
                          +₹{b.winAmount.toFixed(2)}
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              );
            })
          ) : (
            <div className="py-16 text-center space-y-3 bg-[var(--casino-surface)] rounded-2xl border border-[var(--casino-border)] p-8">
              <div className="w-12 h-12 rounded-full bg-[var(--casino-raised)] text-gray-400 mx-auto flex items-center justify-center text-xl">
                🏏
              </div>
              <h4 className="text-base font-extrabold text-white">No Predictions Yet</h4>
              <p className="text-xs text-gray-400 max-w-sm mx-auto">
                You haven&apos;t placed any cricket predictions matching this filter. Select an upcoming or live match to place your first wager!
              </p>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="p-4 bg-[var(--casino-surface)] border-t border-[var(--casino-border)] flex items-center justify-between text-[11px] text-gray-400">
          <div className="flex items-center gap-1.5">
            <ShieldCheck className="w-3.5 h-3.5 text-[#e9b949]" />
            <span>Certified Provably Fair RNG & Sportsbook Ledger</span>
          </div>

          <button
            onClick={onClose}
            className="px-5 py-2 rounded-xl bg-[var(--casino-raised)] hover:bg-[var(--casino-raised)] text-white font-bold text-xs transition-colors"
          >
            Close
          </button>
        </div>
      </motion.div>
    </div>
  );
};
