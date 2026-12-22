import type { Metadata } from 'next';
import { LoginPage } from '../../screens/LoginPage';

export const metadata: Metadata = { title: "Sign In", robots: { index: false, follow: false } };

export default function Page() {
  return <LoginPage />;
}
