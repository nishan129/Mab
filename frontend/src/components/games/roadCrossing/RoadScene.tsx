import React, { useLayoutEffect, useRef, useState } from 'react';
import { LocateFixed } from 'lucide-react';
import type { RoadSnapshot } from '../../../services/roadCrossingService';
import { burst, chicken } from './chicken';
import { landscape, windmill } from './countryside';
import { oval, shape } from './paint';
import { laneSigns, layout, paintRoad } from './road';
import { createTraffic } from './traffic';

type SceneProps = {
  labels: string[];
  round: RoadSnapshot | null;
  animate: boolean;
};

const clamp = (value: number, limit = 1) => Math.max(0, Math.min(limit, value));

export function RoadScene({ labels, round, animate }: SceneProps) {
  const background = useRef<HTMLCanvasElement>(null);
  const foreground = useRef<HTMLCanvasElement>(null);
  const pan = useRef<(delta: number | null, pixels?: boolean) => void>(() => {});
  const drag = useRef<number | null>(null);
  const [browsing, setBrowsing] = useState(false);
  const safe = round?.lastSafeLane ?? 0;
  const lost = round?.status === 'LOST' ? round.attemptedLane ?? safe : null;
  const target = lost ?? safe;
  const [traffic] = useState(createTraffic);
  // Camera and player coordinates are in lanes, independent of viewport pixels.
  const player = useRef(target);
  const camera = useRef(0);

  useLayoutEffect(() => {
    const canvas = foreground.current!;
    const backdrop = background.current!;
    const ctx = canvas.getContext('2d');
    const base = backdrop.getContext('2d');
    if (!ctx || !base) return;

    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
    const from = animate ? player.current : target;
    const started = performance.now();
    let follow = true;
    let visible = true;
    let last = 0;
    let frame = 0;
    let previousCamera = NaN;
    let view: ReturnType<typeof layout>;
    setBrowsing(false);

    function request() {
      if (!frame && visible && !document.hidden) frame = requestAnimationFrame(draw);
    }
    const resize = () => {
      const { width, height } = canvas.getBoundingClientRect();
      if (!width || !height) return;
      const ratio = Math.min(2, window.devicePixelRatio || 1);
      view = layout(width, height, labels.length);
      for (const layer of [canvas, backdrop]) {
        const w = Math.round(width * ratio);
        const h = Math.round(height * ratio);
        if (layer.width !== w || layer.height !== h) {
          layer.width = w;
          layer.height = h;
        }
      }
      base.setTransform(ratio, 0, 0, ratio, 0, 0);
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      landscape(base, width, view.top);
      camera.current = clamp(camera.current, view.limit);
      previousCamera = NaN;
      // Resizing clears both canvas buffers. Repaint the complete board in
      // this layout pass even when the idle animation loop is suspended.
      cancelAnimationFrame(frame);
      draw(performance.now(), true);
    };

    const draw = (now: number, resized = false) => {
      frame = 0;
      if (!view || (!resized && (!visible || document.hidden))) return;
      const still = reduced.matches;
      if (!still) request();
      const dt = Math.min(now - last, 70);
      last = now;
      const { width, height, size, lane, feet, limit, top, bottom } = view;
      const elapsed = now - started;
      const clock = still ? 0 : now;
      const jump = from === target || still ? 1 : clamp(elapsed / 385);
      const step = clamp(jump / .85);
      player.current = from + (target - from) * step * step * (3 - 2 * step);

      if (follow) {
        // Settle on whole lanes so the edge labels stay readable after a hop.
        const destination = clamp(player.current - Math.floor(view.visible * .28), limit);
        const delta = destination - camera.current;
        camera.current = still || (!animate && !Number.isFinite(previousCamera)) || Math.abs(delta) < .001
          ? destination : camera.current + delta * (1 - Math.exp(-dt / 122));
      }
      const offset = camera.current;
      // Static artwork is only repainted on pan, resize, or a confirmed lane change.
      if (previousCamera !== offset) {
        paintRoad(base, view, offset, labels.length, safe, lost);
        previousCamera = offset;
      }
      ctx.clearRect(0, 0, width, height);
      windmill(ctx, width, top, clock);
      ctx.save();
      ctx.beginPath();
      ctx.rect(0, top + 2 * size, width, bottom - top - 6 * size);
      ctx.clip();
      for (let i = Math.max(safe + 1, Math.floor(offset)); i <= Math.min(labels.length, Math.ceil(offset + width / lane)); i++) {
        const x = (i + .5 - offset) * lane;
        if (i === lost) {
          const brake = clamp(jump / .84);
          const stop = feet - 112 * size;
          traffic(ctx, i, x, top, bottom - top, size, clock, stop - (1 - brake) ** 2 * (stop - top + 80 * size));
        } else {
          traffic(ctx, i, x, top, bottom - top, size, clock);
        }
      }
      ctx.restore();
      laneSigns(ctx, view, offset, labels, safe, lost);
      const px = (player.current + .5 - offset) * lane;
      const dazed = lost != null && jump >= .82;
      if (px > -lane && px < width + lane) {
        const halo = dazed ? '#ff7277' : '#ffe655';
        oval(ctx, px, feet, 49 * size, 13 * size, halo + '60');
        ctx.strokeStyle = halo;
        ctx.lineWidth = size * 2.5;
        ctx.stroke();
        chicken(ctx, px, feet, size, clock, jump, dazed);
        if (!dazed && jump === 1) {
          ctx.save();
          ctx.translate(px, feet - (135 + 4 * Math.sin(clock / 260)) * size);
          ctx.scale(size, size);
          shape(ctx, 'M-13 -5H13L0 9Z', '#ffda38', '#6b4126', 2.6);
          ctx.restore();
        }
        if (animate && !still) {
          burst(ctx, px, feet - 47 * size, size, (elapsed - (from === target ? 0 : 302)) / 510, dazed);
        }
      }
    };

    pan.current = (delta, pixels = false) => {
      if (!view) return;
      follow = delta == null;
      setBrowsing(!follow);
      if (delta != null) camera.current = clamp(camera.current + (pixels ? delta / view.lane : delta), view.limit);
      request();
    };
    const observer = new ResizeObserver(resize);
    observer.observe(canvas);
    const visibility = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      if (visible) request();
    });
    visibility.observe(canvas);
    resize();
    document.addEventListener('visibilitychange', request);
    reduced.addEventListener('change', request);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      visibility.disconnect();
      reduced.removeEventListener('change', request);
      document.removeEventListener('visibilitychange', request);
    };
  }, [labels, round?.roundId, round?.status, safe, lost, target, animate, traffic]);

  const handleKey = (event: React.KeyboardEvent<HTMLCanvasElement>) => {
    const shifts: Record<string, number> = { ArrowLeft: -1, ArrowRight: 1, Home: -Infinity, End: Infinity };
    if (!(event.key in shifts)) return;
    event.preventDefault();
    pan.current(shifts[event.key]);
  };

  return <div className="road-scene-wrap">
    <canvas ref={background} aria-hidden="true" />
    <canvas ref={foreground} className="road-scene" tabIndex={0}
      aria-label="Road preview. Drag or use the left and right arrows to browse." onKeyDown={handleKey}
      onPointerDown={event => {
        if (!event.isPrimary) return;
        drag.current = event.clientX;
        event.currentTarget.setPointerCapture(event.pointerId);
      }}
      onPointerMove={event => {
        if (!event.isPrimary || drag.current == null) return;
        const distance = drag.current - event.clientX;
        if (!distance) return;
        drag.current = event.clientX;
        pan.current(distance, true);
      }}
      onLostPointerCapture={() => { drag.current = null; }}
    />
    <span className="sr-only">Last safe lane {safe} of {labels.length}. Traffic is decorative. The server determines every result.</span>
    {browsing && <button className="road-scene-hint" type="button" onClick={() => {
      pan.current(null);
      foreground.current?.focus({ preventScroll: true });
    }}><LocateFixed size={17} />Return to player</button>}
  </div>;
}
