import type { GameItem } from '../../types';
import { orderLotteryGames } from '../../utils/lotteryGameOrder.ts';

type Listing = GameItem & { status?: string; isAvailable?: boolean; maintenance?: boolean };
export interface LobbyCard {
  key: string;
  name: string;
  category: string;
  image?: string;
  entries: Listing[];
  homeVisible?: boolean;
}

const covers: Array<[string, string, string, string?, boolean?]> = [
  ['wingo', 'WinGo', 'LOTTERY'],
  ['k3', 'K3', 'LOTTERY'],
  ['5d', '5D', 'LOTTERY'],
  ['aviator', 'Aviator', 'CRASH'],
  ['road_crossing', 'Road Crossing', 'CRASH'],
  ['mini_roulette', 'Mini Roulette', 'TABLE'],
  // Artwork-only previews. No launch routes or synthetic game records.
  ['seven', '7 Up 7 Down', 'TABLE', '/images/all%20games/7Up7down.png'],
  ['blackjack', 'Blackjack', 'TABLE'],
  ['slots', 'Lucky Sevens', 'SLOT'],
  ['piggy-bank', 'Piggy Bank', 'SLOT', '/images/all%20games/351.png'],
  ['lightning-blitz', 'Lightning Blitz', 'SLOT', '/images/all%20games/3Lightning.png'],
  ['seven-down', '7 Down', 'TABLE', '/images/all%20games/7down.webp'],
  ['aviator-classic', 'Aviator Classic', 'CRASH', '/images/all%20games/Aviator.png', false],
  ['bison-fortune-coins', 'Bison Fortune Coins', 'SLOT', '/images/all%20games/BisonFortuneCoins.png'],
  ['chicken-road-2', 'Chicken Road 2', 'CRASH', '/images/all%20games/chicken-road2.png', false],
  ['fortune-of-aztec', 'Fortune of Aztec', 'SLOT', '/images/all%20games/d26ae7b0723834288f1e75df99c6c1bd.png'],
  ['fortune-garuda', 'Fortune Garuda 500', 'SLOT', '/images/all%20games/Fortune%20Garuda.png'],
  ['fortune-skull-500', 'Fortune Skull 500', 'SLOT', '/images/all%20games/FortuneSkull500.png'],
  ['sky-flight', 'Sky Flight', 'CRASH', '/images/all%20games/gamecategory_20240110061847fevc.png', false],
  ['gold-mine-express', 'Gold Mine Express', 'SLOT', '/images/all%20games/GoldMineExpress.png'],
  ['ice-fishing', 'Ice Fishing', 'LIVE', '/images/all%20games/IceFishing_251210_2649.png'],
  ['jackpot-fishing', 'Jackpot Fishing', 'SLOT', '/images/all%20games/Jackpot%20Fishing.png'],
  ['cayadora-insana-2', 'Cayadora Insana 2', 'SLOT', '/images/all%20games/JackPot.png'],
  ['rummy', 'Rummy', 'TABLE', '/images/all%20games/rummy.png'],
];

const curatedArt: Record<string, string> = {
  miniroulette: 'roulette-cover',
  rummy: 'rummy-cover',
  sicbo: 'sic-bo-cover',
};

export function curatedGameImage(name: string): string | undefined {
  const key = name.toLowerCase().replace(/[^a-z0-9]/g, '');
  return Object.hasOwn(curatedArt, key) ? `/images/showcase/${curatedArt[key]}.webp` : undefined;
}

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
  for (const [key, name, category, artwork, homeVisible] of covers) {
    cards.set(key, {
      key, name, category,
      image: artwork ?? curatedGameImage(name) ?? '/images/lobby/' + key.replace('_','-') + '.webp',
      entries: [],
      ...(homeVisible === false ? { homeVisible: false } : {}),
    });
  }
  for (const game of orderLotteryGames(games)) {
    const id = game.gameId.toLowerCase();
    if (/^(moto_|motorace_)/.test(id)) continue;
    const family = id.match(/^(wingo|k3|5d)_/)?.[1];
    const key = family || (/7\s*up/i.test(id + ' ' + game.gameName) ? 'seven' : id);
    const card = cards.get(key);
    if (card) card.entries.push(game);
    else cards.set(key, { key, name: game.gameName, image: curatedGameImage(game.gameName) ?? game.iconUrl, category: game.category.toUpperCase(), entries: [game] });
  }
  return Array.from(cards.values());
}
