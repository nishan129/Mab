import { api } from './api';

export interface LotteryPeriod {
  id: number;
  gameType: string;
  issueNumber: string;
  remainingSeconds: number;
  totalSeconds: number;
  status: string;
  serverTime: number;
  seedCommitment?: string | null;
  lastResult?: { issueNumber: string; number: number; color: string; size: string; time: string } | null;
}

export interface LotteryHistoryItem {
  issueNumber: string;
  number: number;
  color: string;
  size: string;
  extraData?: string | null;
  seedCommitment?: string | null;
  serverSeed?: string | null;
  time: string;
}

export interface LotteryMyBet {
  betId: number;
  issueNumber: string;
  gameType: string;
  betType: string;
  betSelect: string;
  betAmount: number;
  winAmount: number;
  status: string;
  placedAt: string;
}

export interface LotteryBetReceipt {
  betId: number;
  issueNumber: string;
  gameType: string;
  betSelect: string;
  grossAmount: number;
  feeAmount: number;
  netAmount: number;
  status: string;
  balance: number;
}

export const lotteryService = {
  current: (gameType: string) => api.get<LotteryPeriod>(`/api/v1/lottery/current-period?gameType=${gameType}`),
  history: (gameType: string) => api.get<LotteryHistoryItem[]>(`/api/v1/lottery/history?gameType=${gameType}&limit=20`),
  myBets: (gameType: string) => api.get<LotteryMyBet[]>(`/api/v1/lottery/my-bets?gameType=${gameType}&limit=50`),
  trend: (gameType: string) => api.get<any>(`/api/v1/lottery/trend?gameType=${gameType}`),
  placeBet: (payload: { gameType: string; issueNumber: string; betType: string; betSelect: string; amount: number; multiple: number }) =>
    api.post<LotteryBetReceipt>('/api/v1/lottery/bet', payload, { 'X-Idempotency-Key': crypto.randomUUID() }),
};
