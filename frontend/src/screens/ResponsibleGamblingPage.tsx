'use client';

import React, { useState } from 'react';
import { 
  ShieldCheck, 
  AlertTriangle, 
  Clock, 
  CheckCircle2, 
  Lock, 
  Ban, 
  HelpCircle,
  AlertCircle
} from 'lucide-react';
import { complianceService } from '../services/complianceService';
import { useAuth } from '../context/AuthContext';

export const ResponsibleGamblingPage: React.FC = () => {
  const { user, refreshAccount } = useAuth();

  // Deposit Limits State
  const [dailyDeposit, setDailyDeposit] = useState<string>('5000');
  const [weeklyDeposit, setWeeklyDeposit] = useState<string>('20000');
  const [monthlyDeposit, setMonthlyDeposit] = useState<string>('50000');
  const [dailyLoss, setDailyLoss] = useState<string>('3000');
  const [sessionMinutes, setSessionMinutes] = useState<string>('120');
  const [limitSuccess, setLimitSuccess] = useState<string | null>(null);
  const [isSavingLimits, setIsSavingLimits] = useState<boolean>(false);

  // Self Exclusion State
  const [exclusionDays, setExclusionDays] = useState<number | null>(7);
  const [exclusionReason, setExclusionReason] = useState<string>('Need a cooling-off break');
  const [isExcluding, setIsExcluding] = useState<boolean>(false);
  const [exclusionSuccess, setExclusionSuccess] = useState<string | null>(null);

  // State Jurisdiction Check
  const [checkState, setCheckState] = useState<string>('Maharashtra');
  const [jurisdictionResult, setJurisdictionResult] = useState<string | null>(null);
  const [jurisdictionError, setJurisdictionError] = useState<string | null>(null);

  const handleSaveLimits = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsSavingLimits(true);
    setLimitSuccess(null);
    try {
      await complianceService.setLimits({
        dailyDepositLimit: parseFloat(dailyDeposit) || undefined,
        weeklyDepositLimit: parseFloat(weeklyDeposit) || undefined,
        monthlyDepositLimit: parseFloat(monthlyDeposit) || undefined,
        dailyLossLimit: parseFloat(dailyLoss) || undefined,
        sessionTimeLimitMinutes: parseInt(sessionMinutes) || undefined
      });
      setLimitSuccess('Responsible gambling deposit & loss limits saved successfully!');
    } catch (e: any) {
      alert(e.message || 'Failed to update limits');
    } finally {
      setIsSavingLimits(false);
    }
  };

  const handleApplySelfExclusion = async () => {
    const confirmPrompt = window.confirm(
      `WARNING: You are about to activate self-exclusion for ${
        exclusionDays ? `${exclusionDays} days` : 'PERMANENTLY'
      }. You will be immediately locked out from depositing and placing wagers. Do you confirm?`
    );
    if (!confirmPrompt) return;

    setIsExcluding(true);
    try {
      const res = await complianceService.applySelfExclusion(exclusionDays, exclusionReason);
      setExclusionSuccess(`Self-exclusion activated until: ${res.endAt}. Your account is now restricted.`);
      await refreshAccount();
      setTimeout(() => {
        window.location.href = '/account-issue';
      }, 2500);
    } catch (e: any) {
      alert(e.message || 'Self-exclusion failed');
    } finally {
      setIsExcluding(false);
    }
  };

  const handleCheckJurisdiction = async () => {
    setJurisdictionResult(null);
    setJurisdictionError(null);
    try {
      const res = await complianceService.checkJurisdiction(checkState);
      setJurisdictionResult(`Territory ${res.state} is verified and permitted for real-money gaming.`);
    } catch (e: any) {
      setJurisdictionError(e.message || `${checkState} is restricted under local gaming laws.`);
    }
  };

  return (
    <div className="min-h-screen bg-[var(--casino-bg)] text-gray-100 pb-24 pt-6">
      <div className="max-w-4xl mx-auto px-4 sm:px-6 space-y-6">
        
        {/* Header */}
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-6 h-6 text-emerald-400" />
            <h2 className="text-2xl font-black text-white tracking-wide">
              Responsible Gaming & Player Protection
            </h2>
          </div>
          <p className="text-xs text-gray-400">
            For adults 18 and older. Set account limits or take a break with voluntary self-exclusion.
          </p>
        </div>

        {/* 18+ Mandatory Policy Card */}
        <div className="p-4 rounded-3xl bg-rose-500/10 border border-rose-500/30 flex items-start gap-3">
          <div className="w-10 h-10 rounded-2xl bg-rose-500/20 text-rose-400 font-black text-base flex items-center justify-center shrink-0 border border-rose-500/30">
            18+
          </div>
          <div className="text-xs space-y-1">
            <h4 className="font-extrabold text-rose-300">Underage Play is Strictly Prohibited</h4>
            <p className="text-gray-300 leading-relaxed">
              It is a criminal violation for persons under 18 years of age to register or wager real funds on this platform. We conduct mandatory age verification checks on all cash withdrawals.
            </p>
          </div>
        </div>

        {/* 1. Deposit & Loss Limits Configuration */}
        <div className="bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-3xl p-6 shadow-xl space-y-4">
          <div className="space-y-1">
            <h3 className="text-lg font-black text-white flex items-center gap-2">
              <Clock className="w-5 h-5 text-amber-400" />
              <span>Personal Deposit & Loss Limits</span>
            </h3>
            <p className="text-xs text-gray-400">
              Set personal spending boundaries to prevent excessive wagering.
            </p>
          </div>

          {limitSuccess && (
            <div className="p-3 bg-emerald-500/15 border border-emerald-500/30 rounded-2xl flex items-center gap-2 text-emerald-300 text-xs font-semibold">
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
              <span>{limitSuccess}</span>
            </div>
          )}

          <form onSubmit={handleSaveLimits} className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-2">
            <div>
              <label htmlFor="daily-deposit-limit" className="text-xs font-bold text-gray-300 block mb-1">Daily Deposit Ceiling (₹)</label>
              <input id="daily-deposit-limit"
                type="number"
                value={dailyDeposit}
                onChange={(e) => setDailyDeposit(e.target.value)}
                className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl px-3 py-2 text-xs text-white font-bold focus:outline-none focus:border-amber-500"
              />
            </div>

            <div>
              <label htmlFor="weekly-deposit-limit" className="text-xs font-bold text-gray-300 block mb-1">Weekly Deposit Ceiling (₹)</label>
              <input id="weekly-deposit-limit"
                type="number"
                value={weeklyDeposit}
                onChange={(e) => setWeeklyDeposit(e.target.value)}
                className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl px-3 py-2 text-xs text-white font-bold focus:outline-none focus:border-amber-500"
              />
            </div>

            <div>
              <label htmlFor="monthly-deposit-limit" className="text-xs font-bold text-gray-300 block mb-1">Monthly Deposit Ceiling (₹)</label>
              <input id="monthly-deposit-limit"
                type="number"
                value={monthlyDeposit}
                onChange={(e) => setMonthlyDeposit(e.target.value)}
                className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl px-3 py-2 text-xs text-white font-bold focus:outline-none focus:border-amber-500"
              />
            </div>

            <div>
              <label htmlFor="daily-loss-limit" className="text-xs font-bold text-gray-300 block mb-1">Daily Loss Stop Limit (₹)</label>
              <input id="daily-loss-limit"
                type="number"
                value={dailyLoss}
                onChange={(e) => setDailyLoss(e.target.value)}
                className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl px-3 py-2 text-xs text-white font-bold focus:outline-none focus:border-amber-500"
              />
            </div>

            <div className="sm:col-span-2 pt-2">
              <button
                type="submit"
                disabled={isSavingLimits}
                className="px-6 py-2.5 rounded-xl bg-gradient-to-r from-amber-400 to-amber-500 hover:from-amber-300 text-black font-black text-xs shadow-md active:scale-95 transition-all"
              >
                {isSavingLimits ? 'Saving Limits...' : 'Save Responsible Limits'}
              </button>
            </div>
          </form>
        </div>

        {/* 2. Voluntary Self-Exclusion */}
        <div className="bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-3xl p-6 shadow-xl space-y-4">
          <div className="space-y-1">
            <h3 className="text-lg font-black text-white flex items-center gap-2">
              <Ban className="w-5 h-5 text-rose-500" />
              <span>Voluntary Self-Exclusion & Cooling-Off</span>
            </h3>
            <p className="text-xs text-gray-400">
              Take a temporary cooling-off break or permanently close your account to prevent gambling harm.
            </p>
          </div>

          {exclusionSuccess && (
            <div role="status" className="p-3 bg-amber-500/15 border border-amber-500/30 rounded-2xl flex items-center gap-2 text-amber-300 text-xs font-semibold">
              <AlertCircle className="w-4 h-4 text-amber-400 shrink-0" />
              <span>{exclusionSuccess}</span>
            </div>
          )}

          <div className="space-y-3 pt-2">
            <div>
              <p id="cooling-off-duration" className="text-xs font-bold text-gray-300 block mb-1.5">Select Cooling-Off Duration</p>
              <div role="group" aria-labelledby="cooling-off-duration" className="grid grid-cols-2 sm:grid-cols-5 gap-2">
                {[
                  { label: '24 Hours', days: 1 },
                  { label: '7 Days', days: 7 },
                  { label: '30 Days', days: 30 },
                  { label: '6 Months', days: 180 },
                  { label: 'Permanent', days: null },
                ].map((item, idx) => (
                  <button
                    key={idx}
                    type="button"
                    aria-pressed={exclusionDays === item.days}
                    onClick={() => setExclusionDays(item.days)}
                    className={`py-2 px-3 rounded-xl text-xs font-black transition-all ${
                      exclusionDays === item.days
                        ? 'bg-rose-600 text-white shadow-md'
                        : 'bg-[var(--casino-surface)] border border-[var(--casino-border)] text-gray-400 hover:text-white'
                    }`}
                  >
                    {item.label}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label htmlFor="exclusion-reason" className="text-xs font-bold text-gray-300 block mb-1">Reason for Exclusion (Optional)</label>
              <input id="exclusion-reason"
                type="text"
                value={exclusionReason}
                onChange={(e) => setExclusionReason(e.target.value)}
                placeholder="e.g. Taking a personal break"
                className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl px-3 py-2 text-xs text-white font-medium focus:outline-none focus:border-rose-500"
              />
            </div>

            <button
              type="button"
              onClick={handleApplySelfExclusion}
              disabled={isExcluding}
              className="px-6 py-2.5 rounded-xl bg-rose-600 hover:bg-rose-500 text-white font-black text-xs shadow-md shadow-rose-600/20 active:scale-95 transition-all"
            >
              {isExcluding ? 'Restricting Account...' : 'Activate Self-Exclusion'}
            </button>
          </div>
        </div>

        {/* 3. State Jurisdiction Verification Checker */}
        <div className="bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-3xl p-6 shadow-xl space-y-4">
          <div className="space-y-1">
            <h3 className="text-lg font-black text-white flex items-center gap-2">
              <Lock className="w-5 h-5 text-amber-400" />
              <span>State Regulatory Jurisdiction Checker</span>
            </h3>
            <p className="text-xs text-gray-400">
              Verify if skill gaming is legally permitted in your residential territory.
            </p>
          </div>

          <label htmlFor="residential-state" className="block text-xs font-bold text-gray-300">State of residence</label>
          <div className="flex flex-wrap gap-2">
            <input id="residential-state"
              type="text"
              value={checkState}
              onChange={(e) => setCheckState(e.target.value)}
              placeholder="Enter Indian State (e.g. Telangana, Maharashtra)"
              className="min-w-0 flex-1 bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl px-3 py-2 text-xs text-white font-bold focus:outline-none focus:border-amber-500"
            />
            <button
              onClick={handleCheckJurisdiction}
              className="px-5 py-2 rounded-xl bg-amber-600 hover:bg-amber-500 text-white font-black text-xs transition-colors"
            >
              Verify State
            </button>
          </div>

          {jurisdictionResult && (
            <div role="status" className="p-3 bg-emerald-500/15 border border-emerald-500/30 rounded-xl text-emerald-300 text-xs font-semibold flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
              <span>{jurisdictionResult}</span>
            </div>
          )}

          {jurisdictionError && (
            <div role="alert" className="p-3 bg-rose-500/15 border border-rose-500/30 rounded-xl text-rose-300 text-xs font-semibold flex items-center gap-2">
              <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
              <span>{jurisdictionError}</span>
            </div>
          )}
        </div>

      </div>
    </div>
  );
};
