import assert from 'node:assert/strict';
import test from 'node:test';
import { existsSync } from 'node:fs';
import { gamePath, lobbyCards } from './lobbyCatalog.ts';

const game = (gameId, category = 'LOTTERY') => ({
  gameId, gameName: gameId, category, provider: 'INTERNAL', isHot: false, isNew: false,
});

test('all built-in covers are distinct local files and cannot launch without a catalog entry', () => {
  const cards = lobbyCards([]);
  assert.equal(new Set(cards.map(card => card.image)).size, cards.length);
  for (const card of cards) {
    assert.ok(existsSync(new URL('../../../public' + card.image, import.meta.url)));
    assert.equal(card.entries.find(gamePath), undefined);
  }
});

test('lottery cards retain all available round links and exclude paused rounds', () => {
  const games = [game('wingo_1min'), game('wingo_30s'), game('k3_3min'), game('5d_10min'),
    { ...game('wingo_5min'), status: 'PAUSED' }];
  const cards = lobbyCards(games);
  const links = key => cards.find(card => card.key === key).entries.map(gamePath).filter(Boolean);
  assert.deepEqual(links('wingo'), ['/lottery?game=wingo_30s', '/lottery?game=wingo_1min']);
  assert.deepEqual(links('k3'), ['/lottery?game=k3_3min']);
  assert.deepEqual(links('5d'), ['/lottery?game=5d_10min']);
});

test('dedicated games retain their routes and free-play support', () => {
  assert.equal(gamePath(game('aviator', 'CRASH')), '/aviator');
  assert.equal(gamePath(game('mini_roulette', 'TABLE')), '/mini-roulette');
  assert.equal(gamePath({ ...game('road_crossing', 'CRASH'), playMode: 'FREE_PLAY' }), '/road-crossing');
});

test('unavailable, unsupported and development listings cannot launch', () => {
  for (const listing of [
    game('unknown'), game('wingo_preview'), game('slots', 'SLOT'),
    { ...game('aviator', 'CRASH'), status: 'MAINTENANCE' },
    { ...game('k3_1min'), provider: 'OTHER' },
    { ...game('mini_roulette', 'TABLE'), maintenance: true },
    { ...game('road_crossing', 'CRASH'), isAvailable: false },
  ]) assert.equal(gamePath(listing), null);
});
