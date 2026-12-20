import React, { useLayoutEffect, useRef } from 'react';

const POINTS = [5, 4, 10, 6, 12, 2, 8, 7, 3, 11, 1, 9];
const CENTER = 200;
const OUTER_RADIUS = 178;
const INNER_RADIUS = 72;

const polar = (radius: number, degrees: number) => {
  const angle = degrees * Math.PI / 180;
  return { x: CENTER + Math.cos(angle) * radius, y: CENTER + Math.sin(angle) * radius };
};

const wedgePath = (index: number) => {
  const start = -105 + index * 30;
  const end = start + 30;
  const a = polar(OUTER_RADIUS, start);
  const b = polar(OUTER_RADIUS, end);
  return `M ${CENTER} ${CENTER} L ${a.x} ${a.y} A ${OUTER_RADIUS} ${OUTER_RADIUS} 0 0 1 ${b.x} ${b.y} Z`;
};

const rotate = (angle: number) => `rotate(${angle}deg)`;

const readAngle = (node: HTMLElement) => {
  const transform = getComputedStyle(node).transform;
  if (transform === 'none') return 0;
  const Matrix = window.DOMMatrixReadOnly;
  if (!Matrix) return 0;
  const matrix = new Matrix(transform);
  return (Math.atan2(matrix.b, matrix.a) * 180 / Math.PI + 360) % 360;
};

type Props = {
  points?: number[];
  redNumbers?: number[];
  spinToken: string | null;
  result: number | null;
  onFinished: (roundId: string) => void;
};

