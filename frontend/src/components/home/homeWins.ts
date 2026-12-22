export interface LiveWin {
  id: string;
  username: string;
  gameName: string;
  amount: number;
  status: 'WON';
  settledAt: string;
  multiplier?: number;
}

export const WIN_LIMIT = 20;

function mask(value: unknown) {
  if (typeof value !== 'string' && typeof value !== 'number') return '***';
  const text = String(value).trim();
  if (/^[^*]{1,4}\*{3}$/.test(text)) return text;
  return text.slice(0, text.length > 4 ? 2 : 1) + '***';
}

export function newestFirst(wins: LiveWin[]) {
  const unique = new Map<string, LiveWin>();
  for (const win of wins) {
    if (win?.status !== 'WON' || !win.id || typeof win.gameName !== 'string' || !win.gameName.trim() || !Number.isFinite(Date.parse(win.settledAt))) continue;
    const amount = Number(win.amount);
    if (!Number.isFinite(amount) || amount <= 0) continue;
    unique.set(win.id, { ...win, amount, username: mask(win.username) });
  }
  return [...unique.values()]
    .sort((a, b) => Date.parse(b.settledAt) - Date.parse(a.settledAt))
    .slice(0, WIN_LIMIT);
}

export interface WinCard {
  id: string;
  gameName: string;
  multiplier?: number;
  amount?: number;
}

export function dailyCashouts(rows: unknown): WinCard[] {
  if (!Array.isArray(rows)) return [];
  return rows.flatMap((row, index) => {
    const multiplier = Number(row?.m);
    const payout = Number(row?.p);
    if (!Number.isFinite(multiplier) || multiplier <= 0 || !Number.isFinite(payout) || payout <= 0) return [];
    return [{ id: 'aviator-' + row.round_id + '-' + index, gameName: 'Aviator', multiplier }];
  }).slice(0, WIN_LIMIT);
}

export function biggestWins(wins: LiveWin[]): WinCard[] {
  return [...wins].sort((a,b) => b.amount - a.amount).map(({ id, gameName, multiplier, amount }) => ({
    id, gameName, amount, multiplier: Number.isFinite(multiplier) && Number(multiplier) > 0 ? multiplier : undefined,
  }));
}
