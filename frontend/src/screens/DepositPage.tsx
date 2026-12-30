'use client';

import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import confetti from 'canvas-confetti';
import { 
  CreditCard, 
  Zap, 
  CheckCircle2, 
  AlertCircle, 
  Clock, 
  ArrowRight, 
  ShieldCheck
} from 'lucide-react';
import { walletService, DepositInfo, CreateDepositResult } from '../services/walletService';
import { PayChannel } from '../types';
import { useAuth } from '../context/AuthContext';

export const DepositPage: React.FC = () => {
  const { wallet, refreshAccount } = useAuth();

  const [depositInfo, setDepositInfo] = useState<DepositInfo | null>(null);
  const [selectedChannel, setSelectedChannel] = useState<string>('');
  const [selectedAmount, setSelectedAmount] = useState<number>(500);
  const [customAmount, setCustomAmount] = useState<string>('');
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Active deposit order state
  const [activeOrder, setActiveOrder] = useState<CreateDepositResult | null>(null);
  const [utrNumber, setUtrNumber] = useState<string>('');
  const [isSubmittingUtr, setIsSubmittingUtr] = useState<boolean>(false);
  const [utrSuccessMsg, setUtrSuccessMsg] = useState<string | null>(null);
  const trackedOrderHref = activeOrder
    ? '/history?' + new URLSearchParams({ tab: 'orders', filter: 'DEPOSIT', order: activeOrder.orderId })
    : '/history?tab=orders&filter=DEPOSIT';

  const presetList = depositInfo?.presetAmounts || [100, 300, 500, 1000, 2000, 5000, 10000];
  const channels: PayChannel[] = depositInfo?.channels || [];
  const selectedPayChannel = channels.find((channel) => channel.id === selectedChannel);

  useEffect(() => {
    const fetchInfo = async () => {
      try {
        const info = await walletService.getDepositInfo();
        setDepositInfo(info);
        if (info.channels?.length > 0) {
          setSelectedChannel(info.channels[0].id);
        } else {
          setSelectedChannel('');
        }
      } catch (e: any) {
        setErrorMsg(e.message || 'Failed to load deposit channels');
      } finally {
        setIsLoading(false);
      }
    };
    fetchInfo();
  }, []);

  const handlePresetClick = (amount: number) => {
    setSelectedAmount(amount);
    setCustomAmount('');
  };

  const handleCustomChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setCustomAmount(e.target.value);
    const num = parseFloat(e.target.value);
    setSelectedAmount(e.target.value && !isNaN(num) ? num : 0);
  };

  const handleCreateOrder = async () => {
    const selected = channels.find((channel) => channel.id === selectedChannel);
    if (!Number.isFinite(selectedAmount) || !selected || selectedAmount < selected.min || selectedAmount > selected.max) {
      setErrorMsg(`Enter an amount between INR ${selected?.min ?? 100} and INR ${selected?.max ?? 50000}.`);
      return;
    }
    setErrorMsg(null);
    setIsSubmitting(true);
    try {
      const res = await walletService.createDepositOrder(selectedAmount, selectedChannel);
      setActiveOrder(res);
    } catch (e: any) {
      setErrorMsg(e.message || 'Deposit order creation failed');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSubmitUtr = async (e: React.FormEvent) => {
    e.preventDefault();
    if (utrSuccessMsg) return;
    if (!activeOrder || !/^[a-z0-9]{10,30}$/i.test(utrNumber.trim())) {
      setErrorMsg('Enter a valid UTR or transaction reference (10 to 30 letters or digits).');
      return;
    }
    setErrorMsg(null);
    setIsSubmittingUtr(true);
    try {
      await walletService.submitUtr(activeOrder.orderId, utrNumber.trim());
      setUtrSuccessMsg('Transaction reference submitted. Your payment is waiting for review.');
      confetti({ particleCount: 70, spread: 60, origin: { y: 0.6 }, disableForReducedMotion: true });
      await refreshAccount().catch(() => undefined);
    } catch (e: any) {
      setErrorMsg(e.message || 'Failed to submit UTR');
    } finally {
      setIsSubmittingUtr(false);
    }
  };



  return (
    <div className="min-h-screen bg-[var(--casino-bg)] text-gray-100 pb-24 pt-6">
      <div className="max-w-2xl mx-auto px-4 sm:px-6 space-y-6">
        
        {/* Header */}
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-black text-white tracking-wide">Deposit Cash</h1>
            <p className="text-xs text-gray-400">Pay by UPI QR and track verification securely</p>
          </div>
          <div className="text-right">
            <span className="text-[10px] uppercase font-bold text-gray-400">Current Balance</span>
            <p className="text-base font-black text-emerald-400">
              ₹{(wallet?.balance ?? 0).toFixed(2)}
            </p>
          </div>
        </div>

        <div className="p-4 rounded-2xl bg-amber-500/10 border border-amber-500/25 text-xs text-gray-200">
          Your wallet is credited with the exact deposit amount after admin verification. Pending deposits do not change your balance.
          <Link className="mt-2 inline-flex min-h-11 items-center font-bold underline" href={trackedOrderHref}>{activeOrder ? 'Track this deposit' : 'Check or resume a deposit'}</Link>
        </div>

        {/* Error notification */}
        {errorMsg && (
          <div role="alert" className="p-3 bg-rose-500/15 border border-rose-500/30 rounded-2xl flex items-center gap-2 text-rose-300 text-xs font-semibold">
            <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
            <span>{errorMsg}</span>
          </div>
        )}

        {/* STEP 1: If no active order, select channel and amount */}
        {!activeOrder ? (
          <div className="bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-3xl p-6 shadow-xl space-y-6">
            
            {/* Pay Channels */}
            <div className="space-y-2">
              <h3 className="text-xs font-bold text-gray-300 block">1. Select Payment Channel</h3>
              {channels.length === 0 ? <div className="rounded-2xl border border-[var(--casino-border)] bg-[var(--casino-surface)] p-4 text-xs text-gray-400">No deposit methods are currently available. Please check back later.</div> : <div className="grid grid-cols-2 gap-2.5">
                {channels.map((ch) => (
                  <button
                    key={ch.id}
                    type="button"
                    aria-pressed={selectedChannel === ch.id}
                    onClick={() => setSelectedChannel(ch.id)}
                    className={`p-3 rounded-2xl border text-left transition-all flex items-center justify-between ${
                      selectedChannel === ch.id
                        ? 'bg-amber-500/15 border-amber-500 text-white shadow-md'
                        : 'bg-[var(--casino-surface)] border-[var(--casino-border)] text-gray-300 hover:border-gray-500'
                    }`}
                  >
                    <div className="flex min-w-0 items-center gap-2.5">
                      {ch.logoUrl && <img src={ch.logoUrl} alt="" className="h-8 w-8 shrink-0 rounded-lg object-contain" />}
                      <div className="min-w-0">
                      <p className="text-xs font-extrabold">{ch.name}</p>
                      <p className="text-[10px] text-gray-400">₹{ch.min.toLocaleString('en-IN')} – ₹{ch.max.toLocaleString('en-IN')}</p>
                      </div>
                    </div>
                  </button>
                ))}
              </div>}
            </div>

            {selectedPayChannel && <div className="space-y-3 rounded-2xl border border-[var(--casino-border)] bg-[var(--casino-surface)] p-4">
              <div className="flex items-center gap-2"><CreditCard className="h-4 w-4 text-amber-400" /><h3 className="text-xs font-extrabold text-white">{selectedPayChannel.name} payment details</h3></div>
              {selectedPayChannel.type === 'UPI' && selectedPayChannel.upiId && <DetailRow label="UPI ID" value={selectedPayChannel.upiId} />}
              {selectedPayChannel.type === 'BANK' && <div className="space-y-2"><DetailRow label="Account holder" value={selectedPayChannel.accountHolder || '—'} /><DetailRow label="Bank" value={selectedPayChannel.bankName || '—'} /><DetailRow label="Account number" value={selectedPayChannel.accountNumber || '—'} /><DetailRow label="IFSC" value={selectedPayChannel.ifscCode || '—'} /></div>}
              {selectedPayChannel.instructions && <p className="whitespace-pre-wrap break-words text-xs leading-relaxed text-gray-300">{selectedPayChannel.instructions}</p>}
              {selectedPayChannel.qrCodeUrl && <img src={selectedPayChannel.qrCodeUrl} alt={`${selectedPayChannel.name} payment QR code`} className="mx-auto max-h-56 max-w-full rounded-xl bg-white p-2 object-contain" />}
              {selectedPayChannel.type === 'GATEWAY' && <p className="text-[11px] text-gray-400">You will be directed to the configured payment provider after creating the order.</p>}
            </div>}

            {/* Quick Amount Selector */}
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-bold text-gray-300">2. Select Recharge Amount (₹)</h3>
                <span id="deposit-amount-range" className="text-[11px] text-gray-400">Min: INR {selectedPayChannel?.min ?? 100} | Max: INR {(selectedPayChannel?.max ?? 50000).toLocaleString('en-IN')}</span>
              </div>

              <div className="grid grid-cols-3 sm:grid-cols-4 gap-2">
                {presetList.map((amt) => (
                  <button
                    key={amt}
                    type="button"
                    aria-pressed={selectedAmount === amt && !customAmount}
                    onClick={() => handlePresetClick(amt)}
                    className={`py-2.5 rounded-xl text-xs font-black transition-all ${
                      selectedAmount === amt && !customAmount
                        ? 'bg-gradient-to-r from-amber-500 to-amber-400 text-black shadow-lg shadow-amber-500/20'
                        : 'bg-[var(--casino-surface)] border border-[var(--casino-border)] text-gray-300 hover:bg-[var(--casino-raised)]'
                    }`}
                  >
                    ₹{amt.toLocaleString('en-IN')}
                  </button>
                ))}
              </div>

              {/* Custom amount input */}
              <div className="pt-2">
                <label htmlFor="deposit-custom-amount" className="sr-only">Custom amount in rupees</label>
                <div className="relative">
                  <span className="absolute left-3.5 top-1/2 -translate-y-1/2 text-sm font-black text-amber-400">₹</span>
                  <input
                    id="deposit-custom-amount"
                    aria-describedby="deposit-amount-range"
                    type="number"
                    min={selectedPayChannel?.min ?? 100}
                    max={selectedPayChannel?.max ?? 50000}
                    step="0.01"
                    placeholder="Custom amount"
                    value={customAmount}
                    onChange={handleCustomChange}
                    className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-2xl pl-8 pr-4 py-2.5 text-sm text-white font-bold focus:outline-none focus:border-amber-500"
                  />
                </div>
              </div>
            </div>

            {/* Submit Action */}
            <button
              onClick={handleCreateOrder}
              disabled={isLoading || isSubmitting || !selectedPayChannel || selectedAmount < (selectedPayChannel?.min ?? 100) || selectedAmount > (selectedPayChannel?.max ?? 50000)}
              className="w-full py-3.5 rounded-2xl bg-gradient-to-r from-amber-500 to-amber-400 hover:from-amber-400 text-black font-black text-sm shadow-xl shadow-amber-500/20 active:scale-95 transition-all flex items-center justify-center gap-2"
            >
              <Zap className="w-4 h-4 fill-black" />
              <span>{isSubmitting ? 'Creating Order...' : `Pay ₹${selectedAmount} Now`}</span>
              <ArrowRight className="w-4 h-4 stroke-[3]" />
            </button>

            <div className="flex items-center justify-center gap-2 text-[11px] text-gray-400 pt-1">
              <ShieldCheck className="w-4 h-4 text-emerald-400" />
              <span>Wallet credit follows admin payment verification</span>
            </div>
          </div>
        ) : (
          /* STEP 2: Active Order Created — Show QR Code & UTR Submission Form */
          <div className="bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-3xl p-6 shadow-xl space-y-6 animate-in zoom-in-95 duration-200">
            <div className="flex items-center justify-between pb-3 border-b border-[var(--casino-border)]">
              <div>
                <h3 className="text-base font-black text-white">Complete {selectedPayChannel?.name || 'payment'}</h3>
                <p className="text-xs text-gray-400 font-mono">Order: {activeOrder.orderId}</p>
              </div>
              <div className="flex items-center gap-1.5 text-xs text-amber-400 font-bold bg-amber-500/10 px-2.5 py-1 rounded-full border border-amber-500/20">
                <Clock className="w-3.5 h-3.5" />
                <span>{activeOrder.expireTime ? `Expires ${new Date(activeOrder.expireTime < 1_000_000_000_000 ? activeOrder.expireTime * 1000 : activeOrder.expireTime).toLocaleString()}` : 'Check the payment deadline'}</span>
              </div>
            </div>

            {/* Success alert */}
            {utrSuccessMsg && (
              <div role="status" className="p-3 bg-emerald-500/15 border border-emerald-500/30 rounded-2xl flex items-center gap-2 text-emerald-300 text-xs font-semibold">
                <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-400" />
                <span>{utrSuccessMsg}</span>
              </div>
            )}

            {selectedPayChannel?.type === 'GATEWAY' ? <div className="space-y-3 rounded-2xl border border-[var(--casino-border)] bg-[var(--casino-surface)] p-5 text-center">
              <Clock className="mx-auto h-8 w-8 text-amber-400" />
              <p className="text-sm font-bold text-white">Payment status: Pending</p>
              <p className="text-xs text-gray-400">The configured payment provider will confirm this order. You can track its status in Transaction History.</p>
              {activeOrder.payUrl.startsWith('https://') && <a href={activeOrder.payUrl} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-11 items-center justify-center rounded-xl bg-amber-400 px-4 py-2.5 text-xs font-black text-black">Continue to payment provider</a>}
            </div> : <>
              <div className="space-y-3 rounded-2xl border border-[var(--casino-border)] bg-[var(--casino-surface)] p-4">
                {activeOrder.qrCodeData && <div className="mx-auto flex h-52 w-52 items-center justify-center rounded-2xl bg-white p-2 shadow-xl"><img src={activeOrder.qrCodeData} alt={`${selectedPayChannel?.name || 'Payment'} QR code`} className="h-full w-full rounded-xl object-contain" /></div>}
                <div className="text-center"><p className="text-sm font-black text-white">Amount: INR {selectedAmount.toLocaleString('en-IN')}</p>{activeOrder.qrCodeData && <p className="mt-1 text-xs text-gray-400">Scan the configured QR code</p>}</div>
                {selectedPayChannel?.type === 'UPI' && selectedPayChannel.upiId && <DetailRow label="UPI ID" value={selectedPayChannel.upiId} />}
                {selectedPayChannel?.type === 'BANK' && <div className="space-y-2"><DetailRow label="Account holder" value={selectedPayChannel.accountHolder || '—'} /><DetailRow label="Bank" value={selectedPayChannel.bankName || '—'} /><DetailRow label="Account number" value={selectedPayChannel.accountNumber || '—'} /><DetailRow label="IFSC" value={selectedPayChannel.ifscCode || '—'} /></div>}
                {selectedPayChannel?.instructions && <p className="whitespace-pre-wrap break-words text-xs leading-relaxed text-gray-300">{selectedPayChannel.instructions}</p>}
                <p className="text-center text-[11px] leading-relaxed text-gray-400">Pay the exact amount using the selected method, then submit the transaction reference for verification.</p>
              </div>
              <form onSubmit={handleSubmitUtr} className="space-y-4">
                <div className="space-y-1.5">
                  <label htmlFor="deposit-reference" className="flex items-center gap-1.5 text-xs font-bold text-gray-300"><CheckCircle2 className="h-4 w-4 text-emerald-400" /><span>Enter UTR / transaction reference after payment</span></label>
                  <input id="deposit-reference" aria-describedby="deposit-reference-help" type="text" placeholder="e.g. 432109876543" value={utrNumber} onChange={(e) => setUtrNumber(e.target.value.replace(/[^a-z0-9]/gi, '').slice(0, 30))} disabled={Boolean(utrSuccessMsg)} className="w-full rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-4 py-3 text-sm font-mono tracking-widest text-white focus:border-amber-500 focus:outline-none" required />
                  <p id="deposit-reference-help" className="text-[11px] text-gray-400">Find the reference in your payment app or bank transaction details.</p>
                </div>
                <div className="flex items-center gap-3"><button type="button" onClick={() => setActiveOrder(null)} className="min-h-11 rounded-2xl bg-[var(--casino-raised)] px-4 py-3 text-xs font-bold text-gray-300 transition-colors hover:bg-[var(--casino-raised)]">Cancel</button><button type="submit" disabled={isSubmittingUtr || !utrNumber || Boolean(utrSuccessMsg)} className="min-h-11 flex-1 rounded-2xl bg-gradient-to-r from-amber-500 to-amber-400 py-3 text-sm font-black text-black shadow-xl shadow-amber-500/20 transition-all hover:from-amber-400 active:scale-95">{isSubmittingUtr ? 'Submitting UTR...' : 'Confirm Deposit (Submit UTR)'}</button></div>
              </form>
            </>}
          </div>
        )}

      </div>
    </div>
  );
};

function DetailRow({ label, value }: { label: string; value: string }) {
  return <div className="flex flex-wrap items-start justify-between gap-2 rounded-xl border border-[var(--casino-border)] bg-[var(--casino-raised)] px-3 py-2.5 text-xs"><span className="text-gray-400">{label}</span><span className="max-w-full break-all text-right font-bold text-white">{value}</span></div>;
}
