'use client';

import React, { createContext, useContext, useState, useEffect, ReactNode, useCallback, useRef } from 'react';
import { User, WalletSnapshot } from '../types';
import { SessionExpiredError } from '../services/api';
import { authService } from '../services/authService';
import { wsService } from '../services/websocketService';

interface AuthContextType {
  user: User | null;
  wallet: WalletSnapshot | null;
  token: string | null;
  isAuthenticated: boolean;
  isAdmin: boolean;
  isLoading: boolean;
  login: (token: string, userData: User) => void;
  logout: () => Promise<void>;
  refreshAccount: () => Promise<void>;
  updateBalanceLocally: (cash: number, bonus: number) => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: ReactNode }> = ({ children }) => {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<User | null>(null);
  const [wallet, setWallet] = useState<WalletSnapshot | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const initialAccountCheckStarted = useRef(false);
  const miniRouletteWalletGate = useRef(false);
  const deferredAccountRefresh = useRef(false);

  useEffect(() => {
    try {
      const saved = localStorage.getItem('7e_user');
      if (saved) {
        const account: User = JSON.parse(saved);
        setUser(account);
        setWallet(account.info);
      }
    } catch { /* The server session remains the source of account information. */ }
  }, []);

  const refreshAccount = useCallback(async () => {
    if (miniRouletteWalletGate.current) {
      deferredAccountRefresh.current = true;
      return;
    }
    try {
      const acc = await authService.getAccountInfo();
      if (miniRouletteWalletGate.current) {
        deferredAccountRefresh.current = true;
        return;
      }
      setUser(acc);
      setWallet(acc.info);
      localStorage.setItem('7e_user', JSON.stringify(acc));
      setToken('cookie-session');
    } catch (e) {
      // The API has already cleared the session and notified the auth provider.
      if (!(e instanceof SessionExpiredError)) console.error('Failed to refresh account info:', e);
    } finally {
      setIsLoading(false);
    }
  }, []);

  const login = (_newToken: string, userData: User) => {
    localStorage.setItem('7e_user', JSON.stringify(userData));
    setToken('cookie-session');
    setUser(userData);
    setWallet(userData.info);
  };

  const logout = async () => {
    try {
      await authService.logout();
    } catch {
      // Ignore
    } finally {
      setToken(null);
      setUser(null);
      setWallet(null);
      wsService.close();
      localStorage.removeItem('7e_user');
    }
  };

  const updateBalanceLocally = (cash: number, bonus: number) => {
    if (miniRouletteWalletGate.current) {
      deferredAccountRefresh.current = true;
      return;
    }
    setWallet(prev => {
      if (!prev) return null;
      return {
        ...prev,
        cash,
        bonus,
        balance: cash + bonus
      };
    });
  };

  useEffect(() => {
    if (token) wsService.connect();

    const unsubWs = wsService.subscribe((msg: any) => {
      const code = msg.code || msg.type;
      const data = msg.data || msg;

      if (code === 'UPD_BALANCE') {
        if (miniRouletteWalletGate.current) {
          deferredAccountRefresh.current = true;
          return;
        }
        setWallet(prev => {
          if (!prev) return null;
          return {
            ...prev,
            cash: data.cash !== undefined ? data.cash : prev.cash,
            bonus: data.bonus !== undefined ? data.bonus : prev.bonus,
            balance: data.balance !== undefined ? data.balance : (data.cash ?? prev.cash) + (data.bonus ?? prev.bonus),
            wagerReq: data.wagerReq !== undefined ? data.wagerReq : prev.wagerReq
          };
        });
      } else if (code === 'FREE_NOTICE') {
        window.dispatchEvent(new CustomEvent('user-notice', { detail: data }));
      } else if (code === 'WITHDRAWAL_REQUEST') {
        window.dispatchEvent(new CustomEvent('withdrawal-request', { detail: data }));
      } else if (code === 'VIP_LEVEL_UP') {
        refreshAccount();
      } else if (code === 'ROAD_WALLET_CHANGED') {
        refreshAccount();
      } else if (code === 'bhl' || code === 'BHL') {
        window.location.href = '/account-issue';
      }
    });

    const handleAuthExpired = () => {
      setToken(null);
      setUser(null);
      setWallet(null);
      wsService.close();
      localStorage.removeItem('7e_user');
    };
    const handleMiniRouletteWalletGate = (event: Event) => {
      const detail = (event as CustomEvent<{ active?: boolean; refresh?: boolean }>).detail;
      miniRouletteWalletGate.current = detail?.active === true;
      if (!miniRouletteWalletGate.current && (deferredAccountRefresh.current || detail?.refresh)) {
        deferredAccountRefresh.current = false;
        void refreshAccount();
      }
    };
    const handleRealtimeResync = () => { if (token) void refreshAccount(); };
    window.addEventListener('auth-expired', handleAuthExpired);
    window.addEventListener('realtime-resync', handleRealtimeResync);
    window.addEventListener('mini-roulette-wallet-gate', handleMiniRouletteWalletGate);

    return () => {
      unsubWs();
      window.removeEventListener('auth-expired', handleAuthExpired);
      window.removeEventListener('realtime-resync', handleRealtimeResync);
      window.removeEventListener('mini-roulette-wallet-gate', handleMiniRouletteWalletGate);
    };
  }, [token, refreshAccount]);

  useEffect(() => {
    // Check the HttpOnly cookies once on mount. Signing out should not start another probe.
    if (initialAccountCheckStarted.current) return;
    initialAccountCheckStarted.current = true;
    void refreshAccount();
  }, [refreshAccount]);

  const value: AuthContextType = {
    user,
    wallet,
    token,
    isAuthenticated: !!token && !!user,
    isAdmin: (user?.role === 'ADMIN' || user?.role === 'SUPER_ADMIN'),
    isLoading,
    login,
    logout,
    refreshAccount,
    updateBalanceLocally
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
};

export const useAuth = (): AuthContextType => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};
