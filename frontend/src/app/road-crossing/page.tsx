import type { Metadata } from 'next';
import { ProtectedRoute } from '../../components/layout/ProtectedRoute';
import { RoadCrossingPage } from '../../screens/RoadCrossingPage';

export const metadata: Metadata = { title: "Road Crossing", description: "Explore the Road Crossing game.", robots: { index: false, follow: false } };

export default function Page() {
  return <ProtectedRoute><RoadCrossingPage /></ProtectedRoute>;
}
