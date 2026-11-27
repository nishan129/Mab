import React from 'react';
import { Link } from 'react-router-dom';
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
              <p className="text-[11px] text-gray-400">Encrypted instant payouts</p>
            </div>
          </div>

          <div className="flex items-center gap-3 p-3 rounded-xl bg-[var(--casino-raised)]/50 border border-[var(--casino-border)]">
            <Award className="w-9 h-9 text-amber-400 shrink-0" />
            <div>
              <p className="font-bold text-gray-200 text-[13px]">Provably Fair</p>
              <p className="text-[11px] text-gray-400">Certified RNG algorithms</p>
            </div>
          </div>
        </div>

        {/* Regulatory & Prohibited States Warning */}
        <div className="my-6 p-4 rounded-xl bg-amber-500/5 border border-amber-500/20 text-[11px] leading-relaxed text-amber-200/80">
          <p className="font-bold text-amber-300 mb-1 flex items-center gap-1.5">
            <ShieldAlert className="w-4 h-4 text-amber-400" />
            Regulatory Disclaimer & State Eligibility Notice
          </p>
          Online real-money gaming involves financial risk and may be habit-forming. Please play responsibly within your financial limits. Players must be 18 years of age or older. Participation is strictly prohibited from Indian jurisdictions where real-money skill gaming or wagering is restricted by state laws, including Andhra Pradesh, Telangana, Assam, Nagaland, Sikkim, and Odisha.
        </div>

        {/* Footer Links & Copyright */}
        <div className="flex flex-col sm:flex-row items-center justify-between gap-4 pt-4 text-[12px]">
          <div className="flex flex-wrap items-center justify-center gap-4 text-gray-300">
            <Link to="/responsible-gambling" className="hover:text-emerald-400 transition-colors">Responsible Gaming Policy</Link>
            <span>•</span>
            <Link to="/responsible-gambling" className="hover:text-emerald-400 transition-colors">Deposit Limits & Cool-off</Link>
            <span>•</span>
            <a href="#terms" className="hover:text-gray-100 transition-colors">Terms of Service</a>
            <span>•</span>
            <a href="#privacy" className="hover:text-gray-100 transition-colors">Privacy Policy</a>
            <span>•</span>
            <a href="#provably-fair" className="hover:text-gray-100 transition-colors">RNG Certification</a>
          </div>

          <p className="text-gray-400">
            &copy; {new Date().getFullYear()} CRICX Gaming & Sports Entertainment Ltd. All rights reserved.
          </p>
        </div>

      </div>
    </footer>
  );
};
