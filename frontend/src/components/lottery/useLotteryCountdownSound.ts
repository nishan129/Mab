import { useCallback, useEffect, useRef } from 'react';
import type { LotteryPeriod } from '../../services/lotteryService';

const SOUND_URL = '/sounds/countdown.mp3';
// The existing recording has one tone per second, starting about 0.5s in.
const TONE_OFFSET = 0.45;
const TONE_DURATION = 0.55;
const MAX_TRACKED_ROUNDS = 16;

type PlayTick = (gameType: string | undefined, issueNumber: string | undefined, second: number) => void;

/** Receives ticks directly from the existing backend-synchronized countdown. */
export function useLotteryCountdownSound(period: LotteryPeriod | null) {
  const gameType = period?.gameType;
  const issueNumber = period?.periodEnd ? period.issueNumber : undefined;
  const playTick = useRef<PlayTick | null>(null);
  const onTick = useCallback((second: number) => {
    try { playTick.current?.(gameType, issueNumber, second); }
    catch { /* Audio failures must not interrupt the shared countdown. */ }
  }, [gameType, issueNumber]);

  useEffect(() => {
    if (!window.AudioContext) return;
    let context: AudioContext;
    try { context = new AudioContext(); }
    catch { return; }
    const controller = new AbortController();
    let buffer: AudioBuffer | null = null;
    let source: AudioBufferSourceNode | null = null;
    let round = '';
    const playedByRound = new Map<string, Set<number>>();

    function stop() {
      if (!source) return;
      const playing = source;
      source = null;
      playing.onended = null;
      try { playing.stop(); } catch { /* Already stopped. */ }
      playing.disconnect();
    }

    function play(game: string | undefined, issue: string | undefined, second: number) {
      if (controller.signal.aborted) return;
      const key = `${game}:${issue}`;
      if (round !== key) {
        stop();
        round = key;
      }

      if (document.visibilityState !== 'visible' || !issue ||
        !/^(wingo|k3|5d)_/.test(game ?? '') || !Number.isInteger(second) || second < 1 || second > 5) {
        stop();
        return;
      }
      const played = playedByRound.get(key);
      if (!buffer || context.state !== 'running' || played?.has(second)) return;

      const start = TONE_OFFSET + 5 - second;
      const duration = Math.min(TONE_DURATION, buffer.duration - start);
      if (duration <= 0) return;

      stop();
      const tone = context.createBufferSource();
      tone.buffer = buffer;
      tone.connect(context.destination);
      tone.onended = () => {
        tone.disconnect();
        if (source === tone) source = null;
      };
      try { tone.start(0, start, duration); }
      catch { tone.disconnect(); return; }
      source = tone;
      if (played) played.add(second);
      else {
        playedByRound.set(key, new Set([second]));
        if (playedByRound.size > MAX_TRACKED_ROUNDS) {
          const oldest = playedByRound.keys().next().value;
          if (oldest !== undefined) playedByRound.delete(oldest);
        }
      }
    }

    function unlock() {
      if (!controller.signal.aborted && context.state !== 'running') {
        void context.resume().catch(() => undefined);
      }
    }

    function onVisibilityChange() {
      if (document.visibilityState !== 'visible') stop();
      else if (navigator.userActivation?.hasBeenActive) unlock();
    }

    playTick.current = play;
    void fetch(SOUND_URL, { signal: controller.signal })
      .then(response => {
        if (!response.ok) throw new Error('Countdown sound unavailable');
        return response.arrayBuffer();
      })
      .then(bytes => context.decodeAudioData(bytes))
      .then(decoded => { if (!controller.signal.aborted) buffer = decoded; })
      .catch(() => undefined);

    // Unlock sound on any normal game interaction, even before the countdown.
    // pointerup/click also cover mobile touch gestures.
    const gestures = ['pointerup', 'click', 'keydown'] as const;
    gestures.forEach(event => document.addEventListener(event, unlock, true));
    document.addEventListener('visibilitychange', onVisibilityChange);
    if (navigator.userActivation?.hasBeenActive) unlock();

    return () => {
      controller.abort();
      playTick.current = null;
      gestures.forEach(event => document.removeEventListener(event, unlock, true));
      document.removeEventListener('visibilitychange', onVisibilityChange);
      stop();
      void context.close().catch(() => undefined);
    };
  }, []);

  return onTick;
}
