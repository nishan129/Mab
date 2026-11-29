import { api } from './api';
import { CricketMatch, CricketBetResult, CricketBetItem } from '../types';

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
    return api.post('/api/cricket/bet', params);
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
  }
};
