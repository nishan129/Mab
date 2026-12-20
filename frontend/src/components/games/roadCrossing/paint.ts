export type Brush = CanvasRenderingContext2D;
type Paint = string | CanvasGradient;
export const TAU = Math.PI * 2;

// All artwork uses logical pixels. Only the backing surfaces know the device scale.
export function surface(width: number, height: number, scale: number) {
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);
  const ctx = canvas.getContext('2d')!;
  ctx.scale(scale, scale);
  return ctx;
}

export function gradient(ctx: Brush, top: number, bottom: number, ...stops: string[]) {
  const fill = ctx.createLinearGradient(0, top, 0, bottom);
  stops.forEach((color, i) => fill.addColorStop(i / (stops.length - 1), color));
  return fill;
}

export function box(ctx: Brush, x: number, y: number, w: number, h: number, r: number, fill: Paint, stroke?: Paint, weight = 2) {
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, r);
  ctx.fillStyle = fill;
  ctx.fill();
  if (stroke) {
    ctx.lineWidth = weight;
    ctx.strokeStyle = stroke;
    ctx.stroke();
  }
}

export function oval(ctx: Brush, x: number, y: number, rx: number, ry: number, fill: Paint, angle = 0) {
  ctx.beginPath();
  ctx.ellipse(x, y, rx, ry, angle, 0, TAU);
  ctx.fillStyle = fill;
  ctx.fill();
}

// Only fixed vector outlines are used. Animation transforms the canvas instead
// of creating a new path for every blink, footstep, or passing vehicle.
const outlines = new Map<string, Path2D>();
export function shape(ctx: Brush, d: string, fill: Paint | null, stroke?: Paint, weight = 2) {
  let path = outlines.get(d);
  if (!path) {
    path = new Path2D(d);
    outlines.set(d, path);
  }
  if (fill) {
    ctx.fillStyle = fill;
    ctx.fill(path);
  }
  if (stroke) {
    ctx.strokeStyle = stroke;
    ctx.lineWidth = weight;
    ctx.stroke(path);
  }
}

export function star(ctx: Brush, x: number, y: number, radius: number, color: string, angle = 0) {
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(angle);
  ctx.scale(radius / 10, radius / 10);
  shape(ctx, 'M0 -10 L3 -3 10 -3 5 2 6 9 0 6 -6 9 -5 2 -10 -3 -3 -3 Z', color, '#b75c18', 1.2);
  ctx.restore();
}
