'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useAuth } from '../context/AuthContext';
import { authService } from '../services/authService';
import { TurnstileWidget } from '../components/auth/TurnstileWidget';
import {
  Phone,
  Lock,
  Sparkles,
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Eye,
  EyeOff,
  Loader2,
  Activity,
  CalendarDays,
  Smartphone,
} from 'lucide-react';

function loginDestination() {
  const from = new URLSearchParams(window.location.search).get('from');
  if (!from?.startsWith('/') || from.startsWith('//') || from.includes('\\')) return '/';
  const target = new URL(from, window.location.origin);
  return target.origin === window.location.origin ? target.pathname + target.search + target.hash : '/';
}

const AUTH_BUTTON = 'inline-flex items-center justify-center gap-2 font-bold text-white bg-amber-500 rounded-xl transition-colors disabled:opacity-50';

const INPUT =
  'w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl ' +
  'py-3.5 text-sm text-white font-semibold placeholder:text-gray-500 ' +
  'transition-colors focus:outline-none focus:border-amber-400 focus:ring-2 focus:ring-amber-400/20';

export const LoginPage: React.FC = () => {
  const { login } = useAuth();
  const router = useRouter();
  const [registered, setRegistered] = useState(false);
  const [activeTab, setActiveTab] = useState<'PWD' | 'GUEST'>('PWD');
  const [phone, setPhone] = useState('');
  useEffect(() => {
    try {
      const registeredPhone = sessionStorage.getItem('cricx.registration.phone');
      if (registeredPhone === null) return;
      sessionStorage.removeItem('cricx.registration.phone');
      setRegistered(true);
      setPhone(registeredPhone.startsWith('91') && registeredPhone.length === 12 ? registeredPhone.slice(2) : registeredPhone);
    } catch { /* The login form remains available when storage is disabled. */ }
  }, []);
  const [password, setPassword] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [turnstileToken, setTurnstileToken] = useState<string | null>(null);
  const [turnstileResetKey, setTurnstileResetKey] = useState(0);
  const turnstileRequired = process.env.NODE_ENV === 'production';
  // UI-only: toggles password visibility, no effect on auth logic
  const [showPassword, setShowPassword] = useState(false);

  const handlePasswordLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!phone.trim() || !password) {
      setErrorMsg('Enter your mobile number and password.');
      return;
    }
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const res = await authService.phoneLogin({ phone: phone.trim(), pwd: password, isLogin: true,
        turnstileToken: turnstileToken || undefined });
      login(res.acv, {
        userId: res.userId,
        mobile: res.mobile,
        nickName: res.nickName,
        head: res.head,
        status: 'ACTIVE',
        role: res.role,
        createTime: Date.now(),
        info: res.info
      });
      router.replace(loginDestination());
    } catch (e: any) {
      setErrorMsg(e.message || 'Sign in failed. Check your details or register first.');
    } finally {
      setIsLoading(false);
      setTurnstileToken(null);
      setTurnstileResetKey((value) => value + 1);
    }
  };

  const handleGuestLogin = async () => {
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const res = await authService.phoneLogin({ loginType: 'guest', isLogin: true,
        turnstileToken: turnstileToken || undefined });
      login(res.acv, {
        userId: res.userId,
        mobile: res.mobile,
        nickName: res.nickName,
        head: res.head,
        status: 'ACTIVE',
        role: 'PLAYER',
        createTime: Date.now(),
        info: res.info
      });
      router.replace(loginDestination());
    } catch (e: any) {
      setErrorMsg(e.message || 'Guest login failed.');
    } finally {
      setIsLoading(false);
      setTurnstileToken(null);
      setTurnstileResetKey((value) => value + 1);
    }
  };

  return (
    <main className="relative min-h-screen overflow-hidden bg-[var(--casino-bg)] text-white">
      {/* One entrance moment for the card; respects reduced motion */}
      <style>{`
        @keyframes cricx-card-in {
          from { opacity: 0; transform: translateY(14px) scale(.985); }
          to   { opacity: 1; transform: none; }
        }
        .cricx-card-in { animation: cricx-card-in .55s cubic-bezier(.2,.8,.2,1) both; }
        @media (prefers-reduced-motion: reduce) {
          .cricx-card-in { animation: none; }
        }
      `}</style>

      {/* Ambient gold light */}
      <div aria-hidden className="pointer-events-none absolute -top-40 -left-32 h-[28rem] w-[28rem] rounded-full bg-amber-400/10 blur-3xl" />
      <div aria-hidden className="pointer-events-none absolute -bottom-48 -right-24 h-[30rem] w-[30rem] rounded-full bg-amber-500/10 blur-3xl" />

      <div className="relative mx-auto grid min-h-screen w-full max-w-6xl items-center gap-12 px-4 py-8 sm:px-8 lg:grid-cols-2 lg:px-12">
        {/* Brand panel (desktop only) */}
        <aside className="relative hidden lg:block">
          {/* Cricket-ball seam */}
          <svg
            aria-hidden
            viewBox="0 0 400 400"
            className="pointer-events-none absolute -left-24 top-1/2 h-[26rem] w-[26rem] -translate-y-1/2 text-amber-300/15"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
          >
            <circle cx="200" cy="200" r="190" />
            <path d="M70 60 C 150 140, 150 260, 70 340" strokeDasharray="6 9" />
            <path d="M330 60 C 250 140, 250 260, 330 340" strokeDasharray="6 9" />
          </svg>

          <div className="relative space-y-8">
            <div className="flex items-center gap-3">
              <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-tr from-amber-300 via-amber-500 to-amber-300 text-xl font-black text-slate-950 shadow-lg">
                CX
              </div>
              <span className="text-xl font-black tracking-wide">CRICX</span>
            </div>

            <div className="space-y-3">
              <h1 className="max-w-md text-4xl font-black leading-tight tracking-tight xl:text-5xl">
                Every match, live in one lobby.
              </h1>
              <p className="max-w-sm text-sm leading-relaxed text-gray-400">
                Follow fixtures and watch match odds move as the game unfolds.
              </p>
            </div>

            <ul className="space-y-4 text-sm">
              {[
                { icon: Activity, text: 'Live match odds, bookmaker and sessions' },
                { icon: CalendarDays, text: 'Upcoming fixtures at a glance' },
                { icon: Smartphone, text: 'Sign in with just your mobile number' },
              ].map(({ icon: Icon, text }) => (
                <li key={text} className="flex items-center gap-3 text-gray-300">
                  <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-amber-400/30 bg-amber-400/10 text-amber-300">
                    <Icon className="h-4 w-4" />
                  </span>
                  <span className="font-semibold">{text}</span>
                </li>
              ))}
            </ul>
          </div>
        </aside>

        {/* Form card */}
        <section className="cricx-card-in mx-auto w-full max-w-md">
          <div className="rounded-3xl border border-[var(--casino-border)] bg-[var(--casino-raised)] p-6 shadow-2xl shadow-black/40 sm:p-8">
            <div className="space-y-6">
              <div className="space-y-1 text-center lg:text-left">
                <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-tr from-amber-300 via-amber-500 to-amber-300 text-xl font-black text-slate-950 shadow-lg lg:hidden">
                  CX
                </div>
                <h2 className="text-2xl font-black tracking-wide sm:text-3xl">Welcome to CRICX</h2>
                <p className="text-sm text-gray-400">Your mobile number is your login ID.</p>
              </div>

              {registered && (
                <div
                  role="status"
                  className="flex items-start gap-2 rounded-2xl border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs font-semibold text-emerald-200"
                >
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
                  <span>Account created. Sign in with the mobile number and password you just registered.</span>
                </div>
              )}

              {/* Mode switch: both buttons stay gold; the active one is marked by a dark ring and dot */}
              <div
                role="tablist"
                aria-label="Login method"
                className="grid grid-cols-2 gap-1.5 rounded-2xl border border-[var(--casino-border)] bg-[var(--casino-surface)] p-1.5"
              >
                {([
                  { id: 'PWD', label: 'Sign in' },
                  { id: 'GUEST', label: 'Guest demo' },
                ] as const).map(({ id, label }) => {
                  const selected = activeTab === id;
                  return (
                    <button
                      key={id}
                      type="button"
                      role="tab"
                      aria-selected={selected}
                      onClick={() => { setActiveTab(id); setErrorMsg(null); }}
                      className={`${AUTH_BUTTON} rounded-xl py-2.5 text-xs sm:text-sm ${
                        selected ? 'cx-primary' : 'bg-transparent text-gray-400'
                      }`}
                    >
                      <span
                        aria-hidden
                        className={`h-1.5 w-1.5 rounded-full bg-white transition-opacity ${
                          selected ? 'opacity-100' : 'opacity-0'
                        }`}
                      />
                      {label}
                    </button>
                  );
                })}
              </div>

              {errorMsg && (
                <div
                  role="alert"
                  className="flex items-start gap-2 rounded-2xl border border-rose-500/30 bg-rose-500/15 p-3 text-xs font-semibold text-rose-300"
                >
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
                  <span>{errorMsg}</span>
                </div>
              )}

              <TurnstileWidget onToken={setTurnstileToken} resetKey={turnstileResetKey} />

              {activeTab === 'PWD' ? (
                <form onSubmit={handlePasswordLogin} className="space-y-5">
                  <div className="space-y-1.5">
                    <label htmlFor="login-phone" className="text-xs font-bold text-gray-300">
                      Mobile number
                    </label>
                    <div className="relative">
                      <div className="pointer-events-none absolute left-3.5 top-1/2 flex -translate-y-1/2 items-center gap-1.5 border-r border-[var(--casino-border)] pr-3 text-xs font-bold text-gray-400">
                        <Phone className="h-3.5 w-3.5" />
                        <span>+91</span>
                      </div>
                      <input
                        id="login-phone"
                        type="tel"
                        inputMode="numeric"
                        autoComplete="username"
                        placeholder="9876543210"
                        value={phone}
                        onChange={(e) => {
                          const digits = e.target.value.replace(/\D/g, '');
                          setPhone(digits.startsWith('91') && digits.length === 12 ? digits.slice(2) : digits.slice(0, 10));
                        }}
                        className={`${INPUT} pl-[5.25rem] pr-4`}
                        required
                      />
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <label htmlFor="login-password" className="text-xs font-bold text-gray-300">
                      Password
                    </label>
                    <div className="relative">
                      <Lock className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-400" />
                      <input
                        id="login-password"
                        type={showPassword ? 'text' : 'password'}
                        autoComplete="current-password"
                        placeholder="Enter your password"
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        className={`${INPUT} pl-10 pr-14`}
                        required
                      />
                      <button
                        type="button"
                        onClick={() => setShowPassword((v) => !v)}
                        aria-label={showPassword ? 'Hide password' : 'Show password'}
                        aria-pressed={showPassword}
                        className={`${AUTH_BUTTON} absolute right-1 top-1/2 h-11 w-11 bg-transparent -translate-y-1/2 rounded-lg hover:-translate-y-1/2 active:-translate-y-1/2`}
                      >
                        {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                      </button>
                    </div>
                  </div>

                  <button
                    type="submit"
                    disabled={isLoading || (turnstileRequired && !turnstileToken)}
                    className={`${AUTH_BUTTON} cx-primary w-full rounded-2xl py-3.5 text-sm`}
                  >
                    {isLoading ? (
                      <>
                        <Loader2 className="h-4 w-4 animate-spin" />
                        <span>Signing in…</span>
                      </>
                    ) : (
                      <>
                        <span>Sign in</span>
                        <ArrowRight className="h-4 w-4 stroke-[3]" />
                      </>
                    )}
                  </button>
                </form>
              ) : (
                <div className="space-y-5 py-2 text-center">
                  <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full border border-amber-500/30 bg-amber-500/15 text-amber-300">
                    <Sparkles className="h-6 w-6" />
                  </div>
                  <div className="space-y-1">
                    <h3 className="text-base font-bold">Guest demo</h3>
                    <p className="mx-auto max-w-xs text-xs leading-relaxed text-gray-400">
                      Explore the lobby and fixtures without creating a player account.
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={handleGuestLogin}
                    disabled={isLoading || (turnstileRequired && !turnstileToken)}
                    className={`${AUTH_BUTTON} cx-primary w-full rounded-2xl py-3.5 text-sm`}
                  >
                    {isLoading ? (
                      <>
                        <Loader2 className="h-4 w-4 animate-spin" />
                        <span>Starting demo…</span>
                      </>
                    ) : (
                      <span>Continue as guest</span>
                    )}
                  </button>
                </div>
              )}

              <div className="border-t border-[var(--casino-border)] pt-5 text-center text-xs text-gray-400">
                New here?{' '}
                <Link
                  href="/register"
                  className="font-black text-amber-300 underline-offset-4 hover:underline focus:outline-none focus-visible:underline"
                >
                  Create an account
                </Link>
              </div>
            </div>
          </div>
        </section>
      </div>
    </main>
  );
};
