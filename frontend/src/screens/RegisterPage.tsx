'use client';

import React, { useEffect, useRef, useState } from 'react';
import type { ConfirmationResult } from 'firebase/auth';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { authService } from '../services/authService';
import { TurnstileWidget } from '../components/auth/TurnstileWidget';
import { sendSignupOtp, signupOtpError, verifySignupOtp } from '../../auth.js';
import { cleanMobileInput, toInternationalMobile } from '../utils/mobileNumber';
import { Phone, Lock, AlertCircle, ArrowRight, UserRound } from 'lucide-react';

const FIELD = 'w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl py-2.5 text-sm text-white font-semibold focus:outline-none focus:border-amber-500';
const RESEND_DELAY_MS = 30_000;

export const RegisterPage: React.FC = () => {
  const router = useRouter();

  const [signupUserId, setSignupUserId] = useState('');
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [referrer, setReferrer] = useState('');
  const [isAgeAgreed, setIsAgeAgreed] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [isSending, setIsSending] = useState(false);
  const [code, setCode] = useState('');
  const [confirmation, setConfirmation] = useState<ConfirmationResult | null>(null);
  const [isVerified, setIsVerified] = useState(false);
  const [resendAt, setResendAt] = useState(0);
  const [clock, setClock] = useState(0);
  const captchaContainer = useRef<HTMLDivElement>(null);
  const verifiedToken = useRef<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [turnstileToken, setTurnstileToken] = useState<string | null>(null);
  const [turnstileResetKey, setTurnstileResetKey] = useState(0);
  const turnstileRequired = process.env.NODE_ENV === 'production';
  const secondsUntilResend = Math.max(0, Math.ceil((resendAt - clock) / 1000));
  const busy = isLoading || isSending;

  useEffect(() => {
    if (resendAt <= Date.now()) return;
    const timer = window.setInterval(() => {
      const now = Date.now();
      setClock(now);
      if (now >= resendAt) window.clearInterval(timer);
    }, 250);
    return () => window.clearInterval(timer);
  }, [resendAt]);

  const clearVerification = () => {
    setCode('');
    setConfirmation(null);
    verifiedToken.current = null;
    setIsVerified(false);
  };

  const sendCode = async () => {
    if (busy || Date.now() < resendAt || !captchaContainer.current) return;
    const mobile = toInternationalMobile(phone);
    if (!mobile) {
      setErrorMsg('Enter a valid mobile number with its country code.');
      return;
    }
    setErrorMsg(null);
    setIsSending(true);
    try {
      const next = await sendSignupOtp(mobile, captchaContainer.current);
      clearVerification();
      setConfirmation(next);
      const now = Date.now();
      setClock(now);
      setResendAt(now + RESEND_DELAY_MS);
    } catch (error) {
      if (error && typeof error === 'object' && 'code' in error
          && ['auth/too-many-requests', 'auth/quota-exceeded'].includes(String(error.code))) {
        const now = Date.now();
        setClock(now);
        setResendAt(now + RESEND_DELAY_MS);
      }
      setErrorMsg(signupOtpError(error));
    } finally {
      setIsSending(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
    const mobile = toInternationalMobile(phone);
    const userId = signupUserId.trim().toLowerCase();
    if (!mobile) {
      setErrorMsg('Enter a valid mobile number with its country code.');
      return;
    }
    if (!/^[a-z0-9][a-z0-9_.-]{2,29}$/.test(userId)) {
      setErrorMsg('Use 3–30 characters for your user ID. Start with a letter or number.');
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
    if (!verifiedToken.current && (!confirmation || !/^\d{6}$/.test(code))) {
      setErrorMsg('Send the verification code and enter all six digits.');
      return;
    }
    if (turnstileRequired && !turnstileToken) return;
    setIsLoading(true);
    setErrorMsg(null);
    let registrationAttempted = false;
    try {
      if (!verifiedToken.current && confirmation) {
        verifiedToken.current = await verifySignupOtp(confirmation, code);
        setCode('');
        setConfirmation(null);
        setIsVerified(true);
      }
      if (!verifiedToken.current) return;
      registrationAttempted = true;
      const res = await authService.registerPhone({
        phone: mobile,
        signupUserId: userId,
        firebaseIdToken: verifiedToken.current,
        pwd: password,
        age: 21,
        referrer: referrer || undefined,
        turnstileToken: turnstileToken || undefined,
      });
      clearVerification();
      try { sessionStorage.setItem('cricx.registration.phone', res.mobile ? `+${res.mobile}` : mobile); } catch { /* Login remains available. */ }
      router.replace('/login');
    } catch (error: any) {
      if (!registrationAttempted) {
        if (['auth/code-expired', 'auth/session-expired', 'auth/invalid-verification-id'].includes(error?.code)) clearVerification();
        setErrorMsg(signupOtpError(error));
      } else {
        if (error?.status === 400 && typeof error.message === 'string' && error.message.startsWith('Phone verification is invalid or expired')) {
          clearVerification();
        }
        setErrorMsg(error?.message || 'Registration failed. You can try again.');
      }
    } finally {
      setIsLoading(false);
      if (registrationAttempted) {
        setTurnstileToken(null);
        setTurnstileResetKey((value) => value + 1);
      }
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
          <div role="alert" className="p-3 bg-rose-500/15 border border-rose-500/30 rounded-2xl flex items-center gap-2 text-rose-300 text-xs font-semibold">
            <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
            <span>{errorMsg}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-1">
            <label htmlFor="signup-user-id" className="text-xs font-bold text-gray-300">User ID</label>
            <div className="relative">
              <UserRound className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
              <input id="signup-user-id" autoComplete="username" placeholder="Choose a user ID"
                value={signupUserId} onChange={e => setSignupUserId(e.target.value)} maxLength={30}
                className={`${FIELD} pl-10 pr-4`} disabled={busy} required />
            </div>
          </div>
          <div className="space-y-1">
            <label htmlFor="signup-phone" className="text-xs font-bold text-gray-300">Mobile Number</label>
            <div className="relative">
              <div className="absolute left-3 top-1/2 -translate-y-1/2 flex items-center gap-1 text-gray-400 text-xs font-bold">
                <Phone className="w-3.5 h-3.5" />
                {!phone.startsWith('+') && <span>+91</span>}
              </div>
              <input
                id="signup-phone"
                type="tel"
                autoComplete="tel"
                placeholder="9876543210"
                value={phone}
                onChange={e => {
                  const next = cleanMobileInput(e.target.value);
                  if (next !== phone) clearVerification();
                  setPhone(next);
                }}
                disabled={busy}
                className={`${FIELD} ${phone.startsWith('+') ? 'pl-10' : 'pl-16'} pr-4`}
                required
              />
            </div>
            <div ref={captchaContainer} />
            <div className="flex items-start justify-between gap-3">
              <p className="text-[11px] text-gray-400">Enter + and the country code for a number outside India.</p>
              {!isVerified && <button type="button" onClick={sendCode}
                disabled={busy || secondsUntilResend > 0}
                className="shrink-0 rounded-lg border border-amber-400/30 px-3 py-1.5 text-xs font-bold text-amber-300 disabled:opacity-50">
                {isSending ? 'Sending…' : secondsUntilResend > 0 ? `Resend in ${secondsUntilResend}s` : confirmation ? 'Resend OTP' : 'Send OTP'}
              </button>}
            </div>
          </div>

          {confirmation && <div className="space-y-1">
            <label htmlFor="signup-code" className="text-xs font-bold text-gray-300">Verification code</label>
            <input id="signup-code" inputMode="numeric" autoComplete="one-time-code" maxLength={6}
              value={code} onChange={e => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
              disabled={busy} className={`${FIELD} px-4 tracking-[0.25em]`} required />
          </div>}
          {isVerified && <p role="status" className="text-xs font-semibold text-emerald-300">Mobile verified.</p>}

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
                disabled={busy}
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
              disabled={busy}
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
              disabled={busy}
              className="mt-0.5 w-4 h-4 rounded accent-amber-500 cursor-pointer"
            />
            <label htmlFor="ageCheckbox" className="text-[11px] text-gray-300 leading-tight cursor-pointer">
              <strong className="text-amber-400">Strictly 18+:</strong> I hereby certify that I am at least 18 years of age, not located in a restricted territory, and accept the Terms of Service & Responsible Gaming Policy.
            </label>
          </div>

          <TurnstileWidget onToken={setTurnstileToken} resetKey={turnstileResetKey} />

          <button
            type="submit"
              disabled={busy || (!confirmation && !isVerified) || (turnstileRequired && !turnstileToken)}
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
