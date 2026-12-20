import { api } from './api';

const ROOT = '/api/v1/road-crossing';

export interface RoadRuleset {
  id: string;
  difficulty: string;
  version: number;
  hash: string;
  lane_count: number;
  multipliers_bps: number[];
  minimum_stake_minor: number;
  maximum_stake_minor: number;
  stake_increment_minor: number;
  quick_stakes_minor: number[];
  maximum_gross_payout_minor: number;
  target_rtp_bps: number;
  conditional_survival: Array<{ numerator: number; denominator: number; probability_bps: number }>;
  approvalStatus: string;
}

export interface RoadSnapshot {
  roundId: string;
  version: number;
  status: 'COMMITTED' | 'ACTIVE' | 'LOST' | 'FINISHED' | 'CASHED_OUT' | 'REFUNDED' | 'EXPIRED' | 'REVIEW_REQUIRED';
  reason: string | null;
  rulesetId: string;
  rulesHash: string;
  difficulty: string;
  currency: string;
  stakeMinor: number | null;
  lastSafeLane: number;
  attemptedLane: number | null;
  currentMultiplierBps: number | null;
  nextMultiplierBps: number | null;
  cashoutMinor: number | null;
  grossPaidMinor: number | null;
  refundMinor: number;
  netMinor: number | null;
  availableActions: string[];
  serverTime: string;
  expiresAt: string | null;
  settledAt: string | null;
  availableCashMinor: number | null;
  walletVersion: number | null;
}

export interface RoadConfig {
  gameId: string;
  currency: string;
  available: boolean;
  wageringEnabled: boolean;
  availabilityReason: string | null;
  ruleset: RoadRuleset | null;
}

export interface RoadState {
  gameId: string;
  wageringEnabled: boolean;
  availabilityReason: string | null;
  serverTime: string;
  currency: string;
  cashBalanceMinor: number;
  walletVersion: number;
  activeRound: RoadSnapshot | null;
  recentRounds: RoadSnapshot[];
}

export interface RoadCommitment {
  roundId: string;
  version: number;
  rulesetId: string;
  rulesHash: string;
  nonce: string;
  commitment: string;
  commitmentReceipt: Record<string, unknown>;
  expiresAt: string;
}

export const roadCrossingService = {
  config: () => api.get<RoadConfig>(`${ROOT}/config`),
  state: () => api.get<RoadState>(`${ROOT}/state`),
  commitment: (difficulty: string, key: string) => api.post<RoadCommitment>(`${ROOT}/commitments`, { difficulty }, { 'Idempotency-Key': key }),
  play: (id: string, body: { expected_version: number; rules_hash: string; stake_minor: number; client_seed: string }, key: string) =>
    api.post<RoadSnapshot>(`${ROOT}/rounds/${encodeURIComponent(id)}/play`, body, { 'Idempotency-Key': key }),
  advance: (id: string, version: number, key: string) =>
    api.post<RoadSnapshot>(`${ROOT}/rounds/${encodeURIComponent(id)}/advance`, { expected_version: version }, { 'Idempotency-Key': key }),
  cashout: (id: string, version: number, key: string) =>
    api.post<RoadSnapshot>(`${ROOT}/rounds/${encodeURIComponent(id)}/cashout`, { expected_version: version }, { 'Idempotency-Key': key }),
  returnStake: (id: string, version: number, key: string) =>
    api.post<RoadSnapshot>(`${ROOT}/rounds/${encodeURIComponent(id)}/return`, { expected_version: version }, { 'Idempotency-Key': key }),
  round: (id: string) => api.get<RoadSnapshot>(`${ROOT}/rounds/${encodeURIComponent(id)}`),
  proof: (id: string) => api.get<Record<string, unknown>>(`${ROOT}/rounds/${encodeURIComponent(id)}/proof`),
  history: () => api.get<{ items: RoadSnapshot[]; nextCursor: string | null; hasMore: boolean }>(`${ROOT}/history?limit=20`),
  liveWins: () => api.get<{ wins: Array<{ id: string; username: string; amount: number; settledAt: string }> }>(`${ROOT}/live-wins`),
};
