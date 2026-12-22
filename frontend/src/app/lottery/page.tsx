import type { Metadata } from 'next';
import { Suspense } from 'react';
import { LotteryPage } from '../../screens/LotteryPage';
import { canonicalMetadata } from '../siteMetadata';

export const metadata: Metadata = { ...canonicalMetadata('/lottery'), title: "Lottery", description: "Explore WinGo, K3, and 5D lottery games and round results." };

export default function Page() {
  return <Suspense fallback={<div role="status" className="grid min-h-64 place-items-center">Loading lottery…</div>}><LotteryPage /></Suspense>;
}
