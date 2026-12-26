import { api } from './api';
import { AuthData, User } from '../types';

export const authService = {
  async registerPhone(params: {
    phone: string;
    signupUserId: string;
    firebaseIdToken: string;
    pwd: string;
    age: number;
    referrer?: string;
    turnstileToken?: string;
  }): Promise<{ userId: number; signupUserId: string; mobile: string }> {
    return api.post('/api/account/register', params);
  },

  async phoneLogin(params: {
    phone?: string;
    pwd?: string;
    isLogin?: boolean;
    loginType?: string;
    authKey?: string;
    credential?: string;
    state?: string;
    age?: number;
    referrer?: string;
    turnstileToken?: string;
  }): Promise<AuthData> {
    return api.post<AuthData>('/api/account/phone/login', params);
  },

  async getAccountInfo(): Promise<User> {
    return api.post<User>('/api/account/info', {});
  },

  async updateNickname(name: string): Promise<{ name: string }> {
    return api.post('/api/account/md/name', { name });
  },

  async updateAvatar(head: string): Promise<{ head: string }> {
    return api.post('/api/account/update/head', { head });
  },

  async logout(): Promise<void> {
    try {
      await api.post('/api/account/logout', {});
    } finally {
      localStorage.removeItem('7e_user');
    }
  }
};
