import React, { useEffect, useRef, useState } from 'react';
import { useAuth } from '../../context/AuthContext';
import {
  cricketService, exchangeErrorMessage, exchangeAllInStake, exchangeAmounts, exchangePrice, quoteUsable, type CricketExchangeMarket,
  type CricketExchangeSide, type CricketExchangeBetRequest,
} from '../../services/cricketService';
import { BettingAmountSheet } from '../betting/BettingAmountSheet';

export type ExchangeTarget = {
  matchId: string; marketId: number; selectionId: number; marketName: string;
  selectionName: string; side: CricketExchangeSide; odds: string;
};

const marketName = (type: CricketExchangeMarket['marketType']) => type === 'TOSS' ? 'Toss Winner' : 'Match Winner';
const EMPTY_MARKETS: CricketExchangeMarket[] = [];
const sideStyle = {
  BACK: 'border-sky-400/40 bg-sky-500/20 text-sky-200 hover:bg-sky-500/35',
  LAY: 'border-pink-400/40 bg-pink-500/20 text-pink-200 hover:bg-pink-500/35',
};

export const CricketExchangePanel: React.FC<{
  matchId: string;
  onSelect: (target: ExchangeTarget) => void;
}> = ({ matchId, onSelect }) => {
  const [snapshot, setSnapshot] = useState<{ matchId: string; markets: CricketExchangeMarket[]; error: string | null } | null>(null);
  const current = snapshot?.matchId === matchId ? snapshot : null;
  const markets = current?.markets ?? EMPTY_MARKETS;
  const loading = !current;
  const error = current?.error;
  const [clock, setClock] = useState(0);
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    let visible = true;
    let first = true;
    let reading = false;
    let timer: ReturnType<typeof setTimeout>;
    const read = async () => {
      if (!active || reading) return;
      let delay = 30_000;
      if ((first || visible) && document.visibilityState !== 'hidden') {
        first = false;
        reading = true;
        try {
          const rows = await cricketService.getExchangeMarkets(matchId);
          if (!active) return;
          setSnapshot({ matchId, markets: rows, error: null });
          setClock(Date.now());
          // Only open markets need refreshed quotes inside their short TTL.
          if (rows.some(row => row.status === 'OPEN')) delay = 4_000;
        } catch (failure) {
          if (active) setSnapshot(previous => ({ matchId, markets: previous?.matchId === matchId ? previous.markets : [],
            error: exchangeErrorMessage(failure) }));
        } finally {
          reading = false;
        }
      }
      if (active) timer = setTimeout(read, delay);
    };
    const observer = typeof IntersectionObserver !== 'undefined' && panelRef.current
      ? new IntersectionObserver(([entry]) => {
        const wasVisible = visible;
        visible = entry.isIntersecting;
        if (visible && !wasVisible) { clearTimeout(timer); void read(); }
      }, { rootMargin: '100px' }) : null;
    if (observer && panelRef.current) observer.observe(panelRef.current);
    void read();
    return () => { active = false; observer?.disconnect(); clearTimeout(timer); };
  }, [matchId]);

  useEffect(() => {
    if (!markets.some(market => market.status === 'OPEN')) return;
    const timer = setInterval(() => setClock(Date.now()), 1_000);
    return () => clearInterval(timer);
  }, [markets]);

  return (
    <div ref={panelRef} className="border-t border-[var(--casino-border)] px-3 py-3 space-y-3">
      {loading && <p role="status" className="text-xs text-gray-400">Loading market odds…</p>}
      {error && <p role="status" className="text-xs text-amber-300">{error}</p>}
      {!loading && (['TOSS', 'MATCH_WINNER'] as const).map(type => {
        const market = markets.find(row => row.marketType === type);
        const suspended = market && (market.status !== 'OPEN' || Date.parse(market.closesAt) <= clock);
        return <section key={type} aria-label={marketName(type)} className="space-y-1.5">
          <div className="flex justify-between items-center gap-2 text-xs font-bold">
            <span className="text-slate-200">{marketName(type)}</span>
            {suspended && <span className="text-slate-400">Suspended</span>}
          </div>
          {!market?.selections.length && <p className="text-xs text-slate-400">Odds unavailable</p>}
          {market?.selections.map(selection => <div key={selection.id} className="grid grid-cols-[minmax(0,1fr)_repeat(2,minmax(0,76px))] items-center gap-1.5">
            <span className="truncate text-xs text-slate-300" title={selection.name}>{selection.name}</span>
            {(['BACK', 'LAY'] as const).map(side => {
              const price = exchangePrice(selection, side);
              const disabled = Boolean(error) || !quoteUsable(market, selection, side, clock);
              return <button key={side} type="button" disabled={disabled}
                aria-label={`${side} ${selection.name} ${marketName(type)} ${price ?? 'Odds unavailable'}`}
                onClick={() => {
                  if (!price || !quoteUsable(market, selection, side)) return;
                  onSelect({ matchId, marketId: market.id, selectionId: selection.id,
                    marketName: marketName(type), selectionName: selection.name, side, odds: price });
                }}
                className={`min-h-10 rounded-md border px-1 py-1 text-xs font-bold tabular-nums transition disabled:cursor-not-allowed disabled:opacity-45 ${sideStyle[side]}`}>
                <span className="block text-[10px]">{side}</span>
                <span>{price ?? '—'}</span>
              </button>;
            })}
            {(!exchangePrice(selection, 'BACK') || !exchangePrice(selection, 'LAY')) &&
              <span className="col-span-3 text-[10px] text-slate-400">Odds unavailable</span>}
          </div>)}
        </section>;
      })}
    </div>
  );
};

