import { HomePage } from '../screens/HomePage';
import { canonicalMetadata } from './siteMetadata';

export const metadata = canonicalMetadata('/');

export default function Page() {
  return <HomePage />;
}
