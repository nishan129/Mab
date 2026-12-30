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
    const query = new URLSearchParams();
    if (params?.category) query.set('category', params.category);
    if (params?.provider) query.set('provider', params.provider);
    if (params?.search) query.set('search', params.search);
    return api.get('/api/get/game/list' + (query.size ? '?' + query : ''));
  },

  async getHomeGroupConfig(): Promise<HomeGroupConfig[]> {
    return api.post('/api/home/res/load/home/group/config', {});
  },

  async getHomeBanners(): Promise<HomeBanner[]> {
    return api.post('/api/home/res/load/home/banners', {});
  },

  async getBetHistory(status: 'ALL' | 'WIN' | 'LOSS' | 'PENDING' | 'REFUNDED' = 'ALL', page: number = 1, pageSize: number = 20): Promise<{ historyList: BetHistoryItem[]; finished: boolean; page: number; pageSize: number; totalCount: number }> {
    return api.post('/api/account/bets/hist2', { status, page, pageSize });
  }
};
