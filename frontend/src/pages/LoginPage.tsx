import React, { useState } from 'react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { authService } from '../services/authService';
import { Phone, Lock, Sparkles, AlertCircle, ArrowRight, CheckCircle2 } from 'lucide-react';

type LoginRouteState = {
  from?: { pathname?: string };
  registered?: boolean;
  phone?: string;
};

export const LoginPage: React.FC = () => {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const routeState = location.state as LoginRouteState | null;
  const from = routeState?.from?.pathname || '/';
  const [activeTab, setActiveTab] = useState<'PWD' | 'GUEST'>('PWD');
  const [phone, setPhone] = useState(() => {
    const registeredPhone = routeState?.phone || '';
    return registeredPhone.startsWith('91') && registeredPhone.length === 12
      ? registeredPhone.slice(2)
      : registeredPhone;
  });
  const [password, setPassword] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handlePasswordLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!phone.trim() || !password) {
      setErrorMsg('Enter your mobile number and password.');
      return;
    }
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const res = await authService.phoneLogin({ phone: phone.trim(), pwd: password, isLogin: true });
      login(res.acv, {
        userId: res.userId,
        mobile: res.mobile,
        nickName: res.nickName,
        head: res.head,
        status: 'ACTIVE',
        role: res.role,
        createTime: Date.now(),
        info: res.info
      });
      navigate(from, { replace: true });
    } catch (e: any) {
      setErrorMsg(e.message || 'Sign in failed. Check your details or register first.');
    } finally {
      setIsLoading(false);
    }
  };

  const handleGuestLogin = async () => {
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const res = await authService.phoneLogin({ loginType: 'guest', isLogin: true });
      login(res.acv, {
        userId: res.userId,
        mobile: res.mobile,
        nickName: res.nickName,
        head: res.head,
        status: 'ACTIVE',
        role: 'PLAYER',
        createTime: Date.now(),
        info: res.info
      });
      navigate(from, { replace: true });
    } catch (e: any) {
      setErrorMsg(e.message || 'Guest login failed.');
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-[var(--casino-bg)] flex flex-col items-center justify-center p-4">
      <div className="w-full max-w-md bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-3xl p-6 sm:p-8 shadow-2xl space-y-6">
        <div className="text-center space-y-1">
          <div className="w-12 h-12 rounded-2xl bg-gradient-to-tr from-amber-300 via-amber-500 to-amber-300 mx-auto flex items-center justify-center font-black text-xl text-slate-950 shadow-lg mb-3">CX</div>
          <h2 className="text-2xl font-black text-white tracking-wide">Welcome to CRICX</h2>
          <p className="text-xs text-gray-400">Your mobile number is your login ID.</p>
        </div>

        {routeState?.registered && (
          <div className="p-3 bg-emerald-500/10 border border-emerald-500/30 rounded-2xl flex items-start gap-2 text-emerald-200 text-xs font-semibold">
            <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-400" />
            <span>Account created. Sign in with the mobile number and password you just registered.</span>
          </div>
        )}

        <div className="flex p-1 bg-[var(--casino-surface)] rounded-2xl border border-[var(--casino-border)]">
          <button
            type="button"
            onClick={() => { setActiveTab('PWD'); setErrorMsg(null); }}
            className={`flex-1 py-2 text-xs font-black rounded-xl transition-all ${activeTab === 'PWD' ? 'bg-gradient-to-r from-amber-300 to-amber-300 text-slate-950 shadow-md' : 'text-gray-400 hover:text-white'}`}
          >Password sign in</button>
          <button
            type="button"
            onClick={() => { setActiveTab('GUEST'); setErrorMsg(null); }}
            className={`flex-1 py-2 text-xs font-black rounded-xl transition-all ${activeTab === 'GUEST' ? 'bg-gradient-to-r from-amber-300 to-amber-300 text-slate-950 shadow-md' : 'text-gray-400 hover:text-white'}`}
          >Guest demo</button>
        </div>

        {errorMsg && (
          <div className="p-3 bg-rose-500/15 border border-rose-500/30 rounded-2xl flex items-center gap-2 text-rose-300 text-xs font-semibold">
            <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
            <span>{errorMsg}</span>
          </div>
        )}

        {activeTab === 'PWD' ? (
          <form onSubmit={handlePasswordLogin} className="space-y-4">
            <div className="space-y-1">
              <label className="text-xs font-bold text-gray-300">Mobile number</label>
              <div className="relative">
                <div className="absolute left-3 top-1/2 -translate-y-1/2 flex items-center gap-1 text-gray-400 text-xs font-bold"><Phone className="w-3.5 h-3.5" /><span>+91</span></div>
                <input type="tel" inputMode="numeric" autoComplete="username" placeholder="9876543210" value={phone} onChange={(e) => {
                  const digits = e.target.value.replace(/\D/g, '');
                  setPhone(digits.startsWith('91') && digits.length === 12 ? digits.slice(2) : digits.slice(0, 10));
                }} className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl pl-16 pr-4 py-3 text-sm text-white font-semibold focus:outline-none focus:border-amber-400" required />
              </div>
            </div>
            <div className="space-y-1">
              <label className="text-xs font-bold text-gray-300">Password</label>
              <div className="relative">
                <Lock className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
                <input type="password" autoComplete="current-password" placeholder="Enter your password" value={password} onChange={(e) => setPassword(e.target.value)} className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl pl-10 pr-4 py-3 text-sm text-white font-semibold focus:outline-none focus:border-amber-400" required />
              </div>
            </div>
            <button type="submit" disabled={isLoading} className="w-full py-3.5 rounded-2xl bg-gradient-to-r from-amber-300 via-amber-400 to-amber-300 hover:brightness-105 text-slate-950 font-black text-sm shadow-xl active:scale-[.99] transition-all flex items-center justify-center gap-2">
              <span>{isLoading ? 'Signing in…' : 'Sign in'}</span><ArrowRight className="w-4 h-4 stroke-[3]" />
            </button>
          </form>
        ) : (
          <div className="space-y-4 text-center py-2">
            <div className="w-12 h-12 rounded-full bg-amber-500/20 text-amber-300 mx-auto flex items-center justify-center border border-amber-500/30"><Sparkles className="w-6 h-6" /></div>
            <div><h4 className="font-bold text-white text-sm">Guest demo</h4><p className="text-xs text-gray-400 mt-1">Explore the lobby and fixtures without creating a player account.</p></div>
            <button onClick={handleGuestLogin} disabled={isLoading} className="w-full py-3.5 rounded-2xl bg-gradient-to-r from-amber-300 via-amber-400 to-amber-300 text-slate-950 font-black text-sm shadow-xl active:scale-[.99] transition-all">
              {isLoading ? 'Starting demo…' : 'Continue as guest'}
            </button>
          </div>
        )}

        <div className="pt-4 border-t border-[var(--casino-border)] text-center text-xs text-gray-400">
          New here?{' '}
          <Link to="/register" className="font-black text-amber-300 hover:underline">Create an account</Link>
        </div>
      </div>
    </div>
  );
};
