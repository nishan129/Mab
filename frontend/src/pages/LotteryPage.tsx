import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { ArrowLeft, Clock3, RotateCw, Volume2, WalletCards } from 'lucide-react';
import { lotteryService, LotteryHistoryItem, LotteryPeriod } from '../services/lotteryService';
import { useAuth } from '../context/AuthContext';
import { wsService } from '../services/websocketService';
import { CountdownOverlay } from '../components/lottery/CountdownOverlay';
import { BettingAmountSheet } from '../components/betting/BettingAmountSheet';

const games = [
  { id: 'wingo_30s', name: 'Win Go 30s', kind: 'Win Go', icon: '🎟️', color: 'from-rose-500 to-amber-400', supported: true },
  { id: 'wingo_1min', name: 'Win Go 1Min', kind: 'Win Go', icon: '🎟️', color: 'from-rose-500 to-amber-400', supported: true },
  { id: 'wingo_3min', name: 'Win Go 3Min', kind: 'Win Go', icon: '🎟️', color: 'from-rose-500 to-amber-400', supported: true },
  { id: 'wingo_5min', name: 'Win Go 5Min', kind: 'Win Go', icon: '🎟️', color: 'from-rose-500 to-amber-400', supported: true },
  { id: '5d_1min', name: '5D 1Min', kind: '5D', icon: '🎲', color: 'from-amber-500 to-amber-400', supported: true },
  { id: '5d_3min', name: '5D 3Min', kind: '5D', icon: '🎲', color: 'from-amber-500 to-amber-400', supported: true },
  { id: '5d_5min', name: '5D 5Min', kind: '5D', icon: '🎲', color: 'from-amber-500 to-amber-400', supported: true },
  { id: '5d_10min', name: '5D 10Min', kind: '5D', icon: '🎲', color: 'from-amber-500 to-amber-400', supported: true },
  { id: 'k3_1min', name: 'K3 1Min', kind: 'K3', icon: '🎲', color: 'from-amber-500 to-amber-400', supported: true },
  { id: 'k3_3min', name: 'K3 3Min', kind: 'K3', icon: '🎲', color: 'from-amber-500 to-amber-400', supported: true },
  { id: 'k3_5min', name: 'K3 5Min', kind: 'K3', icon: '🎲', color: 'from-amber-500 to-amber-400', supported: true },
  { id: 'k3_10min', name: 'K3 10Min', kind: 'K3', icon: '🎲', color: 'from-amber-500 to-amber-400', supported: true },
  { id: 'motorace_1min', name: 'MotoRace 1Min', kind: 'MotoRace', icon: '🏁', color: 'from-orange-500 to-red-400', supported: true },
  { id: 'trx_1min', name: 'TRX Win Go', kind: 'TRX', icon: '⛓️', color: 'from-amber-500 to-yellow-300', supported: false },
];

const lotteryGameImage = (gameId: string) => {
  if (gameId.startsWith('wingo_')) return '/images/games/wingo.png';
  if (gameId.startsWith('5d_')) return '/images/games/5d.png';
  if (gameId.startsWith('k3_')) return '/images/games/k3.png';
  if (gameId.startsWith('motorace_')) return '/images/games/motorace.png';
  return null;
};

const wingoRounds = [
  { id: 'wingo_30s', label: '30 Sec' },
  { id: 'wingo_1min', label: '1 Min' },
  { id: 'wingo_3min', label: '3 Min' },
  { id: 'wingo_5min', label: '5 Min' },
];
type BetConfirmation = { text: string; issueNumber: string; gameType: string };

const formatPlacedSelection = (value: string) => value
  .split(/[\s:_]+/)
  .filter(Boolean)
  .map((part) => part.charAt(0).toUpperCase() + part.slice(1).toLowerCase())
  .join(' ');

const confirmationText = (multiplier: number, selection: string, issueNumber: string) =>
  `Bet placed · X${multiplier} · Placed ${formatPlacedSelection(selection)} - ${issueNumber}`;

type WingoGameProps = {
  selected: string;
  setSelected: (game: string) => void;
  period: LotteryPeriod | null;
  history: LotteryHistoryItem[];
  load: () => Promise<void>;
  isAuthenticated: boolean;
  navigate: (path: string) => void;
};

const numberColor = (number: number) => number === 0 || number === 5
  ? number === 0 ? 'from-[#ff3d70] via-[#a855f7] to-[#ff6688]' : 'from-[#10d99a] via-[#9858ff] to-[#32e6a8]'
  : number % 2 === 0 ? 'from-[#ff345f] via-[#ff6b7d] to-[#dc174f]' : 'from-[#00d58b] via-[#35e8a5] to-[#059669]';

