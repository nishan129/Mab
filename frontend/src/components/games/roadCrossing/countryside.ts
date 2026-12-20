import { box, gradient, oval, shape, type Brush } from './paint';

function cloud(ctx: Brush, x: number, y: number, scale: number) {
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(scale, scale);
  shape(ctx, 'M-70 0Q-67 -13 -46 -10Q-42 -30 -20 -24C-12 -60 38 -54 40 -19Q61 -25 66 -8Q80 -9 85 0Z',
    gradient(ctx, -50, 0, '#ffffff', '#fffde7', '#cef1ff'));
  ctx.restore();
}

function house(ctx: Brush, x: number, y: number, scale: number, roof: string) {
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(scale, scale);
  box(ctx, -36, -25, 66, 26, 1, '#f4ab52');
  box(ctx, -40, -45, 7, 18, 1, '#ac5a3f');
  shape(ctx, 'M-52 -25L-36 -46H10L36 -25Z', roof, '#9e4640');
  shape(ctx, 'M-10 0V-25L11 -45L32 -25V0Z', '#ffefb4');
  shape(ctx, 'M-17 -24L11 -48L38 -24', null, '#a44836', 5);
  box(ctx, 5, -19, 12, 20, 1, '#863b34', '#fff9d6');
  for (const dx of [-32, -22, 22]) box(ctx, dx, -19, 6, 10, 1, '#3a7291', '#fff9d6');
  ctx.restore();
}

function tree(ctx: Brush, x: number, y: number, size: number) {
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(size, size);
  oval(ctx, 5, 1, 29, 5, '#35733166');
  shape(ctx, 'M-6 1L-2 -31L5 -31L7 1Z', '#804421');
  shape(ctx, 'M0 -11L-15 -29M1 -18L14 -32', null, '#803c29', 4);
  oval(ctx, 0, -41, 30, 22, '#147354');
  oval(ctx, -17, -42, 18, 19, '#32a445');
  oval(ctx, 12, -42, 20, 16, '#269746');
  oval(ctx, 0, -57, 24, 29, gradient(ctx, -86, -32, '#cde72a', '#74cc27', '#269846'));
  oval(ctx, -14, -54, 16, 15, '#8ad925');
  oval(ctx, 14, -52, 16, 13, '#6dc52a');
  oval(ctx, -6, -75, 12, 6, '#ddfa58', -.35);
  oval(ctx, -24, -53, 6, 4, '#bcf347', -.5);
  ctx.restore();
}

function bushes(ctx: Brush, x: number, y: number, size: number) {
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(size, size);
  for (let i = 0; i < 5; i++) {
    const h = 9 + (i * 13 % 8);
    const dx = (i - 2) * 12;
    oval(ctx, dx, -h / 2, h + 2, h, '#20784c');
    oval(ctx, dx - 1, -h * .86, h + 1, h, i % 2 ? '#46b732' : '#56bd29');
    oval(ctx, dx - 4, -h * 1.4, h * .68, h * .39, '#a8e531', -.22);
  }
  ctx.restore();
}

function flower(ctx: Brush, x: number, y: number, size: number, color: string) {
  oval(ctx, x - size, y + size * 1.4, size * 1.6, size * .6, '#31843d', .5);
  oval(ctx, x + size, y + size, size * 1.6, size * .6, '#31843d', -.6);
  oval(ctx, x, y, size, size * 2, color, .7);
  oval(ctx, x, y, size, size * 2, color, -.9);
  oval(ctx, x, y, size * .82, size * .82, '#ffae19');
}

function fence(ctx: Brush, width: number, y: number) {
  box(ctx, -5, y - 13, width + 10, 5, 0, '#ad7b44');
  box(ctx, -5, y - 14, width + 10, 4, 0, '#fdf1c3');
  for (let x = 6; x < width; x += 41) {
    box(ctx, x, y - 21, 9, 21, 2, '#be8b56');
    box(ctx, x - 1, y - 23, 8, 21, 2, '#fff4cf');
  }
}

