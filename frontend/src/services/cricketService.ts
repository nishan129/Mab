import { api } from './api';
import { CricketMatch, CricketBetResult, CricketBetItem } from '../types';
import { commandKey, completeCommand } from './commandIdempotency';
import { resolveApiUrl } from './endpointConfig';

export type ExchangeBook = { matchId: string; marketType: string; version: number; status: string; back: Array<{ price: string; availableSize: string }>; lay: Array<{ price: string; availableSize: string }> };
export type ExchangeOrder = { id: number; orderUuid: string; status: string; matchedStake: string; unmatchedStake: string; averageMatchedPrice: string | null; liability: string; potentialProfit: string; balances?: { cash: string; bonus: string } | null };

export type CricketExchangeSide = 'BACK' | 'LAY';
export type CricketExchangeMarketType = 'TOSS' | 'MATCH_WINNER';
export type CricketExchangeSelection = { id: number; code: string; name: string; quote?: {
  back: string | null; lay: string | null; version: number; expiresAt: string;
} | null };
export type CricketExchangeMarket = { id: number; marketType: CricketExchangeMarketType;
  status: 'OPEN' | 'SUSPENDED' | 'SETTLED' | 'VOID'; version: number; closesAt: string;
  selections: CricketExchangeSelection[] };
export type CricketExchangeBet = { id: string; marketId: number; selectionId: number; side: CricketExchangeSide;
  stake: string; odds: string; liability: string; potentialPayout: string;
  status: 'OPEN' | 'WON' | 'LOST' | 'VOID'; payout: string | null; createdAt: string };
export type CricketExchangeBetRequest = Pick<CricketExchangeBet, 'marketId' | 'selectionId' | 'side' | 'stake' | 'odds'>;
export type CricketExchangeHistory = { bets: CricketExchangeBet[]; nextCursor: string | null };

function cents(value: string): bigint | null {
  if (!/^\d{1,8}(?:\.\d{1,2})?$/.test(value)) return null;
  const [whole, fraction = ''] = value.split('.');
  return BigInt(whole) * 100n + BigInt(fraction.padEnd(2, '0'));
}

const decimal = (value: bigint) => `${value / 100n}.${String(value % 100n).padStart(2, '0')}`;

export function exchangeAllInStake(cash: number, odds: string, side: CricketExchangeSide): string {
  const price = cents(odds);
  const balance = BigInt(Math.max(0, Math.round(cash * 100)));
  const max = side === 'LAY' && price && price > 100n ? (balance * 100n + 49n) / (price - 100n) : balance;
  return decimal(max > 5000000n ? 5000000n : max);
}

/** Preview uses integer cents and the same positive half-up rounding as the server. */
export function exchangeAmounts(stake: string, odds: string, side: CricketExchangeSide) {
  const amount = cents(stake), price = cents(odds);
  if (amount == null || price == null || amount < 5000n || amount > 5000000n || price <= 101n) return null;
  const net = (amount * (price - 100n) + 50n) / 100n;
  return { stake: decimal(amount), debit: decimal(side === 'BACK' ? amount : net),
    profit: decimal(side === 'BACK' ? net : amount) };
}

export function exchangePrice(selection: CricketExchangeSelection, side: CricketExchangeSide): string | null {
  const price = selection.quote?.[side === 'BACK' ? 'back' : 'lay'];
  return price != null && (cents(price) ?? 0n) > 101n ? price : null;
}

export function quoteUsable(market: CricketExchangeMarket, selection: CricketExchangeSelection, side: CricketExchangeSide, time = Date.now()) {
  return market.status === 'OPEN' && !!exchangePrice(selection, side)
    && Date.parse(market.closesAt) > time && Date.parse(selection.quote?.expiresAt ?? '') > time;
}

