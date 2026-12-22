import type { Metadata } from 'next';
import { ProtectedRoute } from '../../components/layout/ProtectedRoute';
import { AdminPage } from '../../screens/AdminPage';

export const metadata: Metadata = { title: "Admin Console", robots: { index: false, follow: false } };

export default function Page() {
  return <ProtectedRoute adminOnly><AdminPage /></ProtectedRoute>;
}
