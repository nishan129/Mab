import { api } from './api';
import { commandKey, completeCommand } from './commandIdempotency';
import { FantasyMatchCard } from '../types';

export const fantasyService = {
  async getPublicLobby(currencyCode: string = 'INR'): Promise<FantasyMatchCard[]> {
    const res = await api.get(`/api/merchant/v2/lobby-card?currencyCode=${currencyCode}`);
    return res || [];
  },

  async joinContest(params: {
    matchId?: string;
    megaPoolId?: string;
    contestId?: string;
    teamName?: string;
    playerIds?: string[];
    team?: string[];
    captainId?: string;
    captain?: string;
    viceCaptainId?: string;
    viceCaptain?: string;
  }): Promise<{ entryId: string; feePaid: number; teamName: string; status: string }> {
    const payload = {
      contestId: params.contestId || params.megaPoolId || 'pool_mega_100k',
      team: params.team || params.playerIds || ['IND_1', 'IND_2', 'IND_3', 'AUS_1', 'AUS_2'],
      captain: params.captain || params.captainId || 'IND_1',
      viceCaptain: params.viceCaptain || params.viceCaptainId || 'AUS_1'
    };
    return api.post('/api/merchant/v2/lobby-card', payload);
  },

  async spinFreePass(): Promise<{ prize: string; amount: number; message: string }> {
    const result = await api.post<{ prize: string; amount: number; message: string }>(
      '/api/og/game/dream11/free-pass/spin', {}, {
        'Idempotency-Key': commandKey('fantasy.free-pass.spin', {})
      });
    completeCommand('fantasy.free-pass.spin', {});
    return result;
  }
};
