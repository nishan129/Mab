'use client';

import { useEffect, useState, type ReactNode } from 'react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { ShieldAlert, CheckCircle2 } from 'lucide-react';
import { AuthProvider } from '../context/AuthContext';
import { SiteFrame } from '../components/layout/SiteFrame';

function RouteEffects() {
  const pathname = usePathname();
  const router = useRouter();
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);

  useEffect(() => {
    const navigateHash = () => {
      const hash = window.location.hash.toLowerCase();
      if (!hash) return;
      let path: string | undefined;
      if (hash.includes('signin') || hash.includes('login')) path = '/login';
      else if (hash.includes('signup') || hash.includes('register')) path = '/register';
      else if (hash.includes('cricket') || hash.includes('toss')) path = '/cricket';
      else if (hash.includes('deposit')) path = '/deposit';
      else if (hash.includes('withdraw')) path = '/withdraw';
      else if (hash.includes('accountright') || hash.includes('profile') || hash.includes('email') || hash.includes('mail')) path = '/dashboard';
      else if (hash.includes('actwheel') || hash.includes('vip')) path = '/vip';
      if (path) router.replace(path);
    };
    navigateHash();
    window.addEventListener('hashchange', navigateHash);
    return () => window.removeEventListener('hashchange', navigateHash);
  }, [pathname, router]);
  return null;
}

function UserNoticeToast() {
  const [notice, setNotice] = useState<{ title?: string; message?: string } | null>(null);

  useEffect(() => {
    let timeout: ReturnType<typeof setTimeout> | undefined;
    const onNotice = (event: Event) => {
      const detail = (event as CustomEvent).detail || {};
      setNotice({ title: detail.title, message: detail.message });
      if (timeout) clearTimeout(timeout);
      timeout = setTimeout(() => setNotice(null), 7000);
    };
    window.addEventListener('user-notice', onNotice);
    return () => {
      window.removeEventListener('user-notice', onNotice);
      if (timeout) clearTimeout(timeout);
    };
  }, []);

  if (!notice) return null;
  return <div role="status" className="fixed right-4 top-20 z-[120] w-[min(92vw,380px)] rounded-2xl border border-emerald-300/25 bg-[var(--casino-raised)] p-4 shadow-2xl shadow-black/40">
    <div className="flex items-start gap-3"><CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-300" /><div><p className="text-sm font-extrabold text-white">{notice.title || 'Account update'}</p><p className="mt-1 text-xs leading-relaxed text-slate-300">{notice.message}</p></div></div>
  </div>;
}

// Responsible Gaming Age & Jurisdiction Gate (18+ Verification)
function AgeGateBanner() {
  const [agreed, setAgreed] = useState<boolean | null>(null);
  useEffect(() => {
    try { setAgreed(localStorage.getItem('7e_age_verified') === 'true'); }
    catch { setAgreed(false); }
  }, []);

  if (agreed !== false) return null;

  const handleAgree = () => {
    try { localStorage.setItem('7e_age_verified', 'true'); } catch { /* Keep the current session usable. */ }
    setAgreed(true);
  };

  return (
    <div className="fixed bottom-20 md:bottom-5 left-3 right-3 md:left-auto md:right-5 md:max-w-md z-50 bg-[var(--casino-raised)]/98 border border-amber-500/40 rounded-2xl p-4 shadow-2xl backdrop-blur-xl animate-in slide-in-from-bottom-5">
      <div className="flex items-start gap-3">
        <div className="w-9 h-9 rounded-xl bg-[#D9AC52]/15 text-[#D9AC52] flex items-center justify-center shrink-0 border border-amber-500/30">
          <ShieldAlert className="w-5 h-5" />
        </div>
        <div className="space-y-1 text-xs min-w-0">
          <h4 className="font-black text-white flex items-center gap-1.5 text-xs sm:text-sm">
            <span>Strictly 18+ & Fair Play Certification</span>
          </h4>
          <p className="text-gray-300 text-[11px] leading-relaxed">
            By entering CRICX Arena, you certify that you are at least 18 years of age and not accessing from restricted territories (Andhra Pradesh, Telangana, Assam, Nagaland, Sikkim, Odisha).
          </p>
          <div className="pt-2 flex items-center gap-2">
            <button
              onClick={handleAgree}
              className="px-3.5 py-1.5 bg-gradient-to-r from-[#D9AC52] to-[#bf913a] text-black font-black rounded-xl hover:opacity-95 transition-all text-xs flex items-center gap-1 shadow-md shadow-[#D9AC52]/25 active:scale-95"
            >
              <CheckCircle2 className="w-3.5 h-3.5" />
              <span>I Am 18+ & Agree</span>
            </button>
            <Link
              href="/responsible-gambling"
              className="text-gray-400 hover:text-white text-[11px] font-semibold underline px-2"
            >
              Policy Details
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}

export function Providers({ children }: { children: ReactNode }) {
  return <AuthProvider>
    <RouteEffects />
    <UserNoticeToast />
    <SiteFrame ageGate={<AgeGateBanner />}>{children}</SiteFrame>
  </AuthProvider>;
}
