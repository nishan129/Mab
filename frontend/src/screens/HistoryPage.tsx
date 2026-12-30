'use client';

import React, { useState, useEffect, useRef } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { gameService } from '../services/gameService';
import { walletService } from '../services/walletService';
import { BetHistoryItem, FinancialOrder } from '../types';
import { 
  History, 
  Wallet, 
  Gamepad2, 
  TrendingUp, 
  TrendingDown, 
  CheckCircle2,
  AlertCircle
} from 'lucide-react';

export const HistoryPage: React.FC = () => {
  const searchParams = useSearchParams();
  const requestedTab = searchParams.get('tab');
  const requestedFilter = searchParams.get('filter');
  const requestedOrder = searchParams.get('order');
  const orderRequest = useRef(0);
  const betRequest = useRef(0);
  const [activeTab, setActiveTab] = useState<'BETS' | 'ORDERS'>(requestedTab === 'orders' ? 'ORDERS' : 'BETS');

  // Bets State
  const [bets, setBets] = useState<BetHistoryItem[]>([]);
  const [betFilter, setBetFilter] = useState<'ALL' | 'WIN' | 'LOSS' | 'PENDING' | 'REFUNDED'>('ALL');
  const [betPage, setBetPage] = useState(1);
  const [betTotal, setBetTotal] = useState(0);
  const [betFinished, setBetFinished] = useState(false);
  const betPageSize = 20;
  const [loadingBets, setLoadingBets] = useState<boolean>(true);
  const [betsError, setBetsError] = useState<string | null>(null);

  // Orders State
  const [orders, setOrders] = useState<FinancialOrder[]>([]);
  const [orderFilter, setOrderFilter] = useState<'ALL' | 'DEPOSIT' | 'WITHDRAWAL'>(() => {
    return requestedFilter === 'WITHDRAWAL' || requestedFilter === 'DEPOSIT' ? requestedFilter : 'ALL';
  });
  const [loadingOrders, setLoadingOrders] = useState<boolean>(false);
  const [ordersRefresh, setOrdersRefresh] = useState(0);
  const [ordersError, setOrdersError] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [actionError, setActionError] = useState(false);
  const [utrDrafts, setUtrDrafts] = useState<Record<string, string>>({});
  const [submittingUtr, setSubmittingUtr] = useState<string | null>(null);

  useEffect(() => {
    setActiveTab(requestedTab === 'orders' ? 'ORDERS' : 'BETS');
    setOrderFilter(requestedFilter === 'WITHDRAWAL' || requestedFilter === 'DEPOSIT' ? requestedFilter : 'ALL');
  }, [requestedFilter, requestedTab]);

  const fetchBets = async () => {
    const request = ++betRequest.current;
    setLoadingBets(true);
    setBetsError(null);
    try {
      const res = await gameService.getBetHistory(betFilter, betPage, betPageSize);
      if (request !== betRequest.current) return;
      setBets(res.historyList || []);
      setBetTotal(res.totalCount || 0);
      setBetFinished(res.finished ?? true);
    } catch (e) {
      if (request === betRequest.current) setBetsError('Could not load bets. Try again.');
    } finally {
      if (request === betRequest.current) setLoadingBets(false);
    }
  };

  const fetchOrders = async () => {
    const request = ++orderRequest.current;
    setLoadingOrders(true);
    setOrdersError(null);
    try {
      if (requestedOrder) {
        const order = await walletService.getFinancialOrder(requestedOrder);
        if (request === orderRequest.current) setOrders(order ? [order] : []);
      } else if (orderFilter === 'WITHDRAWAL') {
        const res = await walletService.getWithdrawalHistory();
        if (request !== orderRequest.current) return;
        setOrders((res.withdrawals || []).map((w: any) => ({ orderId: w.withdrawalId, type: 'WITHDRAWAL', amount: w.amount, status: w.status,
          channel: w.paymentMethod, destination: w.paymentDetails?.upiId || w.paymentDetails?.accountNumber || w.paymentDetails?.bankName,
          rejectionReason: w.rejectionReason, reviewedAt: w.reviewedAt, paidAt: w.paidAt, refunded: w.refunded, createdAt: w.createdAt, speedup: w.speedup })));
      } else if (orderFilter === 'ALL') {
        const [ordersResult, withdrawalResult] = await Promise.all([walletService.getFinancialOrders('ALL'), walletService.getWithdrawalHistory()]);
        if (request !== orderRequest.current) return;
        const withdrawalOrders = (withdrawalResult.withdrawals || []).map((w: any) => ({ orderId: w.withdrawalId, type: 'WITHDRAWAL' as const, amount: w.amount, status: w.status,
          channel: w.paymentMethod, destination: w.paymentDetails?.upiId || w.paymentDetails?.accountNumber || w.paymentDetails?.bankName,
          rejectionReason: w.rejectionReason, reviewedAt: w.reviewedAt, paidAt: w.paidAt, refunded: w.refunded, createdAt: w.createdAt, speedup: w.speedup }));
        setOrders([...(ordersResult.orders || []).filter(o => o.type !== 'WITHDRAWAL'), ...withdrawalOrders].sort((a, b) => b.createdAt.localeCompare(a.createdAt)));
      } else {
        const res = await walletService.getFinancialOrders(orderFilter);
        if (request !== orderRequest.current) return;
        setOrders(res.orders || []);
      }
    } catch (e) {
      if (request === orderRequest.current) setOrdersError('Could not load orders. Try again.');
    } finally {
      if (request === orderRequest.current) setLoadingOrders(false);
    }
  };

  useEffect(() => {
    if (activeTab === 'BETS') {
      fetchBets();
    } else {
      fetchOrders();
    }
    return () => {
      betRequest.current++;
      orderRequest.current++;
    };
  }, [activeTab, betFilter, betPage, orderFilter, requestedOrder, ordersRefresh]);

  useEffect(() => {
    const refreshOrdersOnNotice = () => {
      if (activeTab === 'ORDERS') setOrdersRefresh(current => current + 1);
    };
    window.addEventListener('user-notice', refreshOrdersOnNotice);
    return () => window.removeEventListener('user-notice', refreshOrdersOnNotice);
  }, [activeTab, orderFilter, requestedOrder]);

  const handleSpeedup = async (orderId: string) => {
    try {
      setActionError(false);
      await walletService.speedupWithdrawal(orderId);
      setActionMsg(`Priority review requested for order ${orderId}. Track the transfer status here.`);
      setOrdersRefresh(current => current + 1);
    } catch (e: any) {
      setActionError(true);
      setActionMsg(e.message || 'Speed-up request failed.');
    }
  };

  const handleCancel = async (orderId: string) => {
    if (!window.confirm(`Are you sure you want to cancel withdrawal ${orderId}? The balance will be restored immediately.`)) return;
    try {
      setActionError(false);
      await walletService.cancelWithdrawal(orderId);
      setActionMsg(`Withdrawal ${orderId} cancelled. Balance refunded.`);
      setOrdersRefresh(current => current + 1);
    } catch (e: any) {
      setActionError(true);
      setActionMsg(e.message || 'Failed to cancel withdrawal.');
    }
  };

  const submitDepositReference = async (orderId: string) => {
    const utr = (utrDrafts[orderId] || '').trim();
    if (!/^[a-z0-9]{10,30}$/i.test(utr)) {
      setActionError(true);
      setActionMsg('Enter a transaction reference of 10 to 30 letters or digits.');
      return;
    }
    setSubmittingUtr(orderId);
    setActionError(false);
    setActionMsg(null);
    try {
      await walletService.submitUtr(orderId, utr);
      setActionMsg(`Reference submitted for order ${orderId}. Waiting for payment review.`);
      setUtrDrafts(current => ({ ...current, [orderId]: '' }));
      setOrdersRefresh(current => current + 1);
    } catch (error) {
      setActionError(true);
      setActionMsg(error instanceof Error ? error.message : 'Could not submit the reference. Check the order and retry.');
    } finally {
      setSubmittingUtr(null);
    }
  };

  return (
    <div className="min-h-screen bg-[var(--casino-bg)] text-gray-100 pb-24 pt-6 sm:pt-8">
      <div className="mx-auto max-w-4xl space-y-5 px-4 sm:space-y-6 sm:px-6">
        
        {/* Header */}
        <div className="flex items-start gap-3 rounded-2xl border border-[var(--casino-border)] bg-[var(--casino-raised)] p-4 shadow-lg sm:items-center sm:gap-4 sm:p-5">
          <div className="grid h-11 w-11 shrink-0 place-items-center rounded-xl border border-amber-300/20 bg-amber-400/10 text-amber-300 sm:h-12 sm:w-12">
            <History className="h-5 w-5 sm:h-6 sm:w-6" />
          </div>
          <div className="min-w-0">
            <h1 className="break-words text-xl font-black tracking-wide text-white sm:text-2xl">Account History</h1>
            <p className="mt-1 text-xs leading-relaxed text-gray-400 sm:text-sm">Review your game wagers, wins, deposits, and payouts.</p>
          </div>
        </div>

        {/* Tab Switcher */}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 sm:gap-4">
          <button
            onClick={() => setActiveTab('BETS')}
            aria-pressed={activeTab === 'BETS'}
            className={`flex min-h-[68px] min-w-0 items-center gap-3 rounded-2xl border p-3.5 text-left transition-all sm:min-h-[76px] sm:p-4 ${
              activeTab === 'BETS'
                ? 'border-amber-300/50 bg-amber-400/10 shadow-md shadow-amber-950/20'
                : 'border-[var(--casino-border)] bg-[var(--casino-raised)] hover:border-amber-300/30 hover:bg-white/[.025]'
            }`}
          >
            <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ${activeTab === 'BETS' ? 'bg-amber-400 text-[#111827]' : 'bg-[var(--casino-surface)] text-amber-300'}`}>
              <Gamepad2 className="h-5 w-5" />
            </span>
            <span className="min-w-0 flex-1">
              <span className={`block break-words text-sm font-black leading-snug ${activeTab === 'BETS' ? 'text-amber-100' : 'text-gray-200'}`}>Bet History</span>
              <span className="mt-1 block text-[11px] leading-relaxed text-gray-400">View wagers and results</span>
            </span>
          </button>

          <button
            onClick={() => setActiveTab('ORDERS')}
            aria-pressed={activeTab === 'ORDERS'}
            className={`flex min-h-[68px] min-w-0 items-center gap-3 rounded-2xl border p-3.5 text-left transition-all sm:min-h-[76px] sm:p-4 ${
              activeTab === 'ORDERS'
                ? 'border-amber-300/50 bg-amber-400/10 shadow-md shadow-amber-950/20'
                : 'border-[var(--casino-border)] bg-[var(--casino-raised)] hover:border-amber-300/30 hover:bg-white/[.025]'
            }`}
          >
            <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ${activeTab === 'ORDERS' ? 'bg-amber-400 text-[#111827]' : 'bg-[var(--casino-surface)] text-amber-300'}`}>
              <Wallet className="h-5 w-5" />
            </span>
            <span className="min-w-0 flex-1">
              <span className={`block break-words text-sm font-black leading-snug ${activeTab === 'ORDERS' ? 'text-amber-100' : 'text-gray-200'}`}>Recharge &amp; Payout Orders</span>
              <span className="mt-1 block text-[11px] leading-relaxed text-gray-400">Track deposits and withdrawals</span>
            </span>
          </button>
        </div>

        {/* Action alert */}
        {actionMsg && (
          <div role={actionError ? 'alert' : 'status'} className={`p-3 rounded-2xl border flex items-center gap-2 text-xs font-semibold ${actionError ? 'bg-rose-500/15 border-rose-500/30 text-rose-300' : 'bg-emerald-500/15 border-emerald-500/30 text-emerald-300'}`}>
            {actionError ? <AlertCircle size={16} aria-hidden="true" /> : <CheckCircle2 size={16} aria-hidden="true" />}
            <span>{actionMsg}</span>
          </div>
        )}

        {/* TAB 1: BET HISTORY */}
        {activeTab === 'BETS' && (
          <div className="space-y-4 rounded-2xl border border-[var(--casino-border)] bg-[var(--casino-raised)] p-4 sm:space-y-5 sm:p-5">
            <div className="flex flex-wrap items-center gap-2">
              {(['ALL', 'WIN', 'LOSS', 'PENDING', 'REFUNDED'] as const).map((filter) => <button key={filter} onClick={() => { setBetFilter(filter); setBetPage(1); }} aria-pressed={betFilter === filter} className={`rounded-xl px-3 py-1.5 text-xs font-bold transition-all ${betFilter === filter ? 'bg-amber-500 text-[#17120a]' : 'bg-[var(--casino-raised)] text-gray-400 hover:text-white'}`}>{filter === 'ALL' ? 'All' : filter === 'WIN' ? 'Win' : filter === 'LOSS' ? 'Loss' : filter === 'PENDING' ? 'Pending' : 'Refunded'}</button>)}
            </div>

            {loadingBets ? (
              <div className="p-12 text-center text-gray-400 text-xs font-bold">Loading bet ledger...</div>
            ) : betsError ? (
              <div role="alert" className="space-y-3 rounded-xl border border-rose-500/30 p-4 text-sm text-rose-200"><p>{betsError}</p><button type="button" className="cx-btn" onClick={() => void fetchBets()}>Retry bets</button></div>
            ) : bets.length === 0 ? (
              <div className="p-12 text-center bg-[var(--casino-raised)] rounded-3xl border border-[var(--casino-border)] text-gray-400 text-xs font-bold">
                No bets found for this filter.
              </div>
            ) : (
              <div className="overflow-hidden rounded-2xl border border-[var(--casino-border)] bg-[var(--casino-surface)] shadow-xl">
                <div className="divide-y divide-[#202a3d]">
                  {bets.map((b) => {
                    const profitLoss = b.profitLoss;
                    const resultTone = b.status === 'WIN' ? 'text-emerald-300' : b.status === 'LOSS' ? 'text-rose-300' : 'text-amber-200';
                    return <article key={b.id} className="flex flex-col gap-3 p-4 transition-colors hover:bg-white/[.025] sm:flex-row sm:items-center sm:justify-between">
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-extrabold text-sm text-white">{b.name}</span>
                          <span className="rounded bg-[var(--casino-surface)] px-2 py-0.5 text-[10px] font-bold text-amber-300">{b.gameType}</span>
                          <span className={`rounded px-2 py-0.5 text-[10px] font-black ${resultTone} bg-white/[.04]`}>{b.status}</span>
                        </div>
                        <p className="break-words text-[11px] text-gray-400">Issue / round: {b.issueNumber || '—'}{b.betType ? ` · ${b.betType}` : ''}{b.selectedOption ? ` · ${b.selectedOption}` : ''}</p>
                        <p className="text-[11px] text-gray-500">Placed {b.time ? new Date(b.time).toLocaleString() : '—'}{b.settledAt ? ` · Settled ${new Date(b.settledAt).toLocaleString()}` : ''}</p>
                        {b.result && <p className="text-[11px] text-gray-500">Result: {b.result}</p>}
                      </div>
                      <div className="flex shrink-0 items-center justify-between gap-5 text-right sm:block">
                        <p className="text-xs text-gray-400">Bet: ₹{b.bet.toFixed(2)}</p>
                        <p className={`flex items-center justify-end gap-1 text-sm font-black ${resultTone}`}>
                          {b.status === 'WIN' ? <TrendingUp className="h-3.5 w-3.5" /> : b.status === 'LOSS' ? <TrendingDown className="h-3.5 w-3.5" /> : null}
                          {b.status === 'PENDING' ? 'Pending settlement' : `${profitLoss > 0 ? '+' : profitLoss < 0 ? '−' : ''}₹${Math.abs(profitLoss).toFixed(2)}`}
                        </p>
                      </div>
                    </article>;
                  })}
                </div>
              </div>
            )}
            {!loadingBets && betTotal > 0 && <div className="flex items-center justify-between gap-3 px-1 text-xs text-gray-400">
              <span>Page {betPage} · {betTotal.toLocaleString()} records</span>
              <div className="flex gap-2"><button type="button" onClick={() => setBetPage((page) => Math.max(1, page - 1))} disabled={betPage <= 1} className="rounded-lg border border-[var(--casino-border)] px-3 py-2 font-bold text-gray-200 disabled:opacity-40">Previous</button><button type="button" onClick={() => setBetPage((page) => page + 1)} disabled={betFinished} className="rounded-lg border border-[var(--casino-border)] px-3 py-2 font-bold text-gray-200 disabled:opacity-40">Next</button></div>
            </div>}
          </div>
        )}

        {/* TAB 2: FINANCIAL ORDERS */}
        {activeTab === 'ORDERS' && (
          <div className="space-y-4 rounded-2xl border border-[var(--casino-border)] bg-[var(--casino-raised)] p-4 sm:space-y-5 sm:p-5">
            {/* Filter buttons */}
            {requestedOrder ? <Link className="cx-btn w-fit" href="/history?tab=orders">Show all orders</Link> : <div className="flex flex-wrap items-center gap-2">
              {(['ALL', 'DEPOSIT', 'WITHDRAWAL'] as const).map((flt) => (
                <button
                  key={flt}
                  onClick={() => setOrderFilter(flt)}
                  aria-pressed={orderFilter === flt}
                  className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-all ${
                    orderFilter === flt ? 'bg-amber-600 text-white' : 'bg-[var(--casino-raised)] text-gray-400 hover:text-white'
                  }`}
                >
                  {flt}
                </button>
              ))}
            </div>}

            {loadingOrders ? (
              <div className="p-12 text-center text-gray-400 text-xs font-bold">Loading orders...</div>
            ) : ordersError ? (
              <div role="alert" className="space-y-3 rounded-xl border border-rose-500/30 p-4 text-sm text-rose-200"><p>{ordersError}</p><button type="button" className="cx-btn" onClick={() => void fetchOrders()}>Retry orders</button></div>
            ) : orders.length === 0 ? (
              <div className="p-12 text-center bg-[var(--casino-raised)] rounded-3xl border border-[var(--casino-border)] text-gray-400 text-xs font-bold">
                {requestedOrder ? 'This order could not be found in your account.' : 'No orders recorded yet.'}
              </div>
            ) : (
              <div className="space-y-3">
                {orders.map((ord) => (
                  <div
                    key={ord.orderId}
                    className="p-4 rounded-2xl bg-[var(--casino-raised)] border border-[var(--casino-border)] hover:border-[var(--casino-border)] transition-all flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                  >
                    <div className="space-y-1">
                      <div className="flex items-center gap-2">
                        <span className={`text-[10px] font-black px-2 py-0.5 rounded ${
                          ord.type === 'DEPOSIT' ? 'bg-emerald-500/20 text-emerald-400' : 'bg-amber-500/20 text-amber-400'
                        }`}>
                          {ord.type}
                        </span>
                        <span className="font-mono text-xs text-white font-bold">{ord.orderId}</span>
                        {ord.channel && <span className="text-[10px] text-gray-400">({ord.channel})</span>}
                      </div>
                      <p className="text-[11px] text-gray-400">
                        {ord.utrSubmittedAt || ord.createdAt} {ord.utr ? `• UTR: ${ord.utr}` : ''}
                      </p>
                      {ord.type === 'WITHDRAWAL' && ord.destination && <p className="text-[10px] text-gray-500">{ord.channel}: {ord.destination}</p>}
                      {ord.type === 'WITHDRAWAL' && ord.rejectionReason && <p className="text-[10px] text-rose-300">{ord.status === 'FAILED' ? 'Transfer failed' : 'Rejected'}: {ord.rejectionReason}{ord.refunded ? ' · Refund credited' : ''}</p>}
                      {ord.type === 'WITHDRAWAL' && ord.reviewedAt && <p className="text-[10px] text-emerald-300">Reviewed: {ord.reviewedAt}{ord.status === 'APPROVED' ? ' · Approved for transfer' : ''}</p>}
                      {ord.type === 'WITHDRAWAL' && ord.paidAt && <p className="text-[10px] text-emerald-300">Transfer marked paid: {ord.paidAt}</p>}
                      {ord.type === 'DEPOSIT' && ord.status === 'PENDING' && ord.utr && <p className="text-[10px] text-amber-200">Submitted - waiting for admin verification · Current status: PENDING</p>}
                      {ord.type === 'DEPOSIT' && ord.status === 'PENDING' && !ord.utr && ord.requiresReference === true && <div className="space-y-2 pt-2">
                        <p className="text-xs text-amber-200">If you have paid, enter the reference from your payment app. Check the order amount before submitting.</p>
                        <label htmlFor={`utr-${ord.orderId}`} className="block text-xs font-bold">Transaction reference for order {ord.orderId}</label>
                        <div className="flex flex-wrap gap-2">
                          <input id={`utr-${ord.orderId}`} value={utrDrafts[ord.orderId] || ''} onChange={event => setUtrDrafts(current => ({ ...current, [ord.orderId]: event.target.value.replace(/[^a-z0-9]/gi, '').slice(0, 30) }))} className="min-h-11 min-w-0 flex-1 rounded-lg border border-[var(--casino-border)] bg-[var(--casino-surface)] px-3 text-sm" />
                          <button type="button" className="cx-btn cx-primary" disabled={submittingUtr === ord.orderId} onClick={() => void submitDepositReference(ord.orderId)}>{submittingUtr === ord.orderId ? 'Submitting…' : 'Submit reference'}</button>
                        </div>
                      </div>}
                      {ord.type === 'DEPOSIT' && ord.status === 'PENDING' && !ord.requiresReference && <p className="text-xs text-gray-300">Waiting for payment confirmation.</p>}
                      {ord.type === 'DEPOSIT' && ord.status === 'EXPIRED' && <p className="text-xs text-gray-300">This payment window expired. If you already paid, contact account support with the order number.</p>}
                      {ord.type === 'DEPOSIT' && ord.status === 'APPROVED' && <p className="text-[10px] text-emerald-300">Credited: {ord.confirmedAt || 'Approved'}{ord.transactionId ? ` · Transaction: ${ord.transactionId}` : ''}</p>}
                    </div>

                    <div className="flex items-center justify-between sm:justify-end gap-4">
                      <div className="text-right">
                        <span className="text-base font-black text-white">
                          ₹{ord.amount.toFixed(2)}
                        </span>
                        <div className="flex items-center justify-end gap-1 mt-0.5">
                          <span className={`text-[10px] font-black uppercase px-2 py-0.5 rounded ${
                            ['APPROVED', 'PAID'].includes(ord.status) ? 'bg-emerald-500/20 text-emerald-400' :
                            ['PENDING', 'PROCESSING', 'IN_REVIEW'].includes(ord.status) ? 'bg-amber-500/20 text-amber-400' :
                            'bg-rose-500/20 text-rose-400'
                          }`}>
                            {ord.status === 'SUCCESS' && ord.type === 'WITHDRAWAL' ? 'PAID' : ord.status.replaceAll('_', ' ')}
                          </span>
                        </div>
                      </div>

                      {/* Speedup and Cancel actions for PENDING withdrawals */}
                      {ord.type === 'WITHDRAWAL' && (ord.status === 'PENDING' || ord.status === 'IN_REVIEW') && (
                        <div className="flex flex-wrap items-center gap-1.5">
                          <button
                            onClick={() => handleSpeedup(ord.orderId)}
                            disabled={ord.speedup}
                            className="p-2 rounded-xl bg-amber-500/20 hover:bg-amber-500/30 text-amber-400 text-xs font-bold transition-colors"
                          >
                            {ord.speedup ? 'Priority requested' : 'Request priority'}
                          </button>
                          <button
                            onClick={() => handleCancel(ord.orderId)}
                            className="p-2 rounded-xl bg-rose-500/20 hover:bg-rose-500/30 text-rose-400 text-xs font-bold transition-colors"
                          >
                            Cancel withdrawal
                          </button>
                        </div>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

      </div>
    </div>
  );
};
