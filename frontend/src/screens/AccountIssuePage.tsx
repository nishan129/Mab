'use client';

import React from 'react';
import Link from 'next/link';
import { AlertOctagon, ShieldAlert, Mail, ArrowLeft, LogOut } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export const AccountIssuePage: React.FC = () => {
  const { logout } = useAuth();

  return (
    <div className="min-h-screen bg-[var(--casino-bg)] flex flex-col items-center justify-center p-4">
      <div className="w-full max-w-md bg-[var(--casino-raised)] border border-rose-500/40 rounded-3xl p-6 sm:p-8 shadow-2xl text-center space-y-6 animate-in zoom-in-95">
        
        <div className="w-16 h-16 rounded-full bg-rose-500/20 text-rose-500 mx-auto flex items-center justify-center border border-rose-500/30">
          <AlertOctagon className="w-8 h-8" />
        </div>

        <div className="space-y-2">
          <h1 className="text-2xl font-black text-white">Account Restricted</h1>
          <p className="text-xs text-gray-300 leading-relaxed">
            Your player account is currently placed on hold. This may be due to voluntary self-exclusion, state regulatory restrictions, or identity verification requirements.
          </p>
        </div>

        <div className="p-4 rounded-2xl bg-[var(--casino-surface)] border border-[var(--casino-border)] text-xs text-left space-y-2">
          <p className="font-bold text-gray-200 flex items-center gap-1.5">
            <ShieldAlert className="w-4 h-4 text-amber-400" />
            Support Assistance:
          </p>
          <p className="text-gray-400 text-[11px] leading-relaxed">
            If you believe this restriction was placed in error or want to ask about remaining funds, contact account support. Include your registered mobile number. Do not send your password or OTP.
          </p>
          <div className="pt-1 text-amber-400 font-mono text-[11px] flex items-center gap-1">
            <Mail className="w-3.5 h-3.5" />
            <a href="mailto:compliance@7e.game.plus?subject=Account%20restriction%20and%20funds" className="underline">compliance@7e.game.plus</a>
          </div>
        </div>

        <div className="flex items-center gap-3 pt-2">
          <Link
            href="/"
            className="flex-1 py-2.5 rounded-xl bg-[var(--casino-raised)] hover:bg-[var(--casino-raised)] text-gray-300 text-xs font-bold transition-colors flex items-center justify-center gap-1.5"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>Lobby Home</span>
          </Link>

          <button
            onClick={() => logout()}
            className="flex-1 py-2.5 rounded-xl bg-rose-600/20 hover:bg-rose-600/30 text-rose-300 border border-rose-600/30 text-xs font-bold transition-colors flex items-center justify-center gap-1.5"
          >
            <LogOut className="w-4 h-4" />
            <span>Sign Out</span>
          </button>
        </div>

      </div>
    </div>
  );
};
