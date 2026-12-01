import { api } from './api';
import { observeServerTime } from './serverClock';
import { completeBetSubmission, idempotencyKeyForBet } from './lotteryBetIdempotency';

export interface LotteryPeriod {
  id: number;
  gameType: string;
  issueNumber: string;
  remainingSeconds: number;
  totalSeconds: number;
  status: string;
  serverTime: number;
  serverTimeOffset?: number;
  periodEnd?: number;
  seedCommitment?: string | null;
  lastResult?: { issueNumber: string; number: number; color: string; size: string; time: string } | null;
  markets: LotteryMarket[];
}

export interface LotteryMarketChoice {
  value: string;
  label: string;
  multiplier: string;
}

export interface LotteryMarket {
  betType: string;
  label: string;
  choices: LotteryMarketChoice[];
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
  current: async (gameType: string) => {
    const startedAt = Date.now();
    const period = await api.get<LotteryPeriod>(`/api/v1/lottery/current-period?gameType=${encodeURIComponent(gameType)}`);
    const receivedAt = Date.now();
    observeServerTime(period.serverTime, startedAt, receivedAt);
    return { ...period, serverTimeOffset: period.serverTime - receivedAt };
  },
  history: (gameType: string) => api.get<LotteryHistoryItem[]>(`/api/v1/lottery/history?gameType=${encodeURIComponent(gameType)}&limit=100`),
  myBets: (gameType: string) => api.get<LotteryMyBet[]>(`/api/v1/lottery/my-bets?gameType=${encodeURIComponent(gameType)}&limit=50`),
  trend: (gameType: string) => api.get<unknown>(`/api/v1/lottery/trend?gameType=${encodeURIComponent(gameType)}`),
  placeBet: async (payload: { gameType: string; issueNumber: string; betType: string; betSelect: string; amount: string; multiple: string }) => {
    const idempotencyKey = idempotencyKeyForBet(payload);
    const result = await api.post<LotteryBetReceipt>('/api/v1/lottery/bet', payload, {
      'X-Idempotency-Key': idempotencyKey,
    });
    completeBetSubmission(payload);
    return result;
  },
};
