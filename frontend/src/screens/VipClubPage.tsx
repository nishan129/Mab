'use client';

import React, { useState, useEffect, useCallback } from 'react';
import Link from 'next/link';
import confetti from 'canvas-confetti';
import { Crown, CheckCircle2 } from 'lucide-react';
import { vipService, UserVipDetail } from '../services/vipService';
import { VipConfig } from '../types';
import { useAuth } from '../context/AuthContext';
import './vipClub.css';

const vipNumber = new Intl.NumberFormat('en-IN');

export const VipClubPage: React.FC = () => {
  const { wallet, refreshAccount, isAuthenticated, isLoading: sessionLoading } = useAuth();
  const [vipDetail, setVipDetail] = useState<UserVipDetail | null>(null);
  const [vipConfigs, setVipConfigs] = useState<VipConfig[] | null>(null);
  const [configError, setConfigError] = useState(false);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [claimMsg, setClaimMsg] = useState<string | null>(null);
  const [claimError, setClaimError] = useState<string | null>(null);
  const [isClaiming, setIsClaiming] = useState<boolean>(false);

  const fetchVipData = async () => {
    try {
      const detail = await vipService.getVipLevel();
      setVipDetail(detail);
    } catch (e) {
      console.error(e);
    } finally {
      setIsLoading(false);
    }
  };

  const loadConfigs = useCallback(async () => {
    setConfigError(false);
    setVipConfigs(null);
    try {
      setVipConfigs(await vipService.getVipConfigs());
    } catch {
      setConfigError(true);
    }
  }, []);

  useEffect(() => { void loadConfigs(); }, [loadConfigs]);

  useEffect(() => {
    if (isAuthenticated) {
      setIsLoading(true);
      void fetchVipData();
    } else {
      setVipDetail(null);
      setIsLoading(false);
    }
  }, [isAuthenticated]);

  const handleClaim = async (type: 'UPGRADE' | 'DAILY' | 'MONTHLY') => {
    setIsClaiming(true);
    setClaimMsg(null);
    setClaimError(null);
    try {
      const res = await vipService.claimReward(type);
      setClaimMsg(res.message || `Claimed ₹${res.claimedAmount.toFixed(2)}. Check your wallet and transaction history.`);
      if (!res.alreadyClaimed) confetti({ particleCount: 90, spread: 70, origin: { y: 0.6 }, disableForReducedMotion: true });
      await refreshAccount().catch(() => undefined);
      await fetchVipData();
    } catch (e: any) {
      setClaimError(e.message || 'Reward is unavailable. Check eligibility and try again.');
    } finally {
      setIsClaiming(false);
    }
  };

  const currentLvl = isAuthenticated ? vipDetail?.currentLevel ?? wallet?.vip?.vipLevel : undefined;
  const tierStart = vipConfigs?.find(tier => tier.level === vipDetail?.currentLevel)?.requiredExperience ?? 0;
  const nextTier = vipConfigs?.find(tier => tier.level === (vipDetail?.currentLevel ?? 0) + 1);
  const progressPct = Math.min(100, Math.max(0, vipDetail && nextTier && nextTier.requiredExperience > tierStart
    ? 100 * (vipDetail.currentExperience - tierStart) / (nextTier.requiredExperience - tierStart)
    : vipDetail?.levelProgressPercent ?? 0));

  return (
    <div className="vip-club min-h-screen bg-[var(--casino-bg)] text-gray-100 pb-24 pt-6">
      <div className="cx-wrap space-y-5">
        <header className="vip-club-hero">
          <img src="/images/showcase/vip-lounge.webp" width={1200} height={800} alt="" fetchPriority="high" decoding="async" />
          <div>
            <Crown aria-hidden="true" size={26} />
            <h1>VIP Club</h1>
            <p>Track your tier, view your benefits and claim available rewards.</p>
            {!isAuthenticated && !sessionLoading && <Link className="cx-btn vip-club-login" href="/login">Log in</Link>}
          </div>
        </header>

        <div className="vip-account-grid">
          <section className="vip-panel vip-tier-progress" aria-labelledby="vip-tier-heading" aria-busy={sessionLoading || isLoading}>
            <h2 id="vip-tier-heading">{currentLvl === undefined ? 'Tier progress' : `VIP ${currentLvl}`}</h2>
            {vipDetail ? <>
              <p><strong>{vipNumber.format(vipDetail.currentExperience)}</strong> / {vipNumber.format(nextTier?.requiredExperience ?? vipDetail.nextLevelExperience)} EXP</p>
              <progress className="vip-progress-bar" aria-label="Progress toward next VIP tier" max={100} value={progressPct}>{progressPct}%</progress>
              <div className="vip-progress-labels"><span>VIP {vipDetail.currentLevel}</span><span>{progressPct}%</span><span>VIP {vipDetail.currentLevel + 1}</span></div>
            </> : <p>{sessionLoading || isLoading ? 'Loading your tier…' : isAuthenticated ? 'Tier progress is temporarily unavailable.' : 'Log in to see your progress.'}</p>}
          </section>
          <section className="vip-panel vip-money-pot" aria-labelledby="vip-vault-heading">
            <img src="/images/showcase/vip-vault.webp" width={840} height={560} alt="" loading="lazy" decoding="async" />
            <div>
              <h2 id="vip-vault-heading">MoneyPot Vault</h2>
              <p>MoneyPot balance and claims are currently unavailable.</p>
            </div>
          </section>
        </div>

        {/* Claim notification */}
        {claimMsg && (
          <div role="status" className="p-3 bg-emerald-500/15 border border-emerald-500/30 rounded-2xl flex items-center gap-2 text-emerald-300 text-xs font-semibold animate-in fade-in">
            <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
            <span>{claimMsg}</span>
          </div>
        )}
        {claimError && <p role="alert" className="rounded-xl border border-rose-400/30 bg-rose-500/10 p-3 text-sm text-rose-200">{claimError}</p>}

        <section className="vip-panel" aria-labelledby="vip-rewards-title">
          <h2 id="vip-rewards-title">Rewards</h2>
          <ul className="vip-rewards">
            {([
              { type: 'UPGRADE', title: 'Level-up bonus', detail: 'A bonus for reaching a new VIP tier.' },
              { type: 'DAILY', title: 'Daily cashback', detail: 'Check eligibility for this day.' },
              { type: 'MONTHLY', title: 'Monthly loyalty bonus', detail: 'Check eligibility for this month.' },
            ] as const).map(reward => (
              <li key={reward.type}>
                <div>
                  <h3 className="font-semibold">{reward.title}</h3>
                  <p>{reward.detail}</p>
                </div>
                {isAuthenticated && <button
                  type="button"
                  onClick={() => void handleClaim(reward.type)}
                  disabled={isClaiming || isLoading || !vipDetail}
                  aria-label={'Claim ' + reward.title.toLowerCase()}
                  className="vip-reward-action"
                >Claim</button>}
              </li>
            ))}
          </ul>
        </section>

        {/* 10 VIP Tiers Breakdown Table */}
        <div className="vip-panel space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 id="vip-tiers-heading" className="text-lg font-black text-white flex items-center gap-2">
              <Crown className="w-5 h-5 text-amber-400" />
              <span>VIP Tier Privileges & Requirements</span>
            </h3>
          </div>

          {configError ? <div>
            <p role="alert">Couldn’t load the current tier requirements and rewards.</p>
            <button type="button" className="cx-btn" onClick={() => void loadConfigs()}>Retry</button>
          </div> : !vipConfigs ? <p role="status">Loading VIP tiers…</p> :
            !vipConfigs.length ? <p role="status">No VIP tiers are available right now.</p> :
          <div className="vip-tiers-scroll" tabIndex={0} role="region" aria-labelledby="vip-tiers-heading">
            <table className="vip-tier-table w-full text-left text-xs font-medium">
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
                {vipConfigs.map((tier) => (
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
                      {vipNumber.format(tier.requiredExperience)} EXP
                    </td>
                    <td className="py-3 px-4 text-emerald-400 font-bold">
                      ₹{vipNumber.format(tier.levelUpBonus)}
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
          </div>}
        </div>

      </div>
    </div>
  );
};
