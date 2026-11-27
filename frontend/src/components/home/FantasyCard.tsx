import React, { useState } from 'react';
import confetti from 'canvas-confetti';
import { Trophy, Clock, Users, Zap, CheckCircle2, AlertCircle, Sparkles } from 'lucide-react';
import { FantasyMatchCard } from '../../types';
import { fantasyService } from '../../services/fantasyService';
import { useAuth } from '../../context/AuthContext';

interface FantasyCardProps {
  card: FantasyMatchCard;
  onJoinSuccess?: () => void;
}

const SAMPLE_CRICKET_PLAYERS = [
  { id: 'p1', name: 'Rohit Sharma', role: 'BAT', team: 'IND', credits: 9.5 },
  { id: 'p2', name: 'Virat Kohli', role: 'BAT', team: 'IND', credits: 10.0 },
  { id: 'p3', name: 'Suryakumar Yadav', role: 'BAT', team: 'IND', credits: 9.0 },
  { id: 'p4', name: 'Hardik Pandya', role: 'ALL', team: 'IND', credits: 9.5 },
  { id: 'p5', name: 'Rishabh Pant', role: 'WK', team: 'IND', credits: 8.5 },
  { id: 'p6', name: 'Jasprit Bumrah', role: 'BOWL', team: 'IND', credits: 9.5 },
  { id: 'p7', name: 'Travis Head', role: 'BAT', team: 'AUS', credits: 9.5 },
  { id: 'p8', name: 'Mitchell Marsh', role: 'ALL', team: 'AUS', credits: 9.0 },
  { id: 'p9', name: 'Glenn Maxwell', role: 'ALL', team: 'AUS', credits: 9.0 },
  { id: 'p10', name: 'Pat Cummins', role: 'BOWL', team: 'AUS', credits: 9.0 },
  { id: 'p11', name: 'Mitchell Starc', role: 'BOWL', team: 'AUS', credits: 9.0 },
];

