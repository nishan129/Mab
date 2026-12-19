import React from 'react';

type Phase = 'waiting' | 'flying' | 'crashed';
type PanelBet = { panel: number; round_id: number; amount: number; payout?: number; status: string };
type Props = {
  panel: 1 | 2;
  phase: Phase;
  rid: number;
  wagering: boolean;
  canBet: boolean;
  bet?: PanelBet;
  amount: number;
  potential: string;
  potentialRef?: React.Ref<HTMLSpanElement>;
  onAction: (action: 'bet' | 'cancel' | 'cashout', panel: 1 | 2, amount: number) => void;
};

function canPlaceBet({ phase, wagering, canBet, bet }: Props) {
  return phase === 'waiting' && wagering && canBet && !bet;
}

function canCancel({ phase, wagering, bet, rid }: Props) {
  return phase === 'waiting' && wagering && bet?.round_id === rid && bet.status === 'active';
}

function canCashOut({ phase, bet, rid }: Props) {
  return phase === 'flying' && bet?.round_id === rid && bet.status === 'active';
}

/** Renders the current panel action with its existing Aviator design classes. */
export function AviatorPanelAction(props: Props) {
  const { panel, phase, wagering, bet, amount, potential, potentialRef, onAction } = props;
  const status = bet?.status;
  const action = canCashOut(props) ? 'cashout' : canCancel(props) ? 'cancel'
    : canPlaceBet(props) ? 'bet' : null;
  const kind = action ?? (bet ? 'done' : 'bet');
  const label = kind === 'cashout' ? 'Cash Out' : kind === 'cancel' ? 'Cancel'
    : kind === 'bet' && phase === 'flying' ? 'Betting closed'
    : kind === 'bet' && phase === 'crashed' ? 'Bet'
    : phase === 'waiting' && !wagering && (!bet || status === 'active') ? 'Takeoff'
    : kind === 'bet' ? 'Bet'
    : status === 'cancelled' ? 'Cancelled'
    : status === 'won' ? 'Cashed Out' : status === 'lost' ? 'Round Lost' : 'Round Ended';
  const onClick = () => {
    if (action) onAction(action, panel, amount);
  };
  return <div className="av-bet-wrap">
    <button className={`av-bet av-bet--${kind}`} disabled={!action} onClick={onClick}>
      <span>{label}</span>
      {/* The live payout is updated directly, so the stake needs its own text node. */}
      {kind === 'cashout'
        ? <span key="payout" ref={potentialRef} className="av-potential" data-stake={bet?.amount}>{potential}</span>
        : <span key="stake" className="av-potential">{potential}</span>}
    </button>
  </div>;
}
