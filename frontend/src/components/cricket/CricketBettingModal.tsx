import React, { useMemo, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { AlertCircle, CheckCircle2, Clock3, Coins, History, MapPin, Trophy, X } from 'lucide-react';
import { CricketMarket, CricketMatch } from '../../types';
import { useAuth } from '../../context/AuthContext';
import { cricketService } from '../../services/cricketService';
import { BettingAmountSheet } from '../betting/BettingAmountSheet';

type MarketType = 'TOSS_WINNER' | 'MATCH_WINNER';
type MarketSide = 'BACK' | 'LAY';
type Selection = { marketType: MarketType; side: MarketSide; teamCode: string; odds: number };

interface CricketBettingModalProps {
  match: CricketMatch;
  initialMarket?: MarketType;
  initialTeam?: string;
  initialOdds?: number | null;
  onClose: () => void;
  onBetPlaced?: () => void;
  onOpenHistory?: () => void;
}

const currency = (amount: number) => `₹${amount.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

function getQuote(market: CricketMarket, teamCode: string, side: MarketSide, match: CricketMatch): number | null {
  const team = teamCode === match.home.code ? 'home' : 'away';
  const quote = market.exchangeQuotes?.[team]?.[side.toLowerCase() as 'back' | 'lay'];
  return typeof quote === 'number' && Number.isFinite(quote) && quote > 1 ? quote : null;
}

function marketState(market: CricketMarket) {
  if (market.status === 'SETTLED' || market.status === 'VOID') return null;
  if (market.status !== 'OPEN' || !market.orderPlacementEnabled) {
    if (market.availabilityReason === 'MATCH_LIVE') return 'Match is live; pre-match betting is suspended';
    if (market.availabilityReason === 'ODDS_NOT_SUPPLIED') return 'Toss Winner odds are not supplied';
    if (market.availabilityReason === 'MARKET_CLOSED') return 'Market closed';
    return 'Model odds unavailable';
  }
  return null;
}

const TeamQuoteRow: React.FC<{
  team: CricketMatch['home'];
  market: CricketMarket;
  match: CricketMatch;
  marketType: MarketType;
  selection: Selection | null;
  onSelect: (selection: Selection) => void;
}> = ({ team, market, match, marketType, selection, onSelect }) => {
  const quotes: MarketSide[] = ['BACK', 'LAY'];
  return (
    <div className="grid grid-cols-[minmax(0,1fr)_minmax(76px,0.58fr)_minmax(76px,0.58fr)] items-center gap-2 rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] p-2 sm:p-2.5">
      <div className="flex min-w-0 items-center gap-2.5">
        {team.logo ? <img src={team.logo} alt="" className="h-8 w-8 shrink-0 rounded-lg bg-[var(--casino-raised)] object-contain p-0.5" /> : <div className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-[var(--casino-raised)] text-xs font-black text-amber-200">{team.code.slice(0, 3)}</div>}
        <div className="min-w-0">
          <p className="break-words text-xs font-bold leading-snug text-white sm:text-sm">{team.name}</p>
          <p className="text-[10px] font-semibold text-slate-400">{team.code}</p>
        </div>
      </div>

      {quotes.map((side) => {
        const price = getQuote(market, team.code, side, match);
        const chosen = selection?.marketType === marketType && selection.teamCode === team.code && selection.side === side;
        const available = price != null && market.status === 'OPEN' && market.orderPlacementEnabled === true;
        return (
          <button
            key={side}
            type="button"
            disabled={!available}
            aria-label={`${side} ${team.name}${price ? ` at ${price.toFixed(2)}` : ', odds unavailable'}`}
            onClick={() => price && onSelect({ marketType, side, teamCode: team.code, odds: price })}
            className={`flex min-h-[48px] min-w-0 flex-col items-center justify-center rounded-lg border px-2 py-1.5 transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-300 disabled:cursor-not-allowed disabled:opacity-55 ${
              chosen
                ? side === 'BACK' ? 'border-amber-300 bg-amber-500/30 ring-1 ring-amber-300/60' : 'border-rose-300 bg-rose-500/30 ring-1 ring-rose-300/60'
                : side === 'BACK' ? 'border-amber-400/30 bg-amber-500/10 hover:border-amber-300/70 hover:bg-amber-500/20' : 'border-rose-400/30 bg-rose-500/10 hover:border-rose-300/70 hover:bg-rose-500/20'
            }`}
          >
            <span className={`text-[9px] font-black uppercase tracking-[0.12em] ${side === 'BACK' ? 'text-amber-200' : 'text-rose-200'}`}>{side}</span>
            <span className="mt-0.5 text-sm font-extrabold tabular-nums text-white">{price == null ? '—' : price.toFixed(2)}</span>
          </button>
        );
      })}
    </div>
  );
};

const MarketPanel: React.FC<{
  title: string;
  marketType: MarketType;
  market: CricketMarket;
  match: CricketMatch;
  selection: Selection | null;
  onSelect: (selection: Selection) => void;
}> = ({ title, marketType, market, match, selection, onSelect }) => {
  const notice = marketState(market);
  const settled = market.status === 'SETTLED' || market.status === 'VOID';
  return (
    <section className="rounded-2xl border border-[var(--casino-border)] bg-[var(--casino-raised)] p-3.5 sm:p-4">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-x-3 gap-y-2">
        <div className="flex min-w-0 items-start gap-2.5">
          <div className="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-xl border border-amber-400/20 bg-amber-400/10 text-amber-300">
            {marketType === 'TOSS_WINNER' ? <Coins className="h-4 w-4" /> : <Trophy className="h-4 w-4" />}
          </div>
          <div className="min-w-0">
            <h3 className="text-sm font-extrabold text-white sm:text-base">{title}</h3>
            <p className="mt-0.5 text-[11px] leading-relaxed text-slate-400">
              {settled ? market.winningTeam ? `Result: ${market.winningTeam}` : 'Market closed' : 'Select an available pre-match model price'}
            </p>
          </div>
        </div>
        {notice && (
          <span className="inline-flex shrink-0 items-center rounded-full border border-amber-300/20 bg-amber-300/10 px-2.5 py-1 text-[9px] font-bold uppercase tracking-wide text-amber-200 sm:text-[10px]">
            {notice}
          </span>
        )}
        {!notice && settled && (
          <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-emerald-300/20 bg-emerald-300/10 px-2.5 py-1 text-[9px] font-bold uppercase tracking-wide text-emerald-200 sm:text-[10px]">
            <CheckCircle2 className="h-3 w-3" /> {market.status === 'VOID' ? 'Voided' : 'Settled'}
          </span>
        )}
      </div>

      <div className="mb-2 grid grid-cols-[minmax(0,1fr)_minmax(76px,0.58fr)_minmax(76px,0.58fr)] gap-2 px-1 text-[9px] font-bold uppercase tracking-[0.14em] text-slate-500">
        <span>Outcome</span><span className="text-center text-amber-200">Back</span><span className="text-center text-rose-200">Lay</span>
      </div>
      <div className="space-y-2">
        <TeamQuoteRow team={match.home} market={market} match={match} marketType={marketType} selection={selection} onSelect={onSelect} />
        <TeamQuoteRow team={match.away} market={market} match={match} marketType={marketType} selection={selection} onSelect={onSelect} />
      </div>
    </section>
  );
};

export const CricketBettingModal: React.FC<CricketBettingModalProps> = ({
  match,
  onClose,
  onBetPlaced,
  onOpenHistory,
}) => {
  const { wallet, isAuthenticated, updateBalanceLocally } = useAuth();
  const [selection, setSelection] = useState<Selection | null>(null);
  const [stake, setStake] = useState('500');
  const [multiplier, setMultiplier] = useState(1);
  const [stakeSheetOpen, setStakeSheetOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isPlacing, setIsPlacing] = useState(false);

  const numericStake = Number(stake) * multiplier;
  const totalBalance = (wallet?.cash ?? 0) + (wallet?.bonus ?? 0);
  const selectedMarket = selection?.marketType === 'TOSS_WINNER' ? match.markets.tossWinner : match.markets.matchWinner;
  const selectedTeam = selection?.teamCode === match.away.code ? match.away : match.home;
  const potentialProfit = useMemo(() => {
    if (!selection || !Number.isFinite(numericStake) || numericStake <= 0) return 0;
    return numericStake * (selection.odds - 1);
  }, [selection, numericStake]);
  const potentialWinnings = selection?.side === 'LAY' && Number.isFinite(numericStake) && numericStake > 0 ? numericStake : 0;
  const totalReturn = selection?.side === 'BACK' && Number.isFinite(numericStake) && numericStake > 0 ? numericStake + potentialProfit : 0;
  const layLiability = useMemo(() => {
    if (!selection || selection.side !== 'LAY' || !Number.isFinite(numericStake) || numericStake <= 0) return 0;
    return numericStake * (selection.odds - 1);
  }, [selection, numericStake]);
  const requiredBalance = selection?.side === 'LAY' ? layLiability : numericStake;
  const maxStakeAmount = selection?.side === 'LAY' && selection.odds > 1
    ? Math.min(50000, totalBalance / (selection.odds - 1))
    : Math.min(50000, totalBalance);
  const orderReady = Boolean(selection && selectedMarket?.orderPlacementEnabled && selectedMarket.status === 'OPEN');

  const submitBet = async (): Promise<boolean> => {
    if (!isAuthenticated) {
      setError('Sign in to place a bet.');
      return false;
    }
    if (!orderReady || !selection) {
      setError('This exchange has no verified market price or order API available.');
      return false;
    }
    if (!Number.isFinite(numericStake) || numericStake < 50 || numericStake > 50000 || requiredBalance > totalBalance) {
      setError(requiredBalance > totalBalance ? 'Insufficient balance for this stake and market price.' : 'Bet amount must be between ₹50 and ₹50,000.');
      return false;
    }
    setIsPlacing(true);
    setError(null);
    const previousCash = wallet?.cash ?? 0;
    const previousBonus = wallet?.bonus ?? 0;
    const optimisticLiability = selection.side === 'LAY' ? numericStake * (selection.odds - 1) : numericStake;
    let optimisticallyUpdated = false;
    try {
      if (wallet) {
        const cashSpend = Math.min(previousCash, optimisticLiability);
        updateBalanceLocally(previousCash - cashSpend, previousBonus - (optimisticLiability - cashSpend));
        optimisticallyUpdated = true;
      }
      await cricketService.placeBet({
        matchId: match.id,
        marketType: selection.marketType,
        selectedTeam: selection.teamCode,
        odds: selection.odds,
        betType: selection.side,
        betAmount: numericStake,
        idempotencyKey: crypto.randomUUID(),
      });
      onBetPlaced?.();
      return true;
    } catch (submitError) {
      if (optimisticallyUpdated) updateBalanceLocally(previousCash, previousBonus);
      setError(submitError instanceof Error ? submitError.message : 'Bet could not be placed.');
      return false;
    } finally {
      setIsPlacing(false);
    }
  };

  const updateStake = (value: string) => {
    if (/^\d{0,7}(\.\d{0,2})?$/.test(value)) setStake(value);
  };

  const teams = [match.home, match.away];

  return (
    <AnimatePresence>
      <div className="fixed inset-0 z-[60] flex items-end justify-center bg-black/80 p-0 backdrop-blur-sm sm:items-center sm:p-4" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
        <motion.div
          role="dialog"
          aria-modal="true"
          aria-labelledby="cricket-bet-title"
          initial={{ y: 20, opacity: 0 }}
          animate={{ y: 0, opacity: 1 }}
          exit={{ y: 20, opacity: 0 }}
          className="flex max-h-[94dvh] w-full max-w-3xl flex-col overflow-hidden rounded-t-[26px] border border-[var(--casino-border)] bg-[var(--casino-surface)] shadow-[0_24px_80px_rgba(0,0,0,0.6)] sm:rounded-[26px]"
        >
          <header className="shrink-0 border-b border-[var(--casino-border)] bg-gradient-to-r from-[#101d2a] via-[#111827] to-[#11172a] px-4 py-4 sm:px-6">
            <div className="flex items-start gap-3">
              <div className="min-w-0 flex-1">
                <div className="mb-1 flex flex-wrap items-center gap-2">
                  <span className="text-[9px] font-black uppercase tracking-[0.18em] text-emerald-300">Cricket Exchange</span>
                  {match.category === 'LIVE' && <span className="inline-flex items-center gap-1 rounded-full bg-rose-400/10 px-2 py-0.5 text-[9px] font-bold uppercase text-rose-200"><span className="h-1.5 w-1.5 animate-pulse rounded-full bg-rose-400" /> Live</span>}
                </div>
                <h2 id="cricket-bet-title" className="break-words text-base font-extrabold leading-snug text-white sm:text-lg">{match.tournament}</h2>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                {onOpenHistory && <button type="button" onClick={onOpenHistory} className="hidden h-9 items-center gap-1.5 rounded-xl border border-[var(--casino-border)] bg-[var(--casino-raised)] px-3 text-xs font-bold text-slate-200 hover:bg-[var(--casino-raised)] sm:inline-flex"><History className="h-3.5 w-3.5 text-amber-300" /> My bets</button>}
                <button type="button" aria-label="Close cricket betting" onClick={onClose} className="grid h-9 w-9 place-items-center rounded-full border border-[var(--casino-border)] bg-[var(--casino-raised)] text-slate-300 transition hover:bg-[var(--casino-raised)] hover:text-white"><X className="h-4 w-4" /></button>
              </div>
            </div>
          </header>

          <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-3.5 py-3.5 sm:px-6 sm:py-5">
            <section className="rounded-2xl border border-[var(--casino-border)] bg-[var(--casino-surface)] p-3.5 sm:p-4">
              <div className="grid grid-cols-2 gap-3 sm:gap-5">
                {teams.map((team, index) => (
                  <div key={team.code} className="flex min-w-0 items-center gap-2.5 sm:gap-3">
                    {team.logo ? <img src={team.logo} alt="" className="h-9 w-9 shrink-0 rounded-xl border border-[var(--casino-border)] bg-[var(--casino-raised)] object-contain p-1 sm:h-11 sm:w-11" /> : <div className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-[var(--casino-raised)] text-xs font-black text-amber-200 sm:h-11 sm:w-11">{team.code.slice(0, 3)}</div>}
                    <div className="min-w-0 flex-1">
                      <p className="break-words text-[11px] font-bold leading-snug text-slate-200 sm:text-sm">{team.name}</p>
                      <p className="mt-0.5 text-[10px] font-black uppercase tracking-wide text-slate-500">{team.code}</p>
                      <p className={`mt-1 break-words text-xs font-extrabold tabular-nums sm:text-sm ${index === 0 ? 'text-emerald-300' : 'text-white'}`}>{team.score || 'Yet to bat'}</p>
                    </div>
                  </div>
                ))}
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-[var(--casino-border)] pt-3 text-[10px] leading-relaxed text-slate-400 sm:text-xs">
                <span className="inline-flex min-w-0 items-center gap-1.5"><MapPin className="h-3.5 w-3.5 shrink-0 text-amber-300" /><span className="break-words">{match.stadium}</span></span>
                <span className="inline-flex items-center gap-1.5"><Clock3 className="h-3.5 w-3.5 shrink-0 text-amber-300" />{match.statusText}</span>
                {match.lastUpdatedAt && <span className="text-slate-500">Updated {new Date(match.lastUpdatedAt).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span>}
              </div>
              {match.liveSummary && <p className="mt-2 rounded-xl border border-amber-400/15 bg-amber-400/5 px-3 py-2 text-[11px] leading-relaxed text-amber-100">{match.liveSummary}</p>}
            </section>

            <div className="mt-4 space-y-3.5">
              <div className="flex items-end justify-between gap-3 px-1">
                <div>
                  <h3 className="text-sm font-extrabold text-white sm:text-base">Betting markets</h3>
                  <p className="mt-0.5 text-[10px] text-slate-400 sm:text-xs">Blue prices are Back · Pink prices are Lay</p>
                </div>
                <span className="shrink-0 text-[9px] font-semibold uppercase tracking-wide text-amber-300">{match.markets.matchWinner.orderPlacementEnabled ? 'Pre-match model prices' : 'Model prices unavailable'}</span>
              </div>
              <MarketPanel title="Toss winner" marketType="TOSS_WINNER" market={match.markets.tossWinner} match={match} selection={selection} onSelect={(next) => { setSelection(next); setError(null); setStakeSheetOpen(true); }} />
              <MarketPanel title="Match winner" marketType="MATCH_WINNER" market={match.markets.matchWinner} match={match} selection={selection} onSelect={(next) => { setSelection(next); setError(null); setStakeSheetOpen(true); }} />
            </div>

            {error && <div className="mt-3 flex items-start gap-2 rounded-xl border border-amber-300/20 bg-amber-300/10 px-3 py-2.5 text-xs leading-relaxed text-amber-100"><AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" />{error}</div>}
          </div>

        </motion.div>
      </div>
      <BettingAmountSheet
        open={stakeSheetOpen && Boolean(selection)}
        selectedOption={selection ? `${selection.side} · ${selectedTeam.name} · ${selection.marketType === 'TOSS_WINNER' ? 'Toss Winner' : 'Match Winner'}` : ''}
        amount={Number(stake) || 0}
        multiplier={multiplier}
        minAmount={50}
        maxAmount={maxStakeAmount / multiplier}
        busy={isPlacing}
        disabled={!orderReady || !selection || !Number.isFinite(numericStake) || numericStake < 50 || numericStake > 50000 || requiredBalance > totalBalance}
        feedback={error || undefined}
        details={<div className="flex items-center justify-between gap-3 rounded-xl border border-[var(--casino-border)] bg-[var(--casino-raised)] px-3 py-2.5 text-xs"><div className="min-w-0"><p className="text-slate-400">{selection?.odds.toFixed(2)} odds · Available {currency(totalBalance)}</p></div><div className="shrink-0 text-right"><p className="text-[9px] uppercase tracking-wide text-slate-500">{selection?.side === 'LAY' ? 'Win · Liability' : 'Profit · Return'}</p><p className={`font-extrabold tabular-nums ${selection?.side === 'LAY' ? 'text-rose-200' : 'text-emerald-200'}`}>{selection ? selection.side === 'LAY' ? `${currency(potentialWinnings)} · ${currency(layLiability)}` : `${currency(potentialProfit)} · ${currency(totalReturn)}` : '—'}</p></div></div>}
        confirmLabel={selection ? `Confirm ${selection.side} bet` : 'Select a market price'}
        onAmountChange={(value) => updateStake(value ? String(value) : '')}
        onMultiplierChange={setMultiplier}
        onClose={() => setStakeSheetOpen(false)}
        onConfirm={submitBet}
      />
    </AnimatePresence>
  );
};
