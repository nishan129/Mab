'use client';

import React, { useState, useEffect } from 'react';
import confetti from 'canvas-confetti';
import { 
  Crown, 
  Sparkles, 
  Coins, 
  Gift, 
  ShieldCheck, 
  CheckCircle2, 
  TrendingUp, 
  Award,
  Zap
} from 'lucide-react';
import { vipService, UserVipDetail } from '../services/vipService';
import { VipConfig } from '../types';
import { useAuth } from '../context/AuthContext';

export const VipClubPage: React.FC = () => {
  const { wallet, refreshAccount } = useAuth();
  const [vipDetail, setVipDetail] = useState<UserVipDetail | null>(null);
  const [vipConfigs, setVipConfigs] = useState<VipConfig[]>([]);
  const [moneyPotInfo, setMoneyPotInfo] = useState<{ accumulated: number; unlockLevel: number; canClaim: boolean } | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [claimMsg, setClaimMsg] = useState<string | null>(null);
  const [isClaiming, setIsClaiming] = useState<boolean>(false);

  const fetchVipData = async () => {
    try {
      const [detail, configs, mPot] = await Promise.all([
        vipService.getVipLevel(),
        vipService.getVipConfigs(),
        vipService.getMoneyPot()
      ]);
      setVipDetail(detail);
      setVipConfigs(configs);
      setMoneyPotInfo(mPot);
    } catch (e) {
      console.error(e);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchVipData();
  }, []);

  const handleClaim = async (type: 'UPGRADE' | 'DAILY_CASHBACK' | 'MONTHLY_CASHBACK') => {
    setIsClaiming(true);
    setClaimMsg(null);
    try {
      const res = await vipService.claimReward(type);
      setClaimMsg(`Successfully claimed ₹${res.claimed.toFixed(2)} ${type.replace('_', ' ')}!`);
      confetti({ particleCount: 90, spread: 70, origin: { y: 0.6 } });
      await refreshAccount();
      await fetchVipData();
    } catch (e: any) {
      alert(e.message || 'Reward already claimed or not yet available.');
    } finally {
      setIsClaiming(false);
    }
  };

  const handleClaimMoneyPot = async () => {
    setIsClaiming(true);
    setClaimMsg(null);
    try {
      const res = await vipService.claimMoneyPot();
      setClaimMsg(`Successfully unlocked MoneyPot! Received ₹${res.claimed.toFixed(2)} cash.`);
      confetti({ particleCount: 100, spread: 80, origin: { y: 0.6 } });
      await refreshAccount();
      await fetchVipData();
    } catch (e: any) {
      alert(e.message || 'Failed to claim MoneyPot');
    } finally {
      setIsClaiming(false);
    }
  };

  const currentLvl = vipDetail?.currentLevel ?? wallet?.vip?.vipLevel ?? 0;
  const progressPct = vipDetail?.levelProgressPercent ?? 35;

  return (
    <div className="min-h-screen bg-[var(--casino-bg)] text-gray-100 pb-24 pt-6">
      <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 space-y-6">
        
        {/* VIP Status Banner */}
        <div className="relative rounded-3xl overflow-hidden bg-gradient-to-r from-amber-600/30 via-orange-700/20 to-[#141b27] border border-amber-500/40 p-6 sm:p-8 shadow-2xl space-y-6">
          <div className="flex flex-col sm:flex-row items-center justify-between gap-6">
            <div className="flex items-center gap-4 text-center sm:text-left">
              <div className="w-20 h-20 rounded-3xl bg-gradient-to-tr from-amber-500 to-yellow-600 flex items-center justify-center font-black text-3xl text-black shadow-xl shadow-amber-500/30 border-2 border-[var(--casino-border)]">
                V{currentLvl}
              </div>
              <div className="space-y-1">
                <span className="text-[10px] uppercase font-black tracking-widest text-amber-400 bg-black/40 px-2.5 py-0.5 rounded-full border border-amber-500/30">
                  VIP LOYALTY CLUB
                </span>
                <h2 className="text-2xl sm:text-3xl font-black text-white">Tier Level {currentLvl}</h2>
                <p className="text-xs text-gray-300">
                  Total Exp: <strong className="text-amber-400">{(vipDetail?.experience ?? 0).toLocaleString()}</strong> / {(vipDetail?.nextLevelExperience ?? 1000).toLocaleString()} EXP
                </p>
              </div>
            </div>

            {/* MoneyPot quick badge */}
            {moneyPotInfo && (
              <div className="bg-[var(--casino-raised)]/90 border border-amber-500/40 rounded-2xl p-4 text-center sm:text-right space-y-2">
                <span className="text-[10px] uppercase font-bold text-gray-400">MoneyPot Vault</span>
                <p className="text-xl font-black text-amber-400">₹{moneyPotInfo.accumulated.toFixed(2)}</p>
                <button
                  onClick={handleClaimMoneyPot}
                  disabled={isClaiming || !moneyPotInfo.canClaim}
                  className="px-4 py-1.5 rounded-xl bg-gradient-to-r from-amber-400 to-amber-500 hover:from-amber-300 text-black font-black text-xs shadow-md active:scale-95 transition-all"
                >
                  Claim MoneyPot
                </button>
              </div>
            )}
          </div>

          {/* Progress Bar */}
          <div className="space-y-1.5">
            <div className="w-full bg-[var(--casino-surface)] rounded-full h-3 border border-[var(--casino-border)] overflow-hidden">
              <div
                className="h-full bg-gradient-to-r from-amber-500 to-yellow-400 rounded-full transition-all duration-500"
                style={{ width: `${progressPct}%` }}
              />
            </div>
            <div className="flex items-center justify-between text-xs text-gray-300 font-bold">
              <span>VIP {currentLvl}</span>
              <span className="text-amber-400">{progressPct}% completed</span>
              <span>VIP {currentLvl + 1}</span>
            </div>
          </div>
        </div>

        {/* Claim notification */}
        {claimMsg && (
          <div className="p-3 bg-emerald-500/15 border border-emerald-500/30 rounded-2xl flex items-center gap-2 text-emerald-300 text-xs font-semibold animate-in fade-in">
            <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
            <span>{claimMsg}</span>
          </div>
        )}

        {/* Claimable Rewards Grid */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          
          {/* 1. Level-Up Upgrade Bonus */}
          <div className="bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-3xl p-5 space-y-3 flex flex-col justify-between shadow-xl">
            <div className="space-y-1.5">
              <div className="w-10 h-10 rounded-2xl bg-amber-500/10 text-amber-400 flex items-center justify-center">
                <Award className="w-5 h-5" />
              </div>
              <h4 className="font-black text-white text-base">Level Up Bonus</h4>
              <p className="text-xs text-gray-400">
                Unlock instant bonus cash every time you level up to the next VIP tier.
              </p>
            </div>
            <button
              onClick={() => handleClaim('UPGRADE')}
              disabled={isClaiming}
              className="w-full py-2.5 rounded-xl bg-gradient-to-r from-amber-500 to-yellow-500 hover:from-amber-400 text-black font-black text-xs shadow-md active:scale-95 transition-all"
            >
              Claim Tier Bonus
            </button>
          </div>

          {/* 2. Daily Cashback */}
          <div className="bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-3xl p-5 space-y-3 flex flex-col justify-between shadow-xl">
            <div className="space-y-1.5">
              <div className="w-10 h-10 rounded-2xl bg-emerald-500/10 text-emerald-400 flex items-center justify-center">
                <Coins className="w-5 h-5" />
              </div>
              <h4 className="font-black text-white text-base">Daily Loss Cashback</h4>
              <p className="text-xs text-gray-400">
                Available: <strong className="text-emerald-400">₹{(vipDetail?.dailyCashBackAvailable ?? 25.0).toFixed(2)}</strong>
              </p>
            </div>
            <button
              onClick={() => handleClaim('DAILY_CASHBACK')}
              disabled={isClaiming}
              className="w-full py-2.5 rounded-xl bg-gradient-to-r from-amber-500 to-amber-400 hover:from-amber-400 text-black font-black text-xs shadow-md active:scale-95 transition-all"
            >
              Collect Daily Cashback
            </button>
          </div>

          {/* 3. Monthly Salary / Loyalty */}
          <div className="bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-3xl p-5 space-y-3 flex flex-col justify-between shadow-xl">
            <div className="space-y-1.5">
              <div className="w-10 h-10 rounded-2xl bg-amber-500/10 text-amber-400 flex items-center justify-center">
                <Sparkles className="w-5 h-5" />
              </div>
              <h4 className="font-black text-white text-base">Monthly Loyalty Bonus</h4>
              <p className="text-xs text-gray-400">
                Available: <strong className="text-amber-400">₹{(vipDetail?.monthlyCashBackAvailable ?? 150.0).toFixed(2)}</strong>
              </p>
            </div>
            <button
              onClick={() => handleClaim('MONTHLY_CASHBACK')}
              disabled={isClaiming}
              className="w-full py-2.5 rounded-xl bg-gradient-to-r from-amber-500 to-amber-500 hover:from-amber-400 text-white font-black text-xs shadow-md active:scale-95 transition-all"
            >
              Collect Monthly Bonus
            </button>
          </div>

        </div>

        {/* 10 VIP Tiers Breakdown Table */}
        <div className="bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-3xl p-6 shadow-xl space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-lg font-black text-white flex items-center gap-2">
              <Crown className="w-5 h-5 text-amber-400" />
              <span>VIP Tier Privileges & Requirements</span>
            </h3>
            <span className="text-xs text-gray-400 font-semibold">10 Progressive Tiers</span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs font-medium">
              <thead className="bg-[var(--casino-surface)] text-gray-400 border-b border-[var(--casino-border)] uppercase tracking-wider">
                <tr>
                  <th className="py-3 px-4">Tier</th>
                  <th className="py-3 px-4">Required EXP</th>
                  <th className="py-3 px-4">Level-Up Gift</th>
                  <th className="py-3 px-4">Daily Cashback</th>
                  <th className="py-3 px-4">Monthly Bonus</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1e2738]">
                {(vipConfigs.length > 0 ? vipConfigs : [
                  { level: 0, requiredExperience: 0, levelUpBonus: 0, dailyCashBack: 0.1, monthlyCashBack: 0.5 },
                  { level: 1, requiredExperience: 500, levelUpBonus: 50, dailyCashBack: 0.3, monthlyCashBack: 1.0 },
                  { level: 2, requiredExperience: 2000, levelUpBonus: 150, dailyCashBack: 0.5, monthlyCashBack: 1.5 },
                  { level: 3, requiredExperience: 5000, levelUpBonus: 300, dailyCashBack: 0.8, monthlyCashBack: 2.0 },
                  { level: 4, requiredExperience: 10000, levelUpBonus: 600, dailyCashBack: 1.2, monthlyCashBack: 2.5 },
                  { level: 5, requiredExperience: 25000, levelUpBonus: 1500, dailyCashBack: 1.8, monthlyCashBack: 3.5 },
                  { level: 6, requiredExperience: 50000, levelUpBonus: 3000, dailyCashBack: 2.5, monthlyCashBack: 5.0 },
                  { level: 7, requiredExperience: 100000, levelUpBonus: 7000, dailyCashBack: 3.5, monthlyCashBack: 7.0 },
                  { level: 8, requiredExperience: 250000, levelUpBonus: 15000, dailyCashBack: 4.5, monthlyCashBack: 9.0 },
                  { level: 9, requiredExperience: 500000, levelUpBonus: 30000, dailyCashBack: 5.5, monthlyCashBack: 12.0 },
                  { level: 10, requiredExperience: 1000000, levelUpBonus: 60000, dailyCashBack: 7.0, monthlyCashBack: 15.0 },
                ]).map((tier) => (
                  <tr
                    key={tier.level}
                    className={`hover:bg-[var(--casino-raised)] transition-colors ${
                      tier.level === currentLvl ? 'bg-amber-500/10 font-bold' : ''
                    }`}
                  >
                    <td className="py-3 px-4 font-black flex items-center gap-1.5">
                      <span className="text-amber-400">VIP {tier.level}</span>
                      {tier.level === currentLvl && (
                        <span className="text-[9px] bg-amber-500 text-black px-1.5 rounded font-black">CURRENT</span>
                      )}
                    </td>
                    <td className="py-3 px-4 font-mono text-gray-300">
                      {tier.requiredExperience.toLocaleString()} EXP
                    </td>
                    <td className="py-3 px-4 text-emerald-400 font-bold">
                      ₹{tier.levelUpBonus.toLocaleString()}
                    </td>
                    <td className="py-3 px-4 text-amber-300">
                      {tier.dailyCashBack}%
                    </td>
                    <td className="py-3 px-4 text-amber-300">
                      {tier.monthlyCashBack}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

      </div>
    </div>
  );
};
