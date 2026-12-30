import { api } from './api';
import { VipConfig } from '../types';

export interface UserVipDetail {
  userId: number;
  currentLevel: number;
  currentExperience: number;
  nextLevelExperience: number;
  levelProgressPercent?: number;
  dailyCashBackAvailable: number;
  monthlyCashBackAvailable: number;
}

export const vipService = {
  async getVipLevel(): Promise<UserVipDetail> {
    return api.post<UserVipDetail>('/api/vip/getVipLevel', {});
  },

  async getVipConfigs(): Promise<VipConfig[]> {
    return api.get<VipConfig[]>('/api/vip/getVipLevelConfig');
  },

  async getRewards(): Promise<{ upgradeReward: number; dailyCashback: number; monthlyCashback: number }> {
    return api.post('/api/vip/get/vip/reward', {});
  },

  async claimReward(type: 'UPGRADE' | 'DAILY' | 'MONTHLY'): Promise<{ claimedAmount: number; alreadyClaimed: boolean; rewardType: string; message: string }> {
    return api.post('/api/vip/col/vip/reward', { type });
  },

  async getMoneyPot(): Promise<{ accumulated: number; unlockLevel: number; canClaim: boolean }> {
    return api.post('/api/vip/moneyPot/info', {});
  },

  async claimMoneyPot(): Promise<{ claimed: number }> {
    return api.post('/api/vip/moneyPot/claim', {});
  }
};
