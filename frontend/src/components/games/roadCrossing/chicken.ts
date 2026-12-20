import { gradient, oval, shape, star, TAU, type Brush } from './paint';

const outline = '#512e40';
const bill = '#ac4616';

function eye(ctx: Brush, x: number, y: number, radius: number, blink: boolean, dazed: boolean) {
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(radius / 10, radius / 10);
  if (dazed || blink) {
    shape(ctx, dazed ? 'M-5 -5L5 5M-5 5L5 -5' : 'M-7 1Q0 -5 7 1', null, outline, 3.5);
  } else {
    oval(ctx, 0, 0, 10, 12, outline);
    oval(ctx, 0, 0, 8.6, 10.6, 'white');
    oval(ctx, 2, 1, 6.6, 8.7, gradient(ctx, -6, 10, '#172039', '#492c36', '#c87930'));
    oval(ctx, 2.6, 0, 4.7, 6.5, '#151526');
    oval(ctx, 0, -4, 2.8, 3, 'white');
    oval(ctx, 5, 4, 1.2, 1.3, '#fffad0');
  }
  ctx.restore();
}

function head(ctx: Brush, time: number, flying: boolean, dazed: boolean) {
  const plumage = gradient(ctx, -80, -29, '#fffef6', '#ffffff', '#c1dcf6');
  const red = gradient(ctx, -111, -73, '#ff9762', '#ff4238', '#c21d44');
  // Comb and cheek tufts sit on different planes so the face can tilt on landing.
  shape(ctx, 'M-13 -78C-32 -99 -18 -106 -8 -95C-10 -117 9 -116 9 -96C22 -114 33 -93 17 -80Z', red, outline, 3);
  shape(ctx, 'M-4 -104Q-1 -110 3 -104M16 -97L18 -98', null, '#ffb9a0', 3);
  shape(ctx, 'M-25 -67C-18 -93 24 -95 31 -67Q39 -46 20 -37Q-4 -26 -27 -39L-22 -43Q-31 -43 -34 -52L-27 -51Q-31 -59 -25 -67Z', plumage, outline, 3);
  shape(ctx, 'M-24 -55Q-13 -39 12 -41Q-5 -35 -20 -42L-16 -46Z', '#b1daef');
  shape(ctx, 'M18 -45Q14 -29 24 -29Q35 -31 29 -46Z', '#ef3744', outline, 2.5);
  oval(ctx, -10, -50, 7, 3.6, '#ffa489', .2);
  const blink = time % 3870 > 3730;
  eye(ctx, 23, -65, 7.8, blink, dazed);
  eye(ctx, 3, -64, 10.4, blink, dazed);
  shape(ctx, 'M-7 -77Q-1 -82 5 -79', null, outline, 2.5);
  const open = flying || dazed || time % 5800 > 5400;
  shape(ctx, open ? 'M14 -51Q22 -30 33 -50Z' : 'M14 -51Q23 -39 35 -51Z', open ? '#c0531b' : '#ff941d', bill);
  shape(ctx, 'M13 -53Q22 -67 40 -53Q43 -50 36 -49L16 -49Q11 -49 13 -53Z',
    gradient(ctx, -60, -48, '#fffca5', '#ffcc2e', '#ff8b0c'), bill, 2.4);
  oval(ctx, 24, -55.5, 4, 1.4, '#fff7a0', -.1);
}

