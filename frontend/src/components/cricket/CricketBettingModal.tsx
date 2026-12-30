import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Modal } from '../layout/Modal';
import { cricketLiveLabel } from '../../services/cricketService';
import { AnimatePresence, motion } from 'framer-motion';
import { AlertCircle, CheckCircle2, Clock3, Coins, History, MapPin, Trophy, X } from 'lucide-react';
import { CricketMarket, CricketMatch } from '../../types';
import { useAuth } from '../../context/AuthContext';
import { cricketService } from '../../services/cricketService';
import { resolveApiUrl } from '../../services/endpointConfig';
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

function getQuote(market: CricketMarket, teamCode: string, side: MarketSide, match: CricketMatch): number | null {
  const team = teamCode === match.home.code ? 'home' : 'away';
  const quote = market.exchangeQuotes?.[team]?.[side.toLowerCase() as 'back' | 'lay'];
  return typeof quote === 'number' && Number.isFinite(quote) && quote > 1 ? quote : null;
}

function marketState(market: CricketMarket) {
  if (market.status === 'SETTLED' || market.status === 'VOID') return null;
  if (market.status !== 'OPEN' || !market.orderPlacementEnabled) {
    if (market.availabilityReason === 'MATCH_LIVE') return null;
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
            aria-pressed={chosen}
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
              {settled ? market.winningTeam ? `Result: ${market.winningTeam}` : 'Market closed' : match.isDemoSimulation ? 'Select a simulated live price' : 'Select an available pre-match model price'}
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
  const { isAuthenticated, refreshAccount, wallet } = useAuth();
  const [selection, setSelection] = useState<Selection | null>(null);
  const [stake, setStake] = useState('');
  const [stakeSheetOpen, setStakeSheetOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const [isPlacing, setIsPlacing] = useState(false);
  const [calculation, setCalculation] = useState<{ liability: number; potentialProfit: number } | null>(null);
  const [calculationError, setCalculationError] = useState<string | null>(null);
  const [exchangeBook, setExchangeBook] = useState<Awaited<ReturnType<typeof cricketService.getExchangeBook>> | null>(null);
  const [exchangeOrders, setExchangeOrders] = useState<Awaited<ReturnType<typeof cricketService.getExchangeOrders>>>([]);
  const [exchangeSide, setExchangeSide] = useState<'BACK' | 'LAY'>('BACK');
  const [exchangeTeam, setExchangeTeam] = useState(match.home.code);
  const [exchangePrice, setExchangePrice] = useState('');
  const [exchangeStake, setExchangeStake] = useState('');
  const [exchangePending, setExchangePending] = useState(false);
  const [exchangeError, setExchangeError] = useState<string | null>(null);
  const exchangeVersionRef = useRef<number | null>(null);

  const refreshExchange = useCallback(async () => {
    const [book, orders] = await Promise.all([
      cricketService.getExchangeBook(match.id),
      isAuthenticated ? cricketService.getExchangeOrders(match.id) : Promise.resolve([]),
    ]);
    if (exchangeVersionRef.current == null || book.version >= exchangeVersionRef.current) {
      exchangeVersionRef.current = book.version;
      setExchangeBook(book);
    }
    setExchangeOrders(orders);
  }, [isAuthenticated, match.id]);

  useEffect(() => {
    if (match.isDemoSimulation) return;
    exchangeVersionRef.current = null;
    let active = true;
    let connected = false;
    const initial = () => { void refreshExchange().catch((e) => { if (active) setExchangeError(e instanceof Error ? e.message : 'Exchange data unavailable.'); }); };
    initial();
    if (!isAuthenticated) return () => { active = false; };
    const stream = new EventSource(resolveApiUrl(`/api/cricket/exchange/stream?match_id=${encodeURIComponent(match.id)}`), { withCredentials: true });
    stream.onopen = () => {
      if (connected) initial();
      connected = true;
    };
    const update = (event: MessageEvent) => {
      if (!active) return;
      try {
        const envelope = JSON.parse(event.data);
        const data = envelope.data ?? envelope;
        const version = Number(envelope.version ?? data.version);
        if (event.type === 'snapshot' || event.type === 'book') {
          if (data.matchId !== match.id || data.marketType !== 'MATCH_WINNER' ||
              !Number.isFinite(version) || !Array.isArray(data.back) || !Array.isArray(data.lay)) return;
          if (exchangeVersionRef.current != null && version < exchangeVersionRef.current) return;
          const gap = exchangeVersionRef.current != null && version > exchangeVersionRef.current + 1;
          setExchangeBook(data);
          exchangeVersionRef.current = version;
          if (event.type === 'snapshot' || gap) {
            void cricketService.getExchangeOrders(match.id)
              .then(orders => { if (active) setExchangeOrders(orders); }).catch(() => initial());
          }
        } else if (event.type === 'order') {
          void cricketService.getExchangeOrders(match.id).then(setExchangeOrders).catch(() => initial());
        } else if (event.type === 'market') {
          initial();
        }
      } catch { initial(); }
    };
    for (const type of ['book', 'order', 'wallet', 'market', 'snapshot']) stream.addEventListener(type, update as EventListener);
    stream.onerror = () => { if (connected) initial(); };
    return () => { active = false; stream.close(); };
  }, [isAuthenticated, match.id, match.isDemoSimulation, refreshExchange]);

  const submitExchangeOrder = async () => {
    if (!isAuthenticated || !exchangePrice || !exchangeStake || exchangePending) return;
    setExchangePending(true);
    setExchangeError(null);
    try {
      await cricketService.placeExchangeOrder({
        match_id: match.id, market_type: 'MATCH_WINNER', selection: exchangeTeam,
        side: exchangeSide, price: exchangePrice, stake: exchangeStake, time_in_force: 'GTC',
      }, crypto.randomUUID());
      await refreshExchange();
      setExchangeStake('');
      onBetPlaced?.();
    } catch (e) {
      setExchangeError(e instanceof Error ? e.message : 'Order could not be placed.');
    } finally {
      setExchangePending(false);
    }
  };

  const selectedMarket = selection?.marketType === 'TOSS_WINNER' ? match.markets.tossWinner : match.markets.matchWinner;
  const selectedTeam = selection?.teamCode === match.away.code ? match.away : match.home;
  const orderReady = Boolean(selection && selectedMarket?.orderPlacementEnabled && selectedMarket.status === 'OPEN');

  useEffect(() => {
    if (!selection || !stake) {
      setCalculation(null);
      setCalculationError(null);
      return;
    }
    let active = true;
    setCalculationError(null);
    cricketService.calculateBet({ betType: selection.side, stake, odds: selection.odds })
      .then((result) => { if (active) setCalculation(result); })
      .catch((calcError) => { if (active) { setCalculation(null); setCalculationError(calcError instanceof Error ? calcError.message : 'Could not calculate this bet.'); } });
    return () => { active = false; };
  }, [selection?.side, selection?.odds, stake]);

  const submitBet = async (): Promise<boolean> => {
    if (!isAuthenticated) {
      setError('Sign in to place a bet.');
      return false;
    }
    if (!selection) return false;
    setIsPlacing(true);
    setError(null);
    setSuccessMessage(null);
    try {
      if (match.isDemoSimulation) {
        const result = await cricketService.placeDemoBet({
          marketType: selection.marketType as 'MATCH_WINNER',
          selectedTeam: selection.teamCode,
          betType: selection.side,
          betAmount: Number(stake),
          odds: selection.odds,
          idempotencyKey: crypto.randomUUID(),
        });
        setSuccessMessage(result.message);
        onBetPlaced?.();
        return true;
      }
      await cricketService.placeBet({
        matchId: match.id,
        marketType: selection.marketType,
        selectedTeam: selection.teamCode,
        odds: selection.odds,
        betType: selection.side,
        betAmount: Number(stake),
        idempotencyKey: crypto.randomUUID(),
      });
      onBetPlaced?.();
      void refreshAccount();
      return true;
    } catch (submitError) {
      setError(submitError instanceof Error ? submitError.message : 'Bet could not be placed.');
      return false;
    } finally {
      setIsPlacing(false);
    }
  };

  const teams = [match.home, match.away];

  return (
    <AnimatePresence>
      <Modal labelledBy="cricket-bet-title" onDismiss={onClose}>
      <div className="fixed inset-0 z-[60] flex items-end justify-center bg-black/80 p-0 backdrop-blur-sm sm:items-center sm:p-4" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
        <motion.div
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
                  {match.category === 'LIVE' && <span className="inline-flex items-center gap-1 rounded-full bg-rose-400/10 px-2 py-0.5 text-[9px] font-bold uppercase text-rose-200">{cricketLiveLabel(match)}</span>}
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
              {match.liveDetails && <p className="mt-2 rounded-xl border border-[var(--casino-border)] bg-[var(--casino-raised)] px-3 py-2 text-[10px] leading-relaxed text-slate-300">
                CSK first innings complete: {match.liveDetails.firstInnings.score} in {match.liveDetails.firstInnings.overs} overs · MI batting: {match.liveDetails.batters.map((batter) => `${batter.name} ${batter.runs}${batter.onStrike ? '*' : ''} (${batter.balls})`).join(' · ')} · {match.liveDetails.bowler.name} {match.liveDetails.bowler.wickets}/{match.liveDetails.bowler.runs} ({match.liveDetails.bowler.overs} ov)
              </p>}
            </section>

            {!match.isDemoSimulation && <section className="mt-4 rounded-2xl border border-[var(--casino-border)] bg-[var(--casino-raised)] p-3.5 sm:p-4">
              <div className="flex items-center justify-between gap-3"><h3 className="text-sm font-extrabold text-white">Exchange book</h3><span className="text-[10px] text-slate-400">Version {exchangeBook?.version ?? '—'}</span></div>
              <div className="mt-3 grid grid-cols-2 gap-3">
                {(['back', 'lay'] as const).map((bookSide) => <div key={bookSide}>
                  <p className="mb-1 text-[10px] font-bold uppercase text-amber-200">{bookSide}</p>
                  {(exchangeBook?.[bookSide] ?? []).map((level, index) => <button key={`${level.price}-${index}`} type="button" onClick={() => { setExchangeSide(bookSide === 'back' ? 'BACK' : 'LAY'); setExchangePrice(level.price); }} className="mb-1 flex w-full justify-between rounded-lg bg-[var(--casino-surface)] px-2 py-1.5 text-xs text-white"><span>{level.price}</span><span>{level.availableSize}</span></button>)}
                </div>)}
              </div>
              {isAuthenticated && <div className="mt-3 space-y-2">
                <div className="flex gap-2">{[match.home, match.away].map((team) => <button key={team.code} type="button" onClick={() => setExchangeTeam(team.code)} className={`rounded-lg px-3 py-1.5 text-xs font-bold ${exchangeTeam === team.code ? 'bg-amber-400 text-black' : 'bg-[var(--casino-surface)] text-white'}`}>{team.code}</button>)}{(['BACK', 'LAY'] as const).map((side) => <button key={side} type="button" onClick={() => setExchangeSide(side)} className={`rounded-lg px-3 py-1.5 text-xs font-bold ${exchangeSide === side ? 'bg-amber-400 text-black' : 'bg-[var(--casino-surface)] text-white'}`}>{side}</button>)}</div>
                <div className="grid grid-cols-2 gap-2"><input aria-label="Exchange price" value={exchangePrice} onChange={(e) => setExchangePrice(e.target.value)} placeholder="Price" className="rounded-lg bg-[var(--casino-surface)] px-3 py-2 text-sm text-white" /><input aria-label="Exchange stake" value={exchangeStake} onChange={(e) => setExchangeStake(e.target.value)} placeholder="Stake" className="rounded-lg bg-[var(--casino-surface)] px-3 py-2 text-sm text-white" /></div>
                <button type="button" disabled={exchangePending || !exchangePrice || !exchangeStake} onClick={() => void submitExchangeOrder()} className="w-full rounded-xl bg-amber-400 px-3 py-2.5 text-sm font-black text-black disabled:opacity-50">{exchangePending ? 'Submitting…' : 'Place exchange order'}</button>
                {exchangeError && <p role="alert" className="text-xs text-rose-200">{exchangeError}</p>}
              </div>}
              {isAuthenticated && <div className="mt-4 space-y-2"><p className="text-xs font-bold text-white">My open orders</p>{exchangeOrders.map((order) => <div key={order.id} className="rounded-xl bg-[var(--casino-surface)] p-3 text-xs text-slate-200"><div className="flex justify-between"><span>{order.status} · matched {order.matchedStake} / unmatched {order.unmatchedStake}</span><button type="button" onClick={() => void cricketService.cancelExchangeOrder(order.id).then(refreshExchange).catch((e) => setExchangeError(e instanceof Error ? e.message : 'Cancel failed.'))} className="text-amber-200">Cancel</button></div><div className="mt-1 text-slate-400">Liability {order.liability} · potential profit {order.potentialProfit}</div></div>)}</div>}
            </section>}

            <div className="mt-4 space-y-3.5">
              <div className="flex items-end justify-between gap-3 px-1">
                <div>
                  <h3 className="text-sm font-extrabold text-white sm:text-base">Betting markets</h3>
                  <p className="mt-0.5 text-[10px] text-slate-400 sm:text-xs">Blue prices are Back · Pink prices are Lay</p>
                </div>
                <span className="shrink-0 text-[9px] font-semibold uppercase tracking-wide text-amber-300">{match.isDemoSimulation ? 'Demo simulated prices' : match.category === 'LIVE' ? 'Live exchange prices' : match.markets.matchWinner.orderPlacementEnabled ? 'Pre-match model prices' : 'Model prices unavailable'}</span>
              </div>
              <MarketPanel title="Toss winner" marketType="TOSS_WINNER" market={match.markets.tossWinner} match={match} selection={selection} onSelect={(next) => { setSelection(next); setError(null); setSuccessMessage(null); setStakeSheetOpen(true); }} />
              <MarketPanel title="Match winner" marketType="MATCH_WINNER" market={match.markets.matchWinner} match={match} selection={selection} onSelect={(next) => { setSelection(next); setError(null); setSuccessMessage(null); setStakeSheetOpen(true); }} />
            </div>

            {error && <div className="mt-3 flex items-start gap-2 rounded-xl border border-amber-300/20 bg-amber-300/10 px-3 py-2.5 text-xs leading-relaxed text-amber-100"><AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" />{error}</div>}
            {successMessage && <div role="status" className="mt-3 rounded-xl border border-emerald-300/20 bg-emerald-300/10 px-3 py-2.5 text-xs leading-relaxed text-emerald-100">{successMessage}</div>}
          </div>

        </motion.div>
      </div>
      </Modal>
      <BettingAmountSheet
        open={stakeSheetOpen && Boolean(selection)}
        selectedOption={selection ? `${selection.side} · ${selectedTeam.name} · ${selection.marketType === 'TOSS_WINNER' ? 'Toss Winner' : 'Match Winner'}` : ''}
        amount={stake}
        busy={isPlacing}
        disabled={!orderReady || !selection || (Boolean(stake) && !calculation)}
        feedback={error || undefined}
        odds={selection?.odds}
        onOddsChange={(odds) => setSelection((current) => current ? { ...current, odds } : current)}
        availableBalance={match.isDemoSimulation ? null : wallet?.balance ?? 0}
        requiredBalance={calculation?.liability ?? null}
        minimumStake={50}
        maximumStake={50000}
        details={<div className="flex items-center justify-between gap-3 rounded-xl border border-[var(--casino-border)] bg-[var(--casino-raised)] px-3 py-2.5 text-xs"><div className="min-w-0"><p className="text-slate-400">Selected {selection?.side} odds · {selection?.odds?.toFixed(2)}</p>{!match.isDemoSimulation && <p className="mt-1 text-[10px] text-slate-500">Available wallet · ₹{(wallet?.balance ?? 0).toLocaleString()}</p>}</div><div className="shrink-0 text-right"><p className="text-[9px] uppercase tracking-wide text-slate-500">Potential profit · {selection?.side === 'LAY' ? 'liability' : 'stake'}</p><p className="font-extrabold tabular-nums text-emerald-200">{calculation ? `₹${calculation.potentialProfit.toLocaleString()} · ₹${calculation.liability.toLocaleString()}` : calculationError || '—'}</p></div></div>}
        confirmLabel={selection ? `Confirm ${selection.side} bet` : 'Select a market price'}
        onAmountChange={setStake}
        onClose={() => setStakeSheetOpen(false)}
        onConfirm={submitBet}
      />
    </AnimatePresence>
  );
};
