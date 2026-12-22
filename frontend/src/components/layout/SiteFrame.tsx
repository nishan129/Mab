'use client';

import { useEffect, useRef, useState, type ReactNode } from 'react';
import Link from 'next/link';
import { ActiveLink } from './ActiveLink';
import { usePathname, useRouter } from 'next/navigation';
import {
  CirclePlus, Crown, Gamepad2, History, House, LogOut, Menu, Plus, ShieldCheck,
  SlidersHorizontal, Trophy, UserRound, Wallet, X,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { Navbar } from './Navbar';
import { BottomNav } from './BottomNav';
import { Footer } from './Footer';
import './site.css';

const year = new Date().getFullYear();
const navigation = [
  { to: '/', label: 'Home', icon: House },
  { to: '/games', label: 'Games', icon: Gamepad2 },
  { to: '/cricket', label: 'Cricket Arena', icon: Trophy },
  { to: '/vip', label: 'VIP Club', icon: Crown },
  { to: '/responsible-gambling', label: 'Play Safe', icon: ShieldCheck },
];
const account = [
  { to: '/dashboard', label: 'My account', icon: UserRound },
  { to: '/deposit', label: 'Deposit', icon: CirclePlus },
  { to: '/withdraw', label: 'Withdraw', icon: Wallet },
  { to: '/history', label: 'Bets & order history', icon: History },
];

export function Brand() {
  return <Link href="/" className="cx-brand" aria-label="CricX home">
    CRIC<svg viewBox="0 0 42 36" aria-hidden="true">
      <path fill="#ab83ff" d="M6 4h12l5 9-6 6zM22 24l7-7 8 15H25z"/>
      <path fill="#8450ff" d="M0 35 30 1h12L12 35z"/>
    </svg>
  </Link>;
}

function Navigation() {
  const { isAuthenticated, isAdmin, wallet, user, logout } = useAuth();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const menu = useRef<HTMLDivElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const closeOutside = (e: PointerEvent) => {
      if (!menu.current?.contains(e.target as Node)) setOpen(false);
    };
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { setOpen(false); toggle.current?.focus(); }
    };
    document.addEventListener('pointerdown', closeOutside);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('pointerdown', closeOutside);
      document.removeEventListener('keydown', escape);
    };
  }, [open]);

  return <header className="cx-ui cx-top">
    <div className="cx-wrap cx-bar">
      <Brand />
      <nav aria-label="Main" className="cx-links">
        {navigation.map(({ to, label, icon: Icon }) =>
          <ActiveLink className="cx-link" href={to} key={to}><Icon size={18}/>{label}</ActiveLink>)}
      </nav>
      <div className="cx-actions">
        {isAuthenticated ? <>
          <Link className="cx-balance" href="/wallet" aria-label="Wallet balance">
            <Wallet size={17}/>₹{(wallet?.balance ?? 0).toLocaleString('en-IN', { maximumFractionDigits: 2 })}
          </Link>
          <Link className="cx-btn cx-primary cx-deposit" href="/deposit" aria-label="Deposit"><Plus size={18}/><span>Deposit</span></Link>
        </> : <>
          <Link className="cx-btn" href="/login">Log In</Link>
          <Link className="cx-btn cx-primary" href="/register">Register</Link>
        </>}
        <div ref={menu} className={isAuthenticated ? 'cx-menu' : 'cx-menu cx-guest'}>
          <button ref={toggle} className="cx-toggle" aria-expanded={open} aria-label="Toggle navigation menu" onClick={() => setOpen(!open)}>
            {open ? <X/> : isAuthenticated ? <UserRound/> : <Menu/>}
          </button>
          {open && <nav className="cx-flyout" aria-label="Quick links" onClick={() => setOpen(false)}>
            {isAuthenticated && <div>
              <strong>{user?.nickName || user?.mobile || 'Player'} · VIP {wallet?.vip?.vipLevel ?? 0}</strong>
              <p>Cash ₹{wallet?.cash?.toFixed(2)} · Bonus ₹{wallet?.bonus?.toFixed(2)}</p>
            </div>}
            {[...navigation, ...account].map(({ to, label, icon: Icon }) =>
              <Link href={to} key={to}><Icon size={18}/>{label}</Link>)}
            {isAdmin && <Link href="/admin"><SlidersHorizontal size={18}/>Admin console</Link>}
            {isAuthenticated && <button onClick={async () => { await logout(); router.push('/login'); }}><LogOut size={18}/>Log out</button>}
          </nav>}
        </div>
      </div>
    </div>
  </header>;
}

function MobileNav() {
  const { isAuthenticated } = useAuth();
  return <nav className="cx-ui cx-bottom" aria-label="Mobile">
    {[
      navigation[0], { ...navigation[2], label: 'Cricket' },
      { to: '/deposit', label: 'Deposit', icon: CirclePlus },
      navigation[1], { ...account[0], label: 'Account', to: isAuthenticated ? '/dashboard' : '/login' },
    ].map(({ to, label, icon: Icon }) => <ActiveLink key={label} href={to} className="cx-mobile-link">
      <Icon size={21}/>{label}
    </ActiveLink>)}
  </nav>;
}

function SiteFooter() {
  return <footer className="cx-footer">
    <div className="cx-wrap">
      <div className="cx-foot-links">
        <Brand />
        <Link href="/games">Games</Link><Link href="/vip">VIP Club</Link>
        <Link href="/responsible-gambling">Responsible gaming & limits</Link>
        <a href="#terms">Terms of Service</a><a href="#privacy">Privacy Policy</a>
        <a href="#provably-fair">RNG Certification</a>
      </div>
      <div className="cx-foot-note">
        <span><b>18+</b> Adults only. Play responsibly.</span>
        <span>© {year} CRICX Gaming & Sports Entertainment Ltd. All rights reserved.</span>
      </div>
    </div>
  </footer>;
}

export function SiteFrame({ children, ageGate }: { children: ReactNode; ageGate: ReactNode }) {
  const pathname = usePathname();
  const route = pathname.toLowerCase().replace(/\/+$/, '') || '/';
  // Keep the original shell and inherited tokens on every protected game surface.
  if (['/cricket','/lottery','/aviator','/mini-roulette','/road-crossing'].includes(route)) {
    return <>{ageGate}<div className="flex flex-col min-h-screen bg-[var(--casino-bg)] text-gray-100 selection:bg-amber-500 selection:text-black">
      <Navbar /><main className="flex-grow">{children}</main><Footer /><BottomNav />
    </div></>;
  }
  const lobby = ['/', '/games', '/mobileallgame'].includes(route);
  const admin = route === '/admin';
  return <div className="cx-site">
    <Navigation key={route} />
    <div className="cx-ui cx-age">{ageGate}</div>
    <main className={lobby ? 'cx-lobby' : admin ? 'cx-ui cx-controls' : 'cx-ui cx-controls cx-player'}>{children}</main>
    {!admin && <><SiteFooter /><MobileNav /></>}
  </div>;
}
