import type { Metadata } from 'next';
import { RegisterPage } from '../../screens/RegisterPage';

export const metadata: Metadata = { title: "Register", robots: { index: false, follow: false } };

export default function Page() {
  return <RegisterPage />;
}
