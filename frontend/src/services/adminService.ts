export type AdminVerification = { password: string; code: string };
import { api } from './api';
import { SystemStats } from '../types';

export interface AdminUserItem {
  id: number;
  userId?: number;
  mobile?: string;
  email?: string;
  nickName?: string;
  nickname?: string;
  role: string;
  status: string;
  createdAt: string;
  wallet: {
    cashBalance: number;
    bonusBalance: number;
    totalDeposited: number;
    totalWithdrawn: number;
    wageringRequirement: number;
  };
  balance?: number;
  cash?: number;
  bonus?: number;
  vipLevel: number;
}

export interface AdminDepositItem {
  id: number;
  orderId: string;
  userId: number;
  userPhone?: string;
  amount: number;
  payChannel: string;
  status: string;
  utrNumber?: string;
  createdAt: string;
  username?: string;
  utrSubmittedAt?: string;
  reviewRemark?: string;
  currency?: string;
  gatewayReference?: string;
  qrCode?: string;
  expireTime?: string;
  confirmedAt?: string;
}

export interface AdminTransactionItem {
  id: string;
  userId: number;
  username?: string;
  type: string;
  amount: number;
  status: string;
  reference: string;
  createdAt: string;
  balanceAfter?: number;
}

export interface AdminWithdrawalItem {
  id: number;
  orderId: string;
  userId: number;
  userPhone?: string;
  amount: number;
  status: string;
  speedupRequested: boolean;
  createdAt: string;
  payoutMethod?: any;
  payoutDestination?: any;
  username?: string;
  rejectionReason?: string;
  reviewedAt?: string;
  paidAt?: string;
}

export type AdminPaymentMethodType = 'UPI' | 'BANK' | 'GATEWAY';

export interface AdminPaymentMethod {
  id: number;
  code: string;
  name: string;
  type: AdminPaymentMethodType;
  logoUrl?: string | null;
  qrCodeUrl?: string | null;
  instructions?: string | null;
  upiId?: string | null;
  accountHolder?: string | null;
  bankName?: string | null;
  accountNumber?: string | null;
  ifscCode?: string | null;
  gatewayCode?: 'STUB_GATEWAY' | null;
  minAmount: number;
  maxAmount: number;
  isActive: boolean;
}

export type AdminPaymentMethodInput = Omit<AdminPaymentMethod, 'id' | 'code'>;

export interface MarketAnalysisReport {
  period: { from: string | null; to: string | null };
  products: { name: string; settledBets: number; stake: number; payout: number; revenue: number }[];
  totals: { settledBets: number; stake: number; payout: number; grossGamingRevenue: number };
  payments: { approvedDeposits: number; depositAmount: number; paidWithdrawals: number; withdrawalAmount: number };
  exchange: { fills: number; matchedVolume: number; openOrders: number; reservedLiability: number; commissionEntries: number; commissions: number };
  currentWalletBalance: number;
}

