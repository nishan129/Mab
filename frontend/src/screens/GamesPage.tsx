'use client';

import { GameGrid } from '../components/games/GameGrid';
import { useLobby } from '../components/games/useLobby';

export function GamesPage() {
  const lobby = useLobby();
  return <div className="cx-ui cx-wrap cx-catalog">
    <h1>Game Lobby</h1>
    <GameGrid {...lobby} />
  </div>;
}
