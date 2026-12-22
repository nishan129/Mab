'use client';

import { useEffect, type ReactNode } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import { useAuth } from '../../context/AuthContext';

export function ProtectedRoute({ children, adminOnly = false }: { children: ReactNode; adminOnly?: boolean }) {
  const { isAuthenticated, isAdmin, isLoading } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (isLoading) return;
    if (!isAuthenticated) {
      const from = pathname + window.location.search + window.location.hash;
      router.replace(`/login?${new URLSearchParams({ from })}`);
    } else if (adminOnly && !isAdmin) {
      router.replace('/');
    }
  }, [adminOnly, isAdmin, isAuthenticated, isLoading, pathname, router]);

  if (isLoading || !isAuthenticated || (adminOnly && !isAdmin)) {
    return (
      <div className="min-h-screen bg-[var(--casino-bg)] flex items-center justify-center" role="status">
        <div className="flex flex-col items-center gap-3">
          <div className="w-10 h-10 border-4 border-amber-500 border-t-transparent rounded-full animate-spin" />
          <p className="text-gray-400 text-sm font-semibold">Loading session...</p>
        </div>
      </div>
    );
  }
  return children;
}
