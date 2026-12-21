import { api } from './api';

const ROOT = '/api/v1/road-crossing';
export type RoadMode = 'FREE_PLAY' | 'PAY';

export interface RoadRuleset {
  id: string;
  difficulty: string;
  version: number;
  hash: string;
  lane_count: number;
  multipliers_bps: number[];
  lane_scores?: number[];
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
  mode?: RoadMode;
  score?: number;
  laneScores?: number[];
  roundId: string;
  version: number;
  status: 'COMMITTED' | 'ACTIVE' | 'LOST' | 'FINISHED' | 'CASHED_OUT' | 'REFUNDED' | 'EXPIRED' | 'REVIEW_REQUIRED';
  reason: string | null;
  rulesetId: string;
  rulesHash: string;
  difficulty: string;
  currency: string | null;
  multipliersBps: number[];
  stakeMinor: number | null;
  lastSafeLane: number;
  attemptedLane: number | null;
  currentMultiplierBps: number | null;
  nextMultiplierBps: number | null;
  cashoutMinor: number | null;
  grossPaidMinor: number | null;
  refundMinor: number | null;
  netMinor: number | null;
  availableActions: string[];
  serverTime: string;
  expiresAt: string | null;
  settledAt: string | null;
  availableCashMinor: number | null;
  walletBalanceMinor?: number | null;
  walletVersion: number | null;
}

export interface RoadConfig {
  gameId: string;
  mode: RoadMode;
  rulesets?: RoadRuleset[];
  currency: string | null;
  freePlayEnabled?: boolean;
  available: boolean;
  wageringEnabled: boolean;
  availabilityReason: string | null;
  serverTime: string;
  ruleset: RoadRuleset | null;
}

export interface RoadState {
  gameId: string;
  mode: RoadMode;
  activeMode?: RoadMode | null;
  bestScore?: number;
  freePlayEnabled?: boolean;
  wageringEnabled: boolean;
  availabilityReason: string | null;
  serverTime: string;
  currency: string | null;
  cashBalanceMinor: number | null;
  walletBalanceMinor?: number | null;
  walletVersion: number | null;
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

export interface RoadPlayBody {
  expected_version: number;
  rules_hash: string;
  stake_minor: number;
  client_seed: string;
}

export type FreeRoadPlayBody = Omit<RoadPlayBody, 'stake_minor'>;

export interface RoadHistory {
  items: RoadSnapshot[];
  nextCursor: string | null;
  hasMore: boolean;
}

export interface RoadAdminRuleset {
  id: string;
  difficulty: string;
  version: number;
  hash: string;
  status: 'DRAFT' | 'PENDING_APPROVAL' | 'ACTIVE' | 'PAUSED' | 'RETIRED';
  submittedBy: number | null;
  approvedBy: number | null;
  submittedAt: string | null;
  approvedAt: string | null;
  terms: Record<string, unknown>;
}

export interface RoadAdminStatus {
  gameStatus: string | null;
  wageringConfigured: boolean;
  wageringEnabled: boolean;
  availabilityReason: string | null;
  rulesets: RoadAdminRuleset[];
}

async function request<T>(path: string, options: RequestInit): Promise<T> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), 15000);
  try {
    return await api.request<T>(`${ROOT}${path}`, { ...options, signal: controller.signal });
  } finally {
    window.clearTimeout(timer);
  }
}
const get = <T>(path: string) => request<T>(path, { method: 'GET', cache: 'no-store' });
const post = <T>(path: string, body: unknown, key: string) => request<T>(path, {
  method: 'POST', body: JSON.stringify(body), headers: { 'Idempotency-Key': key },
});

export const roadCrossingService = {
  adminStatus: () => get<RoadAdminStatus>('/admin/rulesets'),
  submitRuleset: (id: string, reason: string) => request<{ status: string }>(`/admin/rulesets/${encodeURIComponent(id)}/submit`, {
    method: 'POST', body: JSON.stringify({ reason }),
  }),
  approveRuleset: (id: string, reason: string) => request<{ status: string }>(`/admin/rulesets/${encodeURIComponent(id)}/approve`, {
    method: 'POST', body: JSON.stringify({ reason }),
  }),
  config: (mode: RoadMode) => get<RoadConfig>(`/config?mode=${mode}`),
  state: (mode: RoadMode) => get<RoadState>(`/state?mode=${mode}`),
  commitment: (difficulty: string, key: string) => post<RoadCommitment>('/commitments', { difficulty }, key),
  freeCommitment: (key: string) => post<RoadCommitment>('/free/commitments', { difficulty: 'free' }, key),
  play: (id: string, body: RoadPlayBody, key: string) =>
    post<RoadSnapshot>(`/rounds/${encodeURIComponent(id)}/play`, body, key),
  freePlay: (id: string, body: FreeRoadPlayBody, key: string) =>
    post<RoadSnapshot>(`/free/rounds/${encodeURIComponent(id)}/play`, body, key),
  freeAdvance: (id: string, version: number, key: string) =>
    post<RoadSnapshot>(`/free/rounds/${encodeURIComponent(id)}/advance`, { expected_version: version }, key),
  freeStop: (id: string, version: number, key: string) =>
    post<RoadSnapshot>(`/free/rounds/${encodeURIComponent(id)}/stop`, { expected_version: version }, key),
  advance: (id: string, version: number, key: string) =>
    post<RoadSnapshot>(`/rounds/${encodeURIComponent(id)}/advance`, { expected_version: version }, key),
  cashout: (id: string, version: number, key: string) =>
    post<RoadSnapshot>(`/rounds/${encodeURIComponent(id)}/cashout`, { expected_version: version }, key),
  returnStake: (id: string, version: number, key: string) =>
    post<RoadSnapshot>(`/rounds/${encodeURIComponent(id)}/return`, { expected_version: version }, key),
  round: (id: string) => get<RoadSnapshot>(`/rounds/${encodeURIComponent(id)}`),
  proof: (id: string) => get<Record<string, unknown>>(`/rounds/${encodeURIComponent(id)}/proof`),
  history: (mode: RoadMode, cursor?: string) => get<RoadHistory>(`/history?${new URLSearchParams({ mode, limit: '20', ...(cursor ? { cursor } : {}) })}`),
  liveWins: () => get<{ wins: Array<{ id: string; username: string; amount: number; settledAt: string }> }>('/live-wins?mode=PAY'),
};
