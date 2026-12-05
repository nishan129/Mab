import React, { FormEvent, memo, useEffect, useMemo, useState } from 'react';
import { Minus, Plus, X } from 'lucide-react';
import { Empty, Segmented } from './LotteryShared';
import { LotteryMarket } from '../../services/lotteryService';
import { BET_AMOUNTS, COLORS, DIGITS, FIVED_TABS, haptic, inr, Pick, Selection, Family, capitalize, selectionLabel, rulesText } from './lotteryTypes';

/* ───────────── bet controls ───────────── */

export const WinGoControls = memo(function WinGoControls({ onPick, selection }: { onPick: Pick; selection: Selection | null }) {
  return (
    <section className="lt-card lt-panel">
      <div className="lt-colors">
        {COLORS.map((c) => (
          <button key={c} type="button" aria-pressed={selection?.type === 'color' && selection.value === c} onClick={() => onPick('color', c)} className={`lt-color ${c} lt-choice lt-pressable`}>
            {capitalize(c)}
          </button>
        ))}
      </div>
      <div className="lt-ball-grid">
        {DIGITS.map((n) => (
          <button
            key={n}
            type="button"
            aria-label={`Number ${n}`}
            aria-pressed={selection?.type === 'number' && selection.value === String(n)}
            onClick={() => onPick('number', String(n))}
            className={`lt-ball-btn lt-choice lt-pressable ${n % 2 ? 'green' : 'red'} ${n === 0 || n === 5 ? 'violet-edge' : ''}`}
          >
            <span>{n}</span>
          </button>
        ))}
      </div>
      <div className="lt-pair">
        <button type="button" aria-pressed={selection?.type === 'size' && selection.value === 'big'} onClick={() => onPick('size', 'big')} className="lt-market orange lt-choice lt-pressable"><span>Big</span></button>
        <button type="button" aria-pressed={selection?.type === 'size' && selection.value === 'small'} onClick={() => onPick('size', 'small')} className="lt-market blue lt-choice lt-pressable"><span>Small</span></button>
      </div>
    </section>
  );
});

export const K3Controls = memo(function K3Controls({ onPick, markets, selection }: { onPick: Pick; markets: LotteryMarket[]; selection: Selection | null }) {
  const [market, setMarket] = useState('TOTAL');
  const activeMarket = markets.find((item) => item.betType === market) ?? markets[0];
  const marketTabs = markets.map(({ betType, label }) => [betType, label] as const);

  if (!activeMarket) return <section className="lt-card lt-panel"><Empty>K3 markets are unavailable.</Empty></section>;

  return (
    <section className="lt-card lt-panel">
      <Segmented items={marketTabs} value={activeMarket.betType} onChange={setMarket} label="K3 markets" />
      {activeMarket.betType === 'TOTAL' ? (
        <div className="lt-ball-grid cols-4">
          {activeMarket.choices.map(({ value, label, multiplier }) => (
            <button key={value} type="button" aria-pressed={selection?.type === activeMarket.betType && selection.value === value} onClick={() => onPick(activeMarket.betType, value)} className={`lt-ball-btn lt-choice lt-pressable ${Number(value) % 2 ? 'red' : 'green'}`}>
              <span>{label}</span><small>{multiplier}X</small>
            </button>
          ))}
        </div>
      ) : activeMarket.choices.length > 1 ? (
        <div className="lt-pair">
          {activeMarket.choices.map(({ value, label, multiplier }, index) => (
            <button key={value} type="button" aria-pressed={selection?.type === activeMarket.betType && selection.value === value} onClick={() => onPick(activeMarket.betType, value)} className={`lt-market lt-choice ${index ? 'orange' : 'blue'} lt-pressable`}>
              <span>{label}</span><small>{multiplier}X</small>
            </button>
          ))}
        </div>
      ) : (
        <button type="button" aria-pressed={selection?.type === activeMarket.betType && selection.value === activeMarket.choices[0].value} onClick={() => onPick(activeMarket.betType, activeMarket.choices[0].value)} className="lt-market blue lt-choice lt-pressable w-full">
          <span>{activeMarket.choices[0].label}</span><small>{activeMarket.choices[0].multiplier}X</small>
        </button>
      )}
      {(activeMarket.betType === 'SIZE' || activeMarket.betType === 'PARITY') && <p className="lt-note">Any triple loses on {activeMarket.label} bets.</p>}
      <p className="lt-note">Multipliers apply to the stake after the 2% fee.</p>
    </section>
  );
});

