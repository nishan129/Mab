import React, { useState, useEffect, useRef } from 'react';
import confetti from 'canvas-confetti';
import { 
  X, 
  Coins, 
  Flame, 
  Volume2, 
  VolumeX, 
  RotateCcw, 
  TrendingUp,
  AlertCircle,
  Sparkles,
} from 'lucide-react';
import { GameItem } from '../../types';
import { gameService, PlayResult } from '../../services/gameService';
import { useAuth } from '../../context/AuthContext';
import { BettingAmountSheet } from '../betting/BettingAmountSheet';

interface GameArenaModalProps {
  game: GameItem;
  onClose: () => void;
}

const SLOT_SYMBOLS = ['💎', '7️⃣', '🔔', '🍒', '👑', '🍋', '⭐', '🍀'];

export const GameArenaModal: React.FC<GameArenaModalProps> = ({ game, onClose }) => {
  const { wallet, refreshAccount, updateBalanceLocally } = useAuth();
  const [betAmount, setBetAmount] = useState<number>(Math.max(game.minBet, 20));
  const [betMultiplier, setBetMultiplier] = useState(1);
  const [stakeSheetOpen, setStakeSheetOpen] = useState(false);
  const [stakeAction, setStakeAction] = useState<'CRASH' | 'SLOTS' | 'DICE' | null>(null);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [soundEnabled, setSoundEnabled] = useState<boolean>(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [lastResult, setLastResult] = useState<PlayResult | null>(null);

  // Crash State
  const [crashMultiplier, setCrashMultiplier] = useState<number>(1.00);
  const [hasCashedOut, setHasCashedOut] = useState<boolean>(false);
  const [crashed, setCrashed] = useState<boolean>(false);
  const crashIntervalRef = useRef<any>(null);

  // Slot State
  const [slotReels, setSlotReels] = useState<string[]>(['💎', '7️⃣', '🔔']);
  const [isSpinning, setIsSpinning] = useState<boolean>(false);

  // Dice State
  const [diceTarget, setDiceTarget] = useState<number>(50);
  const [diceRollResult, setDiceRollResult] = useState<number | null>(null);

  useEffect(() => {
    return () => {
      if (crashIntervalRef.current) clearInterval(crashIntervalRef.current);
    };
  }, []);

  const totalBalance = (wallet?.cash ?? 0) + (wallet?.bonus ?? 0);
  const placedBetAmount = betAmount * betMultiplier;

  // --- CRASH LOGIC ---
  const handleStartCrash = async () => {
    if (placedBetAmount > totalBalance) {
      setErrorMessage('Insufficient balance. Please deposit funds.');
      return false;
    }
    setErrorMessage(null);
    setIsPlaying(true);
    setHasCashedOut(false);
    setCrashed(false);
    setCrashMultiplier(1.00);

    // Call backend to determine round outcome
    try {
      const cashBet = Math.min(wallet?.cash ?? 0, placedBetAmount);
      const bonusBet = Math.max(0, placedBetAmount - cashBet);

      // Pre-calculate provably fair multiplier on backend
      const res = await gameService.playGame({
        gameId: game.gameId,
        betAmount: placedBetAmount,
        cashBet,
        bonusBet,
        actionData: { type: 'CRASH_START' }
      });
      setLastResult(res);
      if (res.balance !== undefined) {
        updateBalanceLocally(res.balance, 0);
      } else if (res.cashBalance !== undefined) {
        updateBalanceLocally(res.cashBalance, res.bonusBalance ?? 0);
      }

      const targetCrashPoint = res.details?.crashPoint || res.resultData?.multiplier || 1.85;

      let currentM = 1.00;
      crashIntervalRef.current = setInterval(() => {
        currentM += 0.05;
        setCrashMultiplier(parseFloat(currentM.toFixed(2)));

        if (currentM >= targetCrashPoint) {
          clearInterval(crashIntervalRef.current);
          setCrashed(true);
          setIsPlaying(false);
          refreshAccount();
        }
      }, 100);
      return true;

    } catch (e: any) {
      setErrorMessage(e.message || 'Bet placement failed');
      setIsPlaying(false);
      return false;
    }
  };

  const handleCashOutCrash = async () => {
    if (!isPlaying || hasCashedOut || crashed) return;
    if (crashIntervalRef.current) clearInterval(crashIntervalRef.current);

    setHasCashedOut(true);
    setIsPlaying(false);

    try {
      // Winnings = placed bet amount * crash multiplier.
      const winAmount = parseFloat((placedBetAmount * crashMultiplier).toFixed(2));
      if (winAmount > 0) {
        confetti({ particleCount: 90, spread: 75, origin: { y: 0.6 } });
      }
      await refreshAccount();
    } catch {
      // Ignore
    }
  };

  // --- SLOTS LOGIC ---
  const handleSpinSlots = async () => {
    if (placedBetAmount > totalBalance) {
      setErrorMessage('Insufficient balance. Please deposit funds.');
      return false;
    }
    setErrorMessage(null);
    setIsSpinning(true);

    try {
      const cashBet = Math.min(wallet?.cash ?? 0, placedBetAmount);
      const bonusBet = Math.max(0, placedBetAmount - cashBet);

      const res = await gameService.playGame({
        gameId: game.gameId,
        betAmount: placedBetAmount,
        cashBet,
        bonusBet,
        actionData: { type: 'SPIN' }
      });

      // Animate reels
      let ticks = 0;
      const spinInterval = setInterval(() => {
        ticks++;
        setSlotReels([
          SLOT_SYMBOLS[Math.floor(Math.random() * SLOT_SYMBOLS.length)],
          SLOT_SYMBOLS[Math.floor(Math.random() * SLOT_SYMBOLS.length)],
          SLOT_SYMBOLS[Math.floor(Math.random() * SLOT_SYMBOLS.length)]
        ]);

        if (ticks > 12) {
          clearInterval(spinInterval);
          setIsSpinning(false);
          setLastResult(res);
          if (res.balance !== undefined) {
            updateBalanceLocally(res.balance, 0);
          } else {
            updateBalanceLocally(res.cashBalance ?? 0, res.bonusBalance ?? 0);
          }

          if (res.winAmount > 0) {
            confetti({ particleCount: 100, spread: 80, origin: { y: 0.6 } });
            // Align symbols to a winning combo
            const winSym = SLOT_SYMBOLS[Math.floor(Math.random() * 4)];
            setSlotReels([winSym, winSym, winSym]);
          }
          refreshAccount();
        }
      }, 80);
      return true;

    } catch (e: any) {
      setErrorMessage(e.message || 'Spin failed');
      setIsSpinning(false);
      return false;
    }
  };

  // --- DICE LOGIC ---
  const handleRollDice = async () => {
    if (placedBetAmount > totalBalance) {
      setErrorMessage('Insufficient balance. Please deposit funds.');
      return false;
    }
    setErrorMessage(null);
    setIsPlaying(true);

    try {
      const cashBet = Math.min(wallet?.cash ?? 0, placedBetAmount);
      const bonusBet = Math.max(0, placedBetAmount - cashBet);

      const res = await gameService.playGame({
        gameId: game.gameId,
        betAmount: placedBetAmount,
        cashBet,
        bonusBet,
        actionData: { type: 'DICE_ROLL', target: diceTarget }
      });

      const rollVal = res.resultData?.roll ?? Math.floor(Math.random() * 100) + 1;
      setDiceRollResult(rollVal);
      setLastResult(res);
      if (res.balance !== undefined) {
        updateBalanceLocally(res.balance, 0);
      } else {
        updateBalanceLocally(res.cashBalance ?? 0, res.bonusBalance ?? 0);
      }

      if (res.winAmount > 0) {
        confetti({ particleCount: 70, spread: 60, origin: { y: 0.6 } });
      }

      try {
        await refreshAccount();
      } catch {
        // The accepted bet and local result remain valid if account refresh fails.
      }
      return true;
    } catch (e: any) {
      setErrorMessage(e.message || 'Dice roll failed');
      return false;
    } finally {
      setIsPlaying(false);
    }
  };

  const isCrashGame = game.category === 'CRASH' || game.gameId.includes('crash') || game.gameId.includes('aviator');
  const isDiceGame = game.gameId.includes('dice') || game.category === 'DICE';
  const openStakeSheet = (action: 'CRASH' | 'SLOTS' | 'DICE') => {
    setStakeAction(action);
    setStakeSheetOpen(true);
  };
  const confirmStake = async (): Promise<boolean> => {
    if (stakeAction === 'CRASH') return handleStartCrash();
    if (stakeAction === 'SLOTS') return handleSpinSlots();
    if (stakeAction === 'DICE') return handleRollDice();
    return false;
  };

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-[var(--casino-bg)]/90 p-0 backdrop-blur-xl sm:items-center sm:p-4">
      <div className="relative my-auto flex min-h-screen w-full max-w-3xl flex-col overflow-hidden border border-[var(--casino-border)] bg-[var(--casino-surface)] shadow-[0_24px_100px_rgba(0,0,0,.7)] sm:min-h-0 sm:max-h-[94vh] sm:rounded-[2rem]">
        
        {/* Top Control Bar */}
        <div className="sticky top-0 z-30 flex items-center justify-between gap-2 border-b border-[var(--casino-border)] bg-[var(--casino-surface)]/95 px-3 py-3 backdrop-blur-xl sm:px-5 sm:py-4">
          <div className="flex min-w-0 items-center gap-3">
            <div className="grid h-10 w-10 shrink-0 place-items-center rounded-2xl bg-gradient-to-br from-amber-300 via-amber-400 to-amber-500 text-lg shadow-lg shadow-amber-500/20">{isCrashGame ? '🚀' : isDiceGame ? '🎲' : '🎰'}</div>
            <div className="min-w-0"><h3 className="truncate text-sm font-black tracking-wide text-white sm:text-base">{game.gameName}</h3>
              <span className="mt-0.5 inline-flex rounded-full border border-amber-200/15 bg-amber-300/[.07] px-2 py-0.5 text-[9px] font-extrabold uppercase tracking-wider text-amber-200">{game.provider} · {game.category}</span>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">
            <div className="flex items-center gap-1.5 rounded-xl border border-emerald-300/15 bg-emerald-300/[.07] px-2.5 py-2 text-[11px] font-black text-emerald-200 sm:px-3 sm:text-xs">
              <Coins className="h-3.5 w-3.5" />
              <span>₹{totalBalance.toFixed(2)}</span>
            </div>

            <button
              aria-label={soundEnabled ? 'Mute sound' : 'Enable sound'}
              onClick={() => setSoundEnabled(!soundEnabled)}
              className="grid h-10 w-10 place-items-center rounded-xl border border-[var(--casino-border)] bg-white/[.04] text-gray-300 transition hover:border-amber-200/30 hover:text-white"
            >
              {soundEnabled ? <Volume2 className="w-4 h-4" /> : <VolumeX className="w-4 h-4" />}
            </button>

            <button
              aria-label="Close game"
              onClick={onClose}
              className="grid h-10 w-10 place-items-center rounded-xl border border-rose-300/15 bg-rose-400/[.06] text-rose-300 transition hover:bg-rose-500 hover:text-white"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Error notification */}
        {errorMessage && (
          <div className="bg-rose-500/15 border-b border-rose-500/30 px-4 py-2 flex items-center gap-2 text-rose-300 text-xs font-semibold">
            <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
            <span>{errorMessage}</span>
          </div>
        )}

        {/* ARENA STAGE */}
        <div className="min-h-0 flex-1 overflow-y-auto bg-[radial-gradient(ellipse_at_top,rgba(86,72,177,.13),transparent_55%),linear-gradient(180deg,#151520,#0c0d13)] p-3 sm:p-6">
          <div className="flex min-h-[330px] flex-col items-center justify-center rounded-[1.75rem] border border-[var(--casino-border)] bg-[var(--casino-surface)]/70 p-3 shadow-inner sm:min-h-[390px] sm:p-6">
          
          {/* 1. CRASH / AVIATOR ARENA */}
          {isCrashGame && (
            <div className="w-full flex flex-col items-center justify-center space-y-6">
              <div className="relative flex h-56 w-full flex-col items-center justify-center overflow-hidden rounded-[1.5rem] border border-amber-200/10 bg-[radial-gradient(ellipse_at_center,rgba(91,65,190,.2),transparent_58%),#090b12] shadow-inner sm:h-72">
                {/* Background grid lines */}
                <div className="absolute inset-0 bg-[linear-gradient(to_right,#192233_1px,transparent_1px),linear-gradient(to_bottom,#192233_1px,transparent_1px)] bg-[size:24px_24px] opacity-40" />

                {crashed ? (
                  <div className="relative z-10 text-center space-y-2 animate-in zoom-in-50">
                    <div className="text-4xl">💥</div>
                  <p className="text-2xl font-black text-rose-300 sm:text-4xl">FLEW AWAY @ {crashMultiplier.toFixed(2)}x</p>
                    <p className="text-xs text-gray-400">Better luck next round!</p>
                  </div>
                ) : hasCashedOut ? (
                  <div className="relative z-10 text-center space-y-1 animate-in zoom-in-50">
                    <div className="text-4xl">🏆</div>
                    <p className="text-2xl font-black text-emerald-300 sm:text-4xl">CASHED OUT @ {crashMultiplier.toFixed(2)}x</p>
                    <p className="text-sm font-black text-emerald-300">
                      Won: ₹{(placedBetAmount * crashMultiplier).toFixed(2)}
                    </p>
                  </div>
                ) : isPlaying ? (
                  <div className="relative z-10 text-center space-y-2">
                    <div className="text-5xl animate-bounce">🚀</div>
                    <span className="text-5xl font-black tracking-wider text-amber-100 drop-shadow-[0_0_25px_rgba(34,211,238,.55)] sm:text-7xl">
                      {crashMultiplier.toFixed(2)}x
                    </span>
                    <p className="text-xs text-amber-400 font-bold">Multiplier Rising...</p>
                  </div>
                ) : (
                  <div className="relative z-10 text-center space-y-2">
                    <div className="text-5xl">✈️</div>
                    <p className="text-lg font-black text-gray-300">Place Your Bet to Launch</p>
                    <p className="text-xs text-gray-500">Provably Fair RTP: {game.rtp}%</p>
                  </div>
                )}
              </div>

              {/* Crash Bet Action Button */}
              {isPlaying && !hasCashedOut && !crashed ? (
                <button
                  onClick={handleCashOutCrash}
                  className="min-h-14 w-full rounded-2xl border border-amber-100/30 bg-gradient-to-r from-amber-300 via-orange-400 to-amber-500 py-3 text-base font-black text-[#251408] shadow-[0_12px_30px_rgba(245,158,11,.2)] transition-all hover:brightness-110 active:scale-[.98] sm:text-lg"
                >
                  CASH OUT ₹{(placedBetAmount * crashMultiplier).toFixed(2)} ({crashMultiplier.toFixed(2)}x)
                </button>
              ) : (
                <button
                  onClick={() => openStakeSheet('CRASH')}
                  disabled={isPlaying}
                  className="min-h-14 w-full rounded-2xl border border-emerald-100/30 bg-gradient-to-r from-amber-400 via-amber-400 to-amber-400 py-3 text-base font-black text-[#061913] shadow-[0_12px_30px_rgba(233,185,73,.2)] transition-all hover:brightness-110 active:scale-[.98] disabled:opacity-50 sm:text-lg"
                >
                  BET ₹{placedBetAmount} & LAUNCH 🚀
                </button>
              )}
            </div>
          )}

          {/* 2. SLOTS ARENA */}
          {!isCrashGame && !isDiceGame && (
              <div className="flex w-full flex-col items-center justify-center gap-5 sm:gap-7">
              {/* Slot Reels Container */}
              <div className="flex w-full max-w-md items-center justify-center gap-2 rounded-[1.5rem] border border-amber-200/10 bg-[radial-gradient(ellipse_at_top,rgba(168,85,247,.16),transparent_70%),#090b12] p-3 shadow-inner sm:gap-4 sm:p-5">
                {slotReels.map((sym, i) => (
                  <div
                    key={i}
                    className={`aspect-[.86/1] w-[min(23vw,112px)] rounded-2xl border-2 bg-gradient-to-b from-[#242136] to-[#15141e] text-4xl shadow-[inset_0_2px_18px_rgba(0,0,0,.5),0_8px_22px_rgba(0,0,0,.3)] transition-transform sm:text-6xl ${
                      isSpinning ? 'scale-95 border-amber-300/60 animate-pulse' : 'scale-100 border-[var(--casino-border)]'
                    }`}
                  >
                    {sym}
                  </div>
                ))}
              </div>

              {lastResult && !isSpinning && (
                <div className="text-center">
                  {lastResult.winAmount > 0 ? (
                    <div className="text-emerald-400 font-black text-lg animate-bounce flex items-center gap-1.5 justify-center">
                      <Sparkles className="w-5 h-5" />
                      <span>BIG WIN! Won ₹{lastResult.winAmount.toFixed(2)} ({lastResult.multiplier.toFixed(2)}x)</span>
                    </div>
                  ) : (
                    <div className="text-gray-400 font-bold text-sm">
                      No win this spin. Try again!
                    </div>
                  )}
                </div>
              )}

              <button
                onClick={() => openStakeSheet('SLOTS')}
                disabled={isSpinning}
                className="min-h-14 w-full rounded-2xl border border-amber-100/30 bg-gradient-to-r from-amber-300 via-orange-400 to-amber-500 py-3 text-base font-black text-[#251408] shadow-[0_12px_30px_rgba(245,158,11,.2)] transition-all hover:brightness-110 active:scale-[.98] disabled:opacity-50 sm:text-lg"
              >
                {isSpinning ? 'SPINNING...' : `SPIN FOR ₹${placedBetAmount} 🎰`}
              </button>
            </div>
          )}

          {/* 3. DICE ARENA */}
          {isDiceGame && (
            <div className="w-full flex flex-col items-center justify-center space-y-6">
              <div className="w-full max-w-xl space-y-5 rounded-[1.5rem] border border-amber-200/10 bg-[radial-gradient(ellipse_at_top,rgba(124,58,237,.2),transparent_72%),#090b12] p-4 text-center shadow-inner sm:p-6">
                <div className="mx-auto grid h-24 w-24 place-items-center rounded-full border border-amber-200/40 bg-gradient-to-br from-amber-500/30 to-amber-400/10 text-4xl font-black text-amber-100 shadow-[0_0_35px_rgba(139,92,246,.2)] sm:h-32 sm:w-32 sm:text-5xl">
                  {diceRollResult !== null ? diceRollResult : '??'}
                </div>

                <div className="space-y-2">
                  <div className="grid grid-cols-3 gap-2 text-[10px] font-bold text-gray-300 sm:text-xs">
                    <span>Roll Under Target: {diceTarget}</span>
                    <span>Win Chance: {diceTarget}%</span>
                    <span>Payout: {(98 / diceTarget).toFixed(2)}x</span>
                  </div>
                  <input
                    type="range"
                    min="5"
                    max="95"
                    value={diceTarget}
                    onChange={(e) => setDiceTarget(parseInt(e.target.value))}
                    className="w-full accent-amber-500 cursor-pointer"
                  />
                </div>
              </div>

              {lastResult && (
                <div className="rounded-xl border border-[var(--casino-border)] bg-white/[.035] px-4 py-3 text-center font-black">
                  {lastResult.winAmount > 0 ? (
                    <span className="text-emerald-400 text-base">Won ₹{lastResult.winAmount.toFixed(2)}! 🎉</span>
                  ) : (
                    <span className="text-rose-400 text-sm">Rolled {diceRollResult}. Loss.</span>
                  )}
                </div>
              )}

              <button
                onClick={() => openStakeSheet('DICE')}
                disabled={isPlaying}
                className="min-h-14 w-full rounded-2xl border border-amber-200/20 bg-gradient-to-r from-amber-600 via-amber-500 to-amber-500 py-3 text-base font-black text-white shadow-[0_12px_30px_rgba(99,102,241,.23)] transition-all hover:brightness-110 active:scale-[.98] disabled:opacity-50 sm:text-lg"
              >
                ROLL DICE FOR ₹{placedBetAmount} 🎲
              </button>
            </div>
          )}

        </div>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[var(--casino-border)] bg-gradient-to-r from-[#1b1b29] to-[#15151d] px-4 py-3">
          <div><p className="text-[10px] font-black uppercase tracking-[.16em] text-gray-500">Latest round</p><p className="mt-1 text-xs font-bold text-gray-200">{game.gameName}</p></div>
          {lastResult ? <div className="flex items-center gap-3 text-right"><div><p className="text-[10px] font-bold uppercase text-gray-500">Stake</p><p className="text-xs font-black text-white">₹{lastResult.betAmount.toFixed(2)}</p></div><div><p className="text-[10px] font-bold uppercase text-gray-500">Result</p><p className={`text-sm font-black ${lastResult.winAmount > 0 ? 'text-emerald-300' : 'text-rose-300'}`}>{lastResult.winAmount > 0 ? `+₹${lastResult.winAmount.toFixed(2)}` : 'No win'}</p></div><span className="rounded-lg border border-amber-200/10 bg-amber-300/[.06] px-2 py-1 text-xs font-black text-amber-200">{lastResult.multiplier.toFixed(2)}×</span></div> : <span className="text-xs text-gray-500">Round summary appears here after play.</span>}
        </div>
        </div>

        <BettingAmountSheet open={stakeSheetOpen} selectedOption={`${game.gameName} · ${stakeAction === 'CRASH' ? 'Crash bet' : stakeAction === 'SLOTS' ? 'Slot spin' : 'Dice roll'}`} amount={betAmount} multiplier={betMultiplier} minAmount={game.minBet} maxAmount={game.maxBet / betMultiplier} busy={isPlaying || isSpinning} disabled={isPlaying || isSpinning} feedback={errorMessage || undefined} onAmountChange={setBetAmount} onMultiplierChange={setBetMultiplier} onClose={() => setStakeSheetOpen(false)} onConfirm={confirmStake} />

      </div>
    </div>
  );
};
