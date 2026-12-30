'use client';

import { termsUrl } from '../services/siteDocuments';

import React, { useEffect, useRef, useState } from 'react';
import type { ConfirmationResult } from 'firebase/auth';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { authService } from '../services/authService';
import { sendSignupOtp, signupOtpError, signupOtpSetupError, verifySignupOtp } from '../../auth.js';
import { cleanMobileInput, toInternationalMobile } from '../utils/mobileNumber';
import { Phone, Lock, AlertCircle, ArrowRight, UserRound, Eye, EyeOff } from 'lucide-react';

const FIELD = 'w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl py-2.5 text-sm text-white font-semibold focus:outline-none focus:border-amber-500';
const RESEND_DELAY_MS = 30_000;
const MOBILE_ERROR = 'Enter a valid mobile number with its country code.';
const FIELD_IDS = {
  signupUserId: 'signup-user-id', phone: 'signup-phone', code: 'signup-code',
  pwd: 'signup-password', referrer: 'signup-referrer', age: 'ageCheckbox',
};
type SignupField = keyof typeof FIELD_IDS;
type FieldErrors = Partial<Record<SignupField, string>>;

function passwordIssue(value: string): string | undefined {
  if (!value) return 'Enter a password.';
  if (/[^A-Za-z0-9@#]/.test(value)) return 'Use only letters A–Z, a–z, numbers, @ and #. Spaces are not allowed.';
  if (value.length > 8) return 'Your password is too long. Use exactly 8 characters.';
  const missing = [];
  if (!/[A-Z]/.test(value)) missing.push('an uppercase letter');
  if (!/[a-z]/.test(value)) missing.push('a lowercase letter');
  if (!/[0-9]/.test(value)) missing.push('a number');
  if (!/[@#]/.test(value)) missing.push('@ or #');
  if (missing.length) return `Include ${missing.join(', ')}.`;
  if (value.length < 8) return 'Your password is too short. Use exactly 8 characters.';
}

function FieldError({ field, message }: { field: SignupField; message?: string }) {
  if (!message) return null;
  return <p id={`${FIELD_IDS[field]}-error`} role="alert" className="text-xs text-rose-300">{message}</p>;
}

export const RegisterPage: React.FC<{ from?: string }> = ({ from }) => {
  const router = useRouter();
  const loginHref = from ? '/login?' + new URLSearchParams({ from }) : '/login';

  const [signupUserId, setSignupUserId] = useState('');
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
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
  const [errors, setErrors] = useState<FieldErrors>({});
  const focusAfterError = useRef<SignupField | null>(null);
  const secondsUntilResend = Math.max(0, Math.ceil((resendAt - clock) / 1000));
  const busy = isLoading || isSending;
  const codeReady = confirmation !== null && /^\d{6}$/.test(code);
  const passwordError = passwordIssue(password);

  useEffect(() => {
    const field = focusAfterError.current;
    if (!busy && field) {
      focusAfterError.current = null;
      document.getElementById(FIELD_IDS[field])?.focus();
    }
  }, [errors, busy]);

  const reportErrors = (issues: FieldErrors) => {
    focusAfterError.current = (Object.keys(FIELD_IDS) as SignupField[]).find(field => issues[field]) ?? null;
    setErrors(issues);
  };

  const clearError = (field: SignupField) => {
    setErrorMsg(null);
    setErrors(previous => previous[field] ? { ...previous, [field]: undefined } : previous);
  };

  const fieldProps = (field: SignupField) => ({
    'aria-invalid': Boolean(errors[field]),
    'aria-describedby': errors[field] ? `${FIELD_IDS[field]}-error` : undefined,
  });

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
    if (signupOtpSetupError || busy || Date.now() < resendAt || !captchaContainer.current) return;
    const mobile = toInternationalMobile(phone);
    if (!mobile) {
      reportErrors({ ...errors, phone: MOBILE_ERROR });
      return;
    }
    clearError('phone');
    setIsSending(true);
    try {
      const next = await sendSignupOtp(mobile, captchaContainer.current);
      clearVerification();
      clearError('code');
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
      reportErrors({ ...errors, phone: signupOtpError(error) });
    } finally {
      setIsSending(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
    const mobile = toInternationalMobile(phone);
    const userId = signupUserId.trim().toLowerCase();
    setErrorMsg(null);
    const issues: FieldErrors = {};
    if (!/^[a-z0-9][a-z0-9_.-]{2,29}$/.test(userId)) {
      issues.signupUserId = 'Use 3–30 letters, numbers, dots, hyphens or underscores. Start with a letter or number.';
    }
    if (!mobile) issues.phone = MOBILE_ERROR;
    else if (!verifiedToken.current && !confirmation) issues.phone = 'Request an OTP to verify your mobile number.';
    if (confirmation && !codeReady) issues.code = 'Enter all six digits of the OTP.';
    if (passwordError) issues.pwd = passwordError;
    if (referrer.length > 100) issues.referrer = 'Use a referral code of up to 100 characters or leave it blank.';
    if (!isAgeAgreed) issues.age = 'Confirm your eligibility and acceptance of the policies to register.';
    if (!mobile || Object.keys(issues).length) {
      reportErrors(issues);
      return;
    }
    setErrors({});
    setIsLoading(true);
    let registrationAttempted = false;
    try {
      if (!verifiedToken.current && confirmation) {
        verifiedToken.current = await verifySignupOtp(confirmation, code);
        setCode('');
        setConfirmation(null);
        setIsVerified(true);
      }
      if (!verifiedToken.current) {
        clearVerification();
        reportErrors({ phone: 'Phone verification failed. Request a new OTP.' });
        return;
      }
      registrationAttempted = true;
      const res = await authService.registerPhone({
        phone: mobile,
        signupUserId: userId,
        firebaseIdToken: verifiedToken.current,
        pwd: password,
        age: 21,
        referrer: referrer || undefined,
      });
      clearVerification();
      try { sessionStorage.setItem('cricx.registration.phone', res.mobile ? `+${res.mobile}` : mobile); } catch { /* Login remains available. */ }
      router.replace(loginHref);
    } catch (cause) {
      const error = cause as { code?: string; status?: number; messageCode?: string; data?: unknown; message?: string };
      if (!registrationAttempted) {
        const expired = ['auth/code-expired', 'auth/session-expired', 'auth/invalid-verification-id'].includes(error?.code ?? '');
        if (expired) clearVerification();
        reportErrors(expired ? { phone: signupOtpError(error) } : { code: signupOtpError(error) });
      } else if (error?.messageCode === 'ERR_VALIDATION' && Array.isArray(error.data)) {
        const fields: FieldErrors = {};
        for (const issue of error.data) {
          const field = issue?.loc?.[1];
          if (typeof issue?.msg !== 'string') continue;
          if (field === 'verification') {
            clearVerification();
            fields.phone = issue.msg;
          } else if (typeof field === 'string' && Object.hasOwn(FIELD_IDS, field)) {
            fields[field as SignupField] = issue.msg;
          }
        }
        if (Object.keys(fields).length) reportErrors(fields);
        else setErrorMsg('Check your user ID, mobile number and password, then try again.');
      } else if (error?.messageCode === 'ERR_SIGNUP_USER_ID_EXISTS') {
        reportErrors({ signupUserId: 'That user ID is already taken. Choose another one.' });
      } else if (error?.messageCode === 'ERR_ACCOUNT_EXISTS') {
        reportErrors({ phone: 'This mobile number already has an account. Please sign in.' });
      } else if (error?.messageCode === 'ERR_SIGNUP_PHONE_MISMATCH' ||
                 (error?.status === 400 && error.message?.startsWith('Phone verification is invalid or expired'))) {
        clearVerification();
        reportErrors({ phone: 'Verify this mobile number again with a new OTP.' });
      } else if (error?.status === 429) {
        setErrorMsg('Too many registration attempts. Wait before trying again.');
      } else {
        setErrorMsg('Registration is temporarily unavailable. Please try again.');
      }
    } finally {
      setIsLoading(false);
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

        <form noValidate onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-1">
            <label htmlFor="signup-user-id" className="text-xs font-bold text-gray-300">User ID</label>
            <div className="relative">
              <UserRound className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
              <input id="signup-user-id" autoComplete="username" placeholder="Choose a user ID"
                {...fieldProps('signupUserId')}
                value={signupUserId} onChange={e => { setSignupUserId(e.target.value); clearError('signupUserId'); }}
                className={`${FIELD} pl-10 pr-4`} disabled={busy} required />
            </div>
            <FieldError field="signupUserId" message={errors.signupUserId} />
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
                {...fieldProps('phone')}
                type="tel"
                autoComplete="tel"
                placeholder="9876543210"
                value={phone}
                onChange={e => {
                  const next = cleanMobileInput(e.target.value);
                  if (next !== phone) {
                    clearVerification();
                    clearError('phone');
                    clearError('code');
                  }
                  setPhone(next);
                }}
                disabled={busy}
                className={`${FIELD} ${phone.startsWith('+') ? 'pl-10' : 'pl-16'} pr-4`}
                required
              />
            </div>
            <div ref={captchaContainer} />
            <FieldError field="phone" message={errors.phone} />
            {signupOtpSetupError && (
              <p role="alert" className="text-xs text-rose-300">{signupOtpSetupError}</p>
            )}
            <div className="flex items-start justify-between gap-3">
              <p className="text-[11px] text-gray-400">Enter + and the country code for a number outside India.</p>
              {!isVerified && <button type="button" onClick={sendCode}
                disabled={Boolean(signupOtpSetupError) || busy || secondsUntilResend > 0}
                className="shrink-0 rounded-lg border border-amber-400/30 px-3 py-1.5 text-xs font-bold text-amber-300 disabled:opacity-50">
                {isSending ? 'Sending…' : secondsUntilResend > 0 ? `Resend in ${secondsUntilResend}s` : confirmation ? 'Resend OTP' : 'Send OTP'}
              </button>}
            </div>
          </div>

          {confirmation && <div className="space-y-1">
            <label htmlFor="signup-code" className="text-xs font-bold text-gray-300">Enter the 6-digit OTP sent to your mobile</label>
            <input id="signup-code" inputMode="numeric" autoComplete="one-time-code" maxLength={6}
              {...fieldProps('code')}
              value={code} onChange={e => { setCode(e.target.value.replace(/\D/g, '').slice(0, 6)); clearError('code'); }}
              disabled={busy} className={`${FIELD} px-4 tracking-[0.25em]`} required />
            <FieldError field="code" message={errors.code} />
          </div>}
          {isVerified && <p role="status" className="text-xs font-semibold text-emerald-300">Mobile verified.</p>}

          <div className="space-y-1">
            <label htmlFor="signup-password" className="text-xs font-bold text-gray-300">Create password</label>
            <div className="relative">
              <Lock className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
              <input
                id="signup-password"
                type={showPassword ? 'text' : 'password'}
                autoCapitalize="none"
                spellCheck={false}
                autoComplete="new-password"
                placeholder="Exactly 8 characters"
                aria-invalid={Boolean(errors.pwd || (password && passwordError))}
                aria-describedby="signup-password-hint signup-password-feedback"
                value={password}
                onChange={e => { setPassword(e.target.value); clearError('pwd'); }}
                disabled={busy}
                className={`${FIELD} pl-10 pr-12`}
                required
              />
              <button type="button" onClick={() => setShowPassword(value => !value)}
                aria-label={showPassword ? 'Hide password' : 'Show password'} aria-pressed={showPassword}
                className="absolute right-1 top-1/2 flex h-10 w-10 -translate-y-1/2 items-center justify-center rounded-lg text-gray-300 focus-visible:outline-amber-400">
                {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
            <p id="signup-password-hint" className="text-xs text-gray-400">
              Use exactly 8 characters with at least one uppercase letter, one lowercase letter, one number and @ or #.
            </p>
            <p id="signup-password-feedback" aria-live="polite" className="text-xs text-rose-300">
              {errors.pwd ?? (password ? passwordError : null)}
            </p>
          </div>

          <div className="space-y-1">
            <label htmlFor="signup-referrer" className="text-xs font-bold text-gray-300">Referral Code (Optional)</label>
            <input
              id="signup-referrer"
              {...fieldProps('referrer')}
              type="text"
              placeholder="e.g. BONUS777"
              value={referrer}
              onChange={e => { setReferrer(e.target.value); clearError('referrer'); }}
              disabled={busy}
              className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl px-4 py-2 text-xs text-white font-semibold focus:outline-none focus:border-amber-500"
            />
            <FieldError field="referrer" message={errors.referrer} />
          </div>

          {/* 18+ Certification Checkbox */}
          <div className="p-3 bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-2xl flex items-start gap-2.5">
            <input
              type="checkbox"
              id="ageCheckbox"
              {...fieldProps('age')}
              checked={isAgeAgreed}
              onChange={e => { setIsAgeAgreed(e.target.checked); clearError('age'); }}
              disabled={busy}
              className="mt-0.5 w-4 h-4 rounded accent-amber-500 cursor-pointer"
            />
            <label htmlFor="ageCheckbox" className="text-[11px] text-gray-300 leading-tight cursor-pointer">
              <strong className="text-amber-400">Strictly 18+:</strong> I confirm that I am at least 18, am outside restricted territories, and accept the Responsible Gaming Policy{termsUrl ? ' and the Terms of Service' : ''}.
            </label>
          </div>
          <div className="flex flex-wrap gap-3 text-xs text-amber-200">
            <Link className="underline" href="/site-policies#terms">Terms of Service</Link>
            <Link className="underline" href="/site-policies#privacy">Privacy Policy</Link>
            <Link className="underline" href="/responsible-gambling">Responsible Gaming Policy</Link>
          </div>
          <FieldError field="age" message={errors.age} />

          {errorMsg && (
            <div role="alert" className="p-3 bg-rose-500/15 border border-rose-500/30 rounded-2xl flex items-center gap-2 text-rose-300 text-xs font-semibold">
              <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
              <span>{errorMsg}</span>
            </div>
          )}

          <button
            type="submit"
            disabled={busy || (!confirmation && !isVerified)}
            className="w-full py-3 rounded-2xl font-black text-sm shadow-xl active:scale-95 transition-all flex items-center justify-center gap-2 bg-gradient-to-r from-amber-300 to-amber-300 hover:brightness-105 text-slate-950 disabled:opacity-50"
          >
            <span>{isLoading ? 'Creating account…' : isVerified ? 'Complete Registration' : 'Verify OTP & Create Account'}</span>
            <ArrowRight className="w-4 h-4 stroke-[3]" />
          </button>
        </form>

        {/* Footer switch to Login */}
        <div className="pt-4 border-t border-[var(--casino-border)] text-center text-xs text-gray-400">
          Already registered?{' '}
          <Link href={loginHref} className="font-black text-amber-400 hover:underline">
            Sign In Here
          </Link>
        </div>

      </div>
    </div>
  );
};
