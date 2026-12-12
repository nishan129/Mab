import { useCallback, useEffect, useRef } from 'react';
import { aviatorPingMs, recordAviatorPong } from '../services/aviator_clockSync.mjs';
import { aviatorService } from '../services/aviatorService';
import { resolveWebSocketUrl } from '../services/endpointConfig';

type Row = Record<string, any>;
type ConnectionState = 'connecting' | 'connected' | 'reconnecting' | 'failed';
type Waiter = { resolve: (value: Row | null) => void; reject: (error: Error) => void; timer: ReturnType<typeof setTimeout> };
type Options = {
  enabled: boolean;
  resync: () => Promise<void>;
  onState: (message: Row) => void;
  onMessage: (message: Row) => void;
  setStatus: (status: ConnectionState) => void;
  setConnected: (connected: boolean) => void;
  setToast: (message: string) => void;
  setPing: (ping: number) => void;
  onClosed: () => void;
};

export function useAviatorGameSocket(options: Options) {
  const socket = useRef<WebSocket | null>(null);
  const waiters = useRef(new Map<string, Waiter>());
  const callbacks = useRef(options);
  callbacks.current = options;

  useEffect(() => {
    if (!options.enabled) return;
    let stopped = false;
    let retries = 0;
    let retryTimer: ReturnType<typeof setTimeout>;
    let connectTimer: ReturnType<typeof setTimeout>;
    let stableTimer: ReturnType<typeof setTimeout>;
    let pingTimer: ReturnType<typeof setInterval>;

    const resolveWaiters = () => {
      for (const [id, pending] of waiters.current) {
        clearTimeout(pending.timer);
        waiters.current.delete(id);
        pending.resolve(null);
      }
    };
    const connect = async () => {
      if (stopped) return;
      callbacks.current.setStatus(retries ? 'reconnecting' : 'connecting');
      let endpoint: URL;
      try {
        const { ticket } = await aviatorService.wsTicket();
        if (stopped) return;
        endpoint = new URL(resolveWebSocketUrl('/ws/aviator', ticket));
      } catch (error: any) {
        if (stopped) return;
        callbacks.current.setStatus('reconnecting');
        callbacks.current.setToast(error?.message || 'Could not authorize the Aviator connection.');
        const delay = Math.min(30000, 500 * 2 ** Math.min(retries, 6));
        retries++;
        retryTimer = setTimeout(() => void connect(), delay);
        return;
      }

      const current = new WebSocket(endpoint.toString());
      socket.current = current;
      connectTimer = setTimeout(() => {
        if (current.readyState === WebSocket.CONNECTING) current.close();
      }, 10000);
      current.onopen = () => {
        clearTimeout(connectTimer);
        retries = 0;
        callbacks.current.setStatus('connected');
        callbacks.current.setConnected(true);
        void callbacks.current.resync();
        stableTimer = setTimeout(() => { retries = 0; }, 10000);
        clearInterval(pingTimer);
        pingTimer = setInterval(() => {
          if (current.readyState === WebSocket.OPEN) current.send(JSON.stringify({ t: 'ping', c: Date.now() }));
        }, 5000);
      };
      current.onclose = event => {
        clearTimeout(connectTimer);
        clearTimeout(stableTimer);
        clearInterval(pingTimer);
        resolveWaiters();
        callbacks.current.setConnected(false);
        callbacks.current.onClosed();
        if (stopped) return;
        if ([1008, 4401, 4403].includes(event.code)) {
          callbacks.current.setStatus('failed');
          callbacks.current.setToast('Aviator connection rejected. Check sign-in and account eligibility.');
          return;
        }
        callbacks.current.setStatus('reconnecting');
        const delay = Math.min(30000, 500 * 2 ** Math.min(retries, 6)) + Math.floor(Math.random() * 500);
        retries++;
        retryTimer = setTimeout(() => void connect(), delay);
      };
      current.onerror = () => { callbacks.current.setStatus('reconnecting'); current.close(); };
      current.onmessage = message => {
        let data: Row;
        try { data = JSON.parse(message.data); } catch { return; }
        if (data.t === 'pong') {
          recordAviatorPong(Number(data.c), Number(data.s));
          callbacks.current.setPing(aviatorPingMs());
          return;
        }
        if (data.code === 'AVIATOR_ME') data = { ...data.data, t: 'me' };
        if (data.code === 'AVIATOR_BETS') data = { ...data.data, t: 'bets' };
        if (data.code === 'UPD_BALANCE') { callbacks.current.onMessage({ ...data, t: 'wallet' }); return; }
        if (data.code === 'AVIATOR_EVENT') { callbacks.current.onMessage({ ...data.data, t: 'event' }); return; }
        if (data.request_id && (data.t === 'ack' || data.t === 'err')) {
          const pending = waiters.current.get(data.request_id);
          if (pending) {
            clearTimeout(pending.timer);
            waiters.current.delete(data.request_id);
            // An ack without a payload is still a success: resolve with {} (not null) so the caller does
            // not treat it as "no socket" and re-send the same action over HTTP.
            if (data.t === 'ack') pending.resolve(data.data ?? {});
            else if (data.data?.state === 'credit_pending') pending.resolve(data.data);
            else pending.reject(new Error(data.msg || 'Aviator action failed.'));
          }
          return;
        }
        if (data.t === 'state') callbacks.current.onState(data);
        else callbacks.current.onMessage(data);
      };
    };

    void connect();
    return () => {
      stopped = true;
      clearTimeout(retryTimer);
      clearTimeout(connectTimer);
      clearTimeout(stableTimer);
      clearInterval(pingTimer);
      resolveWaiters();
      socket.current?.close();
      socket.current = null;
    };
  }, [options.enabled]);

  const sendAction = useCallback((requestId: string, data: Row): Promise<Row | null> => {
    const current = socket.current;
    if (!current || current.readyState !== WebSocket.OPEN) return Promise.resolve(null);
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => { waiters.current.delete(requestId); resolve(null); }, 700);
      waiters.current.set(requestId, { resolve, reject, timer });
      try { current.send(JSON.stringify({ ...data, request_id: requestId })); }
      catch { clearTimeout(timer); waiters.current.delete(requestId); resolve(null); }
    });
  }, []);

  return { sendAction };
}
