import { box, gradient, oval, shape, surface, type Brush } from './paint';

const fleet = [
  ['coupe', '#ff8573', '#ff324a', '#a5173b'],
  ['taxi', '#fff381', '#ffbc16', '#ce6411'],
  ['van', '#59f9e4', '#14c5b4', '#087384'],
  ['pickup', '#a3e5ff', '#309bff', '#2350b2'],
  ['compact', '#edbbff', '#ac69fa', '#6a36b8'],
  ['delivery', '#ffe688', '#ff8322', '#d34319'],
  ['coupe', '#a8feff', '#20c2ff', '#1251cb'],
  ['compact', '#deff9e', '#88e431', '#3c8d29'],
] as const;

const ink = '#182339';
const pearl = '#fff7e7';
const glass = '#173856';

// The nose points up in local space. Paint each body once, including wheel
// wells and reflections, then move the cached sprites in the animation loop.
function vehicle([kind, light, color, dark]: typeof fleet[number]) {
  const ctx = surface(104, 180, 2);
  ctx.translate(52, 81);
  ctx.lineJoin = 'round';
  const utility = kind === 'delivery' || kind === 'pickup';
  const back = kind === 'delivery' ? 87 : kind === 'van' ? 71 : kind === 'compact' ? 46 : 61;
  const roof = kind === 'coupe' ? 17 : kind === 'pickup' ? 2 : kind === 'compact' ? 14 : 23;
  const windshield = kind === 'van' || kind === 'delivery' ? -53 : -34;
  const paint = gradient(ctx, -63, back, light, color, dark, color, dark);
  const reflection = gradient(ctx, windshield, windshield + 24, '#122844', '#32648b', '#79cfdf');
  for (const side of [-1, 1]) {
    for (const wheel of [-41, back - 23]) box(ctx, side * 32 - 5, wheel - 12, 10, 24, 4, '#111a2c');
    box(ctx, side * 34 - 7, windshield + 10, 14, 9, 4, color, ink, 2.5);
  }
  box(ctx, -34, -62, 68, back + 65, kind === 'van' ? 11 : 17, dark, ink, 3);
  box(ctx, -33, -64, 66, back + 62, kind === 'coupe' ? 19 : 13, paint, ink, 2);
  box(ctx, -30, -61, 60, back + 53, 11, '#ffffff22', '#fff9de66', 1.5);
  box(ctx, -14, -64, 28, 6, 3, ink);
  box(ctx, -11, -63, 22, 1.5, .7, '#b5cedd');
  for (const side of [-1, 1]) {
    ctx.save();
    ctx.scale(side, 1);
    shape(ctx, 'M16 -59Q27 -62 29 -47L20 -50Z', '#fff9c4', dark);
    shape(ctx, 'M19 -57L25 -54', null, 'white', 3);
    if (windshield > -50) shape(ctx, 'M11 -54L17 -51L22 -38L15 -41Z', dark);
    box(ctx, 16, back - 9, 13, 7, 3, '#ff2947', '#81213b');
    box(ctx, 17, back - 8, 9, 2, 1, '#ffb1a2');
    if (kind === 'coupe') box(ctx, 2, -61, 6, 115, 1, pearl);
    ctx.restore();
  }
  box(ctx, -8, back - 7, 16, 5, 1.5, pearl, dark, 1);
  ctx.save();
  ctx.translate(0, windshield);
  shape(ctx, 'M-29 4 Q0 -5 29 4L24 25Q0 19 -24 25Z', reflection, ink, 2.5);
  shape(ctx, 'M-23 6L-14 4L0 21L-11 21ZM-9 4L-5 4L9 21H5Z', '#c3f7ff60');
  shape(ctx, 'M-25 6Q0 -1 25 6', null, '#ace2f1', 1.7);
  ctx.restore();

  if (kind === 'delivery') {
    box(ctx, -38, -21, 76, 104, 6, '#798aa4', ink, 3);
    box(ctx, -36, -23, 72, 99, 5, gradient(ctx, -25, 70, 'white', '#d6ebfc', '#a7bbcf'), ink);
    for (let i = -31; i < 32; i += 10) box(ctx, i, -18, 3, 88, 1, '#ffffffad');
    oval(ctx, 0, 25, 22, 22, color);
    shape(ctx, 'M3 6L-14 29H-3L-7 44L14 20H2Z', pearl);
  } else if (kind === 'van') {
    box(ctx, -30, -27, 60, 86, 7, pearl, dark);
    box(ctx, -23, -17, 46, 31, 6, glass, '#9db8c7', 3);
    shape(ctx, 'M-20 -13H-8L14 10H2Z', '#62abca');
    for (let i = 0; i < 4; i++) box(ctx, -20, 24 + i * 6, 40, 3, 1, '#c4d0d9');
    box(ctx, -21, 60, 42, 6, 2, glass);
  } else {
    box(ctx, -30, -11, 60, roof + 15, 6, glass, ink);
    box(ctx, -32, 1, 64, 4, 1, dark);
    box(ctx, -24, -13, 48, roof + 14, 7, gradient(ctx, -14, roof, light, color), dark);
    box(ctx, -19, -11, 38, 3, 1, '#ffffff99');
    if (utility) {
      box(ctx, -28, 8, 56, 43, 3, '#223750', dark, 3);
      for (let i = -22; i <= 22; i += 7) box(ctx, i, 13, 3, 32, 1, '#485a74');
      box(ctx, -23, 5, 46, 5, 2, glass);
    } else {
      box(ctx, -24, roof + 3, 48, 15, 5, gradient(ctx, roof, roof + 17, '#14223d', '#487a9c'), ink);
      box(ctx, -21, roof + 6, 42, 2, 1, '#81c5ee77');
    }
    if (kind === 'taxi') {
      box(ctx, -21, -4, 42, 19, 4, '#fff4ad', ink);
      ctx.font = '900 12px Arial';
      ctx.textAlign = 'center';
      ctx.fillStyle = ink;
      ctx.fillText('TAXI', 0, 10);
      for (let i = 0; i < 10; i++) {
        box(ctx, i * 5 - 25, 46 + i % 2 * 4, 5, 4, 0, ink);
      }
    }
    if (kind === 'coupe') {
      for (const x of [-8, 2]) box(ctx, x, -12, 6, roof + 12, 0, pearl);
      box(ctx, -31, 43, 62, 9, 3, dark, ink);
      box(ctx, -29, 44, 58, 4, 2, color);
    }
  }
  return { image: ctx.canvas, back };
}

