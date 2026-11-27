import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, ChevronRight, Crown, Flame, Sparkles, Trophy } from 'lucide-react';
import { WinnerTicker } from '../components/home/WinnerTicker';
import { HeroBanner } from '../components/home/HeroBanner';
import { FantasyCard } from '../components/home/FantasyCard';
import { LotteryShowcase } from '../components/home/LotteryShowcase';
import { GameGrid } from '../components/games/GameGrid';
import { CricketMatchCard } from '../components/cricket/CricketMatchCard';
import { CricketBettingModal } from '../components/cricket/CricketBettingModal';
import { gameService, HomeGroupConfig } from '../services/gameService';
import { fantasyService } from '../services/fantasyService';
import { cricketService } from '../services/cricketService';
import { FantasyMatchCard, GameItem, CricketMatch } from '../types';
import { wsService } from '../services/websocketService';

type Market = 'TOSS_WINNER' | 'MATCH_WINNER';

/** Consistent section header: icon chip + title, optional subtitle, link on the right. */
const SectionHeader: React.FC<{
  icon: React.ReactNode;
  title: string;
  subtitle?: string;
  to?: string;
  linkLabel?: string;
  badge?: React.ReactNode;
}> = ({ icon, title, subtitle, to, linkLabel = 'View all', badge }) => (
  <div className="flex items-center justify-between gap-3 px-0.5">
    <div className="min-w-0">
      <h2 className="flex items-center gap-2 text-lg font-black text-white sm:text-2xl">
        <span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-gradient-to-br from-[#ffe497] to-[#e0912f] text-[#3d2a08] sm:h-8 sm:w-8">{icon}</span>
        <span className="truncate">{title}</span>
        {badge}
      </h2>
      {subtitle && <p className="mt-1 truncate text-[11px] text-stone-400 sm:text-xs">{subtitle}</p>}
    </div>
    {to && (
      <Link to={to} className="flex shrink-0 items-center gap-0.5 rounded-xl border border-[var(--casino-border)] bg-white/[.05] px-3 py-2 text-xs font-black text-[#f6c25b] transition hover:bg-white/10 active:scale-95">
        {linkLabel} <ChevronRight size={14} />
      </Link>
    )}
  </div>
);

export const HomePage: React.FC = () => {
  const [groupedConfig, setGroupedConfig] = useState<HomeGroupConfig[]>([]);
  const [fantasyCards, setFantasyCards] = useState<FantasyMatchCard[]>([]);
  const [cricketMatches, setCricketMatches] = useState<CricketMatch[]>([]);
  const [allGames, setAllGames] = useState<GameItem[]>([]);

  const [activeMatchBetting, setActiveMatchBetting] = useState<{
    match: CricketMatch;
    initialMarket?: Market;
    initialTeam?: string;
    initialOdds?: number | null;
  } | null>(null);

  const loadData = async () => {
    try {
      const [groups, lobby, gamesRes, cricRes] = await Promise.allSettled([
        gameService.getHomeGroupConfig(),
        fantasyService.getPublicLobby(),
        gameService.getGameList(),
        cricketService.getMatches(),
      ]);
      if (groups.status === 'fulfilled' && groups.value) setGroupedConfig(groups.value);
      if (lobby.status === 'fulfilled' && lobby.value) setFantasyCards(lobby.value);
      if (gamesRes.status === 'fulfilled' && gamesRes.value?.games) setAllGames(gamesRes.value.games);
      if (cricRes.status === 'fulfilled' && cricRes.value?.matches) setCricketMatches(cricRes.value.matches);
    } catch (e) {
      console.error('Home data load error:', e);
    }
  };

  useEffect(() => { void loadData(); }, []);

  useEffect(() => wsService.subscribe((message: any) => {
    if (message?.code !== 'CRICKET_MATCH_UPDATED' || !message?.data?.match) return;
    const updated = message.data.match as CricketMatch;
    setCricketMatches((current) => {
      const index = current.findIndex((item) => item.id === updated.id);
      if (index < 0) return [updated, ...current];
      return current.map((item) => (item.id === updated.id ? updated : item));
    });
  }), []);

  useEffect(() => wsService.subscribeConnection((connected) => {
    if (!connected) return;
    void cricketService.getMatches().then((res) => setCricketMatches(res.matches || [])).catch(() => undefined);
  }), []);

  useEffect(() => {
    if (wsService.isConnected()) return;
    const fallback = window.setInterval(() => {
      if (!wsService.isConnected()) {
        void cricketService.getMatches().then((res) => setCricketMatches(res.matches || [])).catch(() => undefined);
      }
    }, 30_000);
    return () => window.clearInterval(fallback);
  }, []);

  const handleOpenMatchBetting = (match: CricketMatch, initialMarket?: Market, initialTeam?: string, initialOdds?: number | null) => {
    setActiveMatchBetting({ match, initialMarket, initialTeam, initialOdds });
  };

  const featuredCricketGames = cricketMatches.slice(0, 2);

  return (
    <div className="relative min-h-screen overflow-x-hidden bg-[var(--casino-bg)] pb-28 text-stone-100">
      <div aria-hidden className="pointer-events-none absolute inset-x-0 top-0 h-80 bg-[radial-gradient(ellipse_at_top,rgba(245,196,81,.13),transparent_65%)]" />

      <WinnerTicker />

      <div className="relative mx-auto min-w-0 max-w-7xl space-y-7 px-3 pt-3 sm:space-y-10 sm:px-6 sm:pt-5 lg:px-8">
        <HeroBanner />

        {/* Lottery / fast rounds */}
        <LotteryShowcase />

        {/* Cricket Arena */}
        <section aria-label="Cricket Arena" className="space-y-4">
          <SectionHeader
            icon={<span className="text-[11px] font-black">CX</span>}
            title="Cricket Arena"
            subtitle="Toss winner and match winner for today and tomorrow."
            to="/cricket"
            linkLabel="All matches"
            badge={
              <span className="flex shrink-0 items-center gap-1 rounded-full border border-rose-500/30 bg-rose-500/15 px-2 py-0.5 text-[9px] font-extrabold text-rose-300 sm:text-[10px]">
                <span className="h-1.5 w-1.5 animate-ping rounded-full bg-rose-400" />LIVE
              </span>
            }
          />

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 sm:gap-6">
            {featuredCricketGames.map((match) => (
              <CricketMatchCard key={match.id} match={match} onOpenMatch={handleOpenMatchBetting} />
            ))}
          </div>

          <Link
            to="/cricket"
            className="group flex items-center justify-between gap-3 rounded-2xl border border-[var(--casino-border)] bg-gradient-to-r from-[#2a261e] via-[#221f19] to-[#2a261e] p-3.5 transition hover:border-[#f6c25b]/50 sm:p-4"
          >
            <div className="flex min-w-0 items-center gap-3">
              <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-black/30 text-xl">🏏</span>
              <div className="min-w-0">
                <p className="truncate text-sm font-black text-white">Full cricket schedule</p>
                <p className="truncate text-[11px] text-stone-400">T20, IPL and international fixtures</p>
              </div>
            </div>
            <span className="flex shrink-0 items-center gap-1 text-xs font-black text-[#f6c25b] transition-transform group-hover:translate-x-1">
              Open <ArrowRight size={14} />
            </span>
          </Link>
        </section>

        {/* Casino & slots */}
        {groupedConfig.length > 0 ? (
          groupedConfig.map((grp) => (
            <section key={grp.groupId} className="space-y-4">
              <SectionHeader
                icon={
                  grp.groupId === 'hot' ? <Flame size={16} className="fill-current" /> :
                  grp.groupId === 'crash' ? <Sparkles size={16} /> :
                  <Crown size={16} />
                }
                title={grp.title}
                to="/games"
              />
              <GameGrid games={grp.games} showFilters={false} title="" />
            </section>
          ))
        ) : (
          <GameGrid games={allGames} title="All games" showFilters />
        )}

        {/* Fantasy */}
        {fantasyCards.length > 0 && (
          <section className="space-y-4">
            <SectionHeader
              icon={<Trophy size={16} />}
              title="Mega Cricket League XI"
              subtitle="Join fantasy contests and win real cash prizes."
              badge={<span className="hidden shrink-0 rounded-full border border-[#f6c25b]/30 bg-[#f6c25b]/10 px-2.5 py-0.5 text-[10px] font-black text-[#f6c25b] sm:inline">₹2,50,000 pool</span>}
            />
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2 sm:gap-4">
              {fantasyCards.map((card) => (
                <FantasyCard key={card.mega.megaPoolId} card={card} onJoinSuccess={loadData} />
              ))}
            </div>
          </section>
        )}

        {/* VIP */}
        <section className="relative overflow-hidden rounded-3xl border border-[#f6c25b]/25 bg-gradient-to-br from-[#3a2f17] via-[#241f14] to-[#171613] p-5 shadow-2xl sm:p-8">
          <div aria-hidden className="pointer-events-none absolute -right-10 -top-10 h-48 w-48 rounded-full bg-[#f6c25b]/20 blur-3xl" />
          <div className="relative flex flex-col items-center justify-between gap-5 text-center sm:flex-row sm:text-left">
            <div className="space-y-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-[#f6c25b]/15 px-3 py-1 text-xs font-black text-[#f6c25b]"><Crown size={13} />CricX VIP</span>
              <h3 className="text-xl font-black text-white sm:text-3xl">Daily cashback on every bet</h3>
              <p className="max-w-xl text-xs text-stone-300 sm:text-sm">Climb 10 VIP tiers for zero-fee withdrawals, a weekly cricket salary and a personal account manager.</p>
            </div>
            <Link to="/vip" className="w-full whitespace-nowrap rounded-2xl bg-gradient-to-b from-[#ffe497] to-[#d9a23b] px-7 py-3.5 text-center text-sm font-black text-[#3d2a08] shadow-[0_10px_28px_rgba(245,196,81,.3)] transition active:scale-95 sm:w-auto">
              Join VIP club
            </Link>
          </div>
        </section>
      </div>

      {activeMatchBetting && (
        <CricketBettingModal
          match={cricketMatches.find((m) => m.id === activeMatchBetting.match.id) || activeMatchBetting.match}
          initialMarket={activeMatchBetting.initialMarket}
          initialTeam={activeMatchBetting.initialTeam}
          initialOdds={activeMatchBetting.initialOdds}
          onClose={() => setActiveMatchBetting(null)}
          onBetPlaced={() => { void loadData(); }}
          onOpenHistory={() => setActiveMatchBetting(null)}
        />
      )}
    </div>
  );
};