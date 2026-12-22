import type { Metadata } from 'next';
import { ProtectedRoute } from '../../components/layout/ProtectedRoute';
import { DepositPage } from '../../screens/DepositPage';

export const metadata: Metadata = { title: "Deposit", robots: { index: false, follow: false } };

export default function Page() {
  return <ProtectedRoute><DepositPage /></ProtectedRoute>;
}
