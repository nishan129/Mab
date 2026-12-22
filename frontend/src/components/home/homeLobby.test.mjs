import assert from 'node:assert/strict';
import test from 'node:test';
import { existsSync } from 'node:fs';
import { homeCards, playable, trendingCards, winThumbnail } from './homeCatalog.ts';
import { biggestWins, dailyCashouts, newestFirst } from './homeWins.ts';
import { gamePath } from '../games/lobbyCatalog.ts';

const game = gameId => ({ gameId, gameName: gameId, category: 'LOTTERY', provider: 'INTERNAL' });
const active = ['wingo_30s','wingo_1min','k3_1min','k3_3min','5d_1min','5d_3min',
  'aviator','road_crossing','mini_roulette'].map(game);

test('only playable entries can supply trending cards or shortcuts', () => {
  assert.deepEqual(trendingCards(homeCards([])), []);
  const cards = homeCards([...active, { ...game('spribe_aviator'), provider: 'SPRIBE', gameName: 'Aviator' }]);
  assert.equal(cards.filter(c => c.name === 'Aviator').length, 1);
  const grid = trendingCards(cards);
  assert.equal(grid.length, 9);
  assert.equal(grid[2].card.key, 'aviator');
  assert.equal(new Set(grid.map(({ card }) => card.image)).size, 9);
  assert.equal(grid[6].favoriteKey, 'wingo');
  assert.equal(gamePath(grid[6].card.entries[0]), '/lottery?game=wingo_30s');
  const limited = homeCards(active.map(g => ({ ...g, maintenance: ['aviator','wingo_30s'].includes(g.gameId) })));
  assert.ok(trendingCards(limited).every(({ card }) => playable(card) && !['aviator','wingo_30s'].includes(card.key)));
  assert.equal(winThumbnail('Wingo 30S', cards), '/images/lobby/wingo.webp');
});

test('all preview cards have dedicated local covers and no launch targets', () => {
  const cards = homeCards([]);
  assert.equal(new Set(cards.map(c => c.image)).size, cards.length);
  for (const card of cards) {
    assert.ok(existsSync(new URL('../../../public' + card.image, import.meta.url)));
    assert.equal(playable(card), false);
  }
});

test('public results keep actual net amounts, mask players and never infer odds', () => {
  const win = { id: 'test1', amount: 8.75, gameName: 'K3', username: 'Test Account', status: 'WON', settledAt: '2026-01-01T00:00:00Z' };
  const wins = newestFirst([win, win, { ...win, id: 'test2', username: 'T***', amount: 2, settledAt: '2026-01-02T00:00:00Z' },
    { ...win, id: 'bad', status: 'LOST' }, { ...win, id: 'invalid', amount: NaN }, { ...win, id: 'zero', amount: 0 }]);
  assert.deepEqual(wins.map(w => w.username), ['T***','Te***']);
  assert.deepEqual(biggestWins(wins).map(w => w.amount), [8.75,2]);
  assert.equal(biggestWins(wins)[0].multiplier, undefined);
  assert.deepEqual(biggestWins([]), []);
});

test('authenticated cash-outs use only reported multipliers and discard player details', () => {
  assert.deepEqual(dailyCashouts(undefined), []);
  assert.deepEqual(dailyCashouts([{ p: 200 }, { p: 0, m: 10 }, { p: 10, m: -1 }]), []);
  const [card] = dailyCashouts([{ u: 'hidden', p: 60, m: 5.32, round_id: 123 }]);
  assert.equal(card.multiplier, 5.32);
  assert.equal(JSON.stringify(card).includes('hidden'), false);
});
