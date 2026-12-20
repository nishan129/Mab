export type MiniRoulettePosition = {
  type: 'straight' | 'split' | 'corner' | 'outside';
  numbers: number[];
  multiplier_milli: number;
};

export type MiniRouletteConfig = {
  game_id: 'mini_roulette';
  version: number;
  currency: 'INR';
  min_bet_minor: number;
  max_total_minor: number;
  chips_rupees: number[];
  wheel: number[];
  red_numbers: number[];
  positions: Record<string, MiniRoulettePosition>;
  config_hash: string;
  fairness: {
    outcome_algorithm: 'HMAC-SHA256/REJECTION-SAMPLING-v1';
    commitment_algorithm: 'SHA-256';
    signature_algorithm: 'Ed25519';
    public_key: string;
    key_id: string;
  };
  wagering_enabled: boolean;
  availability: 'OPEN' | 'PAUSED';
  unavailable_reason?: string | null;
};

export type MiniRouletteBet = {
  positionId: string;
  betType: string;
  numbers: number[];
  stakeMinor: number;
  stake: string;
  won: boolean | null;
  payoutMinor: number;
  payout: string;
};

export type MiniRouletteRound = {
  roundId: string;
  commitmentId?: string;
  commitment?: string;
  commitmentProof?: Record<string, unknown>;
  nonce?: number;
  configVersion?: number;
  configHash?: string;
  expiresAt?: string | null;
  serverTime?: string;
  acceptedAt?: string | null;
  settledAt?: string | null;
  status: 'COMMITTED' | 'ACCEPTED' | 'SETTLED' | 'REFUNDED' | 'EXPIRED' | 'REVIEW_REQUIRED';
  currency?: 'INR';
  totalStakeMinor?: number;
  totalStake?: string;
  winningNumber?: number | null;
  colour?: 'red' | 'black' | null;
  grossPayoutMinor?: number;
  grossPayout?: string;
  netResultMinor?: number;
  bets?: MiniRouletteBet[];
  proof?: Record<string, unknown>;
};

export type MiniRouletteState = {
  game_id: 'mini_roulette';
  wagering_enabled: boolean;
  availability?: 'OPEN' | 'PAUSED';
  unavailable_reason?: string | null;
  server_time?: string;
  currency: 'INR';
  cash_balance: string;
  wallet_version: number;
  active_round: MiniRouletteRound | null;
  history: MiniRouletteRound[];
};
