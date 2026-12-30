import { api } from './api';
import { commandKey, completeCommand } from './commandIdempotency';
import { PayChannel, PayoutMethod, FinancialOrder } from '../types';

export interface DepositInfo {
  channels: PayChannel[];
  presetAmounts: number[];
  firstRechargeReward: { cashback: number; minDeposit: number };
}

export interface CreateDepositResult {
  orderId: string;
  payUrl: string;
  qrCodeData: string;
  expireTime: number;
}

export interface WithdrawalInfo {
  withdrawableBalance: number;
  wagerRequirementRemaining: number;
  dailyLimit: number;
  dailyUsed: number;
  minWithdrawal: number;
  maxWithdrawal: number;
  feePercent: number;
  payTypes: PayoutMethod[];
}

export const walletService = {
  getBalanceSnapshot(): Promise<{ cash: number; version: number }> {
    return api.get('/api/wallet/balance');
  },

  async stepUp(password: string): Promise<{ token: string; expiresIn: number }> {
    return api.post('/api/auth/step-up', { password });
  },

  async getDepositInfo(): Promise<DepositInfo> {
    return api.post<DepositInfo>('/api/pay/deposit/info2', {});
  },

  async createDepositOrder(amount: number, payChannel: string): Promise<CreateDepositResult> {
    const payload = {
      amount,
      payChannel,
      currency: 'INR'
    };
    const result = await api.post<CreateDepositResult>('/api/pay/scrNew/createscr', payload, {
      'Idempotency-Key': commandKey('cashier.deposit.create', payload)
    });
    completeCommand('cashier.deposit.create', payload);
    return result;
  },

  async submitUtr(orderId: string, utr: string): Promise<any> {
    const payload = { orderId, utr };
    const result = await api.post('/api/pay/add/utr', payload, {
      'X-Idempotency-Key': commandKey('cashier.deposit.utr', payload)
    });
    completeCommand('cashier.deposit.utr', payload);
    return result;
  },

  async getWithdrawalInfo(): Promise<WithdrawalInfo> {
    return api.post<WithdrawalInfo>('/api/pay/withdrawal/info', {});
  },

  async bindPayoutMethod(params: {
    type: 'BANK' | 'UPI';
    accountHolder: string;
    bankName?: string;
    accountNumber?: string;
    confirmAccountNumber?: string;
    ifsc?: string;
    upiId?: string;
    phone?: string;
  }): Promise<PayoutMethod> {
    return api.post<PayoutMethod>('/api/account/add/withdrawal/payType', params);
  },

  async applyWithdrawal(amount: number, payTypeId: number, stepUpToken: string): Promise<{ orderId: string; amount: number; status: string; message: string }> {
    const payloadKey = `${amount.toFixed(2)}:${payTypeId}`;
    let key = sessionStorage.getItem('withdrawal-idempotency-key');
    if (!key || sessionStorage.getItem('withdrawal-idempotency-payload') !== payloadKey) {
      key = crypto.randomUUID();
      sessionStorage.setItem('withdrawal-idempotency-payload', payloadKey);
    }
    sessionStorage.setItem('withdrawal-idempotency-key', key);
    const result = await api.post('/api/withdrawals', { amount, payTypeId }, {
      'X-Idempotency-Key': key,
      'X-Step-Up-Token': stepUpToken,
    });
    sessionStorage.removeItem('withdrawal-idempotency-key');
    sessionStorage.removeItem('withdrawal-idempotency-payload');
    return result;
  },

  async getWithdrawalHistory(): Promise<{ withdrawals: any[] }> { return api.get('/api/withdrawals/history'); },

  async speedupWithdrawal(orderId: string): Promise<any> {
    return api.post('/api/pay/speedup', { orderId });
  },

  async cancelWithdrawal(orderId: string): Promise<any> {
    const payload = { orderId };
    const result = await api.post('/api/pay/slow/cancel', payload, {
      'X-Idempotency-Key': commandKey('cashier.withdrawal.cancel', payload)
    });
    completeCommand('cashier.withdrawal.cancel', payload);
    return result;
  },

  async getFinancialOrders(type: 'ALL' | 'DEPOSIT' | 'WITHDRAWAL' = 'ALL'): Promise<{ orders: FinancialOrder[] }> {
    return api.post('/api/account/my/orders', { type, page: 1, pageSize: 50 });
  },

  getFinancialOrder(orderId: string): Promise<FinancialOrder | null> {
    return api.post('/api/account/show/order', { orderId });
  },

  async claimGullak(): Promise<{ claimed: number }> {
    const result = await api.post<{ claimed: number }>('/api/account/get/gullak', {}, {
      'Idempotency-Key': commandKey('wallet.gullak.claim', {})
    });
    completeCommand('wallet.gullak.claim', {});
    return result;
  }
};
