import type { Metadata } from 'next';
import { ProtectedRoute } from '../../components/layout/ProtectedRoute';
import { MiniRoulettePage } from '../../screens/MiniRoulettePage';

export const metadata: Metadata = { title: "Mini Roulette", description: "Play Mini Roulette with your CRICX account.", robots: { index: false, follow: false } };

export default function Page() {
  return <ProtectedRoute><MiniRoulettePage /></ProtectedRoute>;
}
