import type { GameItem } from '../../types';
import { curatedGameImage, gamePath, lobbyCards, type LobbyCard } from '../games/lobbyCatalog.ts';

// These are visual listings only. Only entries supplied by the catalog may launch.
const previews = [
  ['pappu', 'Pappu', 'TABLE'],
  ['european-roulette', 'European Roulette', 'LIVE'],
  ['crazy-time', 'Crazy Time', 'LIVE'],
  ['fortune-gems', 'Fortune Gems', 'SLOT'],
  ['piggy-bank', 'Piggy Bank', 'SLOT'],
  ['jhandi-munda', 'Jhandi Munda', 'TABLE'],
  ['chicken-road', 'Chicken Road', 'CRASH'],
  ['sic-bo', 'Sic Bo', 'TABLE'],
  ['rummy', 'Rummy', 'TABLE'],
  ['andar-bahar', 'Andar Bahar', 'TABLE'],
  ['fortune-garuda', 'Fortune Garuda', 'SLOT'],
  ['money-coming', 'Money Coming', 'SLOT'],
  ['ice-fishing', 'Ice Fishing', 'LIVE'],
];

// Always show artwork-only games, even if the live availability check fails.
const previewKeys = new Set([
  'seven', 'blackjack', 'slots', 'piggy-bank', 'lightning-blitz', 'seven-down',
  'bison-fortune-coins', 'fortune-of-aztec', 'fortune-garuda', 'fortune-skull-500',
  'gold-mine-express', 'ice-fishing', 'jackpot-fishing', 'cayadora-insana-2', 'rummy',
  ...previews.map(([key]) => key),
]);
export const isPreview = (card: LobbyCard) => previewKeys.has(card.key);

const normalize = (name: string) => name.toLowerCase().replace(/[^a-z0-9]/g, '');
export const playable = (card: LobbyCard) => card.entries.some(gamePath);

export function homeCards(games: GameItem[]) {
  const unique = new Map<string, LobbyCard>();
  for (const card of lobbyCards(games)) {
    if (card.homeVisible === false) continue;
    const name = normalize(card.name);
    const previous = unique.get(name);
    // Some deployments also list an unconnected provider version of Aviator.
    if (!previous || (!playable(previous) && playable(card))) unique.set(name, card);
  }
  for (const [key, name, category] of previews) {
    const id = normalize(name);
    const card = unique.get(id);
    if (card && playable(card)) continue;
    unique.set(id, { key, name, category, image: card?.image ?? curatedGameImage(name) ?? '/images/home/' + key + '.webp', entries: card?.entries ?? [] });
  }
  return [...unique.values()];
}

export function winThumbnail(name: string, cards: LobbyCard[]) {
  const key = normalize(name);
  if (key.startsWith('cricket')) return '/images/cricket/cricket_ball.jpg';
  return cards.find(card => normalize(card.name) === key ||
    (card.category === 'LOTTERY' && key.startsWith(card.key)) ||
    card.entries.some(game => normalize(game.gameName) === key))?.image;
}

const placement = ['wingo', 'k3', 'aviator', 'road_crossing', 'mini_roulette', '5d'];
const fastArtwork: Record<string, string[]> = {
  wingo: ['win-fast', 'win-gold'], k3: ['k3-fast'], '5d': ['5d-fast'],
};

export function trendingCards(cards: LobbyCard[]) {
  const active = cards.filter(playable);
  const ordered = placement.flatMap(key => active.filter(card => card.key === key));
  const tiles = [...ordered, ...active.filter(card => !placement.includes(card.key))]
    .map(card => ({ card, favoriteKey: card.key }));

  // Fill remaining poster positions with real one-tap durations, retaining
  // the family cards and their full round picker.
  for (const index of [0, 1]) {
    for (const card of ordered) {
      const image = fastArtwork[card.key]?.[index];
      if (!image || tiles.length >= 9) continue;
      const rounds = card.entries.filter(gamePath);
      const round = rounds[index];
      if (!round || rounds.length < 2) continue;
      const duration = round.gameId.split('_')[1].replace(/(\d+)(min|sec|s)$/, '$1 $2');
      tiles.push({
        favoriteKey: card.key,
        card: {
          ...card, key: round.gameId, name: card.name + ' ' + duration,
          image: '/images/home/' + image + '.webp', entries: [round],
        },
      });
    }
  }
  return tiles.slice(0, 9);
}