const exchangeLabels = new Map<number, string>();
const marketReads = new Map<string, Promise<CricketExchangeMarket[]>>();
const queuedMarketReads: Array<() => void> = [];
let activeMarketReads = 0;
export const exchangeBetLabel = (selectionId: number) => exchangeLabels.get(selectionId) || `Selection #${selectionId}`;
export function exchangeErrorMessage(error: unknown): string {
  const failure = error as {status?: number; message?: string; messageCode?: string} | null;
  if (failure?.status === 403 || failure?.status === 404 || /\bdisabled\b|Request failed \((?:403|404)\)/i.test(failure?.message ?? '')) {
    return 'Exchange betting is disabled';
  }
  return failure?.message || 'Exchange data unavailable. Please try again.';
}

function requestExchangeMarkets(matchId: string): Promise<CricketExchangeMarket[]> {
  // Bound simultaneous requests when the Arena renders many fixtures at once.
  return new Promise((resolve, reject) => {
    const run = async () => {
      activeMarketReads++;
      try {
        resolve(await api.get<CricketExchangeMarket[]>(`/api/cricket/matches/${encodeURIComponent(matchId)}/markets`));
      } catch (error) {
        reject(error);
      } finally {
        activeMarketReads--;
        queuedMarketReads.shift()?.();
      }
    };
    if (activeMarketReads < 4) void run();
    else queuedMarketReads.push(() => void run());
  });
}

function getExchangeMarkets(matchId: string): Promise<CricketExchangeMarket[]> {
  const pending = marketReads.get(matchId);
  if (pending) return pending;
  const request = requestExchangeMarkets(matchId)
    .then(markets => {
      for (const market of markets) for (const selection of market.selections) {
        exchangeLabels.set(selection.id, `${market.marketType === 'TOSS' ? 'Toss' : 'Match Winner'} · ${selection.name}`);
      }
      return markets;
    })
    .finally(() => marketReads.delete(matchId));
  marketReads.set(matchId, request);
  return request;
}

async function exchangeGet<T>(url: string): Promise<T> {
  const response = await fetch(resolveApiUrl(url), { credentials: 'include', headers: { 'Content-Type': 'application/json' } });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.message || body.detail || `Request failed (${response.status})`);
  if (body.status !== undefined && body.status !== 200) throw new Error(body.message || 'Exchange request failed');
  return (body.data ?? body) as T;
}

// A published fixture can precede the worker's local match. Only local rows have markets.
export type CricketFixture = Omit<CricketMatch, 'markets'> & { markets?: CricketMatch['markets'] };
type Listing<T> = { matches: T[]; total: number; stale?: boolean; error?: string };
type ProviderFixture = Pick<CricketMatch, 'home' | 'away' | 'startTime' | 'matchType' | 'category'> & {
  localId: string; name: string; venue: string; status: string;
};

function getMatches(): Promise<Listing<CricketMatch>>;
function getMatches(category: string): Promise<Listing<CricketFixture>>;
async function getMatches(category?: string): Promise<Listing<CricketFixture>> {
  if (!category) return api.get('/api/cricket/matches');
  const [provider, local] = await Promise.all([
    api.get<Listing<ProviderFixture>>(`/api/cricket/matches/${category.toLowerCase()}`),
    api.get<Listing<CricketMatch>>('/api/cricket/matches').catch(() => {
      console.warn('Cricket match details unavailable. Showing provider fixtures only.');
      return null;
    }),
  ]);
  const existing = new Map<string, CricketMatch>(local?.matches.map(match => [match.id, match]));
  const matches = provider.matches.map(row => {
    const stored = existing.get(row.localId);
    const match = stored?.home.name === row.home.name && stored.away.name === row.away.name ? stored : undefined;
    return {
      ...match, id: row.localId, category: row.category, matchType: row.matchType,
      tournament: row.name, stadium: row.venue, stadiumImage: match?.stadiumImage ?? '',
      statusText: row.status, liveSummary: row.status, startTime: row.startTime,
      home: { ...row.home, code: match?.home.code ?? row.home.code },
      away: { ...row.away, code: match?.away.code ?? row.away.code },
    };
  });
  return { ...provider, matches };
}

