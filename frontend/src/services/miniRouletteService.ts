import { api } from './api';
import { MiniRouletteConfig, MiniRouletteRound, MiniRouletteState } from '../types/miniRoulette';

const ROOT = '/api/v1/mini-roulette';
const REQUEST_TIMEOUT_MS = 15000;

function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  return api.request<T>(`${ROOT}${path}`, {
    ...options,
    signal: controller.signal,
  }).finally(() => window.clearTimeout(timeout));
}

export const miniRouletteService = {
  getConfig(): Promise<MiniRouletteConfig> {
    return request('/config');
  },

  getState(): Promise<MiniRouletteState> {
    return request('/state');
  },

  createCommitment(idempotencyKey: string): Promise<MiniRouletteRound> {
    return request('/commitments', { method: 'POST', headers: { 'Idempotency-Key': idempotencyKey } });
  },

  spin(payload: {
    round_id: string;
    commitment_id: string;
    client_seed: string;
    bets: { position_id: string; stake_minor: number }[];
  }, idempotencyKey: string): Promise<MiniRouletteRound> {
    return request('/spins', {
      method: 'POST', body: JSON.stringify(payload), headers: { 'Idempotency-Key': idempotencyKey },
    });
  },

  getRound(roundId: string): Promise<MiniRouletteRound> {
    return request(`/rounds/${encodeURIComponent(roundId)}`);
  },

  getProof(roundId: string): Promise<Record<string, unknown>> {
    return request(`/rounds/${encodeURIComponent(roundId)}/proof`);
  },
};
