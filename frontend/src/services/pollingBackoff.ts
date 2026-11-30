/** Backoff state used only while real-time push is unavailable. */
export class PollingBackoff {
  private connected = false;
  private delay = 4000;

  setConnected(connected: boolean): void {
    this.connected = connected;
    if (connected) this.delay = 4000;
  }

  shouldPoll(visible: boolean): boolean {
    return !this.connected && visible;
  }

  nextDelay(random = Math.random()): number {
    const base = this.delay;
    this.delay = Math.min(30000, this.delay * 2);
    return base + Math.floor(random * Math.min(1000, base / 4));
  }

  reset(): void {
    this.delay = 4000;
  }
}