// Feet, tail, scarf, wing and head each move around their own joint.
export function chicken(ctx: Brush, x: number, floor: number, size: number, time: number, progress: number, dazed: boolean) {
  const arc = Math.sin(Math.PI * progress);
  const landing = Math.sin(Math.PI * Math.max(0, (progress - .82) / .18));
  const bob = Math.sin(time / 310);
  const motion = dazed ? 0 : arc;
  ctx.save();
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';
  ctx.translate(x, floor);
  ctx.scale(size, size);
  oval(ctx, 1, 1, 39 - 12 * motion, 8, '#09132959');
  oval(ctx, 1, 0, 29 - 8 * motion, 5, '#0e142c66');
  ctx.translate(0, -motion * 42);
  ctx.scale(1 + landing * .09, 1 - landing * .11);
  for (const side of [1, -1]) {
    ctx.save();
    ctx.translate(side * 11, -17);
    ctx.rotate(-side * motion * 1.1);
    shape(ctx, 'M-3 0H3V10Q17 6 13 14Q11 18 -5 16Q-10 14 -4 9Z', '#ff9e1a', bill, 2.8);
    shape(ctx, 'M0 11L8 11', null, '#ffda54', 2);
    ctx.restore();
  }
  ctx.translate(0, dazed ? 8 : bob * 1.6);
  ctx.rotate(dazed ? -.16 : motion * .14);
  const white = gradient(ctx, -58, -10, '#ffffff', '#fffcf2', '#aacbea');
  shape(ctx, 'M-23 -27Q-42 -27 -49 -48Q-47 -53 -38 -49Q-45 -65 -32 -57Q-31 -71 -20 -51Z', white, outline, 3);
  shape(ctx, 'M-26 -51C-6 -65 20 -56 26 -34C33 -4 -23 -1 -32 -25Q-38 -39 -26 -51Z', white, outline, 3);
  ctx.save();
  ctx.translate(-18, -46);
  ctx.rotate(.17 * bob + .55 * motion);
  shape(ctx, 'M5 5Q-13 -10 -27 -4L-20 1L-25 10Q-10 13 5 5Z', '#14cbdc', '#143c59', 2.5);
  ctx.restore();
  shape(ctx, 'M-22 -49L22 -44L17 -29Q-18 -33 -22 -49Z', '#08a5c6', '#153a59', 2.4);
  shape(ctx, 'M-18 -45Q0 -37 19 -40', null, '#7efaff', 3);
  star(ctx, 11, -36, 5, '#ffdf43', .17);
  ctx.save();
  ctx.translate(-8, -32);
  ctx.rotate(.1 * bob + motion * (1.45 + Math.sin(progress * TAU * 2) * .49));
  shape(ctx, 'M5 -4C-1 -13 -15 -10 -28 1Q-29 7 -22 7Q-23 13 -15 12C-2 17 10 7 5 -4Z',
    gradient(ctx, -10, 14, 'white', '#effaff', '#b6d6ec'), '#54637a', 2.3);
  shape(ctx, 'M-19 0Q-9 -6 -3 -3', null, 'white', 3.5);
  ctx.restore();
  ctx.translate(motion * 4, bob * .7);
  ctx.rotate(dazed ? .32 : bob * .025 - motion * .1);
  head(ctx, time, motion > .2, dazed);
  ctx.restore();

  if (dazed) {
    for (let i = 0; i < 3; i++) {
      const angle = time / 380 + i * TAU / 3;
      star(ctx, x + Math.cos(angle) * size * 36, floor - size * (110 + Math.sin(angle) * 9), size * (7 + 2 * Math.sin(angle)), '#ffe14e', angle);
    }
  }
}

export function burst(ctx: Brush, x: number, y: number, size: number, t: number, loss: boolean) {
  if (t <= 0 || t >= 1) return;
  ctx.save();
  ctx.globalAlpha = 1 - t * t;
  for (let i = 0; i < 12; i++) {
    const angle = i * TAU / 12;
    const distance = (32 + t * (50 + (i % 3) * 14)) * size;
    const px = x + Math.cos(angle) * distance;
    const py = y + Math.sin(angle) * distance + size * (t * t * 80 - 64 * t);
    if (i % 3 === 0) star(ctx, px, py, size * (10 - 4 * t), loss ? '#ff9145' : '#ffef69', angle + t * 3);
    else oval(ctx, px, py, size * 3, size * 6, i % 2 ? '#fffada' : loss ? '#ff6170' : '#74ffe4', angle + t * 4);
  }
  ctx.restore();
}
