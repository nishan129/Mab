import type { Metadata } from 'next';
import { ResponsibleGamblingPage } from '../../screens/ResponsibleGamblingPage';
import { canonicalMetadata } from '../siteMetadata';

export const metadata: Metadata = { ...canonicalMetadata('/responsible-gambling'), title: "Responsible Gambling", description: "Find responsible gaming resources and account limits." };

export default function Page() {
  return <ResponsibleGamblingPage />;
}
