import React, { createContext, useContext, useState, useEffect, ReactNode, useCallback } from 'react';
import { User, WalletSnapshot } from '../types';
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
  const [token, setToken] = useState<string | null>(() => localStorage.getItem('7e_token'));
  const [user, setUser] = useState<User | null>(() => {
    const saved = localStorage.getItem('7e_user');
    return saved ? JSON.parse(saved) : null;
  });
  const [wallet, setWallet] = useState<WalletSnapshot | null>(() => {
    const saved = localStorage.getItem('7e_user');
    return saved ? JSON.parse(saved).info : null;
  });
  const [isLoading, setIsLoading] = useState<boolean>(true);

  const refreshAccount = useCallback(async () => {
    if (!localStorage.getItem('7e_token')) {
      setIsLoading(false);
      return;
    }
    try {
      const acc = await authService.getAccountInfo();
      setUser(acc);
      setWallet(acc.info);
      localStorage.setItem('7e_user', JSON.stringify(acc));
    } catch (e) {
      console.error('Failed to refresh account info:', e);
    } finally {
      setIsLoading(false);
    }
  }, []);

  const login = (newToken: string, userData: User) => {
    localStorage.setItem('7e_token', newToken);
    localStorage.setItem('7e_user', JSON.stringify(userData));
    setToken(newToken);
    setUser(userData);
    setWallet(userData.info);
    wsService.connect(newToken);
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
      localStorage.removeItem('7e_token');
      localStorage.removeItem('7e_user');
    }
  };

  const updateBalanceLocally = (cash: number, bonus: number) => {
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
    if (token) {
      wsService.connect(token);
      refreshAccount();
    } else {
      setIsLoading(false);
    }

    const unsubWs = wsService.subscribe((msg: any) => {
      const code = msg.code || msg.type;
      const data = msg.data || msg;

      if (code === 'UPD_BALANCE') {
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
      } else if (code === 'bhl' || code === 'BHL') {
        window.location.href = '/account-issue';
      }
    });

    const handleAuthExpired = () => {
      logout();
    };
    const handleRealtimeResync = () => { if (localStorage.getItem('7e_token')) void refreshAccount(); };
    window.addEventListener('auth-expired', handleAuthExpired);
    window.addEventListener('realtime-resync', handleRealtimeResync);

    return () => {
      unsubWs();
      window.removeEventListener('auth-expired', handleAuthExpired);
      window.removeEventListener('realtime-resync', handleRealtimeResync);
    };
  }, [token, refreshAccount]);

  const value: AuthContextType = {
    user,
    wallet,
    token,
    isAuthenticated: !!token && !!user,
    isAdmin: user?.role === 'ADMIN',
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
