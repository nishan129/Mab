import type { Metadata, Viewport } from 'next';
import { connection } from 'next/server';
import type { ReactNode } from 'react';
import { Providers } from './providers';
import { siteOrigin } from './siteMetadata';
import '../index.css';

export const metadata: Metadata = {
  metadataBase: siteOrigin ? new URL(siteOrigin) : undefined,
  title: { default: 'CRICX | Gen-Z Cricket Arena & Match Betting', template: '%s | CRICX' },
  description: "CRICX - India's modern Gen-Z cricket gaming platform. Live Toss Winner & Match Winner betting with instant UPI cashouts. 18+ only.",
  icons: { icon: '/favicon.svg' },
  appleWebApp: { capable: true, statusBarStyle: 'black-translucent' },
  openGraph: { siteName: 'CRICX', type: 'website' },
};

export const viewport: Viewport = {
  themeColor: '#07090e',
  width: 'device-width',
  initialScale: 1,
  viewportFit: 'cover',
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  await connection();
  return <html lang="en"><body><div id="root"><Providers>{children}</Providers></div></body></html>;
}
