import type { GameItem } from '../types';

const priority = (game: GameItem) => {
  const id = game.gameId.toLowerCase();
  const name = game.gameName.toLowerCase();
  if (id === 'wingo_30s' || /win\s*go.*30\s*s/.test(name)) return 0;
  if (id === 'wingo_1min' || /win\s*go.*1\s*min/.test(name)) return 1;
  if (id.startsWith('wingo_') || name.includes('win go')) {
    const duration = id.match(/_(\d+)(s|sec|min)/);
    if (duration) return 2 + Number(duration[1]) * (/s|sec/.test(duration[2]) ? 0.001 : 1);
    return 3;
  }
  if (id.startsWith('k3_') || name.startsWith('k3 ')) return 100;
  if (id.startsWith('5d_') || name.startsWith('5d ')) return 110;
  return 200;
};

export const orderLotteryGames = (games: GameItem[]) => games
  .map((game, index) => ({ game, index }))
  .sort((a, b) => priority(a.game) - priority(b.game) || a.index - b.index)
  .map(({ game }) => game);
