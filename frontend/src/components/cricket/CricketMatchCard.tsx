import React from 'react';
import { motion } from 'framer-motion';
import { 
  Trophy, 
  Coins, 
  MapPin, 
  Clock, 
  CheckCircle2, 
  Zap,
  ArrowRight,
  Sparkles
} from 'lucide-react';
import { CricketMatch } from '../../types';

interface CricketMatchCardProps {
  match: CricketMatch;
  onOpenMatch: (match: CricketMatch, initialMarket?: 'TOSS_WINNER' | 'MATCH_WINNER', initialTeam?: string, initialOdds?: number | null) => void;
  onOpenFantasy?: (match: CricketMatch) => void;
}

export const CricketMatchCard: React.FC<CricketMatchCardProps> = ({ match, onOpenMatch, onOpenFantasy }) => {
  const isLive = match.category === 'LIVE';
  const isCompleted = match.category === 'COMPLETED';
  const isStale = match.category === 'STALE';
  const tossUnavailable = !match.markets.tossWinner.orderPlacementEnabled;
  const matchUnavailable = !isLive && !match.markets.matchWinner.orderPlacementEnabled;

  return (
    <motion.div
      initial={{ opacity: 0, y: 15 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true }}
      transition={{ duration: 0.3 }}
      className="group relative rounded-3xl overflow-hidden bg-[var(--casino-surface)] border border-[var(--casino-border)] hover:border-[#D9AC52]/40 shadow-xl hover:shadow-[#D9AC52]/10 transition-all duration-300 flex flex-col justify-between h-full"
    >
      {/* Stadium Atmosphere Backdrop */}
      <div className="absolute inset-0 h-36 overflow-hidden pointer-events-none opacity-20 group-hover:opacity-30 transition-opacity">
        <img
          src={match.stadiumImage}
          alt={match.stadium}
          className="w-full h-full object-cover filter blur-[1px] scale-105 group-hover:scale-110 transition-transform duration-700"
        />
        <div className="absolute inset-0 bg-gradient-to-b from-transparent via-[#0a0f1d]/85 to-[#0a0f1d]" />
      </div>

      {/* Main Card Content */}
      <div className="relative p-4 sm:p-5 flex flex-col space-y-4 flex-1">
        
        {/* Header Bar */}
        <div className="flex items-center justify-between gap-2 border-b border-[var(--casino-border)] pb-2.5">
          <span className="font-extrabold text-white text-xs truncate max-w-[190px] sm:max-w-xs">
            {match.tournament}
          </span>

          <div className="shrink-0">
            {isLive ? (
              <span className="inline-flex items-center gap-1 bg-rose-500/15 border border-rose-500/40 text-rose-400 font-black text-[10px] px-2 py-0.5 rounded-full">
                <span className="w-1.5 h-1.5 rounded-full bg-rose-500 animate-ping" />
                <span>LIVE</span>
              </span>
            ) : isCompleted ? (
              <span className="bg-gray-800 text-gray-300 font-bold text-[10px] px-2 py-0.5 rounded-full border border-gray-700">
                FINAL
              </span>
            ) : isStale ? (
              <span className="bg-amber-950/40 text-amber-300 font-bold text-[10px] px-2 py-0.5 rounded-full border border-amber-700/50">
                DATA STALE
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 bg-[#D9AC52]/10 border border-[#D9AC52]/30 text-[#D9AC52] font-black text-[10px] px-2 py-0.5 rounded-full">
                <Clock className="w-3 h-3" />
                <span>{match.statusText}</span>
              </span>
            )}
          </div>
        </div>

        {/* Stadium Location & Start Time */}
        <div className="flex items-center justify-between text-[11px] text-gray-400 -mt-1">
          <div className="flex items-center gap-1 truncate max-w-[180px] sm:max-w-xs">
            <MapPin className="w-3 h-3 text-amber-400 shrink-0" />
            <span className="truncate">{match.stadium}</span>
          </div>
          <span className="text-gray-400 font-medium shrink-0 text-[10px] sm:text-[11px]">
            {match.startTime}
          </span>
        </div>

        {/* Teams Matchup Scoreboard */}
        <div 
          onClick={() => onOpenMatch(match)}
          className="p-3 rounded-2xl bg-[var(--casino-raised)]/90 border border-[var(--casino-border)] hover:border-[#D9AC52]/40 cursor-pointer transition-all space-y-2.5 shadow-inner"
          title="Click to open betting interface"
        >
          {/* Home Team Row */}
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2.5 min-w-0">
              <img
                src={match.home.logo}
                alt={match.home.name}
                className="w-8 h-8 sm:w-9 sm:h-9 rounded-xl p-0.5 bg-[var(--casino-raised)] border border-[var(--casino-border)] shrink-0 object-contain"
              />
              <div className="min-w-0">
                <h4 className="font-black text-xs sm:text-sm text-white truncate leading-tight">
                  {match.home.name}
                </h4>
                <span className="text-[10px] text-gray-400 font-semibold">{match.home.code}</span>
              </div>
            </div>

            <div className="text-right shrink-0">
              <span className="text-xs sm:text-sm font-black text-[#bf913a]">
                {match.home.score || 'Yet to bat'}
              </span>
            </div>
          </div>

          {/* Divider */}
          <div className="flex items-center justify-between border-t border-[var(--casino-border)] pt-1.5 text-[10px] text-gray-500 font-extrabold uppercase">
            <span>VS</span>
            <span className="text-amber-400">{match.matchType || 'T20'} MATCH</span>
          </div>

          {/* Away Team Row */}
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2.5 min-w-0">
              <img
                src={match.away.logo}
                alt={match.away.name}
                className="w-8 h-8 sm:w-9 sm:h-9 rounded-xl p-0.5 bg-[var(--casino-raised)] border border-[var(--casino-border)] shrink-0 object-contain"
              />
              <div className="min-w-0">
                <h4 className="font-black text-xs sm:text-sm text-white truncate leading-tight">
                  {match.away.name}
                </h4>
                <span className="text-[10px] text-gray-400 font-semibold">{match.away.code}</span>
              </div>
            </div>

            <div className="text-right shrink-0">
              <span className="text-xs sm:text-sm font-black text-gray-300">
                {match.away.score || 'Yet to bat'}
              </span>
            </div>
          </div>
        </div>

        {/* Live Commentary Summary (if available) */}
        {match.liveSummary && (
          <div className="p-2 rounded-xl bg-[var(--casino-raised)] border border-[var(--casino-border)] text-[11px] text-amber-200/90 flex items-center gap-2">
            <Zap className="w-3.5 h-3.5 text-[#D9AC52] shrink-0" />
            <span className="min-w-0">
              <span className="block">{match.liveSummary}</span>
              {match.liveDetails && (
                <span className="mt-1 block whitespace-normal text-[10px] font-semibold leading-relaxed text-gray-300">
                  CSK first innings: {match.liveDetails.firstInnings.score} in {match.liveDetails.firstInnings.overs} overs · Innings complete
                  <br />
                  MI batting: {match.liveDetails.batters.map((batter) => `${batter.name} ${batter.runs}${batter.onStrike ? '*' : ''} (${batter.balls})`).join(' · ')}
                  <br />
                  {match.liveDetails.bowler.name}: {match.liveDetails.bowler.wickets}/{match.liveDetails.bowler.runs} ({match.liveDetails.bowler.overs} ov) · {match.liveDetails.matchStatus}
                </span>
              )}
            </span>
          </div>
        )}

        {/* --- MARKETS SECTION --- */}
        <div className="space-y-3 pt-2 border-t border-[var(--casino-border)]">
          
          {/* Section 1: TOSS WINNER */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-[11px]">
              <span className="font-black text-gray-300 uppercase tracking-wider flex items-center gap-1">
                <Coins className="w-3 h-3 text-amber-400" />
                <span>Toss Winner</span>
              </span>
              {match.markets.tossWinner.isSettled ? (
                <span className="text-[10px] font-bold text-emerald-400 flex items-center gap-1">
                  <CheckCircle2 className="w-3 h-3" />
                  Won by {match.markets.tossWinner.winningTeam}
                </span>
              ) : (
                <span className="text-[9px] font-bold text-amber-400 bg-amber-500/10 px-2 py-0.2 rounded-full border border-amber-500/20">
                  {tossUnavailable ? 'Odds unavailable' : 'Market open'}
                </span>
              )}
            </div>

            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                disabled={tossUnavailable}
                onClick={() => onOpenMatch(match, 'TOSS_WINNER', match.home.code, match.markets.tossWinner.homeOdds)}
                className={`p-2 sm:p-2.5 rounded-xl border flex items-center justify-between text-xs font-black transition-all ${
                  tossUnavailable
                    ? match.markets.tossWinner.winningTeam === match.home.code
                      ? 'bg-emerald-950/40 border-emerald-500/50 text-emerald-300'
                      : 'bg-[var(--casino-raised)] border-gray-800 text-gray-500 opacity-60'
                    : 'bg-[var(--casino-raised)] border-[var(--casino-border)] hover:border-[#D9AC52] hover:bg-[var(--casino-raised)] text-white active:scale-95'
                }`}
              >
                <span className="truncate text-[11px] sm:text-xs">{match.home.code}</span>
                <span className="text-[#D9AC52] text-[11px] sm:text-xs bg-black/40 px-1.5 py-0.5 rounded-md border border-amber-500/30">
                  {match.markets.tossWinner.homeOdds == null ? '—' : `${match.markets.tossWinner.homeOdds.toFixed(2)}x`}
                </span>
              </button>

              <button
                type="button"
                disabled={tossUnavailable}
                onClick={() => onOpenMatch(match, 'TOSS_WINNER', match.away.code, match.markets.tossWinner.awayOdds)}
                className={`p-2 sm:p-2.5 rounded-xl border flex items-center justify-between text-xs font-black transition-all ${
                  tossUnavailable
                    ? match.markets.tossWinner.winningTeam === match.away.code
                      ? 'bg-emerald-950/40 border-emerald-500/50 text-emerald-300'
                      : 'bg-[var(--casino-raised)] border-gray-800 text-gray-500 opacity-60'
                    : 'bg-[var(--casino-raised)] border-[var(--casino-border)] hover:border-[#D9AC52] hover:bg-[var(--casino-raised)] text-white active:scale-95'
                }`}
              >
                <span className="truncate text-[11px] sm:text-xs">{match.away.code}</span>
                <span className="text-[#D9AC52] text-[11px] sm:text-xs bg-black/40 px-1.5 py-0.5 rounded-md border border-amber-500/30">
                  {match.markets.tossWinner.awayOdds == null ? '—' : `${match.markets.tossWinner.awayOdds.toFixed(2)}x`}
                </span>
              </button>
            </div>
          </div>

          {/* Section 2: MATCH WINNER */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-[11px]">
              <span className="font-black text-white uppercase tracking-wider flex items-center gap-1">
                <Trophy className="w-3 h-3 text-[#bf913a]" />
                <span>Match Winner</span>
              </span>
              <span className="text-[10px] font-bold text-[#bf913a]">
                {matchUnavailable ? 'Odds unavailable' : (isLive ? 'Live In-Play' : 'Pre-Match')}
              </span>
            </div>

            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                disabled={matchUnavailable || isCompleted}
                onClick={() => onOpenMatch(match, 'MATCH_WINNER', match.home.code, match.markets.matchWinner.homeOdds)}
                className="p-2 sm:p-2.5 rounded-xl border bg-gradient-to-r from-[#121a2d] to-[#15213a] border-[var(--casino-border)] hover:border-[#bf913a] text-white flex items-center justify-between text-xs font-black transition-all active:scale-95 group/btn"
              >
                <span className="truncate text-[11px] sm:text-xs">{match.home.code}</span>
                <span className="text-[#bf913a] font-black text-[11px] sm:text-xs bg-black/40 px-1.5 py-0.5 rounded-md border border-emerald-500/30 group-hover/btn:scale-105 transition-transform">
                  {match.markets.matchWinner.homeOdds == null ? '—' : `${match.markets.matchWinner.homeOdds.toFixed(2)}x`}
                </span>
              </button>

              <button
                type="button"
                disabled={matchUnavailable || isCompleted}
                onClick={() => onOpenMatch(match, 'MATCH_WINNER', match.away.code, match.markets.matchWinner.awayOdds)}
                className="p-2 sm:p-2.5 rounded-xl border bg-gradient-to-r from-[#121a2d] to-[#15213a] border-[var(--casino-border)] hover:border-[#D9AC52] text-white flex items-center justify-between text-xs font-black transition-all active:scale-95 group/btn"
              >
                <span className="truncate text-[11px] sm:text-xs">{match.away.code}</span>
                <span className="text-[#D9AC52] font-black text-[11px] sm:text-xs bg-black/40 px-1.5 py-0.5 rounded-md border border-amber-500/30 group-hover/btn:scale-105 transition-transform">
                  {match.markets.matchWinner.awayOdds == null ? '—' : `${match.markets.matchWinner.awayOdds.toFixed(2)}x`}
                </span>
              </button>
            </div>
          </div>

        </div>

      </div>

      {/* Card Footer Action */}
      <div className={`grid gap-2 p-3 pt-0 ${match.fantasyEnabled && onOpenFantasy ? 'grid-cols-2' : 'grid-cols-1'}`}>
        {match.fantasyEnabled && onOpenFantasy && <button
          type="button"
          onClick={() => onOpenFantasy(match)}
          className="w-full rounded-2xl border border-emerald-500/30 bg-emerald-500/10 py-2.5 text-xs font-black text-emerald-200 hover:border-emerald-300/60 hover:bg-emerald-500/20 flex items-center justify-center gap-1.5 transition-all"
        >
          <Sparkles className="h-3.5 w-3.5" /> Fantasy data
        </button>}
        <button
          type="button"
          onClick={() => onOpenMatch(match)}
          className="w-full py-2.5 rounded-2xl bg-[var(--casino-raised)] hover:bg-[var(--casino-raised)] border border-[var(--casino-border)] hover:border-[#D9AC52]/50 text-gray-300 hover:text-white text-xs font-black flex items-center justify-center gap-1.5 transition-all group/action"
        >
          <span>Open Betting Interface</span>
          <ArrowRight className="w-3.5 h-3.5 text-[#D9AC52] group-hover/action:translate-x-1 transition-transform" />
        </button>
      </div>
    </motion.div>
  );
};
