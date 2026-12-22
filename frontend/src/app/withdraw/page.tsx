import type { Metadata } from 'next';
import { ProtectedRoute } from '../../components/layout/ProtectedRoute';
import { WithdrawPage } from '../../screens/WithdrawPage';

export const metadata: Metadata = { title: "Withdraw", robots: { index: false, follow: false } };

export default function Page() {
  return <ProtectedRoute><WithdrawPage /></ProtectedRoute>;
}