const WingoGame: React.FC<WingoGameProps> = ({ selected, setSelected, period, history, load, isAuthenticated, navigate }) => {
  const [choice, setChoice] = useState<{ type: string; value: string } | null>(null);
  const [multiplier, setMultiplier] = useState<number>(1);
  const [amount, setAmount] = useState(10);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [confirmation, setConfirmation] = useState<BetConfirmation | null>(null);
  const [tab, setTab] = useState<'GAME' | 'CHART' | 'MINE'>('GAME');
  const [myBets, setMyBets] = useState<any[]>([]);
  const [trend, setTrend] = useState<any>(null);
  const [showRules, setShowRules] = useState(false);
  const [stakeSheetOpen, setStakeSheetOpen] = useState(false);
  const [syncedAt, setSyncedAt] = useState(Date.now());
  const [clockNow, setClockNow] = useState(Date.now());

  useEffect(() => { setSyncedAt(Date.now()); }, [period?.issueNumber, period?.remainingSeconds, period?.serverTime]);
  useEffect(() => { setConfirmation(null); setMessage(''); }, [selected]);
  useEffect(() => {
    if (!confirmation || confirmation.gameType !== selected) return;
    if (period && (period.issueNumber !== confirmation.issueNumber || period.status === 'SETTLED' || period.lastResult?.issueNumber === confirmation.issueNumber)) setConfirmation(null);
  }, [confirmation, period?.issueNumber, period?.status, period?.lastResult?.issueNumber, selected]);
  useEffect(() => {
    const timer = window.setInterval(() => setClockNow(Date.now()), 200);
    return () => window.clearInterval(timer);
  }, []);
  useEffect(() => {
    if (tab === 'MINE' && isAuthenticated) lotteryService.myBets(selected).then(setMyBets).catch(() => setMyBets([]));
    if (tab === 'CHART') lotteryService.trend(selected).then(setTrend).catch(() => setTrend(null));
  }, [tab, selected, isAuthenticated]);

  const remaining = Math.max(0, Math.ceil((Number(period?.remainingSeconds || 0) * 1000 - (clockNow - syncedAt)) / 1000));
  const minutes = String(Math.floor(remaining / 60)).padStart(2, '0');
  const seconds = String(remaining % 60).padStart(2, '0');
  const lastResult = period?.lastResult;
  const selectedMultiplier = multiplier;
  const totalStake = amount * selectedMultiplier;
  const roundClosed = period?.status !== 'OPEN' || remaining <= 5;
  const countdownOverlay = remaining >= 1 && remaining <= 5 && period?.status !== 'SETTLED';
  const selectClass = (type: string, value: string) => `rounded-xl border font-extrabold capitalize transition active:scale-[.98] ${choice?.type === type && choice.value === value ? 'ring-2 ring-white/90 ring-offset-2 ring-offset-[#2c2a28]' : ''}`;
  const selectChoice = (type: string, value: string) => {
    setChoice({ type, value });
    setMessage('');
    setStakeSheetOpen(true);
  };

  const place = async (): Promise<boolean> => {
    if (!isAuthenticated) { navigate('/login'); return false; }
    if (!period || !choice || roundClosed || totalStake < 1) return false;
    if (amount * multiplier > 50000) { setMessage('Total stake cannot exceed ₹50,000.'); return false; }
    setBusy(true); setMessage('');
    const placedIssueNumber = period.issueNumber;
    try {
      const receipt = await lotteryService.placeBet({ gameType: selected, issueNumber: placedIssueNumber, betType: choice.type, betSelect: choice.value, amount, multiple: multiplier });
      setMessage('');
      setConfirmation({ text: confirmationText(multiplier, receipt.betSelect, receipt.issueNumber), issueNumber: receipt.issueNumber, gameType: receipt.gameType });
      return true;
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Bet could not be placed.');
      return false;
    } finally { setBusy(false); }
  };

  return <main className="min-h-screen bg-[var(--casino-bg)] px-3 pb-24 pt-3 text-white sm:px-5">
    <div className="mx-auto max-w-[620px] space-y-4">
      <header className="flex h-14 items-center justify-between border-b border-[var(--casino-border)] px-1">
        <button aria-label="Back" onClick={() => navigate('/games')} className="rounded-full p-2 text-white/80 hover:bg-white/10"><ArrowLeft size={21}/></button>
        <div className="text-center"><p className="text-[10px] font-bold uppercase tracking-[.35em] text-amber-300">LIVE GAME</p><h1 className="text-xl font-black tracking-[.12em] text-white">WIN GO</h1></div>
        <button aria-label="Wallet" onClick={() => navigate('/wallet')} className="rounded-full p-2 text-amber-200 hover:bg-white/10"><WalletCards size={20}/></button>
      </header>

      <div className="flex items-center gap-3 rounded-xl bg-[var(--casino-raised)] px-3 py-2.5 text-xs text-stone-300">
        <Volume2 size={18} className="shrink-0 text-amber-300"/><p className="min-w-0 flex-1 truncate">Choose your number, color or size before the round closes.</p><button onClick={() => setShowRules(true)} className="rounded-lg bg-gradient-to-b from-[#ffe8a5] to-[#d39a30] px-3 py-2 font-bold text-[#50360d]">How to play</button>
      </div>

      <nav aria-label="WinGo round duration" className="grid grid-cols-4 gap-2 rounded-2xl bg-[var(--casino-raised)] p-2">
        {wingoRounds.map((round) => <button key={round.id} onClick={() => { setSelected(round.id); setChoice(null); setMessage(''); }} className={`min-h-[88px] rounded-xl px-1 py-3 text-center transition ${selected === round.id ? 'bg-gradient-to-b from-[#ffe9aa] to-[#d8a543] text-[#6b4b16] shadow-lg shadow-amber-950/30' : 'text-stone-300 hover:bg-white/5'}`}>
          <img src="/images/games/wingo.png" alt="WinGo" loading="lazy" className="mx-auto mb-2 h-10 w-8 rounded-md bg-black/20 object-contain p-0.5 shadow"/><span className="block text-xs font-bold sm:text-sm">WinGo</span><span className="text-xs">{round.label}</span>
        </button>)}
      </nav>

      <section className="relative overflow-hidden rounded-2xl bg-gradient-to-r from-[#ffe6a0] via-[#f3d17e] to-[#e2ad4f] p-4 text-[#694918] shadow-lg shadow-black/20">
        <div className="grid grid-cols-[1fr_auto] items-center gap-3">
          <div><div className="inline-flex items-center gap-2 rounded-full border border-[#aa7b2f]/60 px-4 py-2 text-xs font-semibold"><span>▤</span> Round information</div><p className="mt-3 text-xs font-semibold">WinGo {wingoRounds.find((x) => x.id === selected)?.label}</p><div className="mt-2 flex gap-1.5" aria-label="Recent numbers">{history.slice(0, 5).map((item) => <span key={item.issueNumber} className={`grid h-7 w-7 place-items-center rounded-full border-2 border-white/80 bg-gradient-to-br ${numberColor(item.number)} text-xs font-black text-[#3d3934] shadow`}>{item.number}</span>)}</div></div>
          <div className="text-right"><p className="text-xs font-bold">Time remaining</p><div className="my-2 flex items-center gap-1 font-mono text-3xl font-black tracking-widest text-white drop-shadow-[0_2px_2px_rgba(70,42,10,.7)]"><span className="rounded bg-[var(--casino-raised)] px-1.5 py-1">{minutes}</span><span className="text-[#76501a]">:</span><span className="rounded bg-[var(--casino-raised)] px-1.5 py-1">{seconds}</span></div><p className="max-w-[190px] break-all text-[11px] font-bold sm:text-xs">{period?.issueNumber || 'Connecting to round…'}</p></div>
        </div>
        <div className="mt-3 flex items-center justify-between border-t border-[#9e7127]/25 pt-2 text-[10px] font-semibold"><span>Period ID</span><span className={period?.status === 'OPEN' ? 'text-emerald-800' : 'text-rose-800'}>{period?.status || 'CONNECTING'}</span></div>
      </section>

      <section className="space-y-3 rounded-2xl bg-[var(--casino-raised)] p-3.5 sm:p-5">
        <div className="grid grid-cols-3 gap-2.5">
          {(['GREEN', 'VIOLET', 'RED'] as const).map((color) => <button key={color} aria-pressed={choice?.type === 'COLOR' && choice.value === color} onClick={() => selectChoice('COLOR', color)} className={`${selectClass('COLOR', color)} min-h-[48px] border-transparent text-sm text-white shadow-md ${color === 'GREEN' ? 'bg-[#18ad68]' : color === 'VIOLET' ? 'bg-[#a03fd1]' : 'bg-[#d9373c]'}`}>{color[0] + color.slice(1).toLowerCase()}</button>)}
        </div>
        <div className="grid grid-cols-5 gap-2 rounded-2xl border border-[var(--casino-border)] bg-[var(--casino-raised)] p-2.5 sm:gap-3 sm:p-3">
          {Array.from({ length: 10 }, (_, number) => <button key={number} aria-label={`Bet number ${number}`} aria-pressed={choice?.type === 'NUMBER' && choice.value === String(number)} onClick={() => selectChoice('NUMBER', String(number))} className={`${selectClass('NUMBER', String(number))} mx-auto aspect-square w-full min-w-0 max-w-[72px] rounded-full border-[4px] border-white/65 bg-gradient-to-br ${numberColor(number)} p-1 shadow-[inset_0_2px_5px_rgba(255,255,255,.55),0_7px_16px_rgba(0,0,0,.42)] transition-transform hover:scale-105`}><span className="grid h-full w-full place-items-center rounded-full border border-white/60 bg-black/10 text-2xl font-black leading-none text-white [text-shadow:0_2px_5px_rgba(0,0,0,.85)] sm:text-3xl">{number}</span></button>)}
        </div>
        <div className="grid grid-cols-2 gap-3">
          {(['BIG', 'SMALL'] as const).map((size) => {
            const selectedSize = choice?.type === 'SIZE' && choice.value === size;
            const tone = size === 'BIG'
              ? selectedSize
                ? 'border-amber-200 bg-gradient-to-br from-amber-300 to-orange-500 text-[#38230a] shadow-[0_8px_24px_rgba(245,158,11,.3)]'
                : 'border-amber-300/25 bg-amber-400/[.06] text-amber-100 hover:border-amber-200/60 hover:bg-amber-400/[.12]'
              : selectedSize
                ? 'border-amber-200 bg-gradient-to-br from-amber-300 to-amber-600 text-white shadow-[0_8px_24px_rgba(59,130,246,.3)]'
                : 'border-amber-300/25 bg-amber-400/[.06] text-amber-100 hover:border-amber-200/60 hover:bg-amber-400/[.12]';

            return <button key={size} type="button" aria-pressed={selectedSize} onClick={() => selectChoice('SIZE', size)} className={`min-h-[64px] rounded-2xl border-2 px-4 py-3 text-lg font-black transition-colors active:scale-[.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-300 focus-visible:ring-offset-2 focus-visible:ring-offset-[#2c2a28] ${tone}`}>
              {size === 'BIG' ? 'Big' : 'Small'}
            </button>;
          })}
        </div>
        {message && <p role="status" className="rounded-lg bg-black/20 px-3 py-2 text-xs text-amber-200">{message}</p>}
        {confirmation && confirmation.issueNumber === period?.issueNumber && period?.status !== 'SETTLED' && period?.lastResult?.issueNumber !== confirmation.issueNumber && <p role="status" className="rounded-lg bg-black/20 px-3 py-2 text-xs text-amber-200">{confirmation.text}</p>}
      </section>

      <section className="grid grid-cols-3 gap-2">
        {([['GAME', 'Game history'], ['CHART', 'Chart'], ['MINE', 'My history']] as const).map(([key, label]) => <button key={key} onClick={() => setTab(key)} className={`rounded-xl px-2 py-3 text-sm font-bold ${tab === key ? 'bg-gradient-to-b from-[#ffe9aa] to-[#d8a543] text-[#694918] shadow' : 'bg-[var(--casino-raised)] text-stone-400'}`}>{label}</button>)}
      </section>

      <section className="overflow-hidden rounded-xl bg-[var(--casino-raised)]">
        {tab === 'GAME' && <><div className="grid grid-cols-[1.5fr_.6fr_.8fr_.5fr] bg-[var(--casino-raised)] px-3 py-3 text-[11px] font-bold text-stone-200 sm:text-sm"><span>Period</span><span className="text-center">Number</span><span className="text-center">Big Small</span><span className="text-center">Color</span></div>{history.length ? history.map((row) => <div key={row.issueNumber} className="grid grid-cols-[1.5fr_.6fr_.8fr_.5fr] items-center border-t border-[var(--casino-border)] px-3 py-2.5 text-[11px] sm:text-sm"><span className="truncate text-stone-300">{row.issueNumber}</span><span className={`text-center text-xl font-black ${row.color.includes('red') ? 'text-rose-400' : row.color.includes('violet') ? 'text-amber-400' : 'text-emerald-400'}`}>{row.number}</span><span className="text-center capitalize text-stone-300">{row.size}</span><span className="flex justify-center"><i className={`h-3 w-3 rounded-full ${row.color.includes('red') ? 'bg-rose-500' : row.color.includes('violet') ? 'bg-amber-500' : 'bg-emerald-500'}`}/></span></div>) : <p className="p-7 text-center text-sm text-stone-400">No settled results yet.</p>}</>}
        {tab === 'CHART' && <div className="space-y-3 p-4"><div className="flex items-center justify-between"><h2 className="font-bold">Number trend</h2><button aria-label="Refresh chart" onClick={() => lotteryService.trend(selected).then(setTrend)} className="rounded-lg p-2 text-amber-200"><RotateCw size={16}/></button></div><div className="grid grid-cols-5 gap-2">{Array.from({length: 10}, (_, n) => { const count = Number(trend?.numbers?.[String(n)] || 0); const max = Math.max(1, ...Object.values(trend?.numbers || {}).map(Number)); return <div key={n} className="rounded-lg bg-black/15 p-2 text-center"><div className="mx-auto grid aspect-square w-full max-w-12 place-items-center rounded-full bg-gradient-to-br from-[#ffe4a0] to-[#d7a33d] text-lg font-black text-[#5e4215]">{n}</div><div className="mt-2 h-12 overflow-hidden rounded bg-[var(--casino-raised)] flex items-end"><span className="w-full rounded-t bg-amber-400" style={{height: `${Math.max(5, count / max * 100)}%`}}/></div><span className="mt-1 block text-[10px] text-stone-400">{count}</span></div>; })}</div><p className="text-xs text-stone-400">Counts from the recent settled results shown by the backend.</p></div>}
        {tab === 'MINE' && <div className="divide-y divide-white/5">{!isAuthenticated ? <p className="p-7 text-center text-sm text-stone-400">Log in to view your bets.</p> : myBets.length ? myBets.map((bet) => <div key={bet.betId} className="flex items-center justify-between gap-3 px-4 py-3 text-xs"><div className="min-w-0"><p className="truncate font-bold text-stone-200">{bet.issueNumber} · {bet.betType} {bet.betSelect}</p><p className="mt-1 text-stone-500">₹{bet.betAmount} · {bet.status}</p></div><strong className="text-amber-200">₹{bet.winAmount}</strong></div>) : <p className="p-7 text-center text-sm text-stone-400">No bets for this round duration.</p>}</div>}
      </section>
      <section className="flex items-center justify-between rounded-xl border border-[var(--casino-border)] bg-[var(--casino-raised)] px-4 py-3"><div><p className="text-[10px] uppercase tracking-wider text-stone-500">Latest result</p><p className="mt-1 text-xs text-stone-300">{lastResult?.issueNumber || 'Waiting for result'}</p></div>{lastResult ? <div className="flex items-center gap-2"><span className={`grid h-10 w-10 place-items-center rounded-full bg-gradient-to-br ${numberColor(lastResult.number)} text-lg font-black text-white [text-shadow:0_1px_3px_#333]`}>{lastResult.number}</span><span className="text-xs capitalize text-stone-300">{lastResult.color.replace('_', ' · ')} · {lastResult.size}</span></div> : <button onClick={load} className="text-amber-200"><RotateCw size={17}/></button>}</section>
    </div>
    <CountdownOverlay remaining={remaining} active={countdownOverlay} />
    <BettingAmountSheet open={stakeSheetOpen} selectedOption={choice ? `${choice.type.replace('_', ' ')} · ${choice.value}` : ''} amount={amount} multiplier={multiplier} minAmount={1} maxAmount={50000} busy={busy} disabled={!choice || roundClosed} feedback={message} onAmountChange={setAmount} onMultiplierChange={setMultiplier} onClose={() => setStakeSheetOpen(false)} onConfirm={place} />
    {showRules && <div role="presentation" onClick={() => setShowRules(false)} className="fixed inset-0 z-50 grid place-items-center bg-black/70 p-4"><section role="dialog" aria-modal="true" aria-labelledby="wingo-rules-title" onClick={(event) => event.stopPropagation()} className="w-full max-w-md rounded-2xl border border-amber-200/20 bg-[var(--casino-raised)] p-5 shadow-2xl"><div className="flex items-center justify-between"><h2 id="wingo-rules-title" className="text-lg font-black text-amber-200">How to play WinGo</h2><button aria-label="Close rules" onClick={() => setShowRules(false)} className="rounded-lg px-3 py-1 text-stone-300 hover:bg-white/10">✕</button></div><ul className="mt-4 list-disc space-y-2 pl-5 text-sm leading-relaxed text-stone-300"><li>Choose a round duration and make a prediction before the timer closes.</li><li>Pick one color, number, or Big/Small outcome per bet.</li><li>Select a multiplier and stake. The total stake is stake × multiplier.</li><li>Results appear in Game History after the backend settles the period. Your wallet is charged only when the bet is accepted.</li></ul><button onClick={() => setShowRules(false)} className="mt-5 w-full rounded-xl bg-gradient-to-b from-[#ffe497] to-[#d9a23b] py-2.5 font-black text-[#4d3510]">Got it</button></section></div>}
  </main>;
};

