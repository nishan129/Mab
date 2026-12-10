import { api } from './api';

export type AviatorBetPayload = { slot: 1 | 2; amount: number; auto_cashout?: number | null; idempotency_key: string };
export type AviatorSlotPayload = { slot: 1 | 2; rid?: number; idempotency_key: string };
export type AviatorAutoPayload = { slot: 1 | 2; amount: number; auto_cashout?: number | null } & {
  enabled: boolean;
  stop_on_win?: number | null;
  stop_on_loss?: number | null;
  rounds?: number | null;
};

const AVIATOR_API_ORIGIN = (import.meta.env.VITE_API_URL || '').replace(/\/+$/, '');
const AVIATOR_API = `${AVIATOR_API_ORIGIN}/api/aviator`;

export const aviatorService = {
  wsTicket: () => api.get<{ ticket: string }>(`${AVIATOR_API}/ws-ticket`),
  state: () => api.get<any>(`${AVIATOR_API}/state`),
  bet: (payload: AviatorBetPayload) => api.post<any>(`${AVIATOR_API}/bet`, payload),
  cancel: (payload: AviatorSlotPayload) => api.post<any>(`${AVIATOR_API}/cancel`, payload),
  cashout: (payload: AviatorSlotPayload) => api.post<any>(`${AVIATOR_API}/cashout`, payload),
  setAuto: (payload: AviatorAutoPayload) => api.post<any>(`${AVIATOR_API}/auto-bet`, payload),
  history: () => api.get<any>(`${AVIATOR_API}/history`),
  myBets: () => api.get<any>(`${AVIATOR_API}/my-bets`),
  top: (period: 'day' | 'month') => api.get<any>(`${AVIATOR_API}/top?period=${period}`),
  verify: (roundId: number) => api.get<any>(`${AVIATOR_API}/round/${roundId}/verify`),
};
