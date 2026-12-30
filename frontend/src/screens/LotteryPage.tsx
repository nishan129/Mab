'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { X } from 'lucide-react';
import Link from 'next/link';
import { gameService } from '../services/gameService';
import { lotteryService, LotteryBetReceipt, LotteryMyBet } from '../services/lotteryService';
import { GameItem } from '../types';
import { useAuth } from '../context/AuthContext';
import { BetSheet, FiveDControls, K3Controls, RulesDialog, WinGoControls } from '../components/lottery/LotteryBetting';
import { FiveDResultSummary, GameTabs, RoundSection } from '../components/lottery/LotteryRound';
import { HistoryPanel } from '../components/lottery/LotteryHistory';
import { DataTab, Family, Pick, Selection, errMsg, gameSeconds, haptic, resultPayload } from '../components/lottery/lotteryTypes';
import { useCountdown, useLotteryRound } from '../components/lottery/useLotteryRound';
import { wsService } from '../services/websocketService';
import { secondsUntil } from '../services/serverClock';

const sealWindowSeconds = 5;

export const LotteryPage: React.FC = () => {
  const { isAuthenticated, refreshAccount, wallet } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();

  const [games, setGames] = useState<GameItem[]>([]);
  const [gamesLoading, setGamesLoading] = useState(true);
  const [listError, setListError] = useState(false);
  const [catalogAttempt, setCatalogAttempt] = useState(0);
  const requestedGame = searchParams.get('game') || '';
  const requestedFamily = /^(wingo|k3|5d)_/.exec(requestedGame)?.[1];
  const selectedGame = gamesLoading || listError ? '' :
    (games.find(game => game.gameId === requestedGame) ??
      games.find(game => requestedFamily && game.gameId.startsWith(requestedFamily + '_')) ??
      games[0])?.gameId ?? '';

  const { period, history, loading: roundLoading, error: roundError, reload } = useLotteryRound(selectedGame);
  const secondsLeft = useCountdown(period?.periodEnd, period?.issueNumber, period?.serverTimeOffset);
  const canBet = !!period && !roundError && period.status === 'OPEN' && secondsLeft > sealWindowSeconds;

  const [tab, setTab] = useState<DataTab>('RESULTS');
  const [showRules, setShowRules] = useState(false);
  const [myBets, setMyBets] = useState<LotteryMyBet[]>([]);
  const [trend, setTrend] = useState<unknown>(null);

  const [selection, setSelection] = useState<(Selection & { issue: string }) | null>(null);
  const [receipt, setReceipt] = useState<LotteryBetReceipt | null>(null);
  const [betError, setBetError] = useState<string | null>(null);
  const [tabError, setTabError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const loading = gamesLoading || roundLoading;
  const isK3 = selectedGame.startsWith('k3_');
  const isFiveD = selectedGame.startsWith('5d_');
  const family: Family = isK3 || (!selectedGame && requestedFamily === 'k3') ? 'K3' :
    isFiveD || (!selectedGame && requestedFamily === '5d') ? '5D' : 'WinGo';

  useEffect(() => {
    let active = true;
    gameService
      .getGameList({ category: 'LOTTERY' })
      .then(({ games: list }) => {
        if (!active) return;
        setGames(list.filter(game => /^(wingo|k3|5d)_/.test(game.gameId)));
      })
      .catch(() => active && setListError(true))
      .finally(() => active && setGamesLoading(false));
    return () => { active = false; };
  }, [catalogAttempt]);
  const retryCatalog = () => {
    setListError(false);
    setGamesLoading(true);
    setCatalogAttempt(attempt => attempt + 1);
  };

  /* keep URL in sync */
  useEffect(() => {
    if (selectedGame && requestedGame !== selectedGame) {
      window.history.replaceState(null, '', `?${new URLSearchParams({ game: selectedGame })}`);
    }
  }, [requestedGame, selectedGame]);

  /* tab data */
  const loadMyBets = useCallback(async () => {
    if (!isAuthenticated || !selectedGame) return;
    try { setMyBets(await lotteryService.myBets(selectedGame)); setTabError(null); }
    catch (e) { setTabError(errMsg(e, 'Could not load bets.')); }
  }, [isAuthenticated, selectedGame]);

  useEffect(() => {
    let active = true;
    if (tab === 'MINE') void loadMyBets();
    if (tab === 'TREND' && selectedGame) {
      lotteryService.trend(selectedGame)
        .then((t) => { if (active) { setTrend(t); setTabError(null); } })
        .catch((e) => active && setTabError(errMsg(e, 'Could not load trend.')));
    }
    return () => { active = false; };
  }, [tab, selectedGame, loadMyBets]);

  useEffect(() => {
    const unsubscribe = wsService.subscribe((message: { code?: string; type?: string; data?: { bet?: LotteryMyBet } }) => {
      const code = String(message?.code || message?.type || '').toUpperCase();
      const bet = message?.data?.bet;
      if (code !== 'LOTTERY_BET_SETTLED' || !bet || bet.gameType !== selectedGame) return;
      setMyBets((current) => [bet, ...current.filter((item) => item.betId !== bet.betId)]
        .sort((a, b) => b.placedAt.localeCompare(a.placedAt)));
      void loadMyBets();
    });
    const unsubscribeConnection = wsService.subscribeConnection((connected) => {
      if (connected && isAuthenticated) void loadMyBets();
    });
    if (wsService.isConnected() && isAuthenticated) void loadMyBets();
    return () => { unsubscribe(); unsubscribeConnection(); };
  }, [isAuthenticated, loadMyBets, selectedGame]);

  /* actions (stable identities so memoised children don't re-render) */
  const openBet = useCallback<Pick>((type, value) => {
    if (!canBet || !period) return;
    haptic(8);
    setSelection({ type, value, issue: period.issueNumber });
    setReceipt(null);
    setBetError(null);
  }, [canBet, period]);
  const closeBet = useCallback(() => setSelection(null), []);
  const openRules = useCallback(() => setShowRules(true), []);
  const closeRules = useCallback(() => setShowRules(false), []);
  const refresh = useCallback(() => { void reload(); }, [reload]);
  const selectGame = useCallback((id: string) => {
    window.history.replaceState(null, '', `?${new URLSearchParams({ game: id })}`);
    setSelection(null);
    setReceipt(null);
    setTabError(null);
    setTrend(null);
    setMyBets([]);
  }, []);

  const placeBet = async (amount: string, multiple: number) => {
    if (!period || !selectedGame || !selection || !canBet || selection.issue !== period.issueNumber ||
        secondsUntil(period.periodEnd ?? 0, Date.now(), -(period.serverTimeOffset ?? 0)) <= sealWindowSeconds) return;
    if (!isAuthenticated) {
      router.push('/login?' + new URLSearchParams({ from: '/lottery?game=' + encodeURIComponent(selectedGame) }));
      return;
    }

    setBusy(true);
    setBetError(null);
    try {
      const result = await lotteryService.placeBet({
        gameType: selectedGame,
        issueNumber: period.issueNumber,
        betType: selection.type,
        betSelect: selection.value.toLowerCase(),
        amount,
        multiple: String(multiple),
      });
      setReceipt(result);
      setSelection(null);
      void reload();
      void loadMyBets();
      void refreshAccount().catch(() => undefined);
    } catch (e) {
      setBetError(errMsg(e, 'The backend could not place this bet.'));
    } finally {
      setBusy(false);
    }
  };

  const familyGames = useMemo(() => {
    const prefix = isK3 ? 'k3_' : isFiveD ? '5d_' : 'wingo_';
    return games
      .filter((game) => game.gameId.startsWith(prefix))
      .sort((a, b) => gameSeconds(a.gameId) - gameSeconds(b.gameId));
  }, [games, isK3, isFiveD]);

  const latestResult = history[0];
  const latestPayload = useMemo(() => resultPayload(latestResult), [latestResult]);

  return (
    <div className="lt-page">
      <div className="lt-shell">
        <h1 className="text-xl font-bold">Lottery</h1>
        {gamesLoading ? <p className="lt-banner" role="status">Checking available lottery games…</p> :
          listError ? <div className="lt-banner error">
            <p role="alert">Couldn’t load lottery games. Betting is unavailable until the list loads.</p>
            <button type="button" className="lt-howto lt-pressable" onClick={retryCatalog}>Retry</button>
          </div> : !selectedGame ? <p className="lt-banner" role="status">No lottery games are available right now.</p> : null}
        {!selectedGame && !gamesLoading && <div className="flex flex-wrap gap-3">
          <Link className="lt-howto" href="/games">Back to Game Lobby</Link>
          {requestedFamily && <button type="button" className="lt-howto lt-pressable" onClick={openRules}>How to play {family}</button>}
        </div>}
        {selectedGame && <>
        <GameTabs family={family} games={familyGames} selectedId={selectedGame} loading={false} onSelect={selectGame} />

        {roundError ? <div className="lt-banner error">
          <p role="alert">Couldn’t verify the current round. Betting is paused.</p>
          <button type="button" className="lt-howto lt-pressable" onClick={refresh}>Retry round</button>
        </div> : !period && <p role="status" className="lt-banner">{roundLoading ? 'Loading the current round…' : 'Waiting for the next round.'}</p>}
        {(!period || roundError) && <button type="button" className="lt-howto lt-pressable" onClick={openRules}>How to play {family}</button>}

        {period && !roundError && <>
        {isFiveD && <FiveDResultSummary row={latestResult} digits={latestPayload.digits} />}
        <RoundSection period={period} loading={false} family={family} payload={latestPayload} onShowRules={openRules} />
        {!canBet && <p className="lt-banner" role="status">Betting is closed for this round.</p>}
        <fieldset key={family} className="lt-swap min-w-0 disabled:opacity-60" aria-label={family + ' bet selections'} disabled={!canBet}>
          {isK3 ? <K3Controls onPick={openBet} markets={period?.markets ?? []} selection={selection} /> : isFiveD ? <FiveDControls onPick={openBet} selection={selection} /> : <WinGoControls onPick={openBet} selection={selection} />}
        </fieldset>
        </>}

        {tabError && <p role="alert" className="lt-banner error">Couldn’t load this view. Try again in a moment.</p>}
        {receipt && (
          <p role="status" className="lt-banner ok">
            <span>Bet placed for {receipt.issueNumber}. Amount ₹{receipt.netAmount}; balance ₹{receipt.balance}.</span>
            <button type="button" onClick={() => setReceipt(null)} aria-label="Dismiss"><X size={14} /></button>
          </p>
        )}

        <HistoryPanel
          tab={tab}
          onTabChange={setTab}
          history={history}
          myBets={myBets}
          trend={trend}
          loading={loading}
          isAuthenticated={isAuthenticated}
          gameType={selectedGame}
          latestIssue={history[0]?.issueNumber}
          latestResult={history[0]}
          onRefresh={refresh}
        />
        </>}
      </div>

      {selection && (
        <BetSheet
          key={`${selection.type}-${selection.value}`}
          selection={selection}
          balance={wallet?.balance ?? 0}
          canSubmit={canBet && selection.issue === period?.issueNumber}
          error={betError}
          busy={busy}
          onClose={closeBet}
          onSubmit={(amount, multiple) => void placeBet(amount, multiple)}
        />
      )}

      {showRules && <RulesDialog family={family} onClose={closeRules} />}
    </div>
  );
};
