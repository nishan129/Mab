'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import confetti from 'canvas-confetti';
import { useAuth } from '../context/AuthContext';
import { authService } from '../services/authService';
import { walletService } from '../services/walletService';
import { 
  User, 
  Wallet, 
  Coins, 
  Crown, 
  PlusCircle, 
  ArrowUpRight, 
  History, 
  ShieldCheck, 
  Edit3, 
  Check, 
  Sparkles,
  Award
} from 'lucide-react';

export const DashboardPage: React.FC = () => {
  const { user, wallet, refreshAccount } = useAuth();
  const [isEditingName, setIsEditingName] = useState(false);
  const [nickNameInput, setNickNameInput] = useState(user?.nickName || '');
  const [isClaimingGullak, setIsClaimingGullak] = useState(false);
  const [gullakSuccess, setGullakSuccess] = useState<string | null>(null);

  const handleUpdateName = async () => {
    if (!nickNameInput.trim()) return;
    try {
      await authService.updateNickname(nickNameInput.trim());
      setIsEditingName(false);
      await refreshAccount();
    } catch (e: any) {
      alert(e.message || 'Failed to update nickname');
    }
  };

  const handleClaimGullak = async () => {
    setIsClaimingGullak(true);
    setGullakSuccess(null);
    try {
      const res = await walletService.claimGullak();
      confetti({ particleCount: 80, spread: 70, origin: { y: 0.6 } });
      setGullakSuccess(`Successfully cracked Gullak! Claimed ₹${res.claimed.toFixed(2)} cash.`);
      await refreshAccount();
    } catch (e: any) {
      alert(e.message || 'Failed to claim Gullak');
    } finally {
      setIsClaimingGullak(false);
    }
  };

  const totalBal = (wallet?.cash ?? 0) + (wallet?.bonus ?? 0);
  const wagerReq = wallet?.wagerReq ?? 0;
  const gullakBal = wallet?.gullak ?? 125.50;

  return (
    <div className="min-h-screen bg-[var(--casino-bg)] text-gray-100 pb-24 pt-6">
      <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 space-y-6">
        
        {/* Profile Card Header */}
        <div className="bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-3xl p-6 sm:p-8 shadow-xl flex flex-col sm:flex-row items-center justify-between gap-6">
          <div className="flex min-w-0 flex-col sm:flex-row items-center gap-4 text-center sm:text-left">
            <div className="relative">
              <div className="w-20 h-20 rounded-full bg-gradient-to-tr from-amber-600 to-amber-600 flex items-center justify-center font-black text-2xl text-white shadow-xl">
                {user?.nickName ? user.nickName.charAt(0).toUpperCase() : 'P'}
              </div>
              <div className="absolute -bottom-1 -right-1 bg-amber-500 text-black text-[10px] font-black px-2 py-0.5 rounded-full border-2 border-[var(--casino-border)] flex items-center gap-0.5">
                <Crown className="w-3 h-3 fill-black" />
                VIP {wallet?.vip?.vipLevel ?? 0}
              </div>
            </div>

            <div className="min-w-0 space-y-1">
              <div className="flex justify-center sm:justify-start items-center gap-2">
                {isEditingName ? (
                  <div className="flex items-center gap-2">
                    <input
                      type="text"
                      value={nickNameInput}
                      onChange={(e) => setNickNameInput(e.target.value)}
                      className="bg-[var(--casino-surface)] border border-amber-500 rounded-lg px-2 py-1 text-sm text-white font-bold"
                    />
                    <button
                      onClick={handleUpdateName}
                      className="p-1 rounded bg-emerald-500 text-black hover:bg-emerald-400"
                    >
                      <Check className="w-4 h-4" />
                    </button>
                  </div>
                ) : (
                  <>
                    <h2 className="text-xl font-black text-white">{user?.nickName || 'Player'}</h2>
                    <button
                      onClick={() => {
                        setNickNameInput(user?.nickName || '');
                        setIsEditingName(true);
                      }}
                      aria-label="Edit display name" className="text-gray-400 hover:text-amber-400 p-2"
                    >
                      <Edit3 className="w-4 h-4" />
                    </button>
                  </>
                )}
              </div>

              <p className="text-xs text-gray-400 font-medium">
                Mobile: +91 {user?.mobile ? user.mobile.replace(/(\d{3})\d{4}(\d{3})/, '$1****$2') : 'Verified'} • ID: #{user?.userId || '1001'}
              </p>
              <div className="flex flex-wrap items-center justify-center sm:justify-start gap-2 pt-1">
                <span className="text-[11px] font-bold text-emerald-400 bg-emerald-500/10 px-2 py-0.5 rounded-full border border-emerald-500/20">
                  Verified 18+ Account
                </span>
                <span className="text-[11px] font-bold text-amber-400 bg-amber-500/10 px-2 py-0.5 rounded-full border border-amber-500/20">
                  India Region
                </span>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-center gap-2">
            <Link
              href="/deposit"
              className="px-2.5 sm:px-5 py-2.5 rounded-2xl bg-gradient-to-r from-amber-500 to-amber-400 hover:from-amber-400 text-black font-extrabold text-xs shadow-lg shadow-amber-500/20 flex items-center gap-1.5 transition-all"
            >
              <PlusCircle className="w-4 h-4 stroke-[2.5]" />
              <span>Deposit Funds</span>
            </Link>

            <Link
              href="/withdraw"
              className="px-2.5 sm:px-5 py-2.5 rounded-2xl bg-[var(--casino-raised)] hover:bg-[var(--casino-raised)] text-white font-extrabold text-xs border border-[var(--casino-border)] flex items-center gap-1.5 transition-all"
            >
              <ArrowUpRight className="w-4 h-4" />
              <span>Withdraw</span>
            </Link>
          </div>
        </div>

        {/* Liquid Balance & Turnover Grid */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div className="bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-3xl p-5 space-y-2 shadow-lg">
            <span className="text-xs font-bold text-gray-400 flex items-center gap-1.5">
              <Wallet className="w-4 h-4 text-emerald-400" />
              Total Liquid Balance
            </span>
            <p className="text-2xl font-black text-white">
              ₹{totalBal.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
            </p>
            <div className="flex items-center justify-between text-xs text-gray-400 pt-2 border-t border-[var(--casino-border)]">
              <span>Cash: <strong className="text-emerald-400">₹{wallet?.cash?.toFixed(2)}</strong></span>
              <span>Bonus: <strong className="text-amber-400">₹{wallet?.bonus?.toFixed(2)}</strong></span>
            </div>
          </div>

          <div className="bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-3xl p-5 space-y-2 shadow-lg">
            <span className="text-xs font-bold text-gray-400 flex items-center gap-1.5">
              <ShieldCheck className="w-4 h-4 text-amber-400" />
              Wagering Turnover Left
            </span>
            <p className="text-2xl font-black text-amber-400">
              ₹{wagerReq.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
            </p>
            <p className="text-[11px] text-gray-400 pt-2 border-t border-[var(--casino-border)]">
              Required rollover before bonus cash converts to withdrawable funds
            </p>
          </div>

          <div className="bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-3xl p-5 space-y-2 shadow-lg">
            <span className="text-xs font-bold text-gray-400 flex items-center gap-1.5">
              <Crown className="w-4 h-4 text-amber-400" />
              VIP Experience Points
            </span>
            <p className="text-2xl font-black text-amber-400">
              {(wallet?.vip?.experience ?? 0).toLocaleString('en-IN')} EXP
            </p>
            <div className="pt-2 border-t border-[var(--casino-border)] flex items-center justify-between text-[11px] text-gray-400">
              <span>Next Tier: VIP {(wallet?.vip?.vipLevel ?? 0) + 1}</span>
              <Link href="/vip" className="text-amber-400 font-bold hover:underline">View Perks</Link>
            </div>
          </div>
        </div>

        {/* Gullak Piggy Bank Vault Card */}
        <div className="bg-gradient-to-r from-amber-950/40 via-[#182131] to-[#141b27] border border-amber-500/30 rounded-3xl p-6 shadow-xl flex flex-col sm:flex-row items-center justify-between gap-6">
          <div className="flex items-center gap-4">
            <div className="w-16 h-16 rounded-2xl bg-amber-500/20 text-amber-400 flex items-center justify-center border border-amber-500/30 shrink-0">
              <Coins className="w-8 h-8" />
            </div>
            <div className="space-y-1">
              <div className="flex items-center gap-2">
                <h3 className="text-lg font-black text-white">Gullak Savings Vault</h3>
                <span className="text-[10px] bg-amber-500 text-black font-extrabold px-2 py-0.5 rounded-full">
                  AUTO-SAVED
                </span>
              </div>
              <p className="text-xs text-gray-300">
                A percentage of every bet wagered is automatically saved into your personal Gullak piggy bank.
              </p>
              {gullakSuccess && (
                <p className="text-xs text-emerald-400 font-bold pt-1">{gullakSuccess}</p>
              )}
            </div>
          </div>

          <div className="flex flex-col items-center sm:items-end gap-2 w-full sm:w-auto">
            <div className="text-center sm:text-right">
              <span className="text-[10px] text-gray-400 font-bold uppercase">Vault Accumulation</span>
              <p className="text-2xl font-black text-amber-400">₹{gullakBal.toFixed(2)}</p>
            </div>
            <button
              onClick={handleClaimGullak}
              disabled={isClaimingGullak || gullakBal <= 0}
              className="w-full sm:w-auto px-6 py-2.5 rounded-2xl bg-gradient-to-r from-amber-400 to-amber-500 hover:from-amber-300 text-black font-black text-xs shadow-lg shadow-amber-500/20 active:scale-95 transition-all flex items-center justify-center gap-1.5"
            >
              <Sparkles className="w-4 h-4 fill-black" />
              <span>{isClaimingGullak ? 'Cracking Gullak...' : 'Break & Claim Vault'}</span>
            </button>
          </div>
        </div>

        {/* Quick Hub Navigation Cards */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <Link
            href="/deposit"
            className="p-4 rounded-2xl bg-[var(--casino-raised)] border border-[var(--casino-border)] hover:border-emerald-500/50 transition-all flex flex-col items-center text-center space-y-2 group"
          >
            <div className="w-10 h-10 rounded-xl bg-emerald-500/10 text-emerald-400 flex items-center justify-center group-hover:scale-110 transition-transform">
              <PlusCircle className="w-5 h-5" />
            </div>
            <span className="font-bold text-xs text-gray-200">Recharge / Deposit</span>
          </Link>

          <Link
            href="/withdraw"
            className="p-4 rounded-2xl bg-[var(--casino-raised)] border border-[var(--casino-border)] hover:border-amber-500/50 transition-all flex flex-col items-center text-center space-y-2 group"
          >
            <div className="w-10 h-10 rounded-xl bg-amber-500/10 text-amber-400 flex items-center justify-center group-hover:scale-110 transition-transform">
              <ArrowUpRight className="w-5 h-5" />
            </div>
            <span className="font-bold text-xs text-gray-200">Instant Withdraw</span>
          </Link>

          <Link
            href="/history"
            className="p-4 rounded-2xl bg-[var(--casino-raised)] border border-[var(--casino-border)] hover:border-amber-500/50 transition-all flex flex-col items-center text-center space-y-2 group"
          >
            <div className="w-10 h-10 rounded-xl bg-amber-500/10 text-amber-400 flex items-center justify-center group-hover:scale-110 transition-transform">
              <History className="w-5 h-5" />
            </div>
            <span className="font-bold text-xs text-gray-200">History & Orders</span>
          </Link>

          <Link
            href="/responsible-gambling"
            className="p-4 rounded-2xl bg-[var(--casino-raised)] border border-[var(--casino-border)] hover:border-amber-500/50 transition-all flex flex-col items-center text-center space-y-2 group"
          >
            <div className="w-10 h-10 rounded-xl bg-amber-500/10 text-amber-400 flex items-center justify-center group-hover:scale-110 transition-transform">
              <ShieldCheck className="w-5 h-5" />
            </div>
            <span className="font-bold text-xs text-gray-200">Responsible Gaming</span>
          </Link>
        </div>

      </div>
    </div>
  );
};
