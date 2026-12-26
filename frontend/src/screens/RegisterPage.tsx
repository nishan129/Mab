'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { authService } from '../services/authService';
import { TurnstileWidget } from '../components/auth/TurnstileWidget';
import { Phone, Lock, AlertCircle, ArrowRight } from 'lucide-react';

export const RegisterPage: React.FC = () => {
  const router = useRouter();

  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [referrer, setReferrer] = useState('');
  const [isAgeAgreed, setIsAgeAgreed] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [turnstileToken, setTurnstileToken] = useState<string | null>(null);
  const [turnstileResetKey, setTurnstileResetKey] = useState(0);
  const turnstileRequired = process.env.NODE_ENV === 'production';

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!phone || phone.length < 10) {
      setErrorMsg('Please enter a valid 10-digit mobile number.');
      return;
    }
    if (!password || password.length < 12) {
      setErrorMsg('Password must be at least 12 characters.');
      return;
    }
    if (!isAgeAgreed) {
      setErrorMsg('You must certify that you are 18+ years of age to register.');
      return;
    }
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const res = await authService.registerPhone({
        phone,
        pwd: password,
        age: 21,
        referrer: referrer || undefined,
        turnstileToken: turnstileToken || undefined,
      });
      try { sessionStorage.setItem('cricx.registration.phone', res.mobile || phone); } catch { /* Login remains available. */ }
      router.replace('/login');
    } catch (e: any) {
      setErrorMsg(e.message || 'Registration failed.');
    } finally {
      setIsLoading(false);
      setTurnstileToken(null);
      setTurnstileResetKey((value) => value + 1);
    }
  };

  return (
    <div className="min-h-screen bg-[var(--casino-bg)] flex flex-col items-center justify-center p-4 py-8">
      <div className="w-full max-w-md bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-3xl p-6 sm:p-8 shadow-2xl space-y-6">
        
        {/* Header */}
        <div className="text-center space-y-1">
          <div className="w-12 h-12 rounded-2xl bg-gradient-to-tr from-amber-300 to-amber-500 mx-auto flex items-center justify-center font-black text-xl text-black shadow-lg shadow-amber-500/25 mb-3">
            CX
          </div>
          <h2 className="text-2xl font-black text-white tracking-wide">Create Player Account</h2>
          <p className="text-xs text-gray-400">Create your account, then sign in with your mobile number and password.</p>
        </div>

        {/* Error Alert */}
        {errorMsg && (
          <div className="p-3 bg-rose-500/15 border border-rose-500/30 rounded-2xl flex items-center gap-2 text-rose-300 text-xs font-semibold">
            <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
            <span>{errorMsg}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-1">
            <label className="text-xs font-bold text-gray-300">Mobile Number</label>
            <div className="relative">
              <div className="absolute left-3 top-1/2 -translate-y-1/2 flex items-center gap-1 text-gray-400 text-xs font-bold">
                <Phone className="w-3.5 h-3.5" />
                <span>+91</span>
              </div>
              <input
                type="tel"
                placeholder="9876543210"
                value={phone}
                onChange={(e) => setPhone(e.target.value.replace(/\D/g, '').slice(-10))}
                className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl pl-16 pr-4 py-2.5 text-sm text-white font-semibold focus:outline-none focus:border-amber-500"
                required
              />
            </div>
          </div>

          <div className="space-y-1">
            <label className="text-xs font-bold text-gray-300">Create Password</label>
            <div className="relative">
              <Lock className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
              <input
                type="password"
                autoComplete="new-password"
                placeholder="Minimum 12 characters"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl pl-10 pr-4 py-2.5 text-sm text-white font-semibold focus:outline-none focus:border-amber-500"
                required
              />
            </div>
          </div>

          <div className="space-y-1">
            <label className="text-xs font-bold text-gray-300">Referral Code (Optional)</label>
            <input
              type="text"
              placeholder="e.g. BONUS777"
              value={referrer}
              onChange={(e) => setReferrer(e.target.value)}
              className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl px-4 py-2 text-xs text-white font-semibold focus:outline-none focus:border-amber-500"
            />
          </div>

          {/* 18+ Certification Checkbox */}
          <div className="p-3 bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-2xl flex items-start gap-2.5">
            <input
              type="checkbox"
              id="ageCheckbox"
              checked={isAgeAgreed}
              onChange={(e) => setIsAgeAgreed(e.target.checked)}
              className="mt-0.5 w-4 h-4 rounded accent-amber-500 cursor-pointer"
            />
            <label htmlFor="ageCheckbox" className="text-[11px] text-gray-300 leading-tight cursor-pointer">
              <strong className="text-amber-400">Strictly 18+:</strong> I hereby certify that I am at least 18 years of age, not located in a restricted territory, and accept the Terms of Service & Responsible Gaming Policy.
            </label>
          </div>

          <TurnstileWidget onToken={setTurnstileToken} resetKey={turnstileResetKey} />

          <button
            type="submit"
              disabled={isLoading || (turnstileRequired && !turnstileToken)}
              className="w-full py-3 rounded-2xl font-black text-sm shadow-xl active:scale-95 transition-all flex items-center justify-center gap-2 bg-gradient-to-r from-amber-300 to-amber-300 hover:brightness-105 text-slate-950"
          >
            <span>{isLoading ? 'Creating Account...' : 'Complete Registration'}</span>
            <ArrowRight className="w-4 h-4 stroke-[3]" />
          </button>
        </form>

        {/* Footer switch to Login */}
        <div className="pt-4 border-t border-[var(--casino-border)] text-center text-xs text-gray-400">
          Already registered?{' '}
          <Link href="/login" className="font-black text-amber-400 hover:underline">
            Sign In Here
          </Link>
        </div>

      </div>
    </div>
  );
};
