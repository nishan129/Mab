export interface ApiResponse<T = any> {
  status: number;
  message?: string;
  messageCode?: string;
  data?: T;
}

export interface VipInfo {
  vipLevel: number;
  experience: number;
  dailyCashBack: number;
  monthlyCashBack: number;
}

export interface WalletSnapshot {
  balance: number;
  cash: number;
  bonus: number;
  deposit: number;
  wagerReq?: number;
  gullak?: number;
  vip: VipInfo;
}

export interface User {
  userId: number;
  mobile?: string;
  email?: string;
  nickName?: string;
  head: string;
  status: 'ACTIVE' | 'RESTRICTED' | 'BANNED';
  role: 'PLAYER' | 'ADMIN' | 'SUPER_ADMIN';
  aid?: string;
  createTime: number;
  info: WalletSnapshot;
}

export interface AuthData {
  acn: string;
  acv: string;
  userId: number;
  role: 'PLAYER' | 'ADMIN' | 'SUPER_ADMIN';
  mobile?: string;
  nickName?: string;
  head: string;
  info: WalletSnapshot;
}

export interface GameItem {
  gameId: string;
  gameName: string;
  provider: string;
  category: string;
  iconUrl?: string;
  isHot: boolean;
  isNew: boolean;
  minBet: number;
  maxBet: number;
  rtp: number;
  playMode?: 'FREE_PLAY';
}

export interface FantasyMatchCard {
  variant: string;
  match: {
    matchId: string;
    displayName: string;
    competitionName: string;
    startAt: number;
    isLineup: boolean;
    home: { shortName: string; logoUrl?: string };
    away: { shortName: string; logoUrl?: string };
  };
  mega: {
    megaPoolId: string;
    currentPrizePool: { amount: string; currencyCode: string };
    maxPrizePool: { amount: string; currencyCode: string };
    entryFee: { amount: string; currencyCode: string };
    firstPlacePrize: { amount: string; currencyCode: string };
    filledSpots: number;
    currentCapacity: number;
    maxSpots: number;
    capacitys: number[];
  };
  registrationClosesAt: number;
  viewer: { freePassAvailable: boolean };
  spin: { isSpin: boolean; slots: number[] };
}

export interface PayChannel {
  id: string;
  name: string;
  min: number;
  max: number;
  bonusPercent: number;
  type: 'UPI' | 'BANK' | 'GATEWAY';
  logoUrl?: string | null;
  qrCodeUrl?: string | null;
  instructions?: string | null;
  upiId?: string | null;
  accountHolder?: string | null;
  bankName?: string | null;
  accountNumber?: string | null;
  ifscCode?: string | null;
}

export interface PayoutMethod {
  id: number;
  type: 'BANK' | 'UPI';
  accountHolder: string;
  bankName?: string;
  accountNumber?: string;
  ifsc?: string;
  upiId?: string;
  phone?: string;
}

export interface BetHistoryItem {
  id: string;
  source: 'CASINO' | 'LOTTERY' | 'CRICKET';
  name: string;
  gameType: string;
  issueNumber?: string | null;
  betType?: string | null;
  selectedOption?: string | null;
  bet: number;
  status: 'WIN' | 'LOSS' | 'PENDING' | 'REFUNDED';
  profitLoss: number;
  win: number;
  lost: number;
  refund: number;
  multiplier: number;
  time: string | null;
  settledAt?: string | null;
  result?: string | null;
}

export interface FinancialOrder {
  orderId: string;
  type: 'DEPOSIT' | 'WITHDRAWAL';
  amount: number;
  status: string;
  channel?: string;
  utr?: string;
  transactionId?: string;
  requiresReference?: boolean;
  confirmedAt?: string;
  utrSubmittedAt?: string;
  speedup?: boolean;
  destination?: string;
  rejectionReason?: string;
  reviewedAt?: string;
  paidAt?: string;
  refunded?: boolean;
  createdAt: string;
}

export interface VipConfig {
  level: number;
  requiredExperience: number;
  levelUpBonus: number;
  dailyCashBack: number;
  monthlyCashBack: number;
  weeklySalary: number;
}

export interface SystemStats {
  totalUsers: number;
  activeUsers: number;
  totalDepositsAmount: number;
  totalWithdrawalsAmount: number;
  totalBetsAmount: number;
  totalWinsAmount: number;
  grossGamingRevenue: number;
  pendingDepositsCount: number;
  pendingDepositsWithUtrCount?: number;
  pendingDepositsWithoutUtrCount?: number;
  pendingWithdrawalsCount: number;
  inactiveUsers?: number;
  pendingPaymentsCount?: number;
  approvedPaymentsCount?: number;
  rejectedPaymentsCount?: number;
  totalWalletBalance?: number;
}

export interface CricketTeam {
  code: string;
  name: string;
  logo: string;
  score?: string;
  flag?: string;
}

export interface CricketLiveDetails {
  firstInnings: { team: string; score: string; overs: string; completed: boolean };
  currentInnings: number;
  batters: Array<{ name: string; runs: number; balls: number; out: boolean; onStrike: boolean }>;
  bowler: { name: string; overs: string; runs: number; wickets: number };
  matchStatus: string;
}

export interface CricketMarket {
  marketId: string;
  title: string;
  homeOdds: number | null;
  awayOdds: number | null;
  isSettled: boolean;
  winningTeam: string | null;
  status: 'OPEN' | 'SETTLED' | 'SUSPENDED' | 'VOID';
  exchangeEnabled?: boolean;
  orderPlacementEnabled?: boolean;
  availabilityReason?: 'MATCH_LIVE' | 'ODDS_NOT_SUPPLIED' | 'MARKET_CLOSED' | 'ODDS_UNAVAILABLE' | null;
  exchangeQuotes?: {
    home?: { back?: number | null; lay?: number | null };
    away?: { back?: number | null; lay?: number | null };
  };
  liquidity?: number | null;
  priceSource?: string | null;
}

export interface CricketMatch {
  id: string;
  isDemoSimulation?: boolean;
  fantasyEnabled?: boolean;
  category: 'LIVE' | 'TODAY' | 'TOMORROW' | 'UPCOMING' | 'STALE' | 'COMPLETED';
  tournament: string;
  matchType?: string;
  statusText: string;
  stadium: string;
  stadiumImage: string;
  startTime: string;
  scheduledAt?: string | null;
  home: CricketTeam;
  away: CricketTeam;
  liveSummary?: string;
  liveDetails?: CricketLiveDetails;
  lastUpdatedAt?: string | null;
  markets: {
    tossWinner: CricketMarket;
    matchWinner: CricketMarket;
  };
}

export interface CricketBetResult {
  matchId: string;
  marketType: string;
  selectedTeam: string;
  winningTeam?: string;
  odds: number;
  betAmount: number;
  winAmount: number;
  refundAmount?: number;
  isWon: boolean;
  settled: boolean;
  status: 'WON' | 'LOST' | 'PENDING' | 'REFUNDED';
  newBalance: number;
  cashBalance?: number;
  bonusBalance?: number;
  message: string;
}

export interface CricketBetItem {
  id: number;
  betUuid: string;
  matchId: string;
  marketType: 'TOSS_WINNER' | 'MATCH_WINNER';
  selectedTeam: string;
  winningTeam?: string;
  odds: number;
  betAmount: number;
  winAmount: number;
  refundAmount?: number;
  multiplier: number;
  status: 'WON' | 'LOST' | 'PENDING' | 'REFUNDED';
  placedAt: string;
  settledAt?: string;
  match?: CricketMatch;
}
