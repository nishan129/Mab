import { verge } from './countryside';
import { box, gradient, oval, shape, type Brush } from './paint';

export function layout(width: number, height: number, count: number) {
  const visible = Math.max(3, Math.round(width / 142));
  const lane = width / visible;
  const top = Math.round(height * .25);
  const bottom = Math.round(height * .91);
  const feet = height * .68;
  const size = Math.min(height / 464, lane / 123, 1.22);
  return { width, height, top, bottom, feet, lane, size, visible, limit: Math.max(0, count + 2 - visible) };
}
type Layout = ReturnType<typeof layout>;

function curb(ctx: Brush, x: number, y: number, width: number, scale: number) {
  const step = 34 * scale;
  for (let left = -(x % (step * 2)); left < width; left += step * 2) {
    for (let i = 0; i < 2; i++) {
      box(ctx, left + i * step, y, step + .5, 12 * scale, 1, i ? '#9c3c40' : '#8495ab');
      box(ctx, left + i * step, y, step, 7 * scale, 1, i ? '#ff6346' : '#ffffec');
    }
  }
}

function cone(ctx: Brush, x: number, y: number, size: number) {
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(size, size);
  oval(ctx, 5, 3, 21, 6, '#222a4352');
  box(ctx, -16, -6, 32, 10, 3, '#c0441a', '#742e29');
  shape(ctx, 'M-12 -5L-3 -35Q0 -39 3 -35L12 -5Q0 0 -12 -5Z', gradient(ctx, -32, 0, '#ffb019', '#ff581d'), '#b23c18');
  shape(ctx, 'M-6 -25Q0 -23 6 -25L8 -18Q0 -15 -8 -18Z M-9 -13Q0 -10 9 -13L11 -8Q0 -5 -11 -8Z', '#fff9e9');
  ctx.restore();
}

function sidewalk(ctx: Brush, x: number, finish: boolean, view: Layout) {
  const { top, bottom, lane, size, feet } = view;
  const edge = finish ? x : x + lane;
  ctx.fillStyle = '#7dc53c';
  ctx.fillRect(x, top, lane, bottom - top);
  const pathX = x + (finish ? 0 : lane * .14);
  const tile = lane * .43;
  for (let y = top - tile / 2; y < bottom; y += tile * .72) {
    for (let i = 0; i < 2; i++) {
      box(ctx, pathX + i * tile, y, tile, tile * .72, 3, '#ab9985');
      box(ctx, pathX + i * tile + 1, y + 1, tile - 2, tile * .72 - 3, 3, '#fff0c1');
      box(ctx, pathX + i * tile + 1, y + 4, tile - 2, tile * .72 - 6, 2, '#e4cba7');
    }
  }
  const band = Math.round(lane * .064);
  if (finish) {
    for (let y = top, row = 0; y < bottom; y += band, row++) {
      for (let i = 0; i < 2; i++) {
        ctx.fillStyle = (row + i) % 2 ? '#151a32' : '#ffffff';
        ctx.fillRect(edge + i * band, y, band, band);
      }
    }
  } else {
    ctx.fillStyle = '#8e7767';
    ctx.fillRect(edge - 7, top, 7, bottom - top);
    ctx.fillStyle = '#f8e2bd';
    ctx.fillRect(edge - 9, top, 5, bottom - top);
  }
  ctx.fillStyle = '#ffcf50';
  ctx.fillRect(edge + (finish ? -10 : 5), top, 5, bottom - top);
  cone(ctx, x + lane * .32, top + size * 43, size * .94);
  cone(ctx, x + lane * .75, top + size * 48, size * .77);
  if (finish) {
    ctx.save();
    ctx.translate(x + lane * .54, feet - size * 32);
    ctx.scale(size, size);
    box(ctx, -20, -58, 6, 74, 2, '#374367');
    shape(ctx, 'M-14 -57H29L16 -41L29 -24H-14Z', '#ff5341', '#a63832', 3);
    ctx.restore();
  }
}

function barrier(ctx: Brush, x: number, y: number, scale: number) {
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(scale, scale);
  oval(ctx, 0, 9, 46, 6, '#141d3677');
  for (const dx of [-32, 32]) {
    box(ctx, dx - 4, -6, 8, 17, 2, '#b2c8dc', '#253448');
    box(ctx, dx - 11, 8, 22, 6, 2, '#222b42');
  }
  box(ctx, -44, -15, 88, 18, 4, '#ffc02e', '#172139', 3);
  for (let i = -35; i < 36; i += 18) {
    ctx.save();
    ctx.translate(i, 0);
    shape(ctx, 'M-8 -14H1L9 2H0Z', '#26334b');
    ctx.restore();
  }
  ctx.restore();
}

