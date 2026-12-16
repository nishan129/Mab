import React from 'react';

type Phase = 'waiting' | 'flying' | 'crashed';
type PanelBet = { panel: number; round_id: number; amount: number; payout?: number; status: string };
type Props = {
  panel: 1 | 2;
  phase: Phase;
  rid: number;
  wagering: boolean;
  canBet?: boolean;
  bet?: PanelBet;
  amount: number;
  potential: string;
  potentialRef?: React.Ref<HTMLSpanElement>;
  onAction: (action: 'bet' | 'cancel' | 'cashout', panel: 1 | 2, amount: number) => void;
};

/** Renders the current panel action with its existing Aviator design classes. */
export function AviatorPanelAction({ panel, phase, rid, wagering, canBet = true, bet, amount,
  potential, potentialRef, onAction }: Props) {
  const status = bet?.status;
  const cashable = phase === 'flying' && bet?.round_id === rid
    && status === 'active';
  const cancellable = phase === 'waiting' && bet?.round_id === rid
    && status === 'active';
  const kind = cashable ? 'cashout' : cancellable ? 'cancel' : bet ? 'done' : 'bet';
  const label = kind === 'cashout' ? 'Cash Out' : kind === 'cancel' ? 'Cancel'
    : kind === 'bet' && phase === 'flying' ? 'Betting closed, plane in flight'
    : kind === 'bet' && phase === 'crashed' ? 'Next betting window'
    : kind === 'bet' && phase === 'waiting' && !wagering ? 'Takeoff in progress'
    : kind === 'bet' ? 'Bet'
    : status === 'cancelled' ? 'Cancelled'
    : status === 'won' ? 'Cashed Out' : status === 'lost' ? 'Round Lost' : 'Round Ended';
  const onClick = () => {
    if (wagering && phase === 'waiting' && canBet && kind === 'bet') onAction('bet', panel, amount);
    else if (wagering && kind === 'cancel') onAction('cancel', panel, amount);
    else if (wagering && kind === 'cashout') onAction('cashout', panel, amount);
  };
  return <div className="av-bet-wrap">
    <button className={`av-bet av-bet--${kind}`} disabled={!wagering || kind === 'done'
      || (kind === 'bet' && (phase !== 'waiting' || !canBet))} onClick={onClick}>
      <span>{label}</span><span ref={potentialRef} className="av-potential"
        data-stake={kind === 'cashout' ? bet?.amount : undefined}>{potential}</span>
    </button>
  </div>;
}