type FastRoundGameProps = {
  game: typeof games[number];
  selected: string;
  setSelected: (game: string) => void;
  period: LotteryPeriod | null;
  history: LotteryHistoryItem[];
  navigate: (path: string) => void;
  choice: { type: string; value: string } | null;
  setChoice: React.Dispatch<React.SetStateAction<{ type: string; value: string } | null>>;
  amount: number;
  setAmount: React.Dispatch<React.SetStateAction<number>>;
  multiplier: number;
  setMultiplier: React.Dispatch<React.SetStateAction<number>>;
  confirmation: BetConfirmation | null;
  busy: boolean;
  message: string;
  place: () => Promise<boolean>;
  load: () => Promise<void>;
};

const FastRoundGame: React.FC<FastRoundGameProps> = ({ game, selected, setSelected, period, history, navigate, choice, setChoice, amount, setAmount, multiplier, setMultiplier, confirmation, busy, message, place, load }) => {
  const [syncedAt, setSyncedAt] = useState(Date.now());
  const [clockNow, setClockNow] = useState(Date.now());
  const [position, setPosition] = useState('A');
  const [rank, setRank] = useState(1);
  const [stakeSheetOpen, setStakeSheetOpen] = useState(false);
  const [tab, setTab] = useState<'RESULTS' | 'RULES'>('RESULTS');

  useEffect(() => { setSyncedAt(Date.now()); }, [period?.issueNumber, period?.remainingSeconds, period?.serverTime]);
  useEffect(() => {
    const timer = window.setInterval(() => setClockNow(Date.now()), 200);
    return () => window.clearInterval(timer);
  }, []);

  const remaining = Math.max(0, Math.ceil((Number(period?.remainingSeconds || 0) * 1000 - (clockNow - syncedAt)) / 1000));
  const closed = period?.status !== 'OPEN' || remaining <= 5;
  const family = game.kind === '5D' ? '5d_' : game.kind === 'K3' ? 'k3_' : game.kind === 'MotoRace' ? 'motorace_' : '';
  const durations = family ? games.filter((item) => item.id.startsWith(family)) : [];
  const accentClass = game.kind === '5D' ? 'from-amber-500 to-rose-500' : game.kind === 'K3' ? 'from-amber-500 to-amber-500' : 'from-amber-400 to-amber-500';
  const subheading = game.kind === '5D' ? 'Five digits · position and total markets' : game.kind === 'K3' ? 'Three dice · total, size and parity' : 'Three finishing ranks · choose a number';
  const roundsLabel = (id: string) => id.split('_')[1].replace('min', ' min');
  const selectedClass = (type: string, value: string) => `rounded-xl border px-3 py-3 text-sm font-black transition-all active:scale-[.97] ${choice?.type === type && choice.value === value ? `border-white/70 bg-gradient-to-br ${accentClass} text-white shadow-lg` : 'border-[var(--casino-border)] bg-[var(--casino-raised)] text-gray-200 hover:border-[var(--casino-border)] hover:bg-white/[.06]'}`;
  const select = (type: string, value: string) => {
    setChoice({ type, value });
    setStakeSheetOpen(true);
  };

  const resultDetails = (row: LotteryHistoryItem) => {
    if (!row.extraData) return null;
    try { return JSON.parse(row.extraData); } catch { return null; }
  };

  const resultMarks = (row: LotteryHistoryItem) => {
    const details = resultDetails(row);
    if (game.kind === '5D' && Array.isArray(details?.digits)) return details.digits;
    if (game.kind === 'K3' && Array.isArray(details?.dice)) return details.dice;
    if (game.kind === 'MotoRace' && Array.isArray(details?.ranks)) return details.ranks;
    return [row.number];
  };

  const rules = game.kind === '5D'
    ? 'Pick a digit for one of positions A–E, or predict the five-digit sum as Big/Small or Odd/Even.'
    : game.kind === 'K3'
      ? 'Three dice are rolled. Predict the total from 3–18, Big/Small, or Odd/Even.'
      : 'Pick a number from 0–9 for the selected finishing rank.';

  return <main className="min-h-screen bg-[var(--casino-bg)] px-3 pb-24 pt-3 text-white sm:px-5">
    <div className="mx-auto max-w-[760px] space-y-4 sm:space-y-5">
      <header className="flex items-center justify-between gap-3 border-b border-[var(--casino-border)] px-1 pb-3">
        <button aria-label="Back to games" onClick={() => navigate('/games')} className="grid h-10 w-10 place-items-center rounded-xl border border-[var(--casino-border)] bg-white/[.04] text-gray-200 transition hover:border-amber-200/30 hover:text-white"><ArrowLeft size={19}/></button>
        <div className="min-w-0 flex-1"><p className={`text-[10px] font-black uppercase tracking-[.24em] ${game.kind === '5D' ? 'text-amber-300' : game.kind === 'K3' ? 'text-amber-300' : 'text-amber-300'}`}>LIVE FAST ROUND</p><h1 className="truncate text-xl font-black sm:text-2xl">{game.name}</h1></div>
        <div className={`grid h-14 w-12 shrink-0 place-items-center overflow-hidden rounded-xl bg-gradient-to-br ${accentClass} text-lg shadow-lg`}>
          {lotteryGameImage(game.id) ? <img src={lotteryGameImage(game.id)!} alt={`${game.kind} game`} className="h-full w-full object-contain p-0.5"/> : game.icon}
        </div>
      </header>

      <div className={`overflow-hidden rounded-[1.6rem] border border-[var(--casino-border)] bg-[radial-gradient(ellipse_at_top_right,rgba(139,92,246,.2),transparent_40%),linear-gradient(140deg,#191a27,#10111a_70%,#11121a)] p-4 shadow-[0_18px_50px_rgba(0,0,0,.25)] sm:p-6`}>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div><span className={`inline-flex rounded-full border border-[var(--casino-border)] bg-gradient-to-r ${accentClass} px-2.5 py-1 text-[10px] font-black uppercase tracking-wider text-white`}>{game.kind} GAME</span><h2 className="mt-2 text-2xl font-black sm:text-3xl">{game.name}</h2><p className="mt-1 text-xs text-gray-400 sm:text-sm">{subheading}</p></div>
          <div className="rounded-2xl border border-[var(--casino-border)] bg-black/25 px-4 py-3 text-right"><p className="text-[10px] font-bold uppercase tracking-wider text-gray-400">Time remaining</p><p className="mt-1 font-mono text-3xl font-black tracking-wider text-white sm:text-4xl">{String(Math.floor(remaining / 60)).padStart(2, '0')}<span className="text-amber-300">:</span>{String(remaining % 60).padStart(2, '0')}</p></div>
        </div>
        <div className="mt-5 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--casino-border)] pt-4"><div className="min-w-0"><p className="text-[10px] font-bold uppercase tracking-wider text-gray-500">Current period</p><p className="mt-1 break-all text-sm font-black text-gray-100 sm:text-base">{period?.issueNumber || 'Connecting to round…'}</p></div><span className={`rounded-lg px-2.5 py-1 text-[10px] font-black uppercase tracking-wider ${period?.status === 'OPEN' ? 'bg-emerald-300/10 text-emerald-200' : 'bg-amber-300/10 text-amber-200'}`}>{period?.status || 'CONNECTING'}</span></div>
      </div>

      {durations.length > 1 && <nav aria-label={`${game.kind} round duration`} className="grid grid-cols-4 gap-2 rounded-2xl border border-[var(--casino-border)] bg-[var(--casino-surface)] p-2">
        {durations.map((round) => <button key={round.id} onClick={() => { setSelected(round.id); setChoice(null); }} className={`min-h-11 rounded-xl px-2 py-2 text-xs font-black transition-all active:scale-[.98] sm:text-sm ${selected === round.id ? `bg-gradient-to-r ${accentClass} text-white shadow-lg` : 'bg-white/[.035] text-gray-400 hover:bg-white/[.08] hover:text-white'}`}>{roundsLabel(round.id)}</button>)}
      </nav>}

      <section className="space-y-4 rounded-[1.6rem] border border-[var(--casino-border)] bg-[var(--casino-surface)] p-3.5 shadow-[0_18px_45px_rgba(0,0,0,.2)] sm:space-y-5 sm:p-5">
        {game.kind === '5D' && <>
          <div><div className="mb-2 flex items-center justify-between"><h3 className="text-xs font-black uppercase tracking-[.18em] text-amber-200">Choose a position</h3><span className="text-[10px] text-gray-500">One digit pick</span></div><div className="grid grid-cols-5 gap-2">{'ABCDE'.split('').map((letter) => <button key={letter} aria-pressed={position === letter} onClick={() => setPosition(letter)} className={`min-h-11 rounded-xl border text-sm font-black transition-all ${position === letter ? 'border-amber-200/60 bg-amber-400/15 text-amber-100 shadow-[0_0_18px_rgba(217,70,239,.12)]' : 'border-[var(--casino-border)] bg-[var(--casino-raised)] text-gray-400 hover:border-amber-200/30'}`}>{letter}</button>)}</div></div>
          <div><h3 className="mb-2 text-xs font-black uppercase tracking-[.18em] text-gray-400">Pick digit · {position}</h3><div className="grid grid-cols-5 gap-2 sm:grid-cols-10">{Array.from({length: 10}, (_, n) => <button key={n} aria-pressed={choice?.type === 'POSITION_NUMBER' && choice.value === `${position}:${n}`} onClick={() => select('POSITION_NUMBER', `${position}:${n}`)} className={`${selectedClass('POSITION_NUMBER', `${position}:${n}`)} aspect-square min-h-0 rounded-full px-0 py-0 text-base sm:text-lg`}>{n}</button>)}</div></div>
          <div><h3 className="mb-2 text-xs font-black uppercase tracking-[.18em] text-gray-400">Five digit total</h3><div className="grid grid-cols-2 gap-2">{[['SUM_SIZE','SMALL'],['SUM_SIZE','BIG'],['SUM_PARITY','ODD'],['SUM_PARITY','EVEN']].map(([type, value]) => <button key={`${type}-${value}`} onClick={() => select(type, value)} className={selectedClass(type, value)}>{type === 'SUM_SIZE' ? value === 'BIG' ? 'Big · 23–45' : 'Small · 0–22' : `Total ${value.toLowerCase()}`}</button>)}</div></div>
        </>}

        {game.kind === 'K3' && <>
          <div><div className="mb-2 flex items-center justify-between"><h3 className="text-xs font-black uppercase tracking-[.18em] text-amber-200">Dice total</h3><span className="text-[10px] text-gray-500">3 dice · sum 3–18</span></div><div className="grid grid-cols-4 gap-2 sm:grid-cols-8">{Array.from({length: 16}, (_, n) => String(n + 3)).map((value) => <button key={value} aria-pressed={choice?.type === 'TOTAL' && choice.value === value} onClick={() => select('TOTAL', value)} className={`${selectedClass('TOTAL', value)} min-h-12 px-1 text-base`}>{value}</button>)}</div></div>
          <div className="grid gap-4 sm:grid-cols-2"><div><h3 className="mb-2 text-xs font-black uppercase tracking-[.18em] text-gray-400">Size</h3><div className="grid grid-cols-2 gap-2">{['SMALL','BIG'].map((value) => <button key={value} onClick={() => select('SIZE', value)} className={selectedClass('SIZE', value)}>{value === 'SMALL' ? 'Small · 3–10' : 'Big · 11–18'}</button>)}</div></div><div><h3 className="mb-2 text-xs font-black uppercase tracking-[.18em] text-gray-400">Parity</h3><div className="grid grid-cols-2 gap-2">{['ODD','EVEN'].map((value) => <button key={value} onClick={() => select('PARITY', value)} className={selectedClass('PARITY', value)}>{value}</button>)}</div></div></div>
        </>}

        {game.kind === 'MotoRace' && <>
          <div><div className="mb-2 flex items-center justify-between"><h3 className="text-xs font-black uppercase tracking-[.18em] text-amber-200">Select a finishing rank</h3><span className="text-[10px] text-gray-500">Pick a number for the rank</span></div><div className="grid grid-cols-3 gap-2">{[1,2,3].map((value) => <button key={value} aria-pressed={rank === value} onClick={() => setRank(value)} className={`min-h-12 rounded-xl border text-xs font-black transition-all sm:text-sm ${rank === value ? 'border-amber-200/50 bg-amber-300/10 text-amber-100 shadow-[0_0_18px_rgba(34,211,238,.12)]' : 'border-[var(--casino-border)] bg-[var(--casino-raised)] text-gray-400 hover:border-amber-200/30'}`}><span className="mr-1 text-lg">{value === 1 ? '🥇' : value === 2 ? '🥈' : '🥉'}</span>{value}{value === 1 ? 'st' : value === 2 ? 'nd' : 'rd'} place</button>)}</div></div>
          <div><h3 className="mb-2 text-xs font-black uppercase tracking-[.18em] text-gray-400">Pick race number</h3><div className="grid grid-cols-5 gap-2 sm:grid-cols-10">{Array.from({length: 10}, (_, n) => <button key={n} aria-pressed={choice?.type === 'RANK_NUMBER' && choice.value === `${rank}:${n}`} onClick={() => select('RANK_NUMBER', `${rank}:${n}`)} className={`${selectedClass('RANK_NUMBER', `${rank}:${n}`)} aspect-square min-h-0 rounded-full px-0 py-0 text-base sm:text-lg`}>{n}</button>)}</div></div>
        </>}

        {!game.supported && <div className="rounded-2xl border border-amber-200/15 bg-amber-300/[.05] p-4 text-sm leading-relaxed text-stone-300">This round is listed, but its result engine is unavailable. Bets are disabled until the backend can settle this game.</div>}

        {game.supported && <button type="button" onClick={() => { if (choice) setStakeSheetOpen(true); }} disabled={!choice || busy || closed} className={`min-h-11 w-full rounded-xl bg-gradient-to-r ${accentClass} px-5 py-2.5 text-sm font-black text-white shadow-lg disabled:cursor-not-allowed disabled:opacity-40`}>Review bet amount · ₹{(amount * multiplier).toFixed(2)}</button>}
        {message && <p role="status" className="rounded-xl border border-[var(--casino-border)] bg-black/20 px-3 py-2 text-xs text-amber-100">{message}</p>}
        {confirmation && confirmation.issueNumber === period?.issueNumber && period?.status !== 'SETTLED' && period?.lastResult?.issueNumber !== confirmation.issueNumber && <p role="status" className="rounded-xl border border-[var(--casino-border)] bg-black/20 px-3 py-2 text-xs text-amber-100">{confirmation.text}</p>}
      </section>

      <section className="overflow-hidden rounded-[1.5rem] border border-[var(--casino-border)] bg-[var(--casino-surface)] shadow-[0_18px_45px_rgba(0,0,0,.2)]">
        <div className="flex items-center justify-between border-b border-[var(--casino-border)] px-4 py-3"><div><p className="text-[10px] font-black uppercase tracking-[.18em] text-gray-500">Round feed</p><h2 className="mt-0.5 font-black text-white">{tab === 'RESULTS' ? 'Game history' : 'How to play'}</h2></div><div className="flex gap-1 rounded-xl bg-black/20 p-1"><button onClick={() => setTab('RESULTS')} className={`rounded-lg px-3 py-2 text-[11px] font-black ${tab === 'RESULTS' ? `bg-gradient-to-r ${accentClass} text-white` : 'text-gray-400'}`}>Results</button><button onClick={() => setTab('RULES')} className={`rounded-lg px-3 py-2 text-[11px] font-black ${tab === 'RULES' ? `bg-gradient-to-r ${accentClass} text-white` : 'text-gray-400'}`}>Rules</button></div></div>
        {tab === 'RULES' ? <p className="p-4 text-sm leading-relaxed text-gray-300">{rules}</p> : history.length ? <div className="divide-y divide-white/[.05]">{history.slice(0, 10).map((row) => <div key={row.issueNumber} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3"><div className="min-w-0"><p className="truncate text-[11px] font-bold text-gray-400">{row.issueNumber}</p><p className="mt-1 text-[10px] capitalize text-gray-500">{row.color} · {row.size}</p></div><div className="flex items-center gap-1.5">{resultMarks(row).map((mark: number, index: number) => <span key={`${row.issueNumber}-${index}`} className={`grid h-9 w-9 place-items-center rounded-full border border-[var(--casino-border)] bg-gradient-to-br ${accentClass} text-sm font-black text-white shadow`}>{mark}</span>)}</div><span className="rounded-lg border border-[var(--casino-border)] bg-white/[.035] px-2.5 py-1 text-xs font-black text-gray-200">{row.number}</span></div>)}</div> : <p className="p-8 text-center text-sm text-gray-500">No settled rounds yet.</p>}
        <div className="flex items-center justify-between border-t border-[var(--casino-border)] px-4 py-2.5 text-[10px] text-gray-500"><span>{history.length} recent results</span><button onClick={() => void load()} className="font-bold text-amber-200 hover:text-white">Refresh</button></div>
      </section>
    </div>
    <CountdownOverlay remaining={remaining} active={period?.status !== 'SETTLED'} />
    <BettingAmountSheet open={stakeSheetOpen} selectedOption={choice ? `${choice.type.replace('_', ' ')} · ${choice.value}` : ''} amount={amount} multiplier={multiplier} minAmount={1} maxAmount={50000} busy={busy} disabled={!choice || !game.supported || closed} feedback={message} onAmountChange={setAmount} onMultiplierChange={setMultiplier} onClose={() => setStakeSheetOpen(false)} onConfirm={place} />
  </main>;
};

export const LotteryPage: React.FC = () => {
  const { isAuthenticated } = useAuth();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [selected, setSelected] = useState(params.get('game') || 'wingo_1min');
  const [period, setPeriod] = useState<LotteryPeriod | null>(null);
  const [history, setHistory] = useState<LotteryHistoryItem[]>([]);
  const [choice, setChoice] = useState<{ type: string; value: string } | null>(null);
  const [amount, setAmount] = useState(10);
  const [multiplier, setMultiplier] = useState(1);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [confirmation, setConfirmation] = useState<BetConfirmation | null>(null);

  const load = useCallback(async () => {
    try {
      const [current, past] = await Promise.all([lotteryService.current(selected), lotteryService.history(selected)]);
      setPeriod(current);
      setHistory(past);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not load game data.');
    }
  }, [selected]);

  useEffect(() => {
    setParams({ game: selected }, { replace: true });
    load();
    const timer = window.setInterval(load, 5000);
    return () => window.clearInterval(timer);
  }, [selected, load, setParams]);

  useEffect(() => {
    if (!confirmation) return;
    if (confirmation.gameType !== selected || (period && (period.issueNumber !== confirmation.issueNumber || period.status === 'SETTLED' || period.lastResult?.issueNumber === confirmation.issueNumber))) setConfirmation(null);
  }, [confirmation, period?.issueNumber, period?.status, period?.lastResult?.issueNumber, selected]);

  useEffect(() => wsService.subscribe((msg: any) => {
    const data = msg?.data || {};
    if ((msg?.code === 'LOTTERY_RESULT' || msg?.code === 'LOTTERY_PERIOD') && data.gameType === selected) load();
  }), [selected, load]);

  const place = async (): Promise<boolean> => {
    if (!activeGame.supported) { setMessage('Betting is unavailable for this game until its game-specific settlement is implemented.'); return false; }
    if (!isAuthenticated) { navigate('/login'); return false; }
    if (!period || !choice || amount < 1) return false;
    setBusy(true); setMessage('');
    const placedIssueNumber = period.issueNumber;
    try {
      const receipt = await lotteryService.placeBet({ gameType: selected, issueNumber: placedIssueNumber, betType: choice.type, betSelect: choice.value, amount, multiple: multiplier });
      setMessage('');
      setConfirmation({ text: confirmationText(multiplier, receipt.betSelect, receipt.issueNumber), issueNumber: receipt.issueNumber, gameType: receipt.gameType });
      return true;
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Bet could not be placed.');
      return false;
    } finally { setBusy(false); }
  };

  const activeGame = games.find((game) => game.id === selected) || games[1];
  if (activeGame.kind === 'Win Go') {
    return <WingoGame selected={selected} setSelected={setSelected} period={period} history={history} load={load} isAuthenticated={isAuthenticated} navigate={navigate}/>;
  }

  return <FastRoundGame game={activeGame} selected={selected} setSelected={setSelected} period={period} history={history} navigate={navigate} choice={choice} setChoice={setChoice} amount={amount} setAmount={setAmount} multiplier={multiplier} setMultiplier={setMultiplier} confirmation={confirmation} busy={busy} message={message} place={place} load={load}/>;

};
