import React, { useEffect, useRef, useState } from 'react';
import { motion, useReducedMotion } from 'framer-motion';
import { X } from 'lucide-react';
import { Modal } from '../layout/Modal';

type BettingAmountSheetProps = {
  open: boolean;
  selectedOption: string;
  appearance?: 'cricket';
  heading?: React.ReactNode;
  amount: string;
  busy?: boolean;
  disabled?: boolean;
  feedback?: string;
  details?: React.ReactNode;
  odds?: number;
  availableBalance?: number | null;
  requiredBalance?: number | null;
  minimumStake?: number;
  maximumStake?: number;
  quickAmounts?: number[];
  allInStake?: string;
  onOddsChange?: (odds: number) => void;
  confirmLabel?: string;
  onAmountChange: (amount: string) => void;
  onClose: () => void;
  onConfirm: () => Promise<boolean> | boolean;
};

export const BettingAmountSheet: React.FC<BettingAmountSheetProps> = ({
  open,
  selectedOption,
  appearance,
  heading,
  amount,
  busy = false,
  disabled = false,
  feedback,
  details,
  odds,
  availableBalance,
  requiredBalance,
  minimumStake = 50,
  maximumStake = 50000,
  quickAmounts = [100, 500, 1000, 5000, 25000, 50000, 100000, 500000, 1000000],
  allInStake,
  onOddsChange,
  confirmLabel = 'Place bet',
  onAmountChange,
  onClose,
  onConfirm,
}) => {
  const isCricket = appearance === 'cricket';
  const [draft, setDraft] = useState(amount);
  const reducedMotion = useReducedMotion();
  const [submissionError, setSubmissionError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const submitting = useRef(false);
  const currentAmount = useRef(amount);
  currentAmount.current = amount;
  const numericAmount = Number(draft);
  const stakeValid = Number.isFinite(numericAmount) && numericAmount >= minimumStake && numericAmount <= maximumStake;
  const balanceValid = availableBalance == null || requiredBalance == null || requiredBalance <= availableBalance;
  const validationMessage = draft && !stakeValid
    ? `Stake must be between ₹${minimumStake.toLocaleString()} and ₹${maximumStake.toLocaleString()}.`
    : draft && !balanceValid
      ? `Insufficient wallet balance. Required ₹${requiredBalance?.toLocaleString()}, available ₹${availableBalance?.toLocaleString()}.`
      : null;

  useEffect(() => {
    if (open) setDraft(currentAmount.current);
  }, [open]);

  const submit = async () => {
    if (submitting.current || busy || disabled || !stakeValid || !balanceValid) return;
    submitting.current = true;
    setIsSubmitting(true);
    setSubmissionError(null);
    try {
      if (await onConfirm()) onClose();
    } catch (error) {
      setSubmissionError(error instanceof Error ? error.message : 'Bet could not be placed.');
    } finally {
      submitting.current = false;
      setIsSubmitting(false);
    }
  };

  if (!open) return null;

  return <Modal labelledBy="betting-amount-title" onDismiss={onClose}>
    <div className="fixed inset-0 z-[120] flex items-end justify-center sm:items-center sm:p-4" onMouseDown={event => {
      if (event.target === event.currentTarget) onClose();
    }}>
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 bg-black/65 backdrop-blur-[2px]" />
      <motion.section initial={reducedMotion ? false : { y: '100%' }} animate={{ y: 0 }} transition={{ type: 'spring', stiffness: 360, damping: 34 }} className={isCricket
        ? 'cricket-bet-slip'
        : 'relative z-10 max-h-[88dvh] w-full max-w-xl overflow-y-auto rounded-t-[28px] border border-[var(--casino-border)] bg-gradient-to-b from-[#1b2920] to-[var(--casino-surface)] px-4 pb-[max(20px,env(safe-area-inset-bottom))] pt-4 shadow-[0_-18px_60px_rgba(0,0,0,.45)] sm:rounded-2xl sm:px-6 sm:pt-5 sm:shadow-2xl'}>
        {!isCricket && <div className="mx-auto mb-4 h-1 w-10 rounded-full bg-white/20" />}
        <header className="flex items-start gap-3">
          <div className="min-w-0 flex-1">
            {!isCricket && <p className="text-[10px] font-bold uppercase tracking-[.18em] text-amber-300">Selected bet</p>}
            <h2 id="betting-amount-title" className={isCricket ? 'cricket-slip-heading' : 'mt-1 truncate text-lg font-black text-white sm:text-xl'}>{heading ?? (selectedOption || 'Choose an option')}</h2>
          </div>
          <button type="button" aria-label="Close" onClick={onClose} className="grid h-9 w-9 shrink-0 place-items-center rounded-xl border border-[var(--casino-border)] bg-white/[.04] text-slate-300 hover:bg-white/10"><X className="h-4 w-4" /></button>
        </header>
        {odds != null && <div className="mt-4 grid grid-cols-2 gap-3">
          <div className="flex h-12 overflow-hidden rounded-xl border border-[var(--casino-border)] bg-[var(--casino-raised)]">
            <button type="button" aria-label="Decrease odds" disabled={!onOddsChange || odds <= 1.001} onClick={() => onOddsChange?.(Number((odds - 0.001).toFixed(3)))} className="w-11 shrink-0 bg-white/[.05] text-lg font-black text-white hover:bg-white/10 disabled:opacity-40">−</button>
            <div className="grid min-w-0 flex-1 place-items-center text-lg font-black tabular-nums text-white">{odds.toFixed(3)}</div>
            <button type="button" aria-label="Increase odds" disabled={!onOddsChange || odds >= 1000} onClick={() => onOddsChange?.(Number((odds + 0.001).toFixed(3)))} className="w-11 shrink-0 bg-white/[.05] text-lg font-black text-white hover:bg-white/10 disabled:opacity-40">+</button>
          </div>
          <div className="grid h-12 place-items-center rounded-xl border border-[var(--casino-border)] bg-[var(--casino-raised)] px-2 text-center text-sm font-bold tabular-nums text-slate-200">Stake: ₹{draft || '0'}</div>
        </div>}
        {details && <div className="mt-3">{details}</div>}
        <label className="betting-amount-field mt-5 block text-xs font-bold text-slate-300">{isCricket ? 'Stake' : 'Bet amount'}
          <span className="mt-2 flex h-12 min-w-0 items-center rounded-xl border border-amber-200/25 bg-[var(--casino-surface)] px-3 focus-within:border-amber-200/70"><span className="mr-2 text-sm font-black text-amber-200">₹</span><input type="number" inputMode="decimal" step="any" value={draft} onChange={(event) => { setSubmissionError(null); setDraft(event.target.value); onAmountChange(event.target.value); }} className="min-w-0 flex-1 bg-transparent text-lg font-black tabular-nums text-white outline-none" aria-label="Bet amount" /></span>
        </label>
        <div className="betting-stake-presets mt-3 grid grid-cols-3 gap-2 sm:grid-cols-5">{quickAmounts.map((value) => <button key={value} type="button" aria-pressed={numericAmount === value} onClick={() => { setSubmissionError(null); setDraft(String(value)); onAmountChange(String(value)); }} className="min-h-10 rounded-lg border border-[var(--casino-border)] bg-[var(--casino-raised)] px-2 text-xs font-bold tabular-nums text-slate-100 transition hover:border-amber-300/50 hover:bg-white/[.07]">{isCricket ? `₹${value.toLocaleString('en-IN')}` : `+ ${value.toLocaleString()}`}</button>)}</div>
        <div className="betting-stake-tools mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">{[
          ['MIN STAKE', () => String(minimumStake)],
          ['MAX STAKE', () => String(maximumStake)],
          ['ALL IN', () => allInStake ?? String(availableBalance == null ? maximumStake : Math.min(maximumStake, Math.floor(availableBalance)))],
          ['CLEAR', () => ''],
        ].map(([label, value]) => <button key={label as string} type="button" onClick={() => { const next = (value as () => string)(); setSubmissionError(null); setDraft(next); onAmountChange(next); }} className="min-h-10 rounded-lg border border-[var(--casino-border)] bg-[var(--casino-raised)] px-2 text-[10px] font-black tracking-wide text-slate-200 transition hover:bg-white/[.07]">{label as string}</button>)}</div>
        {(validationMessage || feedback || submissionError) && <p role="status" className="betting-slip-feedback mt-3 rounded-xl border border-amber-200/15 bg-amber-300/[.06] px-3 py-2.5 text-xs font-medium text-amber-100">{validationMessage || feedback || submissionError}</p>}
        <div className="betting-slip-actions mt-3 grid grid-cols-2 gap-2"><button type="button" onClick={onClose} className="min-h-12 rounded-xl border border-[var(--casino-border)] bg-[var(--casino-raised)] px-4 text-sm font-black text-slate-200 transition hover:bg-white/[.07]">Cancel</button><button type="button" onClick={() => void submit()} disabled={busy || disabled || isSubmitting || !stakeValid || !balanceValid} className="betting-slip-submit min-h-12 rounded-xl bg-gradient-to-r from-amber-300 to-amber-500 px-4 text-sm font-black text-[#07131d] shadow-lg shadow-amber-500/10 transition hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-45">{busy || isSubmitting ? 'Processing…' : confirmLabel}</button></div>
      </motion.section>
    </div>
  </Modal>;
};