export const adminService = {
  async listPaymentMethods(): Promise<AdminPaymentMethod[]> { return api.get('/api/admin/payment-methods'); },
  async createPaymentMethod(input: AdminPaymentMethodInput): Promise<AdminPaymentMethod> { return api.post('/api/admin/payment-methods', input); },
  async updatePaymentMethod(id: number, input: AdminPaymentMethodInput): Promise<AdminPaymentMethod> {
    return api.request(`/api/admin/payment-methods/${id}`, { method: 'PUT', body: JSON.stringify(input) });
  },
  async setPaymentMethodActive(id: number, isActive: boolean): Promise<AdminPaymentMethod> {
    return api.request(`/api/admin/payment-methods/${id}/status`, { method: 'PATCH', body: JSON.stringify({ isActive }) });
  },
  async deletePaymentMethod(id: number): Promise<void> {
    await api.request(`/api/admin/payment-methods/${id}`, { method: 'DELETE' });
  },
  async listUsers(page: number = 1, pageSize: number = 20, search = '', status = 'ALL'): Promise<{ users: AdminUserItem[]; totalCount: number; page: number; pageSize: number }> {
    const query = new URLSearchParams({ page: String(page), pageSize: String(pageSize) });
    if (search) query.set('search', search);
    if (status !== 'ALL') query.set('status', status);
    return api.get(`/api/admin/users?${query.toString()}`);
  },

  async getUser(userId: number): Promise<any> { return api.get(`/api/admin/users/${userId}`); },

  async updateUserStatus(adminVerification: AdminVerification, userId: number, status: 'ACTIVE' | 'RESTRICTED' | 'BANNED'): Promise<any> {
    return api.post('/api/admin/users/status', { adminVerification, userId, status });
  },

  async updateUserRole(adminVerification: AdminVerification, userId: number, role: 'PLAYER' | 'ADMIN' | 'SUPER_ADMIN'): Promise<any> {
    return api.post('/api/admin/users/status', { adminVerification, userId, role });
  },

  async listPendingDeposits(): Promise<AdminDepositItem[]> {
    return api.get('/api/admin/deposits/pending');
  },

  async listDeposits(status = 'ALL', page = 1, pageSize = 50): Promise<{ deposits: AdminDepositItem[]; totalCount: number; page: number; pageSize: number }> { return api.get(`/api/admin/deposits?status=${encodeURIComponent(status)}&page=${page}&pageSize=${pageSize}`); },

  async verifyDepositUtr(adminVerification: AdminVerification, orderId: string, approved: boolean, rejectionReason?: string, verifiedUtr?: string, verifiedAmount?: number): Promise<any> {
    return api.post('/api/admin/deposits/verify-utr', { adminVerification, orderId, approved, rejectionReason, verifiedUtr, verifiedAmount });
  },

  async listPendingWithdrawals(status = 'ALL', search = '', method = 'ALL', dateFrom = '', dateTo = ''): Promise<AdminWithdrawalItem[]> {
    const query = new URLSearchParams({ status, search, method });
    if (dateFrom) query.set('dateFrom', dateFrom);
    if (dateTo) query.set('dateTo', dateTo);
    return api.get(`/api/admin/withdrawals/pending?${query.toString()}`);
  },

  async getWithdrawal(orderId: string): Promise<any> { return api.get(`/api/admin/withdrawals/${encodeURIComponent(orderId)}`); },
  async markWithdrawalPaid(adminVerification: AdminVerification, orderId: string): Promise<any> { return api.post(`/api/admin/withdrawals/${encodeURIComponent(orderId)}/mark-paid`, { adminVerification }); },
  async processWithdrawal(adminVerification: AdminVerification, orderId: string): Promise<any> { return api.post(`/api/admin/withdrawals/${encodeURIComponent(orderId)}/processing`, { adminVerification }); },
  async failWithdrawal(adminVerification: AdminVerification, orderId: string, reason: string): Promise<any> { return api.post(`/api/admin/withdrawals/${encodeURIComponent(orderId)}/failed`, { adminVerification, reason }); },

  async reviewWithdrawal(adminVerification: AdminVerification, orderId: string, action: 'APPROVE' | 'REJECT', rejectionReason?: string): Promise<any> {
    return action === 'APPROVE'
      ? api.post(`/api/admin/withdrawals/${encodeURIComponent(orderId)}/approve`, { adminVerification })
      : api.post(`/api/admin/withdrawals/${encodeURIComponent(orderId)}/reject`, { adminVerification, reason: rejectionReason });
  },

  async getSystemStats(): Promise<SystemStats> {
    return api.get('/api/admin/stats');
  },

  async getMarketAnalysis(from: string, to: string): Promise<MarketAnalysisReport> {
    const query = new URLSearchParams({ from, to });
    return api.get(`/api/admin/market-analysis?${query.toString()}`);
  },

  async listTransactions(userId?: number, page = 1, pageSize = 50): Promise<{ transactions: AdminTransactionItem[]; totalCount: number }> {
    const query = new URLSearchParams({ page: String(page), pageSize: String(pageSize) });
    if (userId) query.set('userId', String(userId));
    return api.get(`/api/admin/transactions?${query.toString()}`);
  },

  async adjustWallet(adminVerification: AdminVerification, userId: number, amount: number, reason: string): Promise<any> {
    return api.post('/api/admin/wallet/adjust', { adminVerification, userId, amount, reason, requestId: crypto.randomUUID() });
  },
};
