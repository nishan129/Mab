import React, { useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { X } from 'lucide-react';

type BettingAmountSheetProps = {
  open: boolean;
  selectedOption: string;
  amount: string;
  busy?: boolean;
  disabled?: boolean;
  feedback?: string;
  details?: React.ReactNode;
  confirmLabel?: string;
  onAmountChange: (amount: string) => void;
  onClose: () => void;
  onConfirm: () => Promise<boolean> | boolean;
};

export const BettingAmountSheet: React.FC<BettingAmountSheetProps> = ({
  open,
  selectedOption,
  amount,
  busy = false,
  disabled = false,
  feedback,
  details,
  confirmLabel = 'Place bet',
  onAmountChange,
  onClose,
  onConfirm,
}) => {
  const [draft, setDraft] = useState(amount);
  const [submissionError, setSubmissionError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const submitting = useRef(false);
  const currentAmount = useRef(amount);
  currentAmount.current = amount;

  useEffect(() => {
    if (open) setDraft(currentAmount.current);
  }, [open]);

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

  return <AnimatePresence>
    {open && <div className="fixed inset-0 z-[120] flex items-end justify-center">
      <motion.button type="button" aria-label="Close betting amount panel" onClick={onClose} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="absolute inset-0 bg-black/65 backdrop-blur-[2px]" />
      <motion.section role="dialog" aria-modal="true" aria-labelledby="betting-amount-title" initial={{ y: '100%' }} animate={{ y: 0 }} exit={{ y: '100%' }} transition={{ type: 'spring', stiffness: 360, damping: 34 }} className="relative z-10 max-h-[88dvh] w-full max-w-xl overflow-y-auto rounded-t-[28px] border border-[var(--casino-border)] bg-[var(--casino-surface)] px-4 pb-[max(20px,env(safe-area-inset-bottom))] pt-4 shadow-[0_-18px_60px_rgba(0,0,0,.45)] sm:px-6 sm:pt-5">
        <div className="mx-auto mb-4 h-1 w-10 rounded-full bg-white/20" />
        <header className="flex items-start gap-3">
          <div className="min-w-0 flex-1"><p className="text-[10px] font-bold uppercase tracking-[.18em] text-amber-300">Selected bet</p><h2 id="betting-amount-title" className="mt-1 truncate text-lg font-black text-white sm:text-xl">{selectedOption || 'Choose an option'}</h2></div>
          <button type="button" aria-label="Close" onClick={onClose} className="grid h-9 w-9 shrink-0 place-items-center rounded-xl border border-[var(--casino-border)] bg-white/[.04] text-slate-300 hover:bg-white/10"><X className="h-4 w-4" /></button>
        </header>
        {details && <div className="mt-3">{details}</div>}
        <label className="mt-5 block text-xs font-bold text-slate-300">Bet amount
          <span className="mt-2 flex h-12 min-w-0 items-center rounded-xl border border-amber-200/25 bg-[var(--casino-surface)] px-3 focus-within:border-amber-200/70"><span className="mr-2 text-sm font-black text-amber-200">₹</span><input type="number" inputMode="decimal" step="any" value={draft} onChange={(event) => { setSubmissionError(null); setDraft(event.target.value); onAmountChange(event.target.value); }} className="min-w-0 flex-1 bg-transparent text-lg font-black tabular-nums text-white outline-none" aria-label="Bet amount" /></span>
        </label>
        {(feedback || submissionError) && <p role="status" className="mt-3 rounded-xl border border-amber-200/15 bg-amber-300/[.06] px-3 py-2.5 text-xs font-medium text-amber-100">{feedback || submissionError}</p>}
        <button type="button" onClick={() => void submit()} disabled={busy || disabled || isSubmitting} className="mt-4 min-h-12 w-full rounded-xl bg-gradient-to-r from-amber-300 to-amber-500 px-4 text-sm font-black text-[#07131d] shadow-lg shadow-amber-500/10 transition hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-45">{busy || isSubmitting ? 'Processing…' : confirmLabel}</button>
      </motion.section>
    </div>}
  </AnimatePresence>;
};
