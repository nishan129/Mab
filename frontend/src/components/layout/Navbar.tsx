import React, { useState } from 'react';
import Link from 'next/link';
import { ActiveLink } from './ActiveLink';
import { useRouter } from 'next/navigation';
import { useAuth } from '../../context/AuthContext';
import { 
  Wallet as WalletIcon, 
  PlusCircle, 
  Crown, 
  User as UserIcon, 
  LogOut, 
  History, 
  ShieldCheck, 
  Sliders, 
  Menu, 
  X,
  Coins,
  ChevronRight,
  Trophy,
  Gamepad2
} from 'lucide-react';

export const Navbar: React.FC = () => {
  const { user, wallet, isAuthenticated, isAdmin, logout } = useAuth();
  const [dropdownOpen, setDropdownOpen] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const router = useRouter();

  const handleLogout = async () => {
    await logout();
    setMobileMenuOpen(false);
    router.push('/login');
  };

  return (
    <header className="sticky top-0 z-50 bg-[var(--casino-surface)]/95 backdrop-blur-xl border-b border-[var(--casino-border)] shadow-2xl">
      <div className="max-w-7xl mx-auto px-3 sm:px-6 lg:px-8">
        <div className="flex items-center justify-between h-14 sm:h-16">
          
          {/* Logo & Brand */}
          <div className="flex items-center gap-3 sm:gap-6 min-w-0 flex-1">
            <Link href="/" className="flex items-center gap-2 group shrink-0 min-w-0">
              <div className="w-8 h-8 sm:w-9 sm:h-9 rounded-xl bg-gradient-to-tr from-[#D9AC52] via-[#D9AC52] to-[#bf913a] flex items-center justify-center font-black text-sm text-black shadow-lg shadow-[#D9AC52]/25 group-hover:scale-105 transition-transform">
                CX
              </div>
              <div className="flex flex-col min-w-0">
                <div className="flex items-center gap-1.5">
                  <span className="font-black text-base sm:text-lg text-white tracking-wider flex items-center">
                    CRIC<span className="text-[#D9AC52]">X</span>
                  </span>
                  <span className="text-[8px] sm:text-[9px] bg-[#bf913a]/15 text-[#bf913a] font-black px-1.5 py-0.2 rounded border border-[#bf913a]/30 uppercase tracking-wider">
                    ARENA
                  </span>
                </div>
                <span className="hidden min-[420px]:block text-[9px] sm:text-[10px] text-gray-400 -mt-0.5 tracking-tight font-medium">
                  Cricket & Gaming
                </span>
              </div>
            </Link>

            {/* Desktop Navigation */}
            <nav className="hidden md:flex items-center gap-1 text-xs font-black">
              <ActiveLink href="/cricket" className="px-3 py-1.5 rounded-xl text-[#D9AC52] hover:bg-[#D9AC52]/10 transition-colors flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-rose-500 animate-pulse" />
                <span>Cricket Arena</span>
              </ActiveLink>
              <ActiveLink href="/games" className="px-3 py-1.5 rounded-xl text-gray-300 hover:text-white hover:bg-[var(--casino-raised)] transition-colors">
                Casino & Slots
              </ActiveLink>
              <ActiveLink href="/vip" className="px-3 py-1.5 rounded-xl text-amber-400 hover:text-amber-300 hover:bg-amber-500/10 transition-colors flex items-center gap-1">
                <Crown className="w-3.5 h-3.5 text-amber-400" />
                <span>VIP Club</span>
              </ActiveLink>
              <ActiveLink href="/responsible-gambling" className="px-3 py-1.5 rounded-xl text-gray-300 hover:text-white hover:bg-[var(--casino-raised)] transition-colors flex items-center gap-1">
                <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
                <span>Play Safe (18+)</span>
              </ActiveLink>
            </nav>
          </div>

          {/* Right Section: Auth / Balances */}
          <div className="flex items-center gap-1.5 sm:gap-2.5 shrink-0">
            {isAuthenticated ? (
              <>
                {/* Liquid Balance Pill */}
                <div className="flex items-center bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-full p-0.5 sm:p-1 pl-2.5 sm:pl-3 shadow-inner">
                  <div className="flex flex-col items-start mr-1.5 sm:mr-2">
                    <span className="text-[8px] sm:text-[9px] uppercase font-extrabold text-gray-400 flex items-center gap-0.5">
                      <WalletIcon className="w-2.5 h-2.5 text-emerald-400" />
                      Bal
                    </span>
                    <span className="text-xs sm:text-sm font-black text-emerald-400">
                      ₹{(wallet?.balance ?? 0).toLocaleString('en-IN', { maximumFractionDigits: 1 })}
                    </span>
                  </div>

                  <Link
                    href="/deposit"
                    className="flex items-center gap-1 bg-gradient-to-r from-[#D9AC52] to-[#bf913a] hover:opacity-90 text-black font-black text-[11px] sm:text-xs px-2.5 sm:px-3 py-1 rounded-full shadow-md shadow-[#D9AC52]/25 transition-all transform active:scale-95"
                  >
                    <PlusCircle className="w-3 h-3 stroke-[2.5]" />
                    <span className="hidden min-[380px]:inline">Deposit</span>
                  </Link>
                </div>

                {/* VIP Rank Pill (tablet+) */}
                <Link
                  href="/vip"
                  className="hidden sm:flex items-center gap-1 bg-amber-500/15 border border-amber-500/30 text-amber-300 px-2 py-1 rounded-full text-xs font-bold"
                >
                  <Crown className="w-3 h-3 text-amber-400 fill-amber-400/20" />
                  <span>VIP {wallet?.vip?.vipLevel ?? 0}</span>
                </Link>

                {/* Profile Avatar Dropdown */}
                <div className="relative">
                  <button
                    onClick={() => setDropdownOpen(!dropdownOpen)}
                    className="flex items-center gap-1 p-0.5 rounded-full bg-[var(--casino-raised)] border border-[var(--casino-border)] hover:border-[#D9AC52]/40 transition-colors"
                  >
                    <div className="w-7 h-7 sm:w-8 sm:h-8 rounded-full bg-gradient-to-tr from-amber-600 to-amber-600 flex items-center justify-center text-xs font-black text-white overflow-hidden shadow">
                      {user?.nickName ? user.nickName.charAt(0).toUpperCase() : <UserIcon className="w-3.5 h-3.5" />}
                    </div>
                  </button>

                  {dropdownOpen && (
                    <div 
                      className="absolute right-0 mt-2 w-56 rounded-2xl bg-[var(--casino-raised)] border border-[var(--casino-border)] shadow-2xl py-2 z-50 text-xs font-medium animate-in fade-in slide-in-from-top-2 duration-150"
                      onClick={() => setDropdownOpen(false)}
                    >
                      <div className="px-4 py-2 border-b border-[var(--casino-border)]">
                        <p className="text-[10px] text-gray-400">Signed in as</p>
                        <p className="font-bold text-white truncate">{user?.nickName || user?.mobile || 'Player'}</p>
                        <p className="text-[10px] text-emerald-400 font-semibold mt-0.5">
                          Cash: ₹{wallet?.cash?.toFixed(2)} | Bonus: ₹{wallet?.bonus?.toFixed(2)}
                        </p>
                      </div>

                      <Link href="/dashboard" className="flex items-center gap-2.5 px-4 py-2 text-gray-200 hover:bg-[var(--casino-raised)]">
                        <UserIcon className="w-3.5 h-3.5 text-amber-400" />
                        <span>My Profile & Vault</span>
                      </Link>

                      <Link href="/cricket" className="flex items-center gap-2.5 px-4 py-2 text-gray-200 hover:bg-[var(--casino-raised)]">
                        <Trophy className="w-3.5 h-3.5 text-amber-400" />
                        <span>Cricket Arena</span>
                      </Link>

                      <Link href="/deposit" className="flex items-center gap-2.5 px-4 py-2 text-gray-200 hover:bg-[var(--casino-raised)]">
                        <PlusCircle className="w-3.5 h-3.5 text-emerald-400" />
                        <span>Deposit Funds</span>
                      </Link>

                      <Link href="/withdraw" className="flex items-center gap-2.5 px-4 py-2 text-gray-200 hover:bg-[var(--casino-raised)]">
                        <WalletIcon className="w-3.5 h-3.5 text-amber-400" />
                        <span>Withdraw Funds</span>
                      </Link>

                      <Link href="/history" className="flex items-center gap-2.5 px-4 py-2 text-gray-200 hover:bg-[var(--casino-raised)]">
                        <History className="w-3.5 h-3.5 text-amber-400" />
                        <span>Bets & Order History</span>
                      </Link>

                      <Link href="/responsible-gambling" className="flex items-center gap-2.5 px-4 py-2 text-gray-200 hover:bg-[var(--casino-raised)]">
                        <ShieldCheck className="w-3.5 h-3.5 text-amber-400" />
                        <span>Responsible Limits (18+)</span>
                      </Link>

                      {isAdmin && (
                        <Link href="/admin" className="flex items-center gap-2.5 px-4 py-2 text-amber-400 hover:bg-[var(--casino-raised)] font-bold border-t border-[var(--casino-border)]">
                          <Sliders className="w-3.5 h-3.5 text-amber-400" />
                          <span>Admin Backoffice</span>
                        </Link>
                      )}

                      <div className="border-t border-[var(--casino-border)] mt-1 pt-1">
                        <button
                          onClick={handleLogout}
                          className="w-full text-left flex items-center gap-2.5 px-4 py-2 text-rose-400 hover:bg-rose-500/10 transition-colors font-bold"
                        >
                          <LogOut className="w-3.5 h-3.5" />
                          <span>Log Out</span>
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              </>
            ) : (
              <div className="flex items-center gap-1 sm:gap-2">
                <Link
                  href="/login"
                  className="px-2.5 sm:px-3 py-2 rounded-xl text-[11px] sm:text-xs font-bold text-gray-200 hover:text-white bg-[var(--casino-raised)] hover:bg-[var(--casino-raised)] border border-[var(--casino-border)] transition-colors"
                >
                  Log In
                </Link>
                <Link
                  href="/register"
                  className="px-2.5 sm:px-4 py-2 rounded-xl text-[11px] sm:text-xs font-black text-black bg-gradient-to-r from-[#D9AC52] to-[#bf913a] hover:opacity-95 shadow-md shadow-[#D9AC52]/20 active:scale-95 transition-all"
                >
                  Register
                </Link>
              </div>
            )}

            {/* Mobile Menu Hamburger Button */}
            <button
              onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
              className="md:hidden w-9 h-9 rounded-xl bg-[var(--casino-raised)] border border-[var(--casino-border)] flex items-center justify-center text-gray-200 hover:text-white transition-colors shrink-0"
              aria-label="Toggle navigation menu"
            >
              {mobileMenuOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
            </button>
          </div>
        </div>
      </div>

      {/* Mobile Drawer */}
      {mobileMenuOpen && (
        <div className="md:hidden bg-[var(--casino-surface)] border-b border-[var(--casino-border)] px-4 pt-3 pb-5 space-y-2 animate-in slide-in-from-top-3 duration-200">
          {!isAuthenticated && <div className="grid grid-cols-2 gap-2 pb-2">
            <Link href="/login" onClick={() => setMobileMenuOpen(false)} className="rounded-xl border border-[var(--casino-border)] bg-[var(--casino-raised)] px-3 py-2.5 text-center text-sm font-bold text-white">Log in</Link>
            <Link href="/register" onClick={() => setMobileMenuOpen(false)} className="rounded-xl bg-gradient-to-r from-amber-300 to-amber-300 px-3 py-2.5 text-center text-sm font-black text-slate-950">Create account</Link>
          </div>}
          <Link
            href="/cricket"
            onClick={() => setMobileMenuOpen(false)}
            className="flex items-center justify-between p-3 rounded-2xl bg-gradient-to-r from-[#112038] to-[#141b2c] border border-amber-500/40 text-[#D9AC52]"
          >
            <div className="flex items-center gap-2.5">
              <span className="w-2 h-2 rounded-full bg-rose-500 animate-pulse" />
              <span className="font-black text-sm text-white">Cricket Arena</span>
            </div>
            <span className="text-[10px] bg-rose-500/20 text-rose-400 font-extrabold px-2 py-0.5 rounded-full border border-rose-500/30">
              LIVE ODDS
            </span>
          </Link>

          <div className="grid grid-cols-2 gap-2 pt-1">
            <Link
              href="/games"
              onClick={() => setMobileMenuOpen(false)}
              className="flex items-center gap-2 p-2.5 rounded-xl bg-[var(--casino-raised)] border border-[var(--casino-border)] text-xs font-bold text-gray-200"
            >
              <Gamepad2 className="w-4 h-4 text-amber-400" />
              <span>Casino & Slots</span>
            </Link>

            <Link
              href="/vip"
              onClick={() => setMobileMenuOpen(false)}
              className="flex items-center gap-2 p-2.5 rounded-xl bg-[var(--casino-raised)] border border-[var(--casino-border)] text-xs font-bold text-amber-400"
            >
              <Crown className="w-4 h-4" />
              <span>VIP Club</span>
            </Link>
          </div>

          <div className="pt-2 border-t border-[var(--casino-border)] space-y-1 text-xs font-semibold">
            <Link
              href="/history"
              onClick={() => setMobileMenuOpen(false)}
              className="flex items-center justify-between px-3 py-2 rounded-xl text-gray-300 hover:bg-[var(--casino-raised)]"
            >
              <div className="flex items-center gap-2">
                <History className="w-3.5 h-3.5 text-amber-400" />
                <span>My Bets & Predictions</span>
              </div>
              <ChevronRight className="w-3.5 h-3.5 text-gray-500" />
            </Link>

            <Link
              href="/responsible-gambling"
              onClick={() => setMobileMenuOpen(false)}
              className="flex items-center justify-between px-3 py-2 rounded-xl text-gray-300 hover:bg-[var(--casino-raised)]"
            >
              <div className="flex items-center gap-2">
                <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
                <span>Responsible Gaming (18+)</span>
              </div>
              <ChevronRight className="w-3.5 h-3.5 text-gray-500" />
            </Link>

            {isAdmin && (
              <Link
                href="/admin"
                onClick={() => setMobileMenuOpen(false)}
                className="flex items-center justify-between px-3 py-2 rounded-xl text-amber-400 hover:bg-[var(--casino-raised)] font-bold"
              >
                <div className="flex items-center gap-2">
                  <Sliders className="w-3.5 h-3.5" />
                  <span>Admin Backoffice</span>
                </div>
                <ChevronRight className="w-3.5 h-3.5 text-gray-500" />
              </Link>
            )}

            {isAuthenticated && (
              <button
                onClick={handleLogout}
                className="w-full text-left flex items-center gap-2 px-3 py-2 text-rose-400 hover:bg-rose-500/10 rounded-xl transition-colors font-bold mt-1"
              >
                <LogOut className="w-3.5 h-3.5" />
                <span>Log Out</span>
              </button>
            )}
          </div>
        </div>
      )}
    </header>
  );
};