export const FiveDControls = memo(function FiveDControls({ onPick, selection }: { onPick: Pick; selection: Selection | null }) {
  const [position, setPosition] = useState('A');
  const isSum = position === 'SUM';
  const markets = useMemo(
    () => [
      ['Big', isSum ? 'SUM_SIZE' : 'POSITION_SIZE', isSum ? 'BIG' : `${position}:HIGH`, 'orange'],
      ['Small', isSum ? 'SUM_SIZE' : 'POSITION_SIZE', isSum ? 'SMALL' : `${position}:LOW`, 'blue'],
      ['Odd', isSum ? 'SUM_PARITY' : 'POSITION_PARITY', isSum ? 'ODD' : `${position}:ODD`, 'red'],
      ['Even', isSum ? 'SUM_PARITY' : 'POSITION_PARITY', isSum ? 'EVEN' : `${position}:EVEN`, 'green'],
    ],
    [isSum, position],
  );
  return (
    <section className="lt-card lt-panel">
      <Segmented items={FIVED_TABS} value={position} onChange={setPosition} label="5D position" />
      <div className="lt-quad">
        {markets.map(([label, type, value, tone]) => (
          <button key={label} type="button" aria-pressed={selection?.type === type && selection.value === value} onClick={() => onPick(type, value)} className={`lt-market lt-choice ${tone} lt-pressable`}>
            <span>{label}</span><small>2X</small>
          </button>
        ))}
      </div>
      <div className="lt-ball-grid">
        {DIGITS.map((digit) => (
          <button
            key={digit}
            type="button"
            disabled={isSum}
            aria-pressed={selection?.type === 'POSITION_NUMBER' && selection.value === `${position}:${digit}`}
            onClick={() => onPick('POSITION_NUMBER', `${position}:${digit}`)}
            className="lt-ball-btn neutral lt-choice lt-pressable"
          >
            <span>{digit}</span><small>9X</small>
          </button>
        ))}
      </div>
      <p className="lt-note">Multipliers apply to the stake after the 2% fee.</p>
      {isSum && <p className="lt-note">Choose Big, Small, Odd, or Even for the backend reported sum.</p>}
    </section>
  );
});

/* ───────────── bet sheet & rules ───────────── */

interface BetSheetProps {
  selection: Selection;
  balance: number;
  canSubmit: boolean;
  busy: boolean;
  onClose: () => void;
  onSubmit: (amount: string, multiple: number) => void;
}

export const BetSheet: React.FC<BetSheetProps> = ({ selection, balance, canSubmit, busy, onClose, onSubmit }) => {
  const [amount, setAmount] = useState('10');
  const [multiple, setMultiple] = useState(1);

  const unit = Number(amount);
  const validAmount = Number.isFinite(unit) && unit > 0;
  const total = validAmount ? unit * multiple : 0;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
      document.body.style.overflow = prevOverflow;
    };
  }, [onClose]);

  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (validAmount) { haptic(15); onSubmit(amount, multiple); }
  };

  return (
    <div className="lt-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <form onSubmit={submit} className="lt-sheet" role="dialog" aria-modal="true" aria-label="Place your bet">
        <div className="lt-grip" />
        <header className="lt-sheet-head">
          <div>
            <p>Place your bet</p>
            <h2>{selectionLabel(selection)}</h2>
          </div>
          <button type="button" onClick={onClose} aria-label="Close betting panel" className="lt-icon-btn lt-pressable">
            <X size={18} />
          </button>
        </header>

        <p className="lt-field-label">Bet amount</p>
        <div className="lt-chips">
          {BET_AMOUNTS.map((v) => (
            <button
              type="button"
              key={v}
              aria-pressed={unit === v}
              onClick={() => setAmount(String(v))}
              className={`lt-chip lt-pressable ${unit === v ? 'selected' : ''}`}
            >
              ₹{v}
            </button>
          ))}
        </div>

        <label className="lt-field-label lt-custom">
          Custom amount
          <div className="lt-amount">
            <span>₹</span>
            <input
              type="number"
              inputMode="decimal"
              min="1"
              step="any"
              required
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
            />
          </div>
        </label>

        <div className="lt-qty-row">
          <div>
            <p className="lt-field-label">Quantity</p>
            <p className="lt-hint">Total bet amount</p>
          </div>
          <div className="lt-qty">
            <button type="button" aria-label="Decrease quantity" className="lt-pressable" onClick={() => setMultiple((n) => Math.max(1, n - 1))}>
              <Minus size={16} />
            </button>
            <span>{multiple}</span>
            <button type="button" aria-label="Increase quantity" className="lt-pressable" onClick={() => setMultiple((n) => n + 1)}>
              <Plus size={16} />
            </button>
          </div>
        </div>

        <div className="lt-total"><span>Total</span><strong>₹{inr(total)}</strong></div>
        <div className="lt-balance"><span>Available balance</span><b>₹{inr(balance)}</b></div>

        <button type="submit" disabled={busy || !canSubmit || !validAmount} className="lt-confirm lt-pressable">
          {busy ? 'Placing bet…' : `Confirm Bet · ₹${inr(total)}`}
        </button>
      </form>
    </div>
  );
};

export const RulesDialog = memo(function RulesDialog({ family, onClose }: { family: Family; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <div className="lt-backdrop center" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <section className="lt-rules" role="dialog" aria-modal="true" aria-label={`${family} rules`}>
        <div className="lt-rules-head">
          <h2>How to play · {family}</h2>
          <button type="button" onClick={onClose} aria-label="Close rules" className="lt-icon-btn lt-pressable"><X size={18} /></button>
        </div>
        <p>{rulesText(family)}</p>
      </section>
    </div>
  );
});

