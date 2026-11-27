import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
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
  const navigate = useNavigate();

  const [depositInfo, setDepositInfo] = useState<DepositInfo | null>(null);
  const [selectedChannel, setSelectedChannel] = useState<string>('UPI_PAYTM');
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

  const presetList = depositInfo?.presetAmounts || [100, 300, 500, 1000, 2000, 5000, 10000];
  const channels: PayChannel[] = depositInfo?.channels || [
    { id: 'UPI_PAYTM', name: 'Paytm UPI', min: 100, max: 50000, bonusPercent: 0 },
    { id: 'UPI_PHONEPE', name: 'PhonePe UPI', min: 200, max: 100000, bonusPercent: 0 },
    { id: 'QR_CODE', name: 'Direct UPI QR', min: 100, max: 20000, bonusPercent: 0 },
  ];
  const selectedPayChannel = channels.find((channel) => channel.id === selectedChannel);

  useEffect(() => {
    const fetchInfo = async () => {
      try {
        const info = await walletService.getDepositInfo();
        setDepositInfo(info);
        if (info.channels?.length > 0) {
          setSelectedChannel(info.channels[0].id);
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
      setUtrSuccessMsg(`UTR ${utrNumber} submitted successfully! Your funds will reflect upon verification.`);
      confetti({ particleCount: 70, spread: 60, origin: { y: 0.6 } });
      await refreshAccount();
      setTimeout(() => {
        navigate('/history');
      }, 3000);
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
            <h2 className="text-2xl font-black text-white tracking-wide">Deposit Cash</h2>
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
        </div>

        {/* Error notification */}
        {errorMsg && (
          <div className="p-3 bg-rose-500/15 border border-rose-500/30 rounded-2xl flex items-center gap-2 text-rose-300 text-xs font-semibold">
            <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
            <span>{errorMsg}</span>
          </div>
        )}

        {/* STEP 1: If no active order, select channel and amount */}
        {!activeOrder ? (
          <div className="bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-3xl p-6 shadow-xl space-y-6">
            
            {/* Pay Channels */}
            <div className="space-y-2">
              <label className="text-xs font-bold text-gray-300 block">1. Select Payment Channel</label>
              <div className="grid grid-cols-2 gap-2.5">
                {channels.map((ch) => (
                  <button
                    key={ch.id}
                    type="button"
                    onClick={() => setSelectedChannel(ch.id)}
                    className={`p-3 rounded-2xl border text-left transition-all flex items-center justify-between ${
                      selectedChannel === ch.id
                        ? 'bg-amber-500/15 border-amber-500 text-white shadow-md'
                        : 'bg-[var(--casino-surface)] border-[var(--casino-border)] text-gray-300 hover:border-gray-500'
                    }`}
                  >
                    <div>
                      <p className="text-xs font-extrabold">{ch.name}</p>
                      <p className="text-[10px] text-gray-400">Min: ₹{ch.min}</p>
                    </div>
                  </button>
                ))}
              </div>
            </div>

            {/* Quick Amount Selector */}
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <label className="text-xs font-bold text-gray-300">2. Select Recharge Amount (₹)</label>
                <span className="text-[11px] text-gray-400">Min: INR {selectedPayChannel?.min ?? 100} | Max: INR {(selectedPayChannel?.max ?? 50000).toLocaleString('en-IN')}</span>
              </div>

              <div className="grid grid-cols-3 sm:grid-cols-4 gap-2">
                {presetList.map((amt) => (
                  <button
                    key={amt}
                    type="button"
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
                <div className="relative">
                  <span className="absolute left-3.5 top-1/2 -translate-y-1/2 text-sm font-black text-amber-400">₹</span>
                  <input
                    type="number"
                    min={selectedPayChannel?.min ?? 100}
                    max={selectedPayChannel?.max ?? 50000}
                    step="0.01"
                    placeholder="Or enter custom amount (e.g. 1500)"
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
                <h3 className="text-base font-black text-white">Complete UPI Payment</h3>
                <p className="text-xs text-gray-400 font-mono">Order: {activeOrder.orderId}</p>
              </div>
              <div className="flex items-center gap-1.5 text-xs text-amber-400 font-bold bg-amber-500/10 px-2.5 py-1 rounded-full border border-amber-500/20">
                <Clock className="w-3.5 h-3.5" />
                <span>Expires in 15m</span>
              </div>
            </div>

            {/* Success alert */}
            {utrSuccessMsg && (
              <div className="p-3 bg-emerald-500/15 border border-emerald-500/30 rounded-2xl flex items-center gap-2 text-emerald-300 text-xs font-semibold">
                <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-400" />
                <span>{utrSuccessMsg}</span>
              </div>
            )}

            {/* QR Code Presentation Box */}
            <div className="flex flex-col items-center justify-center p-6 bg-[var(--casino-surface)] rounded-2xl border border-[var(--casino-border)] space-y-3">
              <div className="w-52 h-52 bg-white p-2 rounded-2xl shadow-xl flex items-center justify-center">
                <img
                  src={activeOrder.qrCodeData}
                  alt="UPI payment QR code"
                  className="w-full h-full rounded-xl object-contain"
                />
              </div>
              <div className="text-center space-y-1">
                <p className="text-sm font-black text-white">Amount: INR {selectedAmount.toLocaleString('en-IN')}</p>
                <p className="text-xs text-gray-400">Scan with any UPI app</p>
              </div>
              <p className="max-w-sm text-center text-[11px] leading-relaxed text-gray-400">
                Pay exactly INR {selectedAmount.toLocaleString('en-IN')} using your UPI app, then enter the transaction reference below.
              </p>
            </div>

            {/* 12-Digit UTR Form */}
            <form onSubmit={handleSubmitUtr} className="space-y-4">
              <div className="space-y-1.5">
                <label className="text-xs font-bold text-gray-300 flex items-center gap-1.5">
                  <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                  <span>Enter UTR / transaction reference after payment</span>
                </label>
                <input
                  type="text"
                  placeholder="e.g. 432109876543"
                  value={utrNumber}
                  onChange={(e) => setUtrNumber(e.target.value.replace(/[^a-z0-9]/gi, '').slice(0, 30))}
                  disabled={Boolean(utrSuccessMsg)}
                  className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl px-4 py-3 text-sm font-mono text-white tracking-widest focus:outline-none focus:border-amber-500"
                  required
                />
                <p className="text-[11px] text-gray-400">
                  Find the UTR or transaction reference in your UPI app's payment details.
                </p>
              </div>

              <div className="flex items-center gap-3">
                <button
                  type="button"
                  onClick={() => setActiveOrder(null)}
                  className="px-4 py-3 rounded-2xl bg-[var(--casino-raised)] hover:bg-[var(--casino-raised)] text-gray-300 text-xs font-bold transition-colors"
                >
                  Cancel
                </button>

                <button
                  type="submit"
                  disabled={isSubmittingUtr || !utrNumber || Boolean(utrSuccessMsg)}
                  className="flex-1 py-3 rounded-2xl bg-gradient-to-r from-amber-500 to-amber-400 hover:from-amber-400 text-black font-black text-sm shadow-xl shadow-amber-500/20 active:scale-95 transition-all"
                >
                  {isSubmittingUtr ? 'Submitting UTR...' : 'Confirm Deposit (Submit UTR)'}
                </button>
              </div>
            </form>
          </div>
        )}

      </div>
    </div>
  );
};
