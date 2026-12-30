import React from 'react';
import Link from 'next/link';
import { ShieldAlert, Lock, CheckCircle2, Award } from 'lucide-react';

export const Footer: React.FC = () => {
  return (
    <footer className="bg-[var(--casino-surface)] border-t border-[var(--casino-border)] text-gray-400 text-xs mt-auto pt-10 pb-20 md:pb-10">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        
        {/* Compliance & Responsible Gaming Badges */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 pb-8 border-b border-[var(--casino-border)]">
          <div className="flex items-center gap-3 p-3 rounded-xl bg-[var(--casino-raised)]/50 border border-[var(--casino-border)]">
            <div className="w-10 h-10 rounded-full bg-rose-500/20 text-rose-400 font-black text-sm flex items-center justify-center shrink-0 border border-rose-500/30">
              18+
            </div>
            <div>
              <p className="font-bold text-gray-200 text-[13px]">Strictly 18+</p>
              <p className="text-[11px] text-gray-400">Underage play strictly prohibited</p>
            </div>
          </div>

          <div className="flex items-center gap-3 p-3 rounded-xl bg-[var(--casino-raised)]/50 border border-[var(--casino-border)]">
            <ShieldAlert className="w-9 h-9 text-amber-400 shrink-0" />
            <div>
              <p className="font-bold text-gray-200 text-[13px]">Play Responsibly</p>
              <p className="text-[11px] text-gray-400">Set limits & self-exclusion</p>
            </div>
          </div>

          <div className="flex items-center gap-3 p-3 rounded-xl bg-[var(--casino-raised)]/50 border border-[var(--casino-border)]">
            <Lock className="w-9 h-9 text-emerald-400 shrink-0" />
            <div>
              <p className="font-bold text-gray-200 text-[13px]">256-Bit SSL</p>
              <p className="text-[11px] text-gray-400">Payout requests are reviewed</p>
            </div>
          </div>

          <div className="flex items-center gap-3 p-3 rounded-xl bg-[var(--casino-raised)]/50 border border-[var(--casino-border)]">
            <Award className="w-9 h-9 text-amber-400 shrink-0" />
            <div>
              <p className="font-bold text-gray-200 text-[13px]">Provably Fair</p>
              <p className="text-[11px] text-gray-400">Round verification where available</p>
            </div>
          </div>
        </div>

        {/* Footer Links & Copyright */}
        <div className="flex flex-col sm:flex-row items-center justify-between gap-4 pt-4 text-[12px]">
          <div className="flex flex-wrap items-center justify-center gap-4 text-gray-300">
            <Link href="/responsible-gambling" className="hover:text-emerald-400 transition-colors">Responsible Gaming Policy</Link>
            <span>•</span>
            <Link href="/responsible-gambling" className="hover:text-emerald-400 transition-colors">Deposit Limits & Cool-off</Link>
            <span>•</span>
            <Link href="/site-policies#terms" className="hover:text-gray-100 transition-colors">Terms of Service</Link>
            <span>•</span>
            <Link href="/site-policies#privacy" className="hover:text-gray-100 transition-colors">Privacy Policy</Link>
            <span>•</span>
            <Link href="/site-policies#game-fairness" className="hover:text-gray-100 transition-colors">Game fairness</Link>
          </div>

          <p className="text-gray-400">
            &copy; {new Date().getFullYear()} CRICX Gaming & Sports Entertainment Ltd. All rights reserved.
          </p>
        </div>

      </div>
    </footer>
  );
};
