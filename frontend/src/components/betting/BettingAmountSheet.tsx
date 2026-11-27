import React, { useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { Minus, Plus, X } from 'lucide-react';

const multipliers = [1, 5, 10, 20] as const;
const quickAmounts = [100, 200, 500, 1000, 5000, 10000] as const;

type BettingAmountSheetProps = {
  open: boolean;
  selectedOption: string;
  amount: number;
  multiplier: number;
  minAmount?: number;
  maxAmount?: number;
  step?: number;
  busy?: boolean;
  disabled?: boolean;
  feedback?: string;
  details?: React.ReactNode;
  confirmLabel?: string;
  onAmountChange: (amount: number) => void;
  onMultiplierChange: (multiplier: number) => void;
  onClose: () => void;
  onConfirm: () => Promise<boolean> | boolean;
};

const money = (value: number) => value.toLocaleString('en-IN', { minimumFractionDigits: value % 1 ? 2 : 0, maximumFractionDigits: 2 });

export const BettingAmountSheet: React.FC<BettingAmountSheetProps> = ({
  open,
  selectedOption,
  amount,
  multiplier,
  minAmount = 1,
  maxAmount = 50000,
  step = 1,
  busy = false,
  disabled = false,
  feedback,
  details,
  confirmLabel = 'Place bet',
  onAmountChange,
  onMultiplierChange,
  onClose,
  onConfirm,
}) => {
  const [draft, setDraft] = useState(String(amount));
  const [submissionError, setSubmissionError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const submitting = useRef(false);
  const currentAmount = useRef(amount);
  currentAmount.current = amount;

  useEffect(() => {
    if (open) setDraft(String(currentAmount.current));
  }, [open]);

  const updateDraft = (value: string) => {
    if (!/^\d{0,7}(\.\d{0,2})?$/.test(value)) return;
    setSubmissionError(null);
    setDraft(value);
    onAmountChange(value ? Number(value) : 0);
  };

  const adjustAmount = (delta: number) => {
    const next = Math.min(maxAmount, Math.max(minAmount, Number((amount + delta).toFixed(2))));
    setSubmissionError(null);
    setDraft(String(next));
    onAmountChange(next);
  };

  const submit = async () => {
    if (submitting.current || busy || disabled) return;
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

  const total = amount * multiplier;

  return <AnimatePresence>
    {open && <div className="fixed inset-0 z-[120] flex items-end justify-center">
      <motion.button
        type="button"
        aria-label="Close betting amount panel"
        onClick={onClose}
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        className="absolute inset-0 bg-black/65 backdrop-blur-[2px]"
      />
      <motion.section
        role="dialog"
        aria-modal="true"
        aria-labelledby="betting-amount-title"
        initial={{ y: '100%' }}
        animate={{ y: 0 }}
        exit={{ y: '100%' }}
        transition={{ type: 'spring', stiffness: 360, damping: 34 }}
        className="relative z-10 max-h-[88dvh] w-full max-w-xl overflow-y-auto rounded-t-[28px] border border-[var(--casino-border)] bg-[var(--casino-surface)] px-4 pb-[max(20px,env(safe-area-inset-bottom))] pt-4 shadow-[0_-18px_60px_rgba(0,0,0,.45)] sm:px-6 sm:pt-5"
      >
        <div className="mx-auto mb-4 h-1 w-10 rounded-full bg-white/20" />
        <header className="flex items-start gap-3">
          <div className="min-w-0 flex-1">
            <p className="text-[10px] font-bold uppercase tracking-[.18em] text-amber-300">Selected bet</p>
            <h2 id="betting-amount-title" className="mt-1 truncate text-lg font-black text-white sm:text-xl">{selectedOption || 'Choose an option'}</h2>
          </div>
          <button type="button" aria-label="Close" onClick={onClose} className="grid h-9 w-9 shrink-0 place-items-center rounded-xl border border-[var(--casino-border)] bg-white/[.04] text-slate-300 hover:bg-white/10"><X className="h-4 w-4" /></button>
        </header>

        {details && <div className="mt-3">{details}</div>}

        <div className="mt-5">
          <p className="mb-2 text-xs font-bold text-slate-300">Betting amount</p>
          <div className="grid grid-cols-[44px_minmax(0,1fr)_44px] items-center gap-2">
            <button type="button" aria-label="Decrease betting amount" onClick={() => adjustAmount(-step)} className="grid h-11 w-11 place-items-center rounded-xl border border-[var(--casino-border)] bg-[var(--casino-raised)] text-amber-200 transition hover:border-amber-200/40 hover:bg-amber-300/10"><Minus className="h-4 w-4" /></button>
            <label className="flex h-12 min-w-0 items-center rounded-xl border border-amber-200/25 bg-[var(--casino-surface)] px-3 focus-within:border-amber-200/70">
              <span className="mr-2 text-sm font-black text-amber-200">₹</span>
              <input type="number" inputMode="decimal" min={minAmount} max={maxAmount} step="any" value={draft} onChange={(event) => updateDraft(event.target.value)} className="min-w-0 flex-1 bg-transparent text-lg font-black tabular-nums text-white outline-none" aria-label="Betting amount" />
            </label>
            <button type="button" aria-label="Increase betting amount" onClick={() => adjustAmount(step)} className="grid h-11 w-11 place-items-center rounded-xl border border-[var(--casino-border)] bg-[var(--casino-raised)] text-amber-200 transition hover:border-amber-200/40 hover:bg-amber-300/10"><Plus className="h-4 w-4" /></button>
          </div>
        </div>

        <div className="mt-3">
          <p className="mb-2 text-xs font-bold text-slate-300">Quick amount</p>
          <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
            {quickAmounts.map((value) => <button key={value} type="button" aria-pressed={amount === value} onClick={() => { setSubmissionError(null); setDraft(String(value)); onAmountChange(value); }} className={`min-h-10 rounded-xl border px-2 text-xs font-black tabular-nums transition active:scale-[.98] ${amount === value ? 'border-amber-200/70 bg-amber-400/15 text-amber-100' : 'border-[var(--casino-border)] bg-[var(--casino-raised)] text-slate-300 hover:border-amber-200/40 hover:text-white'}`}>₹{value.toLocaleString('en-IN')}</button>)}
          </div>
        </div>

        <div className="mt-4">
          <p className="mb-2 text-xs font-bold text-slate-300">Quick multiplier</p>
          <div className="grid grid-cols-4 gap-2">
            {multipliers.map((value) => <button key={value} type="button" aria-pressed={multiplier === value} onClick={() => { setSubmissionError(null); onMultiplierChange(value); }} className={`min-h-11 rounded-xl border text-sm font-black transition active:scale-[.98] ${multiplier === value ? 'border-amber-200/70 bg-gradient-to-br from-amber-300 to-amber-500 text-[#08131e] shadow-[0_6px_18px_rgba(233,185,73,.18)]' : 'border-[var(--casino-border)] bg-[var(--casino-raised)] text-slate-300 hover:border-amber-200/35 hover:text-white'}`}>X{value}</button>)}
          </div>
        </div>

        <div className="mt-4 flex items-center justify-between rounded-xl border border-[var(--casino-border)] bg-black/20 px-3.5 py-3">
          <span className="text-xs font-semibold text-slate-400">Total bet</span>
          <strong className="text-lg font-black tabular-nums text-white">₹{money(total)}</strong>
        </div>
        {(feedback || submissionError) && <p role="status" className="mt-3 rounded-xl border border-amber-200/15 bg-amber-300/[.06] px-3 py-2.5 text-xs font-medium text-amber-100">{feedback || submissionError}</p>}
        <button type="button" onClick={() => void submit()} disabled={busy || disabled || isSubmitting} className="mt-4 min-h-12 w-full rounded-xl bg-gradient-to-r from-amber-300 to-amber-500 px-4 text-sm font-black text-[#07131d] shadow-lg shadow-amber-500/10 transition hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-45">{busy || isSubmitting ? 'Processing…' : confirmLabel}</button>
      </motion.section>
    </div>}
  </AnimatePresence>;
};