export const cricketService = {
  calculateBet(params: { betType: 'BACK' | 'LAY'; stake: string; odds: number }): Promise<{
    liability: number;
    potentialProfit: number;
    maximumLoss: number;
    betType: string;
    stake: number;
    odds: number;
  }> {
    return api.post('/api/cricket/bet/calculate', params);
  },

  getMatches,
  getExchangeMarkets,

  async placeFixedExchangeBet(payload: CricketExchangeBetRequest, userScope: string): Promise<CricketExchangeBet> {
    const command = `cricket.fixedExchange.bet:${userScope}`;
    const key = commandKey(command, payload);
    const bet = await api.post<CricketExchangeBet>('/api/cricket/bets', payload, { 'Idempotency-Key': key });
    completeCommand(command, payload);
    return bet;
  },

  getMyExchangeBets(cursor?: string): Promise<CricketExchangeHistory> {
    const query = new URLSearchParams({ limit: '50' });
    if (cursor) query.set('cursor', cursor);
    return api.get(`/api/cricket/bets/my?${query}`);
  },

  async placeDemoBet(params: {
    marketType: 'MATCH_WINNER';
    selectedTeam: string;
    betType: 'BACK' | 'LAY';
    betAmount: number;
    odds: number;
    idempotencyKey: string;
  }): Promise<{ demo: boolean; message: string; betId: string }> {
    return api.post('/api/cricket/demo/bets', params);
  },

  async getMatchById(matchId: string): Promise<CricketMatch> {
    return api.get(`/api/cricket/match/${matchId}`);
  },

  async getFantasyData(matchId: string): Promise<{
    matchId: string;
    fantasyEnabled: boolean;
    squad: any;
    scorecard: any;
    points: any;
    syncedAt: string | null;
    nextRefreshAt: string | null;
    errors: Record<string, string>;
  }> {
    return api.get(`/api/cricket/match/${encodeURIComponent(matchId)}/fantasy`);
  },

  async placeBet(params: {
    matchId: string;
    marketType: 'TOSS_WINNER' | 'MATCH_WINNER';
    selectedTeam: string;
    odds: number;
    betType: 'BACK' | 'LAY';
    betAmount: number;
    idempotencyKey?: string;
  }): Promise<CricketBetResult> {
    const logicalPayload = { ...params, idempotencyKey: undefined };
    const key = commandKey('cricket.bet', logicalPayload);
    const result = await api.post('/api/cricket/bet', { ...params, idempotencyKey: key }, { 'Idempotency-Key': key });
    completeCommand('cricket.bet', logicalPayload);
    return result;
  },

  async getMyBets(marketType?: string, status?: string): Promise<{ bets: CricketBetItem[]; total: number }> {
    const params = new URLSearchParams();
    if (marketType && marketType !== 'ALL') params.append('marketType', marketType);
    if (status && status !== 'ALL') params.append('status', status);
    const qs = params.toString() ? `?${params.toString()}` : '';
    return api.get(`/api/cricket/my-bets${qs}`);
  },

  async syncMatches(): Promise<{ success: boolean; syncedCount: number; updatedCount: number; fromCache?: boolean; providerConfigured?: boolean; providerInfo?: { hitsToday?: number; hitsLimit?: number }; message: string }> {
    return api.post('/api/cricket/sync');
  },

  async getExchangeBook(matchId: string): Promise<ExchangeBook> {
    return exchangeGet(`/api/cricket/exchange/markets/${encodeURIComponent(matchId)}/book`);
  },

  async getExchangeOrders(matchId: string): Promise<ExchangeOrder[]> {
    return exchangeGet(`/api/cricket/exchange/orders?match_id=${encodeURIComponent(matchId)}&status=OPEN&limit=100`);
  },

  async placeExchangeOrder(payload: { match_id: string; market_type: string; selection: string; side: 'BACK' | 'LAY'; price: string; stake: string; time_in_force: 'GTC' | 'IOC' | 'FOK' }, idempotencyKey: string): Promise<ExchangeOrder> {
    return api.post('/api/cricket/exchange/orders', payload, { 'Idempotency-Key': idempotencyKey });
  },

  async cancelExchangeOrder(orderId: number): Promise<ExchangeOrder> {
    return api.post(`/api/cricket/exchange/orders/${orderId}/cancel`);
  }
};