// A distant farm above the expressway. Kept at a fixed horizon while the
// near verge and road move with the camera.
export function landscape(ctx: Brush, width: number, height: number) {
  ctx.save();
  const scale = height / 146;
  const w = width / scale;
  ctx.scale(scale, scale);
  ctx.fillStyle = gradient(ctx, 0, 113, '#34b7ff', '#89e6ff', '#fffcc2');
  ctx.fillRect(0, 0, w, 146);
  const sun = w * .72;
  const glow = ctx.createRadialGradient(sun, 39, 16, sun, 39, 80);
  glow.addColorStop(0, '#ffffaab0');
  glow.addColorStop(1, '#fff5ae00');
  oval(ctx, sun, 39, 80, 80, glow);
  oval(ctx, sun, 39, 25, 25, '#fff9ad');
  oval(ctx, sun, 39, 21, 21, '#fffedc');
  for (let x = 32; x < w + 200; x += 388) {
    cloud(ctx, x, 57, .94);
    cloud(ctx, x + 138, 40, .46);
    cloud(ctx, x + 233, 69, .78);
  }
  for (let x = -50; x < w + 300; x += 286) {
    oval(ctx, x, 111, 197, 65, '#6acabc', -.04);
    oval(ctx, x + 137, 107, 116, 54, '#57b4a8');
    oval(ctx, x, 119, 210, 51, '#9cda40', .12);
    oval(ctx, x + 155, 119, 147, 41, '#64bf40', -.1);
  }
  ctx.fillStyle = gradient(ctx, 106, 145, '#bbdf27', '#79c533');
  ctx.fillRect(0, 106, w, 40);
  for (let x = -10; x < w + 50; x += 33) bushes(ctx, x, 108, .5 + (x % 9) * .025);
  for (let x = 72; x < w; x += 544) {
    house(ctx, x + 25, 107, .67, '#ce5744');
    house(ctx, x + 87, 108, 1.03, '#ff5942');
    house(ctx, x + 302, 107, .84, '#3b8eaf');
    tree(ctx, x + 166, 114, .65);
    tree(ctx, x + 268, 116, .85);
    tree(ctx, x + 413, 115, .61);
  }
  // Windmill tower.
  const mill = w * .52;
  ctx.save();
  ctx.translate(mill, 108);
  shape(ctx, 'M-21 0L-12 -58H12L21 0Z', '#fff4c9', '#af603e');
  shape(ctx, 'M10 -57L20 0H7Z', '#edbb78');
  shape(ctx, 'M-18 -55L0 -73L18 -55Z', '#ff583e', '#b23c35');
  box(ctx, -5, -17, 10, 17, 4, '#7a4438');
  box(ctx, -3, -35, 6, 10, 1, '#396884');
  ctx.restore();
  fence(ctx, w, 124);
  for (let x = -25; x < w + 60; x += 164) {
    bushes(ctx, x + 98, 126, .77);
    flower(ctx, x + 50, 121, 3, 'white');
    flower(ctx, x + 61, 119, 3, '#ff5452');
  }
  for (const side of [0, w]) {
    tree(ctx, side + (side ? -28 : 30), 124, 1.31);
    tree(ctx, side + (side ? -78 : 69), 122, .79);
    bushes(ctx, side + (side ? -25 : 29), 128, 1.2);
  }
  ctx.restore();
}

export function windmill(ctx: Brush, width: number, height: number, time: number) {
  ctx.save();
  ctx.translate(width * .52, height * 53 / 146);
  ctx.scale(height / 146, height / 146);
  ctx.rotate(.46 + time / 4600);
  for (let i = 0; i < 4; i++) {
    ctx.rotate(Math.PI / 2);
    shape(ctx, 'M0 0V-47H10L6 -16H0', '#fffbe6', '#96543c', 2);
    shape(ctx, 'M0 -45H9L8 -38H0Z', '#fc5740');
  }
  oval(ctx, 0, 0, 6, 6, '#883e35');
  oval(ctx, 0, 0, 3.8, 3.8, '#ffb332');
  ctx.restore();
}

export function verge(ctx: Brush, offset: number, w: number, y: number, height: number) {
  ctx.fillStyle = gradient(ctx, y, height, '#c6e335', '#69b52c');
  ctx.fillRect(0, y, w, height - y);
  const factor = Math.min(1.35, (height - y) / 35);
  for (let x = -(offset % 235); x < w + 100; x += 235) {
    bushes(ctx, x, height + 5, factor * 1.2);
    bushes(ctx, x + 49, height + 11, factor * .88);
    flower(ctx, x + 92, height - 12 * factor, 3.5 * factor, '#fff8e2');
    flower(ctx, x + 106, height - 17 * factor, 3 * factor, '#ff6756');
    flower(ctx, x + 122, height - 11 * factor, 3 * factor, '#ffef63');
    for (let i = 0; i < 5; i++) oval(ctx, x + 138 + i * 15, height - (i % 3 * 7 + 3) * factor, 2 * factor, 5 * factor, '#509d39', i - 2);
  }
}
