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

  async launchGame(gameId: string, language: string = 'en'): Promise<unknown> {
    return api.post('/api/og/game/url', { gameId, language });
  },

  async playGame(params: {
    gameId: string;
    betAmount: number;
  }): Promise<unknown> {
    return api.post('/api/games/play', params);
  },

  async getBetHistory(status: 'ALL' | 'WIN' | 'LOSS' | 'PENDING' | 'REFUNDED' = 'ALL', page: number = 1, pageSize: number = 20): Promise<{ historyList: BetHistoryItem[]; finished: boolean; page: number; pageSize: number; totalCount: number }> {
    return api.post('/api/account/bets/hist2', { status, page, pageSize });
  }
};
