import type { Metadata } from 'next';
import { AccountIssuePage } from '../../screens/AccountIssuePage';

export const metadata: Metadata = { title: "Account Issue", robots: { index: false, follow: false } };

export default function Page() {
  return <AccountIssuePage />;
}
