import { ApiResponse } from '../types';

class ApiClient {
  private getHeaders(): HeadersInit {
    const token = localStorage.getItem('7e_token');
    const headers: HeadersInit = {
      'Content-Type': 'application/json',
    };
    if (token) {
      headers['Token'] = token;
    }
    return headers;
  }

  public async request<T = any>(endpoint: string, options: RequestInit = {}): Promise<T> {
    const url = endpoint.startsWith('http') ? endpoint : endpoint;
    const response = await fetch(url, {
      ...options,
      headers: {
        ...this.getHeaders(),
        ...(options.headers || {}),
      },
    });

    if (response.status === 304) {
      return null as any;
    }

    const rawBody = await response.text();
    let data: ApiResponse<T> | null = null;
    if (rawBody.trim()) {
      try {
        data = JSON.parse(rawBody) as ApiResponse<T>;
      } catch {
        const message = response.ok
          ? 'The server returned an invalid response. Please try again.'
          : `Request failed (${response.status}). Please try again.`;
        throw new Error(message);
      }
    }

    if (!data) {
      if (!response.ok) throw new Error(`Request failed (${response.status}). Please try again.`);
      throw new Error('The server returned an empty response. Please try again.');
    }

    if (!response.ok) {
      const detail = (data as any).message || (data as any).detail;
      throw new Error(typeof detail === 'string' ? detail : `Request failed (${response.status}). Please try again.`);
    }

    // Check application level status codes
    if (data.status === 2) {
      // Session expired / unauthorized
      localStorage.removeItem('7e_token');
      localStorage.removeItem('7e_user');
      window.dispatchEvent(new Event('auth-expired'));
      throw new Error(data.message || 'Session expired. Please log in again.');
    }

    if (data.status === 8) {
      // Account Issue / Banned / Restricted
      window.location.href = '/account-issue';
      throw new Error(data.message || 'Account restricted.');
    }

    if (data.status !== 200) {
      throw new Error(data.message || 'Request failed');
    }

    return data.data as T;
  }

  public get<T = any>(endpoint: string, headers?: HeadersInit): Promise<T> {
    return this.request<T>(endpoint, { method: 'GET', headers });
  }

  public post<T = any>(endpoint: string, body?: any, headers?: HeadersInit): Promise<T> {
    return this.request<T>(endpoint, {
      method: 'POST',
      body: body ? JSON.stringify(body) : undefined,
      headers,
    });
  }
}

export const api = new ApiClient();
