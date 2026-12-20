import React, { lazy, Suspense, useEffect, useState } from 'react';
import { BrowserRouter as Router, Routes, Route, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { AuthProvider } from './context/AuthContext';
import { Navbar } from './components/layout/Navbar';
import { Footer } from './components/layout/Footer';
import { BottomNav } from './components/layout/BottomNav';
import { ProtectedRoute } from './components/layout/ProtectedRoute';

// Pages
import { HomePage } from './pages/HomePage';
import { CricketPage } from './pages/CricketPage';
import { LotteryPage } from './pages/LotteryPage';
import { AviatorPage } from './pages/AviatorPage';
import { MiniRoulettePage } from './pages/MiniRoulettePage';
import { LoginPage } from './pages/LoginPage';
import { RegisterPage } from './pages/RegisterPage';
import { DashboardPage } from './pages/DashboardPage';
import { GamesPage } from './pages/GamesPage';
import { DepositPage } from './pages/DepositPage';
import { WithdrawPage } from './pages/WithdrawPage';
import { HistoryPage } from './pages/HistoryPage';
import { VipClubPage } from './pages/VipClubPage';
import { ResponsibleGamblingPage } from './pages/ResponsibleGamblingPage';
import { AccountIssuePage } from './pages/AccountIssuePage';
import { AdminPage } from './pages/AdminPage';
import { ShieldAlert, CheckCircle2 } from 'lucide-react';

const RoadCrossingPage = lazy(() => import('./pages/RoadCrossingPage').then(module => ({ default: module.RoadCrossingPage })));

// Scroll to top helper on route change
function ScrollToTop() {
  const { pathname } = useLocation();

  useEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);

  return null;
}

// 7E.GAME / 7E.plus GlobalComponentAnchorHost hash router support
function HashNavigator() {
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    const hash = window.location.hash.toLowerCase();
    if (!hash) return;

    if (hash.includes('signin') || hash.includes('login')) {
      navigate('/login');
    } else if (hash.includes('signup') || hash.includes('register')) {
      navigate('/register');
    } else if (hash.includes('cricket') || hash.includes('toss')) {
      navigate('/cricket');
    } else if (hash.includes('deposit')) {
      navigate('/deposit');
    } else if (hash.includes('withdraw')) {
      navigate('/withdraw');
    } else if (hash.includes('accountright') || hash.includes('profile')) {
      navigate('/dashboard');
    } else if (hash.includes('email') || hash.includes('mail')) {
      navigate('/dashboard');
    } else if (hash.includes('actwheel') || hash.includes('vip')) {
      navigate('/vip');
    }
  }, [location, navigate]);

  return null;
}

function UserNoticeToast() {
  const [notice, setNotice] = useState<{ title?: string; message?: string } | null>(null);

  useEffect(() => {
    let timeout: ReturnType<typeof setTimeout> | undefined;
    const onNotice = (event: Event) => {
      const detail = (event as CustomEvent).detail || {};
      setNotice({ title: detail.title, message: detail.message });
      if (timeout) clearTimeout(timeout);
      timeout = setTimeout(() => setNotice(null), 7000);
    };
    window.addEventListener('user-notice', onNotice);
    return () => {
      window.removeEventListener('user-notice', onNotice);
      if (timeout) clearTimeout(timeout);
    };
  }, []);

  if (!notice) return null;
  return <div role="status" className="fixed right-4 top-20 z-[120] w-[min(92vw,380px)] rounded-2xl border border-emerald-300/25 bg-[var(--casino-raised)] p-4 shadow-2xl shadow-black/40">
    <div className="flex items-start gap-3"><CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-300" /><div><p className="text-sm font-extrabold text-white">{notice.title || 'Account update'}</p><p className="mt-1 text-xs leading-relaxed text-slate-300">{notice.message}</p></div></div>
  </div>;
}

