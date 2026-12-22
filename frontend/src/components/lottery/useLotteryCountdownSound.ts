import { useEffect, useRef } from 'react';
import type { LotteryPeriod } from '../../services/lotteryService';
import { secondsUntil, serverClockOffset } from '../../services/serverClock';

const SOUND_URL = '/sounds/countdown.mp3';
// The existing recording has one tone per second, starting about 0.5s in.
const TONE_OFFSET = 0.45;
const TONE_DURATION = 0.55;

export function useLotteryCountdownSound(period: LotteryPeriod | null, secondsLeft: number) {
  const gameType = period?.gameType;
  const issueNumber = period?.issueNumber;
  const periodEnd = period?.periodEnd;
  const serverTimeOffset = period?.serverTimeOffset;
  const latest = useRef({ gameType, issueNumber, periodEnd, serverTimeOffset, secondsLeft });
  const syncAudio = useRef<(() => void) | null>(null);

  useEffect(() => {
    latest.current = { gameType, issueNumber, periodEnd, serverTimeOffset, secondsLeft };
    syncAudio.current?.();
  }, [gameType, issueNumber, periodEnd, serverTimeOffset, secondsLeft]);

  useEffect(() => {
    if (!window.AudioContext) return;
    let context: AudioContext;
    try { context = new AudioContext(); }
    catch { return; }
    const controller = new AbortController();
    let buffer: AudioBuffer | null = null;
    let source: AudioBufferSourceNode | null = null;
    let round = '';
    const played = new Set<number>();

    function stop() {
      if (!source) return;
      source.onended = null;
      source.stop();
      source.disconnect();
      source = null;
    }

    function sync() {
      if (controller.signal.aborted) return;
      const current = latest.current;
      const key = `${current.gameType}:${current.issueNumber}`;
      if (round !== key) {
        stop();
        played.clear();
        round = key;
      }

      const second = current.secondsLeft;
      if (document.visibilityState !== 'visible' || !current.issueNumber || !current.periodEnd ||
        !/^(wingo|k3|5d)_/.test(current.gameType ?? '') || second < 1 || second > 5) {
        stop();
        return;
      }
      if (!buffer || context.state !== 'running' || played.has(second)) return;

      // Use the same clock as the visible countdown. In particular, avoid
      // playing a stale tick when returning to a previously hidden tab.
      const now = Date.now();
      const offset = current.serverTimeOffset ?? serverClockOffset();
      if (secondsUntil(current.periodEnd, now, offset) !== second) return;
      const remaining = (current.periodEnd + offset - now) / 1000;
      const start = TONE_OFFSET + 5 - second;
      const duration = Math.min(TONE_DURATION, buffer.duration - start, remaining);
      if (duration <= 0) return;

      stop();
      const tone = context.createBufferSource();
      tone.buffer = buffer;
      tone.connect(context.destination);
      tone.onended = () => {
        tone.disconnect();
        if (source === tone) source = null;
      };
      tone.start(0, start, duration);
      source = tone;
      played.add(second);
    }

    function unlock() {
      if (controller.signal.aborted) return;
      if (context.state === 'running') { sync(); return; }
      void context.resume().then(sync).catch(() => undefined);
    }

    function onVisibilityChange() {
      if (document.visibilityState === 'visible' && navigator.userActivation?.hasBeenActive) unlock();
      else sync();
    }

    syncAudio.current = sync;
    void fetch(SOUND_URL, { signal: controller.signal })
      .then(response => {
        if (!response.ok) throw new Error('Countdown sound unavailable');
        return response.arrayBuffer();
      })
      .then(bytes => context.decodeAudioData(bytes))
      .then(decoded => { if (!controller.signal.aborted) { buffer = decoded; sync(); } })
      .catch(() => undefined);

    // Unlock sound on any normal game interaction, even before the countdown.
    // pointerup/click also cover mobile touch gestures.
    const gestures = ['pointerup', 'click', 'keydown'] as const;
    gestures.forEach(event => document.addEventListener(event, unlock, true));
    context.addEventListener('statechange', sync);
    document.addEventListener('visibilitychange', onVisibilityChange);
    if (navigator.userActivation?.hasBeenActive) unlock();

    return () => {
      controller.abort();
      syncAudio.current = null;
      gestures.forEach(event => document.removeEventListener(event, unlock, true));
      context.removeEventListener('statechange', sync);
      document.removeEventListener('visibilitychange', onVisibilityChange);
      stop();
      void context.close().catch(() => undefined);
    };
  }, []);
}
