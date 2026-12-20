import React, { useEffectEvent, useLayoutEffect, useRef } from 'react';

const POINTS = [5, 4, 10, 6, 12, 2, 8, 7, 3, 11, 1, 9];
const CENTER = 200;
const OUTER_RADIUS = 178;
const INNER_RADIUS = 72;
const POCKET_ANGLE = 360 / POINTS.length;
const IDLE_SPEED = 15; // degrees per second
const WHEEL_SPEED = 480;
const BALL_SPEED = -780;
const LAUNCH_SECONDS = 0.8;
const MIN_SPIN_SECONDS = 1.2;
const BRAKE_SECONDS = 3.8;
const REST_SECONDS = 0.35;

const polar = (radius: number, degrees: number) => {
  const angle = degrees * Math.PI / 180;
  return { x: CENTER + Math.cos(angle) * radius, y: CENTER + Math.sin(angle) * radius };
};

const wedgePath = (index: number) => {
  const start = -90 + (index - 0.5) * POCKET_ANGLE;
  const end = start + POCKET_ANGLE;
  const a = polar(OUTER_RADIUS, start);
  const b = polar(OUTER_RADIUS, end);
  return `M ${CENTER} ${CENTER} L ${a.x} ${a.y} A ${OUTER_RADIUS} ${OUTER_RADIUS} 0 0 1 ${b.x} ${b.y} Z`;
};

// Accelerate once, then keep cruising for as long as the server needs.
function travel(seconds: number, from: number, to: number) {
  const ramp = Math.min(seconds, LAUNCH_SECONDS);
  return from * ramp + (to - from) * ramp * ramp / (2 * LAUNCH_SECONDS) + to * (seconds - ramp);
}

function brakeTo(start: number, speed: number, target: number) {
  // Choose whole turns near the natural stopping distance. The cubic matches
  // the incoming speed and reaches zero velocity exactly at the target.
  const tangent = speed * BRAKE_SECONDS;
  const end = target + 360 * Math.round((start + tangent / 2 - target) / 360);
  return (t: number) => start + (end - start) * t * t * (3 - 2 * t) + tangent * t * (1 - t) ** 2;
}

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
  const pose = useRef({ wheel: 0, ball: 0, idleSpeed: 0 });
  const rolling = spinToken !== null;
  const landed = rolling ? null : result;
  const index = result == null ? -1 : points.indexOf(result);
  const idlePocket = rolling ? -1 : index;
  // A result can arrive on any frame. Reading it must not restart the launch.
  const confirmedPocket = useEffectEvent(() => index);
  const finishRound = useEffectEvent((roundId: string) => onFinished(roundId));

  useLayoutEffect(() => {
    const rotor = rotorRef.current;
    const track = trackRef.current;
    if (!rotor || !track) return;

    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const current = pose.current;
    const { wheel, ball, idleSpeed } = current;
    const paint = (wheelAngle: number, ballAngle: number) => {
      current.wheel = wheelAngle % 360;
      current.ball = ballAngle % 360;
      rotor.style.transform = `rotate(${current.wheel}deg)`;
      track.style.transform = `rotate(${current.ball}deg)`;
    };

    // Carry the ball in its winning pocket even as idle rotation resumes.
    const restingBall = idlePocket < 0 ? ball : wheel + idlePocket * POCKET_ANGLE;
    if (!spinToken && reduced) {
      if (idlePocket >= 0) paint(-idlePocket * POCKET_ANGLE, 0);
      return;
    }

    let frame: number;
    let elapsed = 0;
    let previous = performance.now();
    let stoppedAt: number | undefined;
    let landing: { at: number; wheel: (t: number) => number; ball: (t: number) => number } | undefined;
    const tick = (now: number) => {
      // A suspended tab must not skip straight past the visible landing.
      elapsed += Math.max(0, Math.min(now - previous, 64)) / 1000;
      previous = now;
      if (!spinToken) {
        const offset = travel(elapsed, idleSpeed, IDLE_SPEED);
        current.idleSpeed = idleSpeed + (IDLE_SPEED - idleSpeed) * Math.min(1, elapsed / LAUNCH_SECONDS);
        paint(wheel + offset, restingBall + offset);
      } else if (stoppedAt !== undefined) {
        if (elapsed - stoppedAt >= REST_SECONDS) {
          finishRound(spinToken);
          return;
        }
      } else if (landing) {
        const t = Math.min(1, (elapsed - landing.at) / BRAKE_SECONDS);
        paint(landing.wheel(t), landing.ball(t));
        if (t === 1) stoppedAt = elapsed;
      } else {
        current.idleSpeed = 0;
        if (!reduced) {
          paint(wheel + travel(elapsed, idleSpeed, WHEEL_SPEED), ball + travel(elapsed, idleSpeed, BALL_SPEED));
        }
        const pocket = confirmedPocket();
        if (pocket >= 0 && (reduced || elapsed >= MIN_SPIN_SECONDS)) {
          const target = -pocket * POCKET_ANGLE;
          if (reduced) {
            paint(target, 0);
            stoppedAt = elapsed;
          } else {
            landing = {
              at: elapsed,
              wheel: brakeTo(current.wheel, WHEEL_SPEED, target),
              ball: brakeTo(current.ball, BALL_SPEED, 0),
            };
          }
        }
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [spinToken, idlePocket]);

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
            const angle = -90 + index * POCKET_ANGLE;
            const label = polar(131, angle);
            const red = redNumbers?.includes(number) ?? index % 2 === 0;
            return (
              <g key={number}>
                <path d={wedgePath(index)} fill={red ? '#dd092d' : '#121314'} stroke="#080a09" strokeWidth="2" />
                <path d={`M ${CENTER} ${CENTER} L ${polar(174, angle - POCKET_ANGLE / 2).x} ${polar(174, angle - POCKET_ANGLE / 2).y}`}
                  stroke="#ffffff" strokeOpacity=".09" strokeWidth="1" />
                <text x={label.x} y={label.y} textAnchor="middle" dominantBaseline="central"
                  transform={`rotate(${index * POCKET_ANGLE} ${label.x} ${label.y})`} className="mr-wheel__number">{number}</text>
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
