'use client';

import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import confetti from 'canvas-confetti';
import { 
  Wallet, 
  Plus, 
  ArrowUpRight, 
  AlertCircle, 
  CheckCircle2, 
  Building2, 
  Smartphone, 
  ShieldCheck,
  Zap,
  Info
} from 'lucide-react';
import { walletService, WithdrawalInfo } from '../services/walletService';
import { PayoutMethod } from '../types';
import { useAuth } from '../context/AuthContext';
import { Modal } from '../components/layout/Modal';

function payoutLabel(method: PayoutMethod) {
  if (method.type === 'BANK') {
    return `${method.bankName || 'Bank account'}${method.accountNumber ? ' ending in ' + method.accountNumber.slice(-4) : ''}`;
  }
  const [name, provider] = method.upiId?.split('@') ?? [];
  return name && provider ? `UPI •••${name.length > 3 ? name.slice(-3) : ''}@${provider}` : 'UPI account';
}

export const WithdrawPage: React.FC = () => {
  const { wallet, refreshAccount } = useAuth();

  const [withdrawInfo, setWithdrawInfo] = useState<WithdrawalInfo | null>(null);
  const [selectedPayTypeId, setSelectedPayTypeId] = useState<number | null>(null);
  const [amount, setAmount] = useState<number>(500);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [submittedOrder, setSubmittedOrder] = useState<string | null>(null);
  const [review, setReview] = useState<{ amount: number; method: PayoutMethod } | null>(null);
  const [password, setPassword] = useState('');
  const [reviewError, setReviewError] = useState<string | null>(null);

  // Bind payout method modal
  const [showBindModal, setShowBindModal] = useState<boolean>(false);
  const [bindType, setBindType] = useState<'BANK' | 'UPI'>('UPI');
  const [holderName, setHolderName] = useState<string>('');
  const [accountNumber, setAccountNumber] = useState<string>('');
  const [confirmAccountNumber, setConfirmAccountNumber] = useState<string>('');
  const [bankName, setBankName] = useState<string>('');
  const [ifscCode, setIfscCode] = useState<string>('');
  const [upiId, setUpiId] = useState<string>('');
  const [isBinding, setIsBinding] = useState<boolean>(false);

  const fetchInfo = async () => {
    try {
      const info = await walletService.getWithdrawalInfo();
      setWithdrawInfo(info);
      if (info.payTypes && info.payTypes.length > 0) {
        setSelectedPayTypeId(info.payTypes[0].id);
      }
    } catch (e: any) {
      setErrorMsg(e.message || 'Failed to fetch withdrawal info');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchInfo();
  }, []);

  const handleWithdraw = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isSubmitting) return;
    if (!Number.isFinite(amount) || amount <= 0) {
      setErrorMsg('Enter a valid withdrawal amount.');
      return;
    }
    if (!selectedPayTypeId) {
      setErrorMsg('Please add or select a withdrawal payout method (Bank / UPI).');
      return;
    }
    if (!withdrawInfo) {
      setErrorMsg('Withdrawal details are still loading. Please try again in a moment.');
      return;
    }

    if (amount < withdrawInfo.minWithdrawal || amount > withdrawInfo.maxWithdrawal) {
      setErrorMsg(`Withdrawal amount must be between ₹${withdrawInfo.minWithdrawal} and ₹${withdrawInfo.maxWithdrawal}.`);
      return;
    }

    if (withdrawInfo.wagerRequirementRemaining > 0) {
      setErrorMsg(`You have ₹${withdrawInfo.wagerRequirementRemaining.toFixed(2)} wagering rollover turnover left before withdrawal is permitted.`);
      return;
    }

    if (amount > withdrawInfo.withdrawableBalance) {
      setErrorMsg(`Insufficient available wallet balance. You have ₹${withdrawInfo.withdrawableBalance.toFixed(2)} available to withdraw.`);
      return;
    }

    const method = withdrawInfo.payTypes?.find(item => item.id === selectedPayTypeId);
    if (!method) {
      setErrorMsg('Select a valid payout destination.');
      return;
    }
    setErrorMsg(null);
    setReviewError(null);
    setReview({ amount, method });
  };

  const closeReview = () => {
    if (isSubmitting) return;
    setPassword('');
    setReview(null);
  };

  const submitWithdrawal = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!review || isSubmitting || !password.trim()) return;

    setReviewError(null);
    setIsSubmitting(true);
    try {
      const verification = await walletService.stepUp(password);
      const result = await walletService.applyWithdrawal(review.amount, review.method.id, verification.token);
      setSubmittedOrder(result.orderId);
      setReview(null);
      setSuccessMsg('Withdrawal request submitted for review. Track its status in Transaction History.');
      confetti({ particleCount: 75, spread: 65, origin: { y: 0.6 }, disableForReducedMotion: true });
      // The withdrawal is already committed at this point. A failed balance
      // refresh must not make the user think the submission itself failed.
      await Promise.allSettled([refreshAccount(), fetchInfo()]);
    } catch (e: any) {
      setReviewError(e.message || 'Failed to submit withdrawal request.');
    } finally {
      setPassword('');
      setIsSubmitting(false);
    }
  };

  const handleBindMethod = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!holderName.trim()) {
      setErrorMsg('Please enter the account holder name matching your legal ID.');
      return;
    }
    if (bindType === 'BANK' && accountNumber.trim() !== confirmAccountNumber.trim()) {
      setErrorMsg('Account number and confirmation do not match.');
      return;
    }

    setIsBinding(true);
    setErrorMsg(null);
    try {
      const newMethod = await walletService.bindPayoutMethod({
        type: bindType,
        accountHolder: holderName.trim(),
        bankName: bindType === 'BANK' ? bankName.trim() : undefined,
        accountNumber: bindType === 'BANK' ? accountNumber.trim() : undefined,
        confirmAccountNumber: bindType === 'BANK' ? confirmAccountNumber.trim() : undefined,
        ifsc: bindType === 'BANK' ? ifscCode.trim().toUpperCase() : undefined,
        upiId: bindType === 'UPI' ? upiId.trim() : undefined
      });

      setShowBindModal(false);
      await fetchInfo();
      setSelectedPayTypeId(newMethod.id);
    } catch (e: any) {
      setErrorMsg(e.message || 'Failed to bind payout method.');
    } finally {
      setIsBinding(false);
    }
  };

  const withdrawable = withdrawInfo?.withdrawableBalance ?? wallet?.cash ?? 0;
  const wagerLeft = withdrawInfo?.wagerRequirementRemaining ?? wallet?.wagerReq ?? 0;

  return (
    <div className="min-h-screen bg-[var(--casino-bg)] text-gray-100 pb-24 pt-6">
      <div className="max-w-2xl mx-auto px-4 sm:px-6 space-y-6">
        
        {/* Header */}
        <div>
          <h1 className="text-2xl font-black text-white tracking-wide">Withdraw Funds</h1>
          <p className="text-sm text-gray-300">Request a payout to your linked bank account or UPI ID. The amount is reserved while your request is reviewed.</p>
        </div>

        {/* Notifications */}
        {errorMsg && !showBindModal && (
          <div role="alert" className="p-3 bg-rose-500/15 border border-rose-500/30 rounded-2xl flex items-center gap-2 text-rose-300 text-xs font-semibold">
            <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
            <span>{errorMsg}</span>
          </div>
        )}

        {successMsg && (<>
          <div role="status" className="p-3 bg-emerald-500/15 border border-emerald-500/30 rounded-2xl flex items-center gap-2 text-emerald-300 text-xs font-semibold">
            <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-400" />
            <span>{successMsg}</span>
          </div>
          {submittedOrder && <Link className="cx-btn cx-primary w-fit" href={'/history?' + new URLSearchParams({ tab: 'orders', filter: 'WITHDRAWAL', order: submittedOrder })}>Track withdrawal {submittedOrder}</Link>}
        </>)}

        {/* Balances & Rollover Status */}
        <div className="grid grid-cols-2 gap-3">
          <div className="bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-2xl p-4 space-y-1">
            <span className="text-[10px] uppercase font-bold text-gray-400">Available to Withdraw</span>
            <p className="text-xl font-black text-emerald-400">
              ₹{withdrawable.toFixed(2)}
            </p>
            <span className="text-[10px] text-gray-400">Main wallet funds, after rollover requirements</span>
          </div>

          <div className="bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-2xl p-4 space-y-1">
            <span className="text-[10px] uppercase font-bold text-gray-400">Rollover Turnover Left</span>
            <p className="text-xl font-black text-amber-400">
              ₹{wagerLeft.toFixed(2)}
            </p>
            <span className="text-[10px] text-gray-400">Wager requirements</span>
          </div>
        </div>

        {/* Wagering Notice if rollover > 0 */}
        {wagerLeft > 0 && (
          <div className="p-3.5 rounded-2xl bg-amber-500/10 border border-amber-500/30 text-xs text-amber-200 flex items-start gap-2.5">
            <Info className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
            <div>
              <p className="font-bold">Turnover Rollover Required</p>
              <p className="text-[11px] text-amber-300/80">
                You have promotional bonus turnover of ₹{wagerLeft.toFixed(2)} remaining. Play any games to fulfill wagering requirements before initiating withdrawal.
              </p>
            </div>
          </div>
        )}

        {/* Form Container */}
        <div className="bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-3xl p-6 shadow-xl space-y-6">
          
          {/* Payout Methods List */}
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 id="withdraw-destination" className="text-xs font-bold text-gray-300">1. Select Withdrawal Destination</h2>
              <button
                type="button"
                onClick={() => { setErrorMsg(null); setShowBindModal(true); }}
                className="text-xs font-bold text-amber-400 hover:text-amber-300 flex items-center gap-1"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>Add Bank / UPI</span>
              </button>
            </div>

            {withdrawInfo?.payTypes && withdrawInfo.payTypes.length > 0 ? (
              <div className="space-y-2" role="group" aria-labelledby="withdraw-destination">
                {withdrawInfo.payTypes.map((pm) => (
                  <button
                    key={pm.id}
                    type="button"
                    aria-pressed={selectedPayTypeId === pm.id}
                    onClick={() => setSelectedPayTypeId(pm.id)}
                    className={`w-full text-left p-3.5 rounded-2xl border cursor-pointer transition-all flex items-center justify-between ${
                      selectedPayTypeId === pm.id
                        ? 'bg-amber-500/15 border-amber-500 text-white shadow-md'
                        : 'bg-[var(--casino-surface)] border-[var(--casino-border)] text-gray-300 hover:border-gray-500'
                    }`}
                  >
                    <div className="flex items-center gap-3">
                      <div className="w-10 h-10 rounded-xl bg-[var(--casino-raised)] flex items-center justify-center text-amber-400">
                        {pm.type === 'BANK' ? <Building2 className="w-5 h-5" /> : <Smartphone className="w-5 h-5" />}
                      </div>
                      <div>
                        <p className="text-xs font-extrabold">{pm.accountHolder}</p>
                        <p className="text-[11px] text-gray-400 font-mono">
                          {payoutLabel(pm)}
                        </p>
                      </div>
                    </div>

                    <span className="text-[10px] font-black uppercase bg-[var(--casino-raised)] px-2 py-0.5 rounded text-gray-300 border border-[var(--casino-border)]">
                      {pm.type}
                    </span>
                  </button>
                ))}
              </div>
            ) : (
              <button type="button"
                onClick={() => { setErrorMsg(null); setShowBindModal(true); }}
                className="w-full p-6 border-2 border-dashed border-[var(--casino-border)] rounded-2xl text-center cursor-pointer hover:border-amber-500/50 transition-colors space-y-1"
              >
                <Plus className="w-6 h-6 text-amber-400 mx-auto" />
                <p className="text-xs font-bold text-gray-300">No payout method linked</p>
                <p className="text-[11px] text-gray-500">Click to add Bank Account or UPI ID</p>
              </button>
            )}
          </div>

          {/* Amount Selection */}
          <form noValidate onSubmit={handleWithdraw} className="space-y-4">
            <div className="space-y-2">
              <label htmlFor="withdraw-amount" className="text-xs font-bold text-gray-300">2. Enter Withdrawal Amount (₹)</label>
              <div className="relative">
                <span className="absolute left-3.5 top-1/2 -translate-y-1/2 text-sm font-black text-amber-400">₹</span>
                <input id="withdraw-amount"
                  type="number"
                  min={withdrawInfo?.minWithdrawal || 200}
                  max={withdrawInfo?.maxWithdrawal || 50000}
                  value={amount}
                  onChange={(e) => setAmount(parseFloat(e.target.value) || 0)}
                  className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-2xl pl-8 pr-4 py-3 text-base text-white font-bold focus:outline-none focus:border-amber-500"
                  required
                />
              </div>

              {/* Quick preset buttons */}
              <div className="grid grid-cols-3 sm:grid-cols-6 gap-2 pt-1">
                {[500, 1000, 2000, 5000, 10000].map((amt) => (
                  <button
                    key={amt}
                    type="button"
                    onClick={() => setAmount(amt)}
                    className="flex-1 py-1.5 rounded-lg bg-[var(--casino-surface)] hover:bg-[var(--casino-raised)] text-gray-300 text-xs font-bold transition-colors border border-[var(--casino-border)]"
                  >
                    ₹{amt}
                  </button>
                ))}
                <button
                  type="button"
                  onClick={() => setAmount(Math.floor(withdrawable))}
                  className="px-3 py-1.5 rounded-lg bg-[var(--casino-surface)] hover:bg-[var(--casino-raised)] text-amber-400 text-xs font-bold transition-colors border border-[var(--casino-border)]"
                >
                  ALL
                </button>
              </div>
            </div>

            {/* Submit Button */}
            <button
              type="submit"
              disabled={isSubmitting || isLoading || !!successMsg}
              className="w-full py-3.5 rounded-2xl bg-gradient-to-r from-amber-500 to-amber-400 hover:from-amber-400 text-black font-black text-sm shadow-xl shadow-amber-500/20 active:scale-95 transition-all flex items-center justify-center gap-2"
            >
              <ArrowUpRight className="w-4 h-4 stroke-[2.5]" />
              <span>{isLoading ? 'Loading wallet…' : successMsg ? 'Request submitted' : isSubmitting ? 'Submitting request…' : `Review withdrawal · ₹${amount}`}</span>
            </button>
          </form>

        </div>

        {review && <Modal labelledBy="withdraw-review-title" describedBy="withdraw-review-note" onDismiss={closeReview}>
          <div className="fixed inset-0 grid place-items-center bg-black/80 p-4">
            <form onSubmit={submitWithdrawal} className="max-h-[90dvh] w-full max-w-md space-y-4 overflow-auto rounded-2xl border border-[var(--casino-border)] bg-[var(--casino-raised)] p-5">
              <h2 id="withdraw-review-title" className="text-lg font-bold">Review withdrawal</h2>
              <p>₹{review.amount.toFixed(2)} to {payoutLabel(review.method)}</p>
              <p id="withdraw-review-note" className="text-sm text-gray-300">This amount will be reserved while your request is reviewed. You can track the request in Transaction History.</p>
              <label className="block text-sm font-bold">Account password
                <input type="password" autoComplete="current-password" required value={password} onChange={event => setPassword(event.target.value)} disabled={isSubmitting}
                  className="mt-2 block min-h-11 w-full rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-3" />
              </label>
              {reviewError && <p role="alert" className="text-sm text-rose-300">{reviewError}</p>}
              <div className="flex flex-wrap justify-end gap-2">
                <button type="button" className="cx-btn" disabled={isSubmitting} onClick={closeReview}>Cancel</button>
                <button type="submit" className="cx-btn cx-primary" disabled={isSubmitting || !password.trim()}>{isSubmitting ? 'Submitting…' : 'Submit request'}</button>
              </div>
            </form>
          </div>
        </Modal>}

        {showBindModal && (
          <Modal labelledBy="withdraw-payout-title" onDismiss={() => { if (!isBinding) setShowBindModal(false); }}>
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm p-4">
            <div className="bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-3xl max-w-md w-full max-h-[90dvh] overflow-auto p-6 shadow-2xl space-y-4">
              <div className="flex items-center justify-between pb-3 border-b border-[var(--casino-border)]">
                <h3 id="withdraw-payout-title" className="text-base font-black text-white">Add Payout Account</h3>
                <button type="button" aria-label="Close payout account form" disabled={isBinding} onClick={() => setShowBindModal(false)} className="grid h-10 w-10 place-items-center text-gray-400 hover:text-white">✕</button>
              </div>

              {/* Type selector */}
              <div className="flex gap-2 p-1 bg-[var(--casino-surface)] rounded-xl border border-[var(--casino-border)]">
                <button
                  type="button"
                  aria-pressed={bindType === 'UPI'}
                  onClick={() => setBindType('UPI')}
                  className={`flex-1 py-1.5 rounded-lg text-xs font-black ${
                    bindType === 'UPI' ? 'bg-amber-500 text-black' : 'text-gray-400'
                  }`}
                >
                  UPI ID
                </button>
                <button
                  type="button"
                  aria-pressed={bindType === 'BANK'}
                  onClick={() => setBindType('BANK')}
                  className={`flex-1 py-1.5 rounded-lg text-xs font-black ${
                    bindType === 'BANK' ? 'bg-amber-500 text-black' : 'text-gray-400'
                  }`}
                >
                  Bank Account (IMPS)
                </button>
              </div>

              <form onSubmit={handleBindMethod} className="space-y-3">
                {errorMsg && <p role="alert" className="text-sm text-rose-300">{errorMsg}</p>}
                <div>
                  <label htmlFor="payout-holder" className="text-xs font-bold text-gray-300 block mb-1">Account Holder Legal Name</label>
                  <input id="payout-holder"
                    type="text"
                    placeholder="As printed on Bank / PAN"
                    value={holderName}
                    onChange={(e) => setHolderName(e.target.value)}
                    className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl px-3 py-2 text-xs text-white font-bold focus:outline-none focus:border-amber-500"
                    required
                  />
                </div>

                {bindType === 'UPI' ? (
                  <div>
                    <label htmlFor="payout-upi" className="text-xs font-bold text-gray-300 block mb-1">UPI ID (VPA)</label>
                    <input id="payout-upi"
                      type="text"
                      placeholder="e.g. yourname@okaxis or 9876543210@paytm"
                      value={upiId}
                      onChange={(e) => setUpiId(e.target.value)}
                      className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl px-3 py-2 text-xs text-white font-bold focus:outline-none focus:border-amber-500"
                      required
                    />
                  </div>
                ) : (
                  <>
                    <div>
                      <label htmlFor="payout-bank" className="text-xs font-bold text-gray-300 block mb-1">Bank Name</label>
                      <input id="payout-bank" type="text" placeholder="e.g. State Bank of India" value={bankName} onChange={(e) => setBankName(e.target.value)} className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl px-3 py-2 text-xs text-white font-bold focus:outline-none focus:border-amber-500" required />
                    </div>
                    <div>
                      <label htmlFor="payout-number" className="text-xs font-bold text-gray-300 block mb-1">Bank Account Number</label>
                      <input id="payout-number"
                        type="text"
                        inputMode="numeric"
                        placeholder="e.g. 50100234567890"
                        value={accountNumber}
                        onChange={(e) => setAccountNumber(e.target.value)}
                        className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl px-3 py-2 text-xs text-white font-bold focus:outline-none focus:border-amber-500"
                        required
                      />
                    </div>
                    <div>
                      <label htmlFor="payout-confirm-number" className="text-xs font-bold text-gray-300 block mb-1">Confirm Account Number</label>
                      <input id="payout-confirm-number" type="text" inputMode="numeric" placeholder="Re-enter account number" value={confirmAccountNumber} onChange={(e) => setConfirmAccountNumber(e.target.value)} className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl px-3 py-2 text-xs text-white font-bold focus:outline-none focus:border-amber-500" required />
                    </div>
                    <div>
                      <label htmlFor="payout-ifsc" className="text-xs font-bold text-gray-300 block mb-1">IFSC Code</label>
                      <input id="payout-ifsc"
                        type="text"
                        placeholder="e.g. HDFC0000123"
                        value={ifscCode}
                        onChange={(e) => setIfscCode(e.target.value)}
                        className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl px-3 py-2 text-xs text-white font-bold uppercase focus:outline-none focus:border-amber-500"
                        required
                      />
                    </div>
                  </>
                )}

                <button
                  type="submit"
                  disabled={isBinding}
                  className="w-full py-3 rounded-2xl bg-amber-500 hover:bg-amber-400 text-black font-black text-xs shadow-xl active:scale-95 transition-all mt-2"
                >
                  {isBinding ? 'Binding...' : 'Save & Link Payout Method'}
                </button>
              </form>
            </div>
          </div>
          </Modal>
        )}

      </div>
    </div>
  );
};
