import React from 'react';

export const AVIATOR_MIN_BET = 1;
export const AVIATOR_MAX_BET = 5000;
export const AVIATOR_BET_STEP = 100;
export const AVIATOR_QUICK_AMOUNTS = [200, 500, 1000, 2000] as const;

export function clampAviatorBetAmount(value: number) {
  return Math.max(AVIATOR_MIN_BET,
    Math.min(AVIATOR_MAX_BET, Math.round(value * 100) / 100));
}

type Props = {
  amount: number;
  disabled?: boolean;
  balance: number | null;
  onChange: (amount: number) => void;
};

export function AviatorBetAmount({ amount, disabled = false, balance, onChange }: Props) {
  const insufficient = balance != null && amount > balance;
  return <div className="av-stake">
    <div className="av-stepper">
      <button disabled={disabled || amount <= AVIATOR_MIN_BET} aria-label="Decrease bet by 100"
        onClick={() => onChange(clampAviatorBetAmount(amount - AVIATOR_BET_STEP))}>−</button>
      <strong>{amount.toLocaleString('en-IN', { maximumFractionDigits: 2 })}</strong>
      <button disabled={disabled || amount >= AVIATOR_MAX_BET} aria-label="Increase bet by 100"
        onClick={() => onChange(clampAviatorBetAmount(amount + AVIATOR_BET_STEP))}>+</button>
    </div>
    <div className="av-quick">{AVIATOR_QUICK_AMOUNTS.map(value => <button key={value}
      disabled={disabled || value > AVIATOR_MAX_BET} onClick={() => onChange(value)}>{value}</button>)}</div>
    {insufficient && <div className="av-amount-error" role="status">Insufficient main wallet balance.</div>}
  </div>;
}