// Responsible Gaming Age & Jurisdiction Gate (18+ Verification)
function AgeGateBanner() {
  const [agreed, setAgreed] = useState<boolean>(() => {
    return localStorage.getItem('7e_age_verified') === 'true';
  });

  if (agreed) return null;

  const handleAgree = () => {
    localStorage.setItem('7e_age_verified', 'true');
    setAgreed(true);
  };

  return (
    <div className="fixed bottom-20 md:bottom-5 left-3 right-3 md:left-auto md:right-5 md:max-w-md z-50 bg-[var(--casino-raised)]/98 border border-amber-500/40 rounded-2xl p-4 shadow-2xl backdrop-blur-xl animate-in slide-in-from-bottom-5">
      <div className="flex items-start gap-3">
        <div className="w-9 h-9 rounded-xl bg-[#D9AC52]/15 text-[#D9AC52] flex items-center justify-center shrink-0 border border-amber-500/30">
          <ShieldAlert className="w-5 h-5" />
        </div>
        <div className="space-y-1 text-xs min-w-0">
          <h4 className="font-black text-white flex items-center gap-1.5 text-xs sm:text-sm">
            <span>Strictly 18+ & Fair Play Certification</span>
          </h4>
          <p className="text-gray-300 text-[11px] leading-relaxed">
            By entering CRICX Arena, you certify that you are at least 18 years of age and not accessing from restricted territories (Andhra Pradesh, Telangana, Assam, Nagaland, Sikkim, Odisha).
          </p>
          <div className="pt-2 flex items-center gap-2">
            <button
              onClick={handleAgree}
              className="px-3.5 py-1.5 bg-gradient-to-r from-[#D9AC52] to-[#bf913a] text-black font-black rounded-xl hover:opacity-95 transition-all text-xs flex items-center gap-1 shadow-md shadow-[#D9AC52]/25 active:scale-95"
            >
              <CheckCircle2 className="w-3.5 h-3.5" />
              <span>I Am 18+ & Agree</span>
            </button>
            <a
              href="/responsible-gambling"
              className="text-gray-400 hover:text-white text-[11px] font-semibold underline px-2"
            >
              Policy Details
            </a>
          </div>
        </div>
      </div>
    </div>
  );
}

function App() {
  return (
    <AuthProvider>
      <Router>
        <ScrollToTop />
        <HashNavigator />
        <AgeGateBanner />
        <UserNoticeToast />

        <div className="flex flex-col min-h-screen bg-[var(--casino-bg)] text-gray-100 selection:bg-amber-500 selection:text-black">
          {/* Top Sticky Navbar */}
          <Navbar />

          {/* Main View Router */}
          <main className="flex-grow">
            <Routes>
              {/* Public Cricket Arena & Lobby */}
              <Route path="/" element={<HomePage />} />
              <Route path="/cricket" element={<CricketPage />} />
              <Route path="/games" element={<GamesPage />} />
              <Route path="/lottery" element={<LotteryPage />} />
              <Route path="/aviator" element={<ProtectedRoute><AviatorPage /></ProtectedRoute>} />
              <Route path="/mini-roulette" element={<ProtectedRoute><MiniRoulettePage /></ProtectedRoute>} />
              <Route path="/road-crossing" element={<ProtectedRoute><Suspense fallback={<div role="status" className="min-h-screen grid place-items-center">Loading Road Crossing…</div>}><RoadCrossingPage /></Suspense></ProtectedRoute>} />
              <Route path="/mobileAllGame" element={<GamesPage />} />
              <Route path="/vip" element={<VipClubPage />} />
              <Route path="/vipClub" element={<VipClubPage />} />
              <Route path="/responsible-gambling" element={<ResponsibleGamblingPage />} />
              <Route path="/account-issue" element={<AccountIssuePage />} />
              <Route path="/AccountIssue" element={<AccountIssuePage />} />

              {/* Authentication Routes */}
              <Route path="/login" element={<LoginPage />} />
              <Route path="/SignIn" element={<LoginPage />} />
              <Route path="/register" element={<RegisterPage />} />
              <Route path="/SignUp" element={<RegisterPage />} />

              {/* Protected Player Account Routes */}
              <Route
                path="/dashboard"
                element={
                  <ProtectedRoute>
                    <DashboardPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/profile"
                element={
                  <ProtectedRoute>
                    <DashboardPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/wallet"
                element={
                  <ProtectedRoute>
                    <DashboardPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/AccountRight"
                element={
                  <ProtectedRoute>
                    <DashboardPage />
                  </ProtectedRoute>
                }
              />

              {/* Protected Financial Cashier Routes */}
              <Route
                path="/deposit"
                element={
                  <ProtectedRoute>
                    <DepositPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/mobileDepositV3"
                element={
                  <ProtectedRoute>
                    <DepositPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/withdraw"
                element={
                  <ProtectedRoute>
                    <WithdrawPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/mobileWithdraw"
                element={
                  <ProtectedRoute>
                    <WithdrawPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/history"
                element={
                  <ProtectedRoute>
                    <HistoryPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/betHistory"
                element={
                  <ProtectedRoute>
                    <HistoryPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/mobileHistory"
                element={
                  <ProtectedRoute>
                    <HistoryPage />
                  </ProtectedRoute>
                }
              />

              {/* Protected Backoffice Operator / Admin Dashboard */}
              <Route
                path="/admin"
                element={
                  <ProtectedRoute adminOnly={true}>
                    <AdminPage />
                  </ProtectedRoute>
                }
              />

              {/* Catch-all redirect to Home */}
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </main>

          {/* Footer & Badges */}
          <Footer />

          {/* Bottom Persistent Navigation Bar (Mobile) */}
          <BottomNav />
        </div>
      </Router>
    </AuthProvider>
  );
}

export default App;
