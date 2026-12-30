'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { HomeLobby } from '../components/home/HomeLobby';
import { HomeScoreboard, pickScoreboardFixture } from '../components/home/HomeScoreboard';
import { useLobby } from '../components/games/useLobby';
import { CricketBettingModal } from '../components/cricket/CricketBettingModal';
import { gameService } from '../services/gameService';
import { cricketService, type CricketFixture } from '../services/cricketService';
import type { CricketMatch } from '../types';
import { wsService } from '../services/websocketService';

export const HomePage: React.FC = () => {
  const catalog = useLobby();
  const [hotIds, setHotIds] = useState(new Set<string>());
  const [cricketMatches, setCricketMatches] = useState<CricketFixture[]>([]);
  const [cricketLoading, setCricketLoading] = useState(true);
  const [cricketDelayed, setCricketDelayed] = useState(false);
  const [activeMatchBetting, setActiveMatchBetting] = useState<CricketMatch | null>(null);

  useEffect(() => {
    let disposed = false;
    void gameService.getHomeGroupConfig().then(groups => {
      if (disposed || !Array.isArray(groups)) return;
      const hot = groups.find(group => group.groupId === 'hot');
      setHotIds(new Set(hot?.games.map(game => game.gameId)));
    }).catch(() => undefined);
    return () => { disposed = true; };
  }, []);

  useEffect(() => {
    let disposed = false;
    let fetching = false;
    let refreshTimer: number | undefined;

    async function loadCricket() {
      if (fetching || disposed || document.visibilityState === 'hidden') return;
      fetching = true;
      try {
        const result = await cricketService.getMatches('ALL');
        if (disposed) return;
        if (result.matches.length || !result.stale) setCricketMatches(result.matches);
        setCricketDelayed(Boolean(result.stale));
      } catch {
        if (!disposed) setCricketDelayed(true);
      } finally {
        fetching = false;
        if (!disposed) setCricketLoading(false);
      }
    }

    void loadCricket();
    const unsubscribe = wsService.subscribe(message => {
      if (message?.code !== 'CRICKET_FIXTURES_UPDATED' && message?.code !== 'CRICKET_MATCH_UPDATED') return;
      if (refreshTimer !== undefined) return;
      refreshTimer = window.setTimeout(() => {
        refreshTimer = undefined;
        void loadCricket();
      }, 500);
    });
    const poll = window.setInterval(loadCricket, 60_000);
    document.addEventListener('visibilitychange', loadCricket);
    return () => {
      disposed = true;
      unsubscribe();
      window.clearTimeout(refreshTimer);
      window.clearInterval(poll);
      document.removeEventListener('visibilitychange', loadCricket);
    };
  }, []);

  return (
    <div className="cx-home cx-cricket-theme">
      <div className="relative mx-auto min-w-0 max-w-7xl space-y-7 px-3 pt-3 sm:space-y-10 sm:px-6 sm:pt-5 lg:px-8">
        <HomeScoreboard
          match={pickScoreboardFixture(cricketMatches)}
          loading={cricketLoading}
          delayed={cricketDelayed}
          onOpenMatch={setActiveMatchBetting}
        />
        <HomeLobby {...catalog} games={catalog.games.map(game => hotIds.has(game.gameId) ? { ...game, isHot: true } : game)}>
          <section className="home-vip-summary home-vip-illustrated rounded-xl p-4 sm:p-6">
            <img src="/images/showcase/vip-lounge.webp" alt="" width={1200} height={800} loading="lazy" decoding="async" />
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="space-y-2">
                <h2 className="text-xl font-bold text-white">VIP Club</h2>
                <p className="text-sm text-[var(--cx-soft)]">Cashback, tier rewards and withdrawal benefits.</p>
              </div>
              <Link href="/vip" className="cx-btn shrink-0">View VIP Club</Link>
            </div>
          </section>
        </HomeLobby>
      </div>

      {activeMatchBetting && (
        <CricketBettingModal
          match={cricketMatches.find((m): m is CricketMatch => m.id === activeMatchBetting.id && !!m.markets) ?? activeMatchBetting}
          onClose={() => setActiveMatchBetting(null)}
          onOpenHistory={() => setActiveMatchBetting(null)}
        />
      )}
    </div>
  );
};