export function paintRoad(ctx: Brush, view: Layout, camera: number, count: number, safe: number, lost: number | null) {
  const { width, height, top, bottom, feet, lane, size } = view;
  const offset = camera * lane;
  ctx.save();
  ctx.beginPath();
  ctx.rect(0, top, width, bottom - top);
  ctx.clip();
  ctx.fillStyle = gradient(ctx, top, bottom, '#394359', '#59647c', '#4c5872', '#343e56');
  ctx.fillRect(0, top, width, bottom - top);
  for (let i = 1; i <= count; i++) {
    const x = (i - camera) * lane;
    if (x + lane < 0 || x > width) continue;
    const center = x + lane / 2;
    if (i <= safe || i === lost || (lost == null && i === safe + 1)) {
      ctx.fillStyle = i === lost ? '#f0475840' : i <= safe ? '#32d79927' : '#ffca3721';
      ctx.fillRect(x, top, lane, bottom - top);
    }
    ctx.fillStyle = '#141f371a';
    for (const side of [-1, 1]) ctx.fillRect(center + side * lane * .2 - lane * .06, top, lane * .12, bottom - top);
    // Aggregate, patches and scuffs are pinned to their lane while panning.
    for (let j = 1; j <= 90; j++) {
      ctx.fillStyle = j % 2 ? '#dee6ff19' : '#18263c30';
      ctx.fillRect(x + lane * ((j * 127 + i * 13) % 179) / 179, top + (bottom - top) * ((j * j * 71 + i * 31) % 229) / 229, 1 + j % 4, 1 + j % 2);
    }
    if (i < count) {
      const spacing = (bottom - top) / 6;
      for (let j = 0; j < 6; j++) {
        const y = top + j * spacing + 9;
        box(ctx, x + lane - 2.5, y, 5, spacing * .55, 1.2, '#f6f6e6cc');
      }
    }
    if (i <= safe) barrier(ctx, center, top + 47 * size, size);
    else {
      ctx.save();
      ctx.translate(center, top + 58 * size);
      ctx.scale(size, i % 2 ? size : -size);
      shape(ctx, 'M-8 -31H8V0H23L0 24L-23 0H-8Z', '#e7efff37');
      ctx.restore();
    }
    // Dashed route at foot level and the next step's double chevron.
    for (let j = 0; j < 6; j++) oval(ctx, x + (j + .5) * lane / 6, feet, 2.6 * size, 2.6 * size, '#fafbffc4');
    if (lost == null && i === safe + 1) {
      ctx.save();
      ctx.translate(center, feet - 4);
      ctx.scale(size, size);
      oval(ctx, 0, 3, 36, 17, '#14203970');
      shape(ctx, 'M-17 -9L-6 2L-17 13M1 -9L12 2L1 13', null, '#ffdc54', 7);
      ctx.restore();
    }
  }
  if (offset < lane) sidewalk(ctx, -offset, false, view);
  const end = (count + 1) * lane - offset;
  if (end < width) sidewalk(ctx, end, true, view);
  ctx.fillStyle = gradient(ctx, top, top + 42 * size, '#08132f99', '#08132f00');
  ctx.fillRect(0, top, width, 42 * size);
  ctx.restore();
  verge(ctx, offset, width, bottom, height);
  curb(ctx, offset, top - 10 * size, width, size);
  curb(ctx, offset, bottom - 4 * size, width, size);
}

export function laneSigns(ctx: Brush, view: Layout, camera: number, labels: string[], safe: number, lost: number | null) {
  const { width, height, lane } = view;
  const h = Math.min(42, height * .092);
  const w = Math.min(108, lane * .78);
  const y = height * .825;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.font = '900 ' + Math.min(17, Math.max(12, w * .17), h * .51) + 'px "Segoe UI", system-ui, sans-serif';
  for (let i = 0; i <= labels.length + 1; i++) {
    const x = (i + .5 - camera) * lane;
    if (x < -w || x > width + w) continue;
    const next = lost == null && i === safe + 1 && i <= labels.length;
    const passed = i <= safe;
    const text = i === 0 ? 'START' : i > labels.length ? 'FINISH' : labels[i - 1];
    const edge = i === lost ? '#ff7783' : next ? '#fff398' : passed ? '#88ffce' : '#8393ad';
    const fill = i === lost ? '#903548' : passed ? '#076554' : '#26314b';
    box(ctx, x - w / 2, y - h / 2 + 3, w, h + 1, h * .38, '#121e34', '#10172b77');
    box(ctx, x - w / 2, y - h / 2, w, h, h * .38,
      next ? gradient(ctx, y - h / 2, y + h / 2, '#ffe978', '#ffb020') : fill, edge);
    ctx.fillStyle = next ? '#432609' : '#ffffff';
    ctx.fillText(text, x, y + .5, w - 12);
  }
}
