import type { Metadata } from 'next';
import { GamesPage } from '../../screens/GamesPage';
import { canonicalMetadata } from '../siteMetadata';

export const metadata: Metadata = { ...canonicalMetadata('/games'), title: "Game Lobby", description: "Explore the CRICX game lobby and find your favorite games." };

export default function Page() {
  return <GamesPage />;
}
