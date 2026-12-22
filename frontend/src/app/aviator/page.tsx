import type { Metadata } from 'next';
import { ProtectedRoute } from '../../components/layout/ProtectedRoute';
import { AviatorPage } from '../../screens/AviatorPage';

export const metadata: Metadata = { title: "Aviator", description: "View Aviator rounds and play with your CRICX account.", robots: { index: false, follow: false } };

export default function Page() {
  return <ProtectedRoute><AviatorPage /></ProtectedRoute>;
}