export const FantasyCard: React.FC<FantasyCardProps> = ({ card, onJoinSuccess }) => {
  const { isAuthenticated, wallet, refreshAccount } = useAuth();
  const [showJoinModal, setShowJoinModal] = useState(false);
  const [showSpinModal, setShowSpinModal] = useState(false);
  const [spinResult, setSpinResult] = useState<string | null>(null);
  const [isSpinning, setIsSpinning] = useState(false);

  // Team building state
  const [teamName, setTeamName] = useState('My Champions XI');
  const [selectedPlayers, setSelectedPlayers] = useState<string[]>(SAMPLE_CRICKET_PLAYERS.map(p => p.id));
  const [captain, setCaptain] = useState<string>('p2'); // Virat Kohli
  const [viceCaptain, setViceCaptain] = useState<string>('p6'); // Jasprit Bumrah
  const [isJoining, setIsJoining] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const fillPercent = Math.min(100, Math.round((card.mega.filledSpots / card.mega.maxSpots) * 100));

  const handleSpinFreePass = async () => {
    if (!isAuthenticated) {
      alert('Please log in to spin the Free Pass wheel.');
      return;
    }
    setIsSpinning(true);
    setSpinResult(null);
    try {
      const res = await fantasyService.spinFreePass();
      setSpinResult(res.message);
      confetti({ particleCount: 80, spread: 70, origin: { y: 0.6 } });
      await refreshAccount();
    } catch (e: any) {
      alert(e.message || 'Spin failed');
    } finally {
      setIsSpinning(false);
    }
  };

  const handleJoinContest = async () => {
    if (!isAuthenticated) {
      alert('Please log in to enter the fantasy contest.');
      return;
    }
    const fee = parseFloat(card.mega.entryFee.amount);
    if ((wallet?.balance ?? 0) < fee) {
      setErrorMsg(`Insufficient funds. Entry fee is ₹${fee}. Please deposit funds first.`);
      return;
    }

    if (selectedPlayers.length !== 11) {
      setErrorMsg('Please select exactly 11 players for your squad.');
      return;
    }
    if (!captain || !viceCaptain || captain === viceCaptain) {
      setErrorMsg('Please select distinct Captain and Vice-Captain.');
      return;
    }

    setIsJoining(true);
    setErrorMsg(null);
    try {
      await fantasyService.joinContest({
        matchId: card.match.matchId,
        megaPoolId: card.mega.megaPoolId,
        teamName,
        playerIds: selectedPlayers,
        captainId: captain,
        viceCaptainId: viceCaptain
      });

      setSuccessMsg('Successfully entered the contest! Good luck!');
      confetti({ particleCount: 100, spread: 80, origin: { y: 0.5 } });
      await refreshAccount();
      setTimeout(() => {
        setShowJoinModal(false);
        setSuccessMsg(null);
        if (onJoinSuccess) onJoinSuccess();
      }, 1800);
    } catch (e: any) {
      setErrorMsg(e.message || 'Failed to join contest');
    } finally {
      setIsJoining(false);
    }
  };

  return (
    <div className="min-w-0 bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-3xl p-4 sm:p-5 shadow-xl hover:border-[var(--casino-border)] transition-all">
      {/* Header / Competition */}
      <div className="flex flex-wrap items-center justify-between gap-2 pb-4 border-b border-[var(--casino-border)] text-xs">
        <span className="min-w-0 max-w-full truncate font-extrabold text-amber-400 bg-amber-500/10 px-3 py-1 rounded-full border border-amber-500/20">
          {card.match.competitionName}
        </span>
        <div className="flex items-center gap-1.5 text-gray-400 font-semibold">
          <Clock className="w-3.5 h-3.5 text-amber-400" />
          <span>Starting Soon</span>
        </div>
      </div>

      {/* Match Teams VS */}
      <div className="py-4 flex items-center justify-between gap-1">
        <div className="flex items-center gap-2 min-w-0">
          <div className="w-12 h-12 rounded-2xl bg-gradient-to-tr from-amber-600 to-amber-800 flex items-center justify-center font-black text-white text-sm shadow-md">
            {card.match.home.shortName}
          </div>
          <div className="min-w-0">
            <h4 className="font-black text-white text-base">{card.match.home.shortName}</h4>
            <p className="text-[11px] text-gray-400">Team Home</p>
          </div>
        </div>

        <div className="flex flex-col items-center">
          <span className="text-xs font-black text-rose-500 bg-rose-500/10 px-2 py-0.5 rounded-full border border-rose-500/20">
            VS
          </span>
          <span className="text-[10px] text-gray-500 mt-1">T20 Derby</span>
        </div>

        <div className="flex items-center gap-2 flex-row-reverse text-right min-w-0">
          <div className="w-12 h-12 rounded-2xl bg-gradient-to-tr from-amber-600 to-yellow-700 flex items-center justify-center font-black text-white text-sm shadow-md">
            {card.match.away.shortName}
          </div>
          <div className="min-w-0">
            <h4 className="font-black text-white text-base">{card.match.away.shortName}</h4>
            <p className="text-[11px] text-gray-400">Team Away</p>
          </div>
        </div>
      </div>

      {/* Prize Pool Highlights */}
      <div className="p-3.5 rounded-2xl bg-[var(--casino-raised)] border border-[var(--casino-border)] my-2">
        <div className="flex items-center justify-between mb-2">
          <div>
            <span className="text-[10px] uppercase font-bold text-gray-400">Total Prize Pool</span>
            <p className="text-xl font-black text-amber-400 flex items-center gap-1">
              <Trophy className="w-5 h-5 text-amber-400" />
              ₹{parseFloat(card.mega.currentPrizePool.amount).toLocaleString('en-IN')}
            </p>
          </div>

          <div className="text-right">
            <span className="text-[10px] uppercase font-bold text-gray-400">1st Place Prize</span>
            <p className="text-lg font-black text-emerald-400">
              ₹{parseFloat(card.mega.firstPlacePrize.amount).toLocaleString('en-IN')}
            </p>
          </div>
        </div>

        {/* Progress bar */}
        <div className="space-y-1">
          <div className="w-full bg-[var(--casino-surface)] rounded-full h-2 overflow-hidden border border-[var(--casino-border)]">
            <div
              className="bg-gradient-to-r from-amber-500 to-amber-400 h-full rounded-full transition-all duration-500"
              style={{ width: `${fillPercent}%` }}
            />
          </div>
          <div className="flex items-center justify-between text-[10px] font-semibold text-gray-400">
            <span className="flex items-center gap-1">
              <Users className="w-3 h-3 text-gray-400" />
              {card.mega.filledSpots.toLocaleString('en-IN')} spots filled
            </span>
            <span>{card.mega.maxSpots.toLocaleString('en-IN')} total</span>
          </div>
        </div>
      </div>

      {/* Action Footer */}
      <div className="flex items-center gap-2 pt-2">
        {card.viewer.freePassAvailable && (
          <button
            onClick={() => setShowSpinModal(true)}
            className="flex items-center gap-1.5 px-3 py-2.5 rounded-2xl bg-amber-500/10 hover:bg-amber-500/20 text-amber-400 border border-amber-500/30 text-xs font-black transition-colors"
          >
            <Sparkles className="w-4 h-4 text-amber-400" />
            <span>Spin Free Pass</span>
          </button>
        )}

        <button
          onClick={() => setShowJoinModal(true)}
          className="flex-1 flex items-center justify-center gap-2 py-2.5 px-4 rounded-2xl bg-gradient-to-r from-amber-500 to-amber-500 hover:from-amber-400 hover:to-amber-400 text-black font-extrabold text-sm shadow-lg shadow-amber-500/20 active:scale-95 transition-all"
        >
          <Zap className="w-4 h-4 fill-black" />
          <span>Join For ₹{card.mega.entryFee.amount}</span>
        </button>
      </div>

      {/* Free Pass Spin Modal */}
      {showSpinModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm p-4">
          <div className="bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-3xl max-w-sm w-full p-6 text-center space-y-4 shadow-2xl animate-in zoom-in-95">
            <div className="w-14 h-14 rounded-full bg-amber-500/20 text-amber-400 mx-auto flex items-center justify-center">
              <Sparkles className="w-7 h-7" />
            </div>

            <h3 className="text-lg font-black text-white">Daily Free Pass Wheel</h3>
            <p className="text-xs text-gray-300">
              Spin to win free entry tickets or instant bonus cash into your wallet!
            </p>

            {spinResult ? (
              <div className="p-3 bg-emerald-500/10 border border-emerald-500/30 rounded-2xl text-emerald-300 text-sm font-bold flex items-center justify-center gap-2">
                <CheckCircle2 className="w-5 h-5 text-emerald-400" />
                <span>{spinResult}</span>
              </div>
            ) : (
              <button
                onClick={handleSpinFreePass}
                disabled={isSpinning}
                className="w-full py-3 rounded-2xl bg-gradient-to-r from-amber-400 to-amber-500 text-black font-black text-sm hover:from-amber-300 active:scale-95 transition-all shadow-xl shadow-amber-500/20"
              >
                {isSpinning ? 'Spinning...' : 'SPIN NOW 🎰'}
              </button>
            )}

            <button
              onClick={() => {
                setShowSpinModal(false);
                setSpinResult(null);
              }}
              className="w-full text-xs font-bold text-gray-400 hover:text-white pt-2"
            >
              Close
            </button>
          </div>
        </div>
      )}

      {/* Join Contest Squad Builder Modal */}
      {showJoinModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm p-4">
          <div className="bg-[var(--casino-raised)] border border-[var(--casino-border)] rounded-3xl max-w-lg w-full max-h-[90vh] overflow-y-auto p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between pb-3 border-b border-[var(--casino-border)]">
              <div>
                <h3 className="text-lg font-black text-white">Select Your Fantasy Squad (11)</h3>
                <p className="text-xs text-gray-400">IND vs AUS • Entry: ₹{card.mega.entryFee.amount}</p>
              </div>
              <button
                onClick={() => setShowJoinModal(false)}
                className="text-gray-400 hover:text-white text-lg font-bold"
              >
                ✕
              </button>
            </div>

            {errorMsg && (
              <div className="p-3 bg-rose-500/10 border border-rose-500/30 rounded-xl text-rose-300 text-xs font-semibold flex items-center gap-2">
                <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
                <span>{errorMsg}</span>
              </div>
            )}

            {successMsg && (
              <div className="p-3 bg-emerald-500/10 border border-emerald-500/30 rounded-xl text-emerald-300 text-xs font-semibold flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-400" />
                <span>{successMsg}</span>
              </div>
            )}

            <div>
              <label className="text-xs font-bold text-gray-300 block mb-1">Squad Name</label>
              <input
                type="text"
                value={teamName}
                onChange={(e) => setTeamName(e.target.value)}
                className="w-full bg-[var(--casino-surface)] border border-[var(--casino-border)] rounded-xl px-3 py-2 text-sm text-white font-semibold focus:outline-none focus:border-amber-500"
              />
            </div>

            {/* Players list with Captain / Vice Captain selectors */}
            <div className="space-y-2">
              <span className="text-xs font-bold text-gray-300 block">Select Captain (2x) & Vice-Captain (1.5x)</span>
              <div className="space-y-1.5 max-h-56 overflow-y-auto pr-1">
                {SAMPLE_CRICKET_PLAYERS.map((player) => (
                  <div
                    key={player.id}
                    className="flex items-center justify-between bg-[var(--casino-surface)] p-2.5 rounded-xl border border-[var(--casino-border)] text-xs"
                  >
                    <div>
                      <span className="font-bold text-white mr-2">{player.name}</span>
                      <span className="text-[10px] text-gray-400">({player.team} • {player.role})</span>
                    </div>

                    <div className="flex items-center gap-2">
                      <button
                        onClick={() => setCaptain(player.id)}
                        className={`px-2 py-0.5 rounded text-[10px] font-black ${
                          captain === player.id
                            ? 'bg-amber-500 text-black'
                            : 'bg-[var(--casino-raised)] text-gray-400 hover:text-white'
                        }`}
                      >
                        C (2x)
                      </button>

                      <button
                        onClick={() => setViceCaptain(player.id)}
                        className={`px-2 py-0.5 rounded text-[10px] font-black ${
                          viceCaptain === player.id
                            ? 'bg-amber-500 text-white'
                            : 'bg-[var(--casino-raised)] text-gray-400 hover:text-white'
                        }`}
                      >
                        VC (1.5x)
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* Entry Summary */}
            <div className="bg-[var(--casino-surface)] p-3 rounded-2xl border border-[var(--casino-border)] flex items-center justify-between text-xs font-bold">
              <span className="text-gray-400">Wallet Balance: ₹{wallet?.balance?.toFixed(2) ?? '0.00'}</span>
              <span className="text-emerald-400">Fee: ₹{card.mega.entryFee.amount}</span>
            </div>

            <button
              onClick={handleJoinContest}
              disabled={isJoining}
              className="w-full py-3 rounded-2xl bg-gradient-to-r from-amber-500 to-amber-500 hover:from-amber-400 text-black font-black text-sm shadow-xl active:scale-95 transition-all"
            >
              {isJoining ? 'Joining Contest...' : `Pay ₹${card.mega.entryFee.amount} & Confirm Entry`}
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
