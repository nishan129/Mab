import type { Metadata } from 'next';
import { Suspense } from 'react';
import { ProtectedRoute } from '../../components/layout/ProtectedRoute';
import { HistoryPage } from '../../screens/HistoryPage';

export const metadata: Metadata = { title: "Bets & Order History", robots: { index: false, follow: false } };

export default function Page() {
  return <ProtectedRoute><Suspense fallback={<div role="status" className="grid min-h-64 place-items-center">Loading history…</div>}><HistoryPage /></Suspense></ProtectedRoute>;
}
