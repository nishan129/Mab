import { api } from './api';
import { GameItem, BetHistoryItem } from '../types';

export interface HomeGroupConfig {
  groupId: string;
  title: string;
  icon: string;
  games: GameItem[];
}

export interface HomeBanner {
  id: number;
  imageUrl: string;
  title: string;
  link: string;
}

export interface PlayResult {
  gameId: string;
  betAmount: number;
  winAmount: number;
  multiplier: number;
  balance?: number;
  walletBalance?: number;
  cashBalance?: number;
  bonusBalance?: number;
  details?: any;
  actionData?: any;
  resultData?: any;
}

export const gameService = {
  async getGameList(params?: { category?: string; provider?: string; search?: string }): Promise<{ games: GameItem[]; total: number }> {
    return api.post('/api/get/game/list', params || {});
  },

  async getHomeGroupConfig(): Promise<HomeGroupConfig[]> {
    return api.post('/api/home/res/load/home/group/config', {});
  },

  async getHomeBanners(): Promise<HomeBanner[]> {
    return api.post('/api/home/res/load/home/banners', {});
  },

  async launchGame(gameId: string, language: string = 'en'): Promise<{ gameUrl: string; token: string }> {
    return api.post('/api/og/game/url', { gameId, language });
  },

  async playGame(params: {
    gameId: string;
    betAmount: number;
    action?: string;
    targetMultiplier?: number;
    cashBet?: number;
    bonusBet?: number;
    actionData?: any;
  }): Promise<PlayResult> {
    const payload = {
      gameId: params.gameId,
      betAmount: params.betAmount,
      action: params.action || params.actionData?.type || 'SPIN',
      targetMultiplier: params.targetMultiplier || (params.actionData?.targetMultiplier ?? 2.0)
    };
    const res = await api.post<any>('/api/games/play', payload);
    return {
      gameId: res.gameId,
      betAmount: res.betAmount,
      winAmount: res.winAmount,
      multiplier: res.multiplier,
      balance: res.balance,
      walletBalance: res.balance,
      cashBalance: res.balance,
      bonusBalance: 0,
      details: res.details,
      resultData: res.details || { multiplier: res.multiplier, winAmount: res.winAmount },
      actionData: payload
    };
  },

  async getBetHistory(status: 'ALL' | 'WIN' | 'LOSS' | 'PENDING' | 'REFUNDED' = 'ALL', page: number = 1, pageSize: number = 20): Promise<{ historyList: BetHistoryItem[]; finished: boolean; page: number; pageSize: number; totalCount: number }> {
    return api.post('/api/account/bets/hist2', { status, page, pageSize });
  }
};
