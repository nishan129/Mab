import { LotteryHistoryItem } from '../../services/lotteryService';

/* ───────────── types & constants ───────────── */

export type DataTab = 'RESULTS' | 'MINE' | 'TREND';
export type Selection = { type: string; value: string };
export type Family = 'WinGo' | 'K3' | '5D';
export type Pick = (type: string, value: string) => void;
export type ResultPayload = { dice?: number[]; digits?: number[]; sum?: number };

export const COLORS = ['green', 'violet', 'red'] as const;
export const BET_AMOUNTS = [10, 100, 500, 1000];
export const POLL_MS = 4000;
export const DIGITS = Array.from({ length: 10 }, (_, n) => n);
export const HISTORY_TABS: ReadonlyArray<readonly [DataTab, string]> = [
  ['RESULTS', 'Game history'],
  ['TREND', 'Chart'],
  ['MINE', 'My History'],
];
export const FIVED_TABS = ['A', 'B', 'C', 'D', 'E', 'SUM'].map((p) => [p, p] as const);

export const EMPTY_3: (number | null)[] = [null, null, null];
export const EMPTY_5: (number | null)[] = [null, null, null, null, null];
export const DICE_PIPS: Record<number, number[]> = {
  1: [4], 2: [0, 8], 3: [0, 4, 8], 4: [0, 2, 6, 8], 5: [0, 2, 4, 6, 8], 6: [0, 2, 3, 5, 6, 8],
};

/* ───────────── helpers ───────────── */

export const errMsg = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback);
export const capitalize = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export const pad2 = (n: number) => String(n).padStart(2, '0');
export const inr = (n: number) => n.toLocaleString('en-IN', { maximumFractionDigits: 2 });
export const isVisible = () => document.visibilityState === 'visible';
export const haptic = (ms = 10) => { try { navigator.vibrate?.(ms); } catch { /* unsupported */ } };

export const selectionLabel = ({ type, value }: Selection) =>
  type === 'number' ? `Number ${value}` : ({ TWO_SAME: '2 Same', THREE_SAME: '3 Same', DIFFERENT: 'Different' }[type] || capitalize(value));

export const shortGameName = (name: string) => {
  const num = name.match(/\d+/)?.[0];
  return num ? `${num} ${/min/i.test(name) ? 'Min' : 'Sec'}` : name;
};

export const resultPayload = (row?: LotteryHistoryItem): ResultPayload => {
  if (!row?.extraData) return {};
  try { return JSON.parse(row.extraData) as ResultPayload; } catch { return {}; }
};

export const resultTone = (color: string) => {
  const c = color.toLowerCase();
  if (c.includes('green_violet')) return 'amber';
  if (c.includes('red')) return 'red';
  if (c.includes('green')) return 'green';
  return 'violet';
};

export const sameHistory = (a: LotteryHistoryItem[], b: LotteryHistoryItem[]) =>
  a.length === b.length &&
  a.every((r, i) => r.issueNumber === b[i].issueNumber && r.number === b[i].number && r.extraData === b[i].extraData);

export const gameSeconds = (id: string) => {
  const m = id.match(/_(\d+)(s|sec|min)/i);
  return m ? Number(m[1]) * (/s|sec/i.test(m[2]) ? 1 : 60) : 0;
};

export const gameDurationLabel = (gameId: string, gameName: string) => {
  const fromId = gameId.match(/_(\d+)(s|sec|min)$/i);
  if (fromId) return `${fromId[1]}${/min/i.test(fromId[2]) ? 'Min' : 'Sec'}`;
  const fromName = gameName.match(/(\d+)\s*(min|sec|s)\b/i);
  return fromName ? `${fromName[1]}${/min/i.test(fromName[2]) ? 'Min' : 'Sec'}` : gameName;
};

export const rulesText = (family: Family) =>
  family === 'K3'
    ? 'Choose a total, Size, Parity, 2 Same, 3 Same, or Different. Small means a sum of 4–10 and Big means 11–17. Triples lose on Size and Parity. 2 Same means exactly one pair; 3 Same means all three dice match; Different means all three dice differ. Multipliers are provided by the game server.'
    : family === '5D'
      ? 'Choose A–E to bet on that digit, or SUM for the backend-reported total. Select a digit, size, or parity. Results shown above come from the settled game history.'
      : 'Choose a color, number, or size for the current backend period. Results are settled by the game server.';

