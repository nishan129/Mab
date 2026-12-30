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
const EXCHANGE_SIDES = ['BACK', 'LAY'] as const;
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
    <div ref={panelRef} className="cricket-markets">
      {loading && <p role="status" className="text-xs text-gray-400">Loading market odds…</p>}
      {error && <p role="status" className="text-xs text-amber-300">{error}</p>}
      {!loading && (['TOSS', 'MATCH_WINNER'] as const).map(type => {
        const market = markets.find(row => row.marketType === type);
        const marketStatus = market?.status === 'SETTLED' ? 'Settled'
          : market?.status === 'VOID' ? 'Void'
          : market && (market.status !== 'OPEN' || Date.parse(market.closesAt) <= clock) ? 'Suspended' : null;
        return <section key={type} aria-label={marketName(type)} className="cricket-market">
          <div className="cricket-price-grid cricket-market-heading">
            <div>
              <h3>{marketName(type)}</h3>
              {marketStatus && <span className="cricket-market-status">{marketStatus}</span>}
            </div>
            {!!market?.selections.length && <>
              <span className="text-sky-300" aria-hidden="true">Back</span>
              <span className="text-pink-300" aria-hidden="true">Lay</span>
            </>}
          </div>
          {!market?.selections.length && <p className="text-xs text-slate-400">Odds unavailable</p>}
          {market?.selections.map(selection => <div key={selection.id} className="cricket-price-grid cricket-market-selection">
            <span className="cricket-selection-name">{selection.name}</span>
            {EXCHANGE_SIDES.map(side => {
              const price = exchangePrice(selection, side);
              const disabled = Boolean(error) || !quoteUsable(market, selection, side, clock);
              return <button key={side} type="button" data-side={side} disabled={disabled}
                aria-label={`${side} ${selection.name} ${marketName(type)} ${price ?? 'Odds unavailable'}`}
                onClick={() => {
                  if (!price || !quoteUsable(market, selection, side)) return;
                  onSelect({ matchId, marketId: market.id, selectionId: selection.id,
                    marketName: marketName(type), selectionName: selection.name, side, odds: price });
                }}
                className={`cricket-price border tabular-nums ${sideStyle[side]}`}>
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
  const [{ side, odds }, setQuote] = useState({ side: target.side, odds: target.odds });
  const [stake, setStake] = useState('100');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [switching, setSwitching] = useState(false);
  const [sideError, setSideError] = useState<string | null>(null);
  const operationInFlight = useRef(false);
  const amounts = exchangeAmounts(stake, odds, side);
  const balance = Number(wallet?.cash ?? 0);
  const cash = Number.isFinite(balance) ? Math.max(0, balance) : 0;

  const readPrice = async (nextSide: CricketExchangeSide) => {
    const markets = await cricketService.getExchangeMarkets(target.matchId);
    const market = markets.find(row => row.id === target.marketId);
    const selection = market?.selections.find(row => row.id === target.selectionId);
    return market && selection && quoteUsable(market, selection, nextSide)
      ? exchangePrice(selection, nextSide) : null;
  };

  const switchSide = async (nextSide: CricketExchangeSide) => {
    if (nextSide === side || operationInFlight.current) return;
    operationInFlight.current = true;
    setSwitching(true);
    setSideError(null);
    try {
      const price = await readPrice(nextSide);
      if (price === null) {
        setSideError(`${nextSide === 'BACK' ? 'Back' : 'Lay'} odds are unavailable for this selection.`);
        return;
      }
      setQuote({ side: nextSide, odds: price });
      setError(null);
    } catch (failure) {
      setSideError(exchangeErrorMessage(failure));
    } finally {
      operationInFlight.current = false;
      setSwitching(false);
    }
  };

  const confirm = async () => {
    if (!isAuthenticated || !user) { setError('Sign in to place a bet.'); return false; }
    if (!amounts || Number(amounts.debit) > cash || operationInFlight.current) return false;
    const payload: CricketExchangeBetRequest = {
      marketId: target.marketId, selectionId: target.selectionId, side, odds, stake: amounts.stake,
    };
    operationInFlight.current = true;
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
          const newPrice = await readPrice(side);
          if (newPrice !== null) {
            setQuote({ side, odds: newPrice });
            setError('Price refreshed. Review the odds and confirm again.');
          }
        } catch {
          // Retain the original server error.
        }
      }
      return false;
    } finally {
      operationInFlight.current = false;
      setBusy(false);
    }
  };

  return <BettingAmountSheet
    open selectedOption={`${side} · ${target.selectionName} · ${target.marketName}`}
    appearance="cricket"
    heading={<>
      <span className="cricket-slip-market">{target.marketName}</span>
      <span className="cricket-slip-selection">{target.selectionName}</span>
      <span className="cricket-slip-odds"><small>Odds</small>{odds}</span>
    </>}
    amount={stake} busy={busy} disabled={!isAuthenticated || !amounts || switching}
    feedback={!isAuthenticated ? 'Sign in to place a bet.' : error ?? undefined}
    minimumStake={50} maximumStake={50000} availableBalance={isAuthenticated ? cash : null}
    quickAmounts={[50, 100, 500, 1000, 5000, 25000, 50000]} allInStake={exchangeAllInStake(cash, odds, side)}
    requiredBalance={amounts ? Number(amounts.debit) : null}
    confirmLabel={`Place ${side} bet`}
    details={<>
      <div className="cricket-slip-sides" role="group" aria-label="Bet side" aria-busy={switching}>
        {EXCHANGE_SIDES.map(option => (
          <button key={option} type="button" data-side={option} aria-pressed={side === option}
            disabled={busy || switching} onClick={() => void switchSide(option)}>
            {option === 'BACK' ? 'Back' : 'Lay'}
          </button>
        ))}
      </div>
      {(switching || sideError) && <p className="cricket-slip-side-feedback" role="status">{switching ? 'Checking odds…' : sideError}</p>}
      <dl className="cricket-slip-summary">
        <div><dt>Main wallet</dt><dd>₹{cash.toFixed(2)}</dd></div>
        <div><dt>{side === 'LAY' ? 'Liability (debit)' : 'Stake debit'}</dt><dd>{amounts ? `₹${amounts.debit}` : '—'}</dd></div>
        <div><dt>Potential profit</dt><dd className="cricket-slip-profit">{amounts ? `₹${amounts.profit}` : '—'}</dd></div>
      </dl>
      {!amounts && <p className="cricket-slip-stake-hint">Enter ₹50–₹50,000 with at most two decimals.</p>}
    </>}
    onAmountChange={setStake} onClose={() => { if (!busy) onClose(); }} onConfirm={confirm}
  />;
};
