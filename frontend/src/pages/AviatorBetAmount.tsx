import React from 'react';

export const AVIATOR_MIN_BET = 1;
export const AVIATOR_MAX_BET = 5000;
export const AVIATOR_BET_STEP = 100;
export const AVIATOR_QUICK_AMOUNTS = [200, 500, 1000, 2000] as const;

export function clampAviatorBetAmount(value: number, minimum = AVIATOR_MIN_BET,
  maximum = AVIATOR_MAX_BET) {
  return Math.max(minimum,
    Math.min(maximum, Math.round(value * 100) / 100));
}

type Props = {
  amount?: number;
  disabled?: boolean;
  balance?: number | null;
  minAmount?: number;
  maxAmount?: number;
  onChange?: (amount: number) => void;
};

export function AviatorBetAmount({ amount = 100, disabled = false, balance = null,
  minAmount = AVIATOR_MIN_BET, maxAmount = AVIATOR_MAX_BET,
  onChange = () => {} }: Props) {
  const boundedAmount = clampAviatorBetAmount(amount, minAmount, maxAmount);
  const insufficient = balance != null && boundedAmount > balance;
  return <div className="av-stake">
    <div className="av-stepper">
      <button disabled={disabled || boundedAmount <= minAmount} aria-label="Decrease bet by 100"
        onClick={() => onChange(clampAviatorBetAmount(boundedAmount - AVIATOR_BET_STEP, minAmount, maxAmount))}>−</button>
      <strong>{boundedAmount.toLocaleString('en-IN', { maximumFractionDigits: 2 })}</strong>
      <button disabled={disabled || boundedAmount >= maxAmount} aria-label="Increase bet by 100"
        onClick={() => onChange(clampAviatorBetAmount(boundedAmount + AVIATOR_BET_STEP, minAmount, maxAmount))}>+</button>
    </div>
    <div className="av-quick">{AVIATOR_QUICK_AMOUNTS.map(value => <button key={value}
      disabled={disabled || value < minAmount || value > maxAmount} onClick={() => onChange(value)}>{value}</button>)}</div>
    {insufficient && <div className="av-amount-error" role="status">Insufficient main wallet balance.</div>}
  </div>;
}
