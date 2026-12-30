import type { Metadata } from 'next';
import { LoginPage } from '../../screens/LoginPage';

export const metadata: Metadata = { title: "Sign In", robots: { index: false, follow: false } };

export default async function Page({ searchParams }: {
  searchParams: Promise<{ from?: string | string[] }>;
}) {
  const { from } = await searchParams;
  return <LoginPage from={typeof from === 'string' ? from : undefined} />;
}
