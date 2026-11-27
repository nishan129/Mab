import { api } from './api';

export interface DepositLimits {
  dailyDepositLimit?: number;
  weeklyDepositLimit?: number;
  monthlyDepositLimit?: number;
  dailyLossLimit?: number;
  sessionTimeLimitMinutes?: number;
}

export const complianceService = {
  async setLimits(limits: DepositLimits): Promise<any> {
    return api.post('/api/compliance/limits', limits);
  },

  async applySelfExclusion(durationDays: number | null, reason?: string): Promise<{ isPermanent: boolean; endAt: string }> {
    return api.post('/api/compliance/self-exclusion', { durationDays, reason });
  },

  async verifyAge(birthYear: number): Promise<any> {
    return api.post('/api/compliance/verify-age', { birthYear });
  },

  async checkJurisdiction(state: string): Promise<{ permitted: boolean; state: string }> {
    return api.post('/api/compliance/jurisdiction-check', { state });
  }
};