export const RouletteWheel: React.FC<Props> = ({ points = POINTS, redNumbers, spinToken, result, onFinished }) => {
  const rotorRef = useRef<HTMLDivElement>(null);
  const trackRef = useRef<HTMLDivElement>(null);
  const rolling = spinToken !== null;
  const landed = rolling ? null : result;
  const index = result == null ? -1 : points.indexOf(result);

  useLayoutEffect(() => {
    const rotor = rotorRef.current;
    const track = trackRef.current;
    if (!rotor || !track) return;

    const target = index < 0 ? 0 : (360 - index * 30) % 360;
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduced || !rotor.animate || !window.DOMMatrixReadOnly) {
      if (spinToken && index >= 0) {
        rotor.style.transform = rotate(target);
        track.style.transform = rotate(0);
        onFinished(spinToken);
      }
      return;
    }

    const start = readAngle(rotor);
    const ball = readAngle(track);
    if (!spinToken) {
      // Keep the wheel alive between rounds. Freezing the current transform on
      // cleanup lets a later spin continue from the exact visible angle.
      const idle = rotor.animate(
        [{ transform: rotate(start) }, { transform: rotate(start + 360) }],
        { duration: 24000, iterations: Infinity, easing: 'linear' },
      );
      return () => {
        rotor.style.transform = rotate(readAngle(rotor));
        idle.cancel();
      };
    }

    if (index < 0) {
      // Build momentum from the idle pace while the server confirms the round.
      const wheelLoop = rotor.animate([
        { transform: rotate(start), offset: 0, easing: 'cubic-bezier(.55,0,.85,.35)' },
        { transform: rotate(start + 360), offset: .24, easing: 'linear' },
        { transform: rotate(start + 3 * 360), offset: 1 },
      ], { duration: 5200, iterations: Infinity });
      const ballLoop = track.animate([
        { transform: rotate(ball), offset: 0, easing: 'cubic-bezier(.55,0,.85,.35)' },
        { transform: rotate(ball - 360), offset: .24, easing: 'linear' },
        { transform: rotate(ball - 5 * 360), offset: 1 },
      ], { duration: 5200, iterations: Infinity });
      return () => {
        // Keep both current positions when the final result arrives.
        rotor.style.transform = rotate(readAngle(rotor));
        track.style.transform = rotate(readAngle(track));
        wheelLoop.cancel();
        ballLoop.cancel();
      };
    }

    const end = start + 3 * 360 + (target - start + 360) % 360;
    const orbitEnd = -Math.ceil((ball + 5 * 360) / 360) * 360;
    const duration = 5200;
    rotor.style.transform = rotate(target);
    track.style.transform = rotate(0);
    const wheel = rotor.animate([
      { transform: rotate(start), offset: 0, easing: 'cubic-bezier(.55,0,.85,.35)' },
      { transform: rotate(start + 32), offset: .14, easing: 'linear' },
      { transform: rotate(end - 24), offset: .82, easing: 'cubic-bezier(.18,.68,.18,1)' },
      { transform: rotate(end), offset: 1 },
    ], { duration });
    const orbit = track.animate([
      { transform: rotate(ball), offset: 0, easing: 'cubic-bezier(.55,0,.85,.35)' },
      { transform: rotate(ball - 360), offset: .14, easing: 'linear' },
      { transform: rotate(orbitEnd + 24), offset: .82, easing: 'cubic-bezier(.18,.68,.18,1)' },
      { transform: rotate(orbitEnd), offset: 1 },
    ], { duration });

    let disposed = false;
    let completed = false;
    let finishTimeout: number | null = null;
    void Promise.all([wheel.finished, orbit.finished]).then(() => {
      if (disposed || completed) return;
      completed = true;
      rotor.style.transform = rotate(target);
      track.style.transform = rotate(0);
      wheel.cancel();
      orbit.cancel();
      // Leave a short, still landing beat before publishing the result.
      finishTimeout = window.setTimeout(() => {
        if (!disposed) onFinished(spinToken);
      }, 350);
    }).catch(() => {
      // Cancellation is expected when another round state replaces this one.
    });
    return () => {
      disposed = true;
      if (finishTimeout !== null) window.clearTimeout(finishTimeout);
      wheel.cancel();
      orbit.cancel();
    };
  }, [spinToken, index, onFinished]);

  return (
    <div className={`mr-wheel${rolling ? ' is-rolling' : ''}`} role="img"
      aria-label={landed == null ? 'Mini Roulette wheel' : `Mini Roulette landed on ${landed}`}>
      <div className="mr-wheel__rim" />
      <div ref={rotorRef} className="mr-wheel__rotor">
        <svg className="mr-wheel__svg" viewBox="0 0 400 400" aria-hidden="true">
          <defs>
            <radialGradient id="mr-wheel-core" cx="38%" cy="28%">
              <stop offset="0" stopColor="#fff7e6" />
              <stop offset=".55" stopColor="#ead9cf" />
              <stop offset="1" stopColor="#9c6066" />
            </radialGradient>
            <linearGradient id="mr-wheel-metal" x1="0" x2="1" y1="0" y2="1">
              <stop offset="0" stopColor="#fff0bd" />
              <stop offset=".48" stopColor="#c99a45" />
              <stop offset="1" stopColor="#704411" />
            </linearGradient>
          </defs>
          <circle cx={CENTER} cy={CENTER} r="194" fill="#062718" />
          <circle cx={CENTER} cy={CENTER} r="187" fill="url(#mr-wheel-metal)" />
          <circle cx={CENTER} cy={CENTER} r="181" fill="#080b0a" />
          {points.map((number, index) => {
            const angle = -90 + index * 30;
            const label = polar(131, angle);
            const red = redNumbers?.includes(number) ?? index % 2 === 0;
            return (
              <g key={number}>
                <path d={wedgePath(index)} fill={red ? '#dd092d' : '#121314'} stroke="#080a09" strokeWidth="2" />
                <path d={`M ${CENTER} ${CENTER} L ${polar(174, -105 + index * 30).x} ${polar(174, -105 + index * 30).y}`}
                  stroke="#ffffff" strokeOpacity=".09" strokeWidth="1" />
                <text x={label.x} y={label.y} textAnchor="middle" dominantBaseline="central"
                  transform={`rotate(${index * 30} ${label.x} ${label.y})`} className="mr-wheel__number">{number}</text>
              </g>
            );
          })}
          <circle cx={CENTER} cy={CENTER} r={INNER_RADIUS + 5} fill="#070a09" />
          <circle cx={CENTER} cy={CENTER} r={INNER_RADIUS} fill="url(#mr-wheel-core)" stroke="#fff0d5" strokeOpacity=".6" strokeWidth="2" />
          <g className="mr-wheel__hub">
            <path d="M200 200 L177 181 M200 200 L223 180 M200 200 L228 216 M200 200 L181 225"
              stroke="#0a0b0b" strokeWidth="11" strokeLinecap="round" />
            <circle cx="177" cy="181" r="8" fill="#080909" /><circle cx="223" cy="180" r="8" fill="#080909" />
            <circle cx="228" cy="216" r="8" fill="#080909" /><circle cx="181" cy="225" r="8" fill="#080909" />
            <circle cx={CENTER} cy={CENTER} r="13" fill="#090a09" stroke="#332b27" strokeWidth="3" />
          </g>
          <circle cx={CENTER} cy={CENTER} r="177" fill="none" stroke="#fff" strokeOpacity=".12" strokeWidth="1" />
        </svg>
      </div>
      <div ref={trackRef} className="mr-wheel__ball-track" aria-hidden="true"><i /></div>
      <div className="mr-wheel__pointer" aria-hidden="true"><i /></div>
      <div className="mr-wheel__caption" aria-live="polite">
        {landed == null ? (rolling ? 'The wheel is spinning' : '12 numbers · fair draw') : `Result · ${landed}`}
      </div>
    </div>
  );
};