export const CricketExchangeBetSlip: React.FC<{
  target: ExchangeTarget;
  onClose: () => void;
  onBetPlaced: () => void;
  onToast: (message: string, error?: boolean) => void;
}> = ({ target, onClose, onBetPlaced, onToast }) => {
  const { isAuthenticated, user, wallet, refreshAccount } = useAuth();
  const [odds, setOdds] = useState(target.odds);
  const [stake, setStake] = useState('100');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const amounts = exchangeAmounts(stake, odds, target.side);
  const balance = Number(wallet?.cash ?? 0);
  const cash = Number.isFinite(balance) ? Math.max(0, balance) : 0;

  const confirm = async () => {
    if (!isAuthenticated || !user) { setError('Sign in to place a bet.'); return false; }
    if (!amounts || Number(amounts.debit) > cash || busy) return false;
    const payload: CricketExchangeBetRequest = {
      marketId: target.marketId, selectionId: target.selectionId, side: target.side, odds, stake: amounts.stake,
    };
    setBusy(true);
    setError(null);
    try {
      await cricketService.placeFixedExchangeBet(payload, String(user.userId));
      onToast('Exchange bet placed successfully.');
      onBetPlaced();
      void refreshAccount();
      return true;
    } catch (failure) {
      const message = exchangeErrorMessage(failure);
      setError(message);
      onToast(message, true);
      if ((failure as { messageCode?: string })?.messageCode === 'PRICE_CHANGED') {
        // Refresh the server quote and require another explicit confirmation.
        try {
          const markets = await cricketService.getExchangeMarkets(target.matchId);
          const market = markets.find(row => row.id === target.marketId);
          const selection = market?.selections.find(row => row.id === target.selectionId);
          const newPrice = selection && exchangePrice(selection, target.side);
          if (market && selection && newPrice && quoteUsable(market, selection, target.side)) {
            setOdds(newPrice);
            setError('Price refreshed. Review the odds and confirm again.');
          }
        } catch {
          // Retain the original server error.
        }
      }
      return false;
    } finally {
      setBusy(false);
    }
  };

  return <BettingAmountSheet
    open selectedOption={`${target.side} · ${target.selectionName} · ${target.marketName}`}
    amount={stake} busy={busy} disabled={!isAuthenticated || !amounts}
    feedback={!isAuthenticated ? 'Sign in to place a bet.' : error ?? undefined}
    minimumStake={50} maximumStake={50000} availableBalance={cash}
    quickAmounts={[50, 100, 500, 1000, 5000, 25000, 50000]} allInStake={exchangeAllInStake(cash, odds, target.side)}
    requiredBalance={amounts ? Number(amounts.debit) : null}
    confirmLabel={`Place ${target.side} bet`}
    details={<div className="grid grid-cols-2 gap-2 rounded-xl border border-[var(--casino-border)] bg-[var(--casino-raised)] p-3 text-xs">
      <span>Odds <strong className="text-white">{odds}</strong></span>
      <span>Main wallet <strong className="text-white">₹{cash.toFixed(2)}</strong></span>
      <span>{target.side === 'LAY' ? 'Liability (debit)' : 'Stake (debit)'} <strong className="block text-white">{amounts ? `₹${amounts.debit}` : '—'}</strong></span>
      <span>Potential profit <strong className="block text-emerald-300">{amounts ? `₹${amounts.profit}` : '—'}</strong></span>
      {!amounts && <span className="col-span-2 text-amber-300">Enter ₹50–₹50,000 with at most two decimals.</span>}
    </div>}
    onAmountChange={setStake} onClose={() => { if (!busy) onClose(); }} onConfirm={confirm}
  />;
};
