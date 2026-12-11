import { api } from './api';
import { CricketMatch, CricketBetResult, CricketBetItem } from '../types';
import { commandKey, completeCommand } from './commandIdempotency';
import { resolveApiUrl } from './endpointConfig';

export type ExchangeBook = { matchId: string; marketType: string; version: number; status: string; back: Array<{ price: string; availableSize: string }>; lay: Array<{ price: string; availableSize: string }> };
export type ExchangeOrder = { id: number; orderUuid: string; status: string; matchedStake: string; unmatchedStake: string; averageMatchedPrice: string | null; liability: string; potentialProfit: string; balances?: { cash: string; bonus: string } | null };

async function exchangeGet<T>(url: string): Promise<T> {
  const response = await fetch(resolveApiUrl(url), { credentials: 'include', headers: { 'Content-Type': 'application/json' } });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.message || body.detail || `Request failed (${response.status})`);
  if (body.status !== undefined && body.status !== 200) throw new Error(body.message || 'Exchange request failed');
  return (body.data ?? body) as T;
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

  async getMatches(category?: string): Promise<{ matches: CricketMatch[]; total: number }> {
    const query = category && category !== 'ALL' ? `?category=${category}` : '';
    return api.get(`/api/cricket/matches${query}`);
  },

  async getDemoMatch(): Promise<CricketMatch> {
    return api.get('/api/cricket/demo/match');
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
