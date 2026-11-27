import React from 'react';
import { CricketMatch } from '../../types';
import { CricketBettingModal } from './CricketBettingModal';

interface CricketBetSlipModalProps {
  match: CricketMatch;
  marketType: 'TOSS_WINNER' | 'MATCH_WINNER';
  selectedTeamCode: string;
  odds: number;
  onClose: () => void;
  onBetPlaced?: () => void;
  onOpenHistory?: () => void;
}

export const CricketBetSlipModal: React.FC<CricketBetSlipModalProps> = ({
  match,
  marketType,
  selectedTeamCode,
  odds,
  onClose,
  onBetPlaced,
  onOpenHistory
}) => {
  return (
    <CricketBettingModal
      match={match}
      initialMarket={marketType}
      initialTeam={selectedTeamCode}
      initialOdds={odds}
      onClose={onClose}
      onBetPlaced={onBetPlaced}
      onOpenHistory={onOpenHistory}
    />
  );
};
