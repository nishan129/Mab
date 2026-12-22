import type { Metadata } from 'next';
import { VipClubPage } from '../../screens/VipClubPage';
import { canonicalMetadata } from '../siteMetadata';

export const metadata: Metadata = { ...canonicalMetadata('/vip'), title: "VIP Club", description: "Explore CRICX player rewards and VIP benefits." };

export default function Page() {
  return <VipClubPage />;
}
