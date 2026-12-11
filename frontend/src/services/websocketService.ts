import { api } from './api';
import { resolveApiUrl, resolveWebSocketUrl } from './endpointConfig';

type MessageHandler = (data: any) => void;
type ConnectionHandler = (connected: boolean) => void;

class WebSocketService {
  private ws: WebSocket | null = null;
  private active: boolean = false;
  private pingTimer: any = null;
  private reconnectTimer: any = null;
  private listeners: Set<MessageHandler> = new Set();
  private connectionListeners: Set<ConnectionHandler> = new Set();
  private isConnecting: boolean = false;
  private reconnectAttempt = 0;
  private connected = false;
  private hasOpened = false;
  private readonly seenEventIds = new Set<string>();

  public connect() {
    if (this.ws && this.active && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }

    this.close(false);
    this.active = true;
    void this.connectWithTicket();
  }

  private async connectWithTicket() {
    if (!this.active || this.isConnecting) return;
    this.isConnecting = true;
    try {
      const { ticket } = await api.get<{ ticket: string }>(resolveApiUrl('/api/ws-ticket'));
      if (!this.active) { this.isConnecting = false; return; }
      const wsUrl = resolveWebSocketUrl('/ws', ticket);
      this.ws = new WebSocket(wsUrl);

      this.ws.onopen = () => {
        this.isConnecting = false;
        if (this.hasOpened) window.dispatchEvent(new Event('realtime-resync'));
        this.hasOpened = true;
        this.reconnectAttempt = 0;
        this.setConnected(true);
        this.startHeartbeat();
        try {
          this.ws?.send(JSON.stringify({ code: 'INIT' }));
        } catch {
          // Ignore
        }
      };

      this.ws.onmessage = (event) => {
        try {
          const parsed = JSON.parse(event.data);
          this.notifyListeners(parsed);
        } catch {
          // Non-JSON or string message
          this.notifyListeners({ raw: event.data });
        }
      };

      this.ws.onclose = (event) => {
        this.isConnecting = false;
        this.setConnected(false);
        this.stopHeartbeat();
        if (event.code === 1008 || event.code === 4001) {
          this.active = false;
          return;
        }
        // Retry with capped backoff to avoid a reconnect storm during outages.
        if (this.active) {
          this.reconnectAttempt += 1;
          const delay = Math.min(30000, 500 * (2 ** Math.min(this.reconnectAttempt, 6))) + Math.floor(Math.random() * 1000);
          this.reconnectTimer = setTimeout(() => {
            this.connect();
          }, delay);
        }
      };

      this.ws.onerror = (err) => {
        console.warn('WebSocket connection notice:', err);
      };
    } catch (e) {
      this.isConnecting = false;
      if (this.active) {
        this.reconnectAttempt += 1;
        const delay = Math.min(30000, 500 * (2 ** Math.min(this.reconnectAttempt, 6))) + Math.floor(Math.random() * 1000);
        this.reconnectTimer = setTimeout(() => this.connect(), delay);
      }
    }
  }

  private startHeartbeat() {
    this.stopHeartbeat();
    this.pingTimer = setInterval(() => {
      if (this.ws && this.ws.readyState === WebSocket.OPEN) {
        this.ws.send(JSON.stringify({ code: 'PING', time: Date.now() }));
      }
    }, 25000);
  }

  private stopHeartbeat() {
    if (this.pingTimer) {
      clearInterval(this.pingTimer);
      this.pingTimer = null;
    }
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  public subscribe(handler: MessageHandler): () => void {
    this.listeners.add(handler);
    return () => {
      this.listeners.delete(handler);
    };
  }

  public subscribeConnection(handler: ConnectionHandler): () => void {
    this.connectionListeners.add(handler);
    return () => this.connectionListeners.delete(handler);
  }

  public isConnected(): boolean {
    return this.connected;
  }

  private setConnected(connected: boolean) {
    if (this.connected === connected) return;
    this.connected = connected;
    this.connectionListeners.forEach((listener) => {
      try { listener(connected); } catch (error) { console.error('WebSocket connection subscriber failed:', error); }
    });
  }

  private notifyListeners(data: any) {
    const eventId = typeof data?.eventId === 'string' ? data.eventId : null;
    if (eventId) {
      if (this.seenEventIds.has(eventId)) return;
      this.seenEventIds.add(eventId);
      if (this.seenEventIds.size > 2000) {
        const oldest = this.seenEventIds.values().next().value;
        if (oldest) this.seenEventIds.delete(oldest);
      }
    }
    this.listeners.forEach((listener) => {
      try {
        listener(data);
      } catch (err) {
        console.error('Error in WS subscriber:', err);
      }
    });
  }

  public close(clearToken = true) {
    if (clearToken) { this.active = false; this.hasOpened = false; }
    this.setConnected(false);
    this.stopHeartbeat();
    if (this.ws) {
      this.ws.onclose = null;
      this.ws.onerror = null;
      this.ws.close();
      this.ws = null;
    }
  }
}

export const wsService = new WebSocketService();
