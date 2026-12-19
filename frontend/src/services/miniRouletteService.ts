import { api } from './api';
import { MiniRouletteConfig, MiniRouletteRound, MiniRouletteState } from '../types/miniRoulette';

const ROOT = '/api/v1/mini-roulette';

export const miniRouletteService = {
  getConfig(): Promise<MiniRouletteConfig> {
    return api.get(`${ROOT}/config`);
  },

  getState(): Promise<MiniRouletteState> {
    return api.get(`${ROOT}/state`);
  },

  createCommitment(idempotencyKey: string): Promise<MiniRouletteRound> {
    return api.post(`${ROOT}/commitments`, undefined, { 'Idempotency-Key': idempotencyKey });
  },

  spin(payload: {
    round_id: string;
    commitment_id: string;
    client_seed: string;
    bets: { position_id: string; stake_minor: number }[];
  }, idempotencyKey: string): Promise<MiniRouletteRound> {
    return api.post(`${ROOT}/spins`, payload, { 'Idempotency-Key': idempotencyKey });
  },

  getRound(roundId: string): Promise<MiniRouletteRound> {
    return api.get(`${ROOT}/rounds/${encodeURIComponent(roundId)}`);
  },

  getProof(roundId: string): Promise<Record<string, unknown>> {
    return api.get(`${ROOT}/rounds/${encodeURIComponent(roundId)}/proof`);
  },
};
