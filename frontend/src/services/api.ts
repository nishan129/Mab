import { ApiResponse } from '../types';
import { resolveApiUrl } from './endpointConfig';

export class SessionExpiredError extends Error {
  constructor(message = 'Session expired. Please log in again.') {
    super(message);
    this.name = 'SessionExpiredError';
  }
}

class ApiClient {
  private refreshInFlight: Promise<boolean> | null = null;
  private authGeneration = 0;

  private getHeaders(): HeadersInit {
    const headers: HeadersInit = {
      'Content-Type': 'application/json',
    };
    return headers;
  }

  public async request<T = any>(endpoint: string, options: RequestInit = {}): Promise<T> {
    return this.execute<T>(endpoint, options, true);
  }

  private async execute<T>(endpoint: string, options: RequestInit, canRefresh: boolean): Promise<T> {
    const url = resolveApiUrl(endpoint);
    const generationAtStart = this.authGeneration;
    const startedAt = performance.now();
    let response: Response;
    try {
      response = await fetch(url, {
      ...options,
      credentials: 'include',
      headers: {
        ...this.getHeaders(),
        ...(options.headers || {}),
      },
      });
    } catch (error) {
      console.info(`[api.timing] ${options.method || 'GET'} ${endpoint} failed after ${(performance.now() - startedAt).toFixed(1)}ms`);
      throw error;
    }

    if (response.status === 401) {
      if (canRefresh && endpoint !== '/api/auth/refresh') {
        const refreshed = generationAtStart !== this.authGeneration || await this.refreshSession();
        if (refreshed) return this.execute<T>(endpoint, options, false);
      }
      this.expireSession();
      throw new SessionExpiredError();
    }
    if (response.status === 304) {
      console.info(`[api.timing] ${options.method || 'GET'} ${endpoint} http_status=304 duration_ms=${(performance.now() - startedAt).toFixed(1)}`);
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

    console.info(`[api.timing] ${options.method || 'GET'} ${endpoint} http_status=${response.status} app_status=${data.status} duration_ms=${(performance.now() - startedAt).toFixed(1)}`);

    if (!response.ok) {
      const detail = (data as any).message || (data as any).detail;
      throw Object.assign(new Error(typeof detail === 'string' ? detail : `Request failed (${response.status}). Please try again.`), {
        status: response.status, messageCode: data.messageCode, data: data.data,
      });
    }

    // Check application level status codes
    if (data.status === 2) {
      this.expireSession();
      throw new SessionExpiredError(data.message || undefined);
    }

    if (data.status === 8) {
      // Account Issue / Banned / Restricted
      window.location.href = '/account-issue';
      throw new Error(data.message || 'Account restricted.');
    }

    if (data.status !== 200) {
      throw Object.assign(new Error(data.message || 'Request failed'), {
        status: data.status, messageCode: data.messageCode, data: data.data,
      });
    }

    return data.data as T;
  }

  private refreshSession(): Promise<boolean> {
    if (!this.refreshInFlight) {
      this.refreshInFlight = (async () => {
        try {
          const response = await fetch(resolveApiUrl('/api/auth/refresh'), {
            method: 'POST',
            credentials: 'include',
            headers: { 'Content-Type': 'application/json' },
          });
          if (!response.ok) return false;
          const body = await response.json().catch(() => null);
          if (body?.status !== 200) return false;
          this.authGeneration += 1;
          return true;
        } catch {
          return false;
        }
      })().finally(() => { this.refreshInFlight = null; });
    }
    return this.refreshInFlight;
  }

  private expireSession(): void {
    localStorage.removeItem('7e_user');
    window.dispatchEvent(new Event('auth-expired'));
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