export function createTraffic() {
  const sprites = fleet.map(vehicle);
  return (ctx: Brush, lane: number, x: number, roadY: number, height: number, size: number, time: number, impact?: number) => {
    const type = (lane - 1) % sprites.length;
    const { image, back } = sprites[type];
    const down = lane % 2 === 1 || impact !== undefined;
    const distance = height + (back + 115) * size;
    const duration = 2350 + (type * 379 % 1120) + (back > 65 ? 550 : 0);
    const phase = (time / duration + lane * .409 + (down ? .08 : .84)) % 1;
    const travel = phase * distance - (back + 25) * size;
    const y = impact ?? (roadY + (down ? travel : height - travel));
    const drift = impact === undefined ? Math.sin(phase * 4 + lane) * 2 : 0;
    ctx.save();
    ctx.translate(x + drift, y);
    ctx.scale(size, size);
    if (down) ctx.rotate(Math.PI);
    const shadow = down ? -1 : 1;
    box(ctx, -36 + shadow * 5, -62 + shadow * 8, 73, back + 65, 16, '#0b122950');
    box(ctx, -35 + shadow * 2, -64 + shadow * 4, 70, back + 67, 15, '#080e245c');
    for (const side of [-1, 1]) {
      oval(ctx, 22 * side, -61, 12, 17, '#fff69b29');
      if (impact === undefined) {
        box(ctx, side * 34, back - 10, 2, 42, 1, '#e3f6ff4d');
        box(ctx, side * 40, back - 25, 1, 31, 1, '#e3f6ff55');
      }
    }
    ctx.drawImage(image, -52, -81, 104, 180);
    ctx.restore();
  };
}
