import type { GameItem } from '../../types';
import { orderLotteryGames } from '../../utils/lotteryGameOrder.ts';

type Listing = GameItem & { status?: string; isAvailable?: boolean; maintenance?: boolean };
export interface LobbyCard {
  key: string;
  name: string;
  category: string;
  image?: string;
  entries: Listing[];
}

const covers = [
  ['wingo', 'WinGo', 'LOTTERY'],
  ['k3', 'K3', 'LOTTERY'],
  ['5d', '5D', 'LOTTERY'],
  ['aviator', 'Aviator', 'CRASH'],
  ['road_crossing', 'Road Crossing', 'CRASH'],
  ['mini_roulette', 'Mini Roulette', 'TABLE'],
  // Artwork-only previews. No launch routes or synthetic game records.
  ['seven', '7 Up 7 Down', 'TABLE'],
  ['blackjack', 'Blackjack', 'TABLE'],
  ['slots', 'Lucky Sevens', 'SLOT'],
];

// Only the existing dedicated routes have playable screens. Other providers
// previously opened a "Coming soon" placeholder.
export function gamePath(game: Listing) {
  if (game.provider.toUpperCase() !== 'INTERNAL' || game.maintenance || game.isAvailable === false) return null;
  if (game.status && game.status.toUpperCase() !== 'ACTIVE') return null;
  const id = game.gameId.toLowerCase();
  if (game.category.toUpperCase() === 'LOTTERY'
    && /^(wingo|k3|5d)_\d+(?:s|sec|min)$/.test(id)) return '/lottery?game=' + encodeURIComponent(game.gameId);
  if (id === 'mini_roulette') return '/mini-roulette';
  if (id === 'road_crossing') return '/road-crossing';
  if (id === 'aviator') return '/aviator';
  return null;
}

export function lobbyCards(games: Listing[]) {
  const cards = new Map<string, LobbyCard>();
  for (const [key, name, category] of covers) {
    cards.set(key, { key, name, category, image: '/images/lobby/' + key.replace('_','-') + '.webp', entries: [] });
  }
  for (const game of orderLotteryGames(games)) {
    const id = game.gameId.toLowerCase();
    if (/^(moto_|motorace_)/.test(id)) continue;
    const family = id.match(/^(wingo|k3|5d)_/)?.[1];
    const key = family || (/7\s*up/i.test(id + ' ' + game.gameName) ? 'seven' : id);
    const card = cards.get(key);
    if (card) card.entries.push(game);
    else cards.set(key, { key, name: game.gameName, image: game.iconUrl, category: game.category.toUpperCase(), entries: [game] });
  }
  return Array.from(cards.values());
}
