import { api } from './api';
import { resolveApiUrl } from './endpointConfig';

export type AviatorSlotPayload = { slot: 1 | 2; round_id: number; idempotency_key: string };
export type AviatorBetPayload = AviatorSlotPayload & { amount: number; auto_cashout?: number | null };
type AviatorCashoutPayload = { slot: 1 | 2; rid: number; idempotency_key: string };
export type AviatorAutoPayload = { slot: 1 | 2; amount: number; auto_cashout?: number | null } & {
  enabled: boolean;
  stop_on_win?: number | null;
  stop_on_loss?: number | null;
  rounds?: number | null;
};

const AVIATOR_API = resolveApiUrl('/api/aviator');

export const aviatorService = {
  wsTicket: () => api.get<{ ticket: string }>(`${AVIATOR_API}/ws-ticket`),
  state: () => api.get<any>(`${AVIATOR_API}/state`),
  bet: (payload: AviatorBetPayload) => api.post<any>(`${AVIATOR_API}/bet`, payload),
  cancel: (payload: AviatorSlotPayload) => api.post<any>(`${AVIATOR_API}/cancel`, payload),
  cashout: (payload: AviatorCashoutPayload) => api.post<any>(`${AVIATOR_API}/cashout`, payload),
  setAuto: (payload: AviatorAutoPayload) => api.post<any>(`${AVIATOR_API}/auto-bet`, payload),
  history: () => api.get<any>(`${AVIATOR_API}/history`),
  myBets: () => api.get<any>(`${AVIATOR_API}/my-bets`),
  top: (period: 'day' | 'month') => api.get<any>(`${AVIATOR_API}/top?period=${period}`),
  verify: (roundId: number) => api.get<any>(`${AVIATOR_API}/round/${roundId}/verify`),
};
