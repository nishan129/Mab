import { api } from './api';

export type AviatorBetPayload = { slot: 1 | 2; amount: number; auto_cashout?: number | null; idempotency_key: string };
export type AviatorSlotPayload = { slot: 1 | 2; idempotency_key: string };
export type AviatorAutoPayload = { slot: 1 | 2; amount: number; auto_cashout?: number | null } & {
  enabled: boolean;
  stop_on_win?: number | null;
  stop_on_loss?: number | null;
  rounds?: number | null;
};

export const aviatorService = {
  wsTicket: () => api.get<{ ticket: string }>('/api/v1/aviator/ws-ticket'),
  state: () => api.get<any>('/api/v1/aviator/state'),
  bet: (payload: AviatorBetPayload) => api.post<any>('/api/v1/aviator/bet', payload),
  cancel: (payload: AviatorSlotPayload) => api.post<any>('/api/v1/aviator/cancel', payload),
  cashout: (payload: AviatorSlotPayload) => api.post<any>('/api/v1/aviator/cashout', payload),
  setAuto: (payload: AviatorAutoPayload) => api.post<any>('/api/v1/aviator/auto-bet', payload),
  history: () => api.get<any>('/api/v1/aviator/history'),
  myBets: () => api.get<any>('/api/v1/aviator/my-bets'),
  top: (period: 'day' | 'month') => api.get<any>(`/api/v1/aviator/top?period=${period}`),
  verify: (roundId: number) => api.get<any>(`/api/v1/aviator/round/${roundId}/verify`),
};
