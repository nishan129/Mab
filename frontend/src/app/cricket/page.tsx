import type { Metadata } from 'next';
import { CricketPage } from '../../screens/CricketPage';
import { canonicalMetadata } from '../siteMetadata';

export const metadata: Metadata = { ...canonicalMetadata('/cricket'), title: "Live Cricket Arena", description: "Explore live cricket fixtures, match markets, and fantasy cricket." };

export default function Page() {
  return <CricketPage />;
}
