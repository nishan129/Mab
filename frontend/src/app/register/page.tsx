import type { Metadata } from 'next';
import { RegisterPage } from '../../screens/RegisterPage';

export const metadata: Metadata = { title: "Register", robots: { index: false, follow: false } };

export default async function Page({ searchParams }: {
  searchParams: Promise<{ from?: string | string[] }>;
}) {
  const { from } = await searchParams;
  return <RegisterPage from={typeof from === 'string' ? from : undefined} />;
}
