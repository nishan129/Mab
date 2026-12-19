import React, { useEffect, useRef, useState } from 'react';

const RED = new Set([1, 3, 5, 8, 10, 12]);
const POINTS = [5, 4, 10, 6, 12, 2, 8, 7, 3, 11, 1, 9];
const CENTER = 200;
const OUTER_RADIUS = 178;
const INNER_RADIUS = 72;
const TAU = Math.PI * 2;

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

const currentDegrees = (element: HTMLElement) => {
  const matrix = new DOMMatrixReadOnly(getComputedStyle(element).transform);
  return (Math.atan2(matrix.b, matrix.a) * 180 / Math.PI + 360) % 360;
};

type Props = {
  spinToken: string | null;
  result: number | null;
  onFinished?: () => void;
};

export const RouletteWheel: React.FC<Props> = ({ spinToken, result, onFinished }) => {
  const rotorRef = useRef<HTMLDivElement>(null);
  const rotationRef = useRef(0);
  const handledResultRef = useRef<number | null>(null);
  const fallbackRef = useRef<number | null>(null);
  const [rolling, setRolling] = useState(false);
  const [landed, setLanded] = useState<number | null>(null);

  useEffect(() => {
    const rotor = rotorRef.current;
    if (!rotor) return;
    if (!spinToken) {
      rotor.style.animation = 'none';
      setRolling(false);
      return;
    }
    if (fallbackRef.current !== null) window.clearTimeout(fallbackRef.current);
    handledResultRef.current = null;
    setLanded(null);
    setRolling(true);
    rotor.style.transition = 'none';
    rotor.style.transform = `rotate(${rotationRef.current}deg)`;
    rotor.style.setProperty('--mr-wheel-start', `${rotationRef.current}deg`);
    void rotor.offsetWidth;
    rotor.style.animation = window.matchMedia('(prefers-reduced-motion: reduce)').matches
      ? 'none' : 'mini-roulette-wheel-spin 1.35s linear infinite';
    return () => {
      if (fallbackRef.current !== null) window.clearTimeout(fallbackRef.current);
      rotor.style.animation = 'none';
    };
  }, [spinToken]);

  useEffect(() => {
    const rotor = rotorRef.current;
    if (!rotor || !spinToken || result == null || !POINTS.includes(result)
        || handledResultRef.current === result) return;
    handledResultRef.current = result;

    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const current = currentDegrees(rotor);
    const targetIndex = POINTS.indexOf(result);
    const desired = (360 - targetIndex * 30) % 360;
    const delta = (desired - current + 360) % 360;
    const turns = reduced ? 1 : 5;
    const target = current + delta + turns * 360;
    const duration = reduced ? 850 : 4700;

    rotor.style.animation = 'none';
    rotor.style.transition = 'none';
    rotor.style.transform = `rotate(${current}deg)`;
    void rotor.offsetWidth;
    setLanded(result);
    setRolling(true);
    requestAnimationFrame(() => {
      rotor.style.transition = `transform ${duration}ms cubic-bezier(.12,.72,.12,1)`;
      rotor.style.transform = `rotate(${target}deg)`;
    });

    let completed = false;
    const complete = () => {
      if (completed) return;
      completed = true;
      rotationRef.current = target;
      setRolling(false);
      onFinished?.();
      rotor.removeEventListener('transitionend', onTransitionEnd);
      if (fallbackRef.current !== null) window.clearTimeout(fallbackRef.current);
      fallbackRef.current = null;
    };
    const onTransitionEnd = (event: TransitionEvent) => {
      if (event.target === rotor && event.propertyName === 'transform') complete();
    };
    rotor.addEventListener('transitionend', onTransitionEnd);
    fallbackRef.current = window.setTimeout(complete, duration + 180);
    return () => {
      rotor.removeEventListener('transitionend', onTransitionEnd);
      if (fallbackRef.current !== null) window.clearTimeout(fallbackRef.current);
    };
  }, [result, spinToken, onFinished]);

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
          {POINTS.map((number, index) => {
            const angle = -90 + index * 30;
            const label = polar(131, angle);
            return (
              <g key={number}>
                <path d={wedgePath(index)} fill={RED.has(number) ? '#dd092d' : '#121314'} stroke="#080a09" strokeWidth="2" />
                <path d={`M ${CENTER} ${CENTER} L ${polar(174, -105 + index * 30).x} ${polar(174, -105 + index * 30).y}`}
                  stroke="#ffffff" strokeOpacity=".09" strokeWidth="1" />
                <text x={label.x} y={label.y} textAnchor="middle" dominantBaseline="central"
                  className="mr-wheel__number">{number}</text>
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
      <div className="mr-wheel__ball-track" aria-hidden="true"><i /></div>
      <div className="mr-wheel__pointer" aria-hidden="true"><i /></div>
      <div className="mr-wheel__caption" aria-live="polite">
        {landed == null ? (rolling ? 'The wheel is spinning' : '12 numbers · fair draw') : `Result · ${landed}`}
      </div>
    </div>
  );
};
