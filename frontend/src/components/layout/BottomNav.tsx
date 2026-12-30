import React from 'react';
import { ActiveLink } from './ActiveLink';
import { Home, Gamepad2, Plus, Trophy } from 'lucide-react';
import { ProfileAvatar } from './ProfileAvatar';
import Link from 'next/link';
import { useAuth } from '../../context/AuthContext';

export const BottomNav: React.FC = () => {
  const { isAuthenticated } = useAuth();

  return (
    <nav className="md:hidden fixed bottom-0 left-0 right-0 z-40 bg-[var(--casino-surface)]/98 backdrop-blur-2xl border-t border-[var(--casino-border)] px-2 py-1 shadow-[0_-10px_25px_-5px_rgba(0,0,0,0.5)] pb-[calc(0.25rem+env(safe-area-inset-bottom,0px))]">
      <div className="flex items-center justify-around max-w-md mx-auto">
        
        {/* 1. Home */}
        <ActiveLink
          href="/"
          end
          className={({ isActive }) =>
            `flex flex-col items-center justify-center py-1 px-2.5 rounded-xl transition-all ${
              isActive ? 'text-[#D9AC52]' : 'text-gray-400 hover:text-gray-200'
            }`
          }
        >
          {({ isActive }) => (
            <>
              <Home className={`w-5 h-5 ${isActive ? 'stroke-[2.5] filter drop-shadow-[0_0_6px_rgba(233,185,73,0.6)]' : ''}`} />
              <span className={`text-[10px] mt-0.5 ${isActive ? 'font-black text-[#D9AC52]' : 'font-semibold'}`}>
                Home
              </span>
            </>
          )}
        </ActiveLink>

        {/* 2. Cricket Arena */}
        <ActiveLink
          href="/cricket"
          className={({ isActive }) =>
            `flex flex-col items-center justify-center py-1 px-2.5 rounded-xl transition-all ${
              isActive ? 'text-[#bf913a]' : 'text-gray-400 hover:text-gray-200'
            }`
          }
        >
          {({ isActive }) => (
            <>
              <div className="relative">
                <Trophy className={`w-5 h-5 ${isActive ? 'stroke-[2.5] filter drop-shadow-[0_0_6px_rgba(233,185,73,0.6)]' : ''}`} />
                <span className="absolute -top-1 -right-1 w-2 h-2 rounded-full bg-rose-500 animate-pulse" />
              </div>
              <span className={`text-[10px] mt-0.5 ${isActive ? 'font-black text-[#bf913a]' : 'font-semibold'}`}>
                Cricket
              </span>
            </>
          )}
        </ActiveLink>

        {/* 3. Center Deposit Quick Action */}
                      <Link
                      href={isAuthenticated ? '/deposit' : '/login'}
                      className="-mt-5 flex flex-col items-center justify-center rounded-2xl outline-none focus:outline-none focus-visible:outline-none [-webkit-tap-highlight-color:transparent]"
                    >
                      <div className="h-12 w-12 rounded-2xl overflow-hidden border-[3px] border-[var(--casino-border)] bg-gradient-to-tr from-[#D9AC52] via-[#D9AC52] to-[#bf913a] text-black flex items-center justify-center shadow-[inset_0_2px_5px_rgba(255,255,255,0.3),inset_0_-3px_6px_rgba(120,80,15,0.2)] transform active:scale-95 transition-all">
                        <Plus className="h-6 w-6 stroke-[3]" />
                      </div>

                      <span className="text-[11px] font-black mt-0.5 tracking-wider !text-white">
                        Deposit
                      </span>
                    </Link>
        {/* 4. Casino Games */}
        <ActiveLink
          href="/games"
          className={({ isActive }) =>
            `flex flex-col items-center justify-center py-1 px-2.5 rounded-xl transition-all ${
              isActive ? 'text-[#D9AC52]' : 'text-gray-400 hover:text-gray-200'
            }`
          }
        >
          {({ isActive }) => (
            <>
              <Gamepad2 className={`w-5 h-5 ${isActive ? 'stroke-[2.5] filter drop-shadow-[0_0_6px_rgba(233,185,73,0.6)]' : ''}`} />
              <span className={`text-[10px] mt-0.5 ${isActive ? 'font-black text-[#D9AC52]' : 'font-semibold'}`}>
                Casino
              </span>
            </>
          )}
        </ActiveLink>

        {/* 5. Account / Profile */}
        <ActiveLink
          href={isAuthenticated ? '/dashboard' : '/login'}
          className={({ isActive }) =>
            `flex flex-col items-center justify-center py-1 px-2.5 rounded-xl transition-all ${
              isActive ? 'text-[#D9AC52]' : 'text-gray-400 hover:text-gray-200'
            }`
          }
        >
          {({ isActive }) => (
            <>
              <ProfileAvatar size={20} className={isActive ? 'drop-shadow-[0_0_6px_rgba(233,185,73,0.6)]' : ''} />
              <span className={`text-[10px] mt-0.5 ${isActive ? 'font-black text-[#D9AC52]' : 'font-semibold'}`}>
                Account
              </span>
            </>
          )}
        </ActiveLink>

      </div>
    </nav>
  );
};
