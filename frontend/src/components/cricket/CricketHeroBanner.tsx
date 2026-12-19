import React from 'react';
import { Trophy, Coins } from 'lucide-react';
import { CricketMatch } from '../../types';

interface CricketHeroBannerProps {
  featuredMatch?: CricketMatch;
  showLegacyActions?: boolean;
  onOpenMatch: (match: CricketMatch, initialMarket?: 'TOSS_WINNER' | 'MATCH_WINNER', initialTeam?: string, initialOdds?: number | null) => void;
}

export const CricketHeroBanner: React.FC<CricketHeroBannerProps> = ({ featuredMatch, onOpenMatch, showLegacyActions = true }) => {
  if (!featuredMatch) return null;
  const matchWinnerUnavailable = !featuredMatch.markets.matchWinner.orderPlacementEnabled;
  const tossUnavailable = !featuredMatch.markets.tossWinner.orderPlacementEnabled;

  return (
    <div className="relative rounded-3xl overflow-hidden border border-[var(--casino-border)] bg-[var(--casino-surface)] shadow-2xl">
      {/* Background Stadium Backdrop with Neon Glow Overlay */}
      <div className="absolute inset-0 pointer-events-none">
        <img
          src={featuredMatch.stadiumImage || '/images/cricket/floodlights.jpg'}
          alt="Stadium"
          className="w-full h-full object-cover opacity-25 filter blur-[0.5px]"
        />
        <div className="absolute inset-0 bg-gradient-to-r from-[#101713] via-[#151F19]/90 to-[#101713]/70" />
        <div className="absolute -top-24 -left-24 w-80 h-80 rounded-full bg-[#D9AC52]/15 blur-3xl pointer-events-none" />
        <div className="absolute -bottom-24 -right-24 w-80 h-80 rounded-full bg-[#bf913a]/15 blur-3xl pointer-events-none" />
      </div>

      <div className="relative p-6 sm:p-8 lg:p-10 flex flex-col lg:flex-row lg:items-center justify-between gap-8">
        
        {/* Left Column: Match Details & Pitch Atmosphere */}
        <div className="space-y-4 max-w-xl">
          <div className="flex flex-wrap items-center gap-2">
            <span className="flex items-center gap-1.5 bg-rose-500/20 border border-rose-500/40 text-rose-400 font-black text-xs px-3 py-1 rounded-full uppercase tracking-wider">
              <span className="w-2 h-2 rounded-full bg-rose-500 animate-ping inline-block" />
              <span>LIVE ARENA MATCH</span>
            </span>

            <span className="bg-[var(--casino-raised)] text-gray-300 font-extrabold text-xs px-3 py-1 rounded-full border border-[var(--casino-border)]">
              {featuredMatch.tournament}
            </span>
          </div>

          <div className="space-y-1">
            <h2 className="text-3xl sm:text-4xl lg:text-5xl font-black text-white tracking-tight leading-tight flex flex-wrap items-center gap-3">
              <span>{featuredMatch.home.name}</span>
              <span className="text-[#D9AC52] text-2xl sm:text-3xl">VS</span>
              <span>{featuredMatch.away.name}</span>
            </h2>
            <p className="text-xs sm:text-sm text-gray-300 flex items-center gap-2 pt-1 font-medium">
              <span>🏟️ {featuredMatch.stadium}</span>
              <span>•</span>
              <span className="text-[#bf913a] font-bold">{featuredMatch.liveSummary || 'Live Match Center'}</span>
            </p>
          </div>

          {/* Quick Odds Bar Right On Hero */}
          {showLegacyActions && <div className="pt-2 space-y-2">
            <div className="flex items-center justify-between text-xs font-bold text-gray-300">
              <span className="flex items-center gap-1.5 text-white">
                <Trophy className="w-4 h-4 text-[#bf913a]" />
                <span>Instant Match Winner Markets:</span>
              </span>
              <span className="text-gray-400 text-[11px]">{matchWinnerUnavailable ? 'Odds unavailable' : 'Market open'}</span>
            </div>

            <div className="grid grid-cols-2 gap-3 max-w-md">
              <button
                type="button"
                disabled={matchWinnerUnavailable}
                onClick={() => onOpenMatch(featuredMatch, 'MATCH_WINNER', featuredMatch.home.code, featuredMatch.markets.matchWinner.homeOdds)}
                className="p-3 rounded-2xl bg-gradient-to-r from-[#19251D] to-[#151F19] border border-amber-500/40 hover:border-[#D9AC52] text-white flex items-center justify-between font-black text-xs sm:text-sm shadow-lg shadow-[#D9AC52]/10 active:scale-95 transition-all group"
              >
                <div className="flex items-center gap-2">
                  <img src={featuredMatch.home.logo} alt="" className="w-6 h-6 object-contain" />
                  <span>{featuredMatch.home.code}</span>
                </div>
                <span className="text-[#D9AC52] font-black text-base bg-black/40 px-2 py-0.5 rounded-lg border border-amber-500/30 group-hover:scale-105 transition-transform">
                  {featuredMatch.markets.matchWinner.homeOdds == null ? '—' : `${featuredMatch.markets.matchWinner.homeOdds.toFixed(2)}x`}
                </span>
              </button>

              <button
                type="button"
                disabled={matchWinnerUnavailable}
                onClick={() => onOpenMatch(featuredMatch, 'MATCH_WINNER', featuredMatch.away.code, featuredMatch.markets.matchWinner.awayOdds)}
                className="p-3 rounded-2xl bg-gradient-to-r from-[#19251D] to-[#151F19] border border-amber-500/40 hover:border-[#D9AC52] text-white flex items-center justify-between font-black text-xs sm:text-sm shadow-lg shadow-[#D9AC52]/10 active:scale-95 transition-all group"
              >
                <div className="flex items-center gap-2">
                  <img src={featuredMatch.away.logo} alt="" className="w-6 h-6 object-contain" />
                  <span>{featuredMatch.away.code}</span>
                </div>
                <span className="text-[#D9AC52] font-black text-base bg-black/40 px-2 py-0.5 rounded-lg border border-amber-500/30 group-hover:scale-105 transition-transform">
                  {featuredMatch.markets.matchWinner.awayOdds == null ? '—' : `${featuredMatch.markets.matchWinner.awayOdds.toFixed(2)}x`}
                </span>
              </button>
            </div>
          </div>}
        </div>

        {/* Right Column: Visual Match Card & Live Coin Toss CTA */}
        <div className="flex flex-col items-center justify-center p-6 rounded-3xl bg-[var(--casino-raised)]/80 backdrop-blur-xl border border-[var(--casino-border)] shadow-2xl space-y-4 max-w-sm w-full">
          <div className="flex items-center justify-around w-full">
            <div className="flex flex-col items-center space-y-1">
              <img
                src={featuredMatch.home.logo}
                alt={featuredMatch.home.name}
                className="w-16 h-16 object-contain rounded-2xl p-1 bg-[var(--casino-raised)] border border-amber-500/40 shadow-xl"
              />
              <span className="font-black text-sm text-white">{featuredMatch.home.code}</span>
              <span className="text-xs font-bold text-[#bf913a]">{featuredMatch.home.score || 'Yet to bat'}</span>
            </div>

            <div className="flex flex-col items-center">
              <span className="w-8 h-8 rounded-full bg-[var(--casino-raised)] text-gray-400 font-black text-xs flex items-center justify-center border border-[var(--casino-border)]">
                VS
              </span>
              <span className="text-[10px] text-rose-400 font-extrabold mt-1">{featuredMatch.statusText}</span>
            </div>

            <div className="flex flex-col items-center space-y-1">
              <img
                src={featuredMatch.away.logo}
                alt={featuredMatch.away.name}
                className="w-16 h-16 object-contain rounded-2xl p-1 bg-[var(--casino-raised)] border border-amber-500/40 shadow-xl"
              />
              <span className="font-black text-sm text-white">{featuredMatch.away.code}</span>
              <span className="text-xs font-bold text-gray-300">{featuredMatch.away.score || 'Yet to bat'}</span>
            </div>
          </div>

          {/* Quick Toss Winner Button */}
          {showLegacyActions && <div className="w-full pt-2">
            <button
              disabled={tossUnavailable}
              onClick={() => onOpenMatch(featuredMatch, 'TOSS_WINNER', featuredMatch.home.code, featuredMatch.markets.tossWinner.homeOdds)}
              className="w-full py-3 rounded-2xl bg-gradient-to-r from-amber-500 to-yellow-400 hover:from-amber-400 hover:to-yellow-300 text-black font-black text-xs uppercase tracking-wider shadow-lg shadow-amber-500/20 active:scale-95 transition-all flex items-center justify-center gap-1.5"
            >
              <Coins className="w-4 h-4" />
              <span>{featuredMatch.markets.tossWinner.homeOdds == null ? 'Toss market unavailable' : `Bet on Toss Winner (${featuredMatch.markets.tossWinner.homeOdds.toFixed(2)}x)`}</span>
            </button>
          </div>}
        </div>

      </div>
    </div>
  );
};
