import React from 'react';
import { NavLink } from 'react-router-dom';
import { Home, Gamepad2, Plus, User, Trophy } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';

const GOLD = '#D9AC52';

type TabProps = {
  to: string;
  label: string;
  Icon: React.ElementType;
  end?: boolean;
  badge?: boolean;
};

const Tab: React.FC<TabProps> = ({ to, label, Icon, end, badge }) => (
  <NavLink
    to={to}
    end={end}
    className={({ isActive }) =>
      `flex flex-1 flex-col items-center justify-center gap-1 pt-3 pb-2 transition-colors ${
        isActive ? 'text-[#D9AC52]' : 'text-white hover:text-gray-200'
      }`
    }
  >
    <span className="relative">
      <Icon className="h-7 w-7" strokeWidth={1.75} />
      {badge && (
        <span className="absolute -top-1 -right-1 h-2.5 w-2.5 rounded-full bg-rose-500 ring-2 ring-[var(--casino-surface)]" />
      )}
    </span>
    <span className="text-[13px] font-semibold leading-none">{label}</span>
  </NavLink>
);

export const BottomNav: React.FC = () => {
  const { isAuthenticated } = useAuth();

  return (
    <nav
      className="md:hidden fixed bottom-0 left-0 right-0 z-40 border-t border-[var(--casino-border)] bg-[var(--casino-surface)] shadow-[0_-8px_24px_rgba(0,0,0,0.45)] pb-[env(safe-area-inset-bottom,0px)]"
    >
      <div className="mx-auto flex max-w-md items-end justify-between px-2">
        {/* 1. Home */}
        <Tab to="/" end label="Home" Icon={Home} />

        {/* 2. Cricket (with live dot) */}
        <Tab to="/cricket" label="Cricket" Icon={Trophy} badge />

        {/* 3. Center raised Deposit button */}
        <NavLink
          to={isAuthenticated ? '/deposit' : '/login'}
          className="group relative flex flex-1 flex-col items-center justify-end pb-2 focus-visible:outline-none"
        >
          <span
            className="-mt-0 mb-1 -translate-y-5 flex h-[68px] w-[68px] items-center justify-center rounded-[20px] text-black transition-transform group-active:scale-95 group-focus-visible:ring-2 group-focus-visible:ring-[#D9AC52]"
            style={{
              background: `linear-gradient(145deg, #E6BC62 0%, ${GOLD} 55%, #C79A40 100%)`,
              boxShadow:
                '0 0 0 4px rgba(0,0,0,0.35), 0 8px 18px rgba(0,0,0,0.55), inset 0 2px 4px rgba(255,255,255,0.35)',
            }}
          >
            <Plus className="h-9 w-9" strokeWidth={3} />
          </span>
          {/* label sits lower, under the raised button */}
          <span className="-mt-4 text-[13px] font-bold leading-none text-[#D9AC52]">
            Deposit
          </span>
        </NavLink>

        {/* 4. Casino */}
        <Tab to="/games" label="Casino" Icon={Gamepad2} />

        {/* 5. Account */}
        <Tab
          to={isAuthenticated ? '/dashboard' : '/login'}
          label="Account"
          Icon={User}
        />
      </div>
    </nav>
  );
};