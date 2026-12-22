import type { Metadata } from 'next';
import { ProtectedRoute } from '../../components/layout/ProtectedRoute';
import { DashboardPage } from '../../screens/DashboardPage';

export const metadata: Metadata = { title: "My Account", robots: { index: false, follow: false } };

export default function Page() {
  return <ProtectedRoute><DashboardPage /></ProtectedRoute>;
}
