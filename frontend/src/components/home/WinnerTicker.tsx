import React, { useEffect, useState } from 'react';
import { Trophy } from 'lucide-react';
import { api } from '../../services/api';

interface LiveWin {
  id: string;
  username: string;
  gameName: string;
  amount: number;
  status: 'WON';
  settledAt: string;
}

const WIN_LIMIT = 20;

function newestFirst(wins: LiveWin[]): LiveWin[] {
  const unique = new Map<string, LiveWin>();
  wins.filter((win) => win?.status === 'WON' && Number(win.amount) > 0)
    .forEach((win) => unique.set(win.id, win));
  return [...unique.values()]
    .sort((a, b) => Date.parse(b.settledAt) - Date.parse(a.settledAt))
    .slice(0, WIN_LIMIT);
}

function recentTime(value: string, now: number): string {
  const parsed = Date.parse(value);
  if (!Number.isFinite(parsed)) return 'Recently';
  const elapsed = Math.max(0, now - parsed);
  const minutes = Math.floor(elapsed / 60_000);
  if (minutes < 1) return 'Just now';
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return new Date(value).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

export const WinnerTicker: React.FC = () => {
  const [wins, setWins] = useState<LiveWin[]>([]);
  const [now, setNow] = useState(Date.now());
  const [viewportWidth, setViewportWidth] = useState(0);

  useEffect(() => {
    let active = true;
    let receivedStreamSnapshot = false;
    const apply = (incoming: LiveWin[], fromStream = false) => {
      if (fromStream) receivedStreamSnapshot = true;
      if (active) setWins(newestFirst(Array.isArray(incoming) ? incoming : []));
    };

    void api.get<{ wins: LiveWin[] }>(`/api/live-wins?limit=${WIN_LIMIT}`)
      .then((response) => { if (!receivedStreamSnapshot) apply(response?.wins || []); })
      .catch(() => undefined);

    const stream = new EventSource(`/api/live-wins/stream?limit=${WIN_LIMIT}`);
    const onWins = (event: Event) => {
      try {
        const payload = JSON.parse((event as MessageEvent).data) as { wins?: LiveWin[] };
        apply(payload.wins || [], true);
      } catch {
        // Ignore malformed stream frames and wait for the next database snapshot.
      }
    };
    stream.addEventListener('live-wins', onWins);

    return () => {
      active = false;
      stream.removeEventListener('live-wins', onWins);
      stream.close();
    };
  }, []);

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 30_000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    const updateWidth = () => setViewportWidth(window.innerWidth);
    updateWidth();
    window.addEventListener('resize', updateWidth);
    return () => window.removeEventListener('resize', updateWidth);
  }, []);

  const copiesPerLoop = wins.length
    ? Math.max(1, Math.ceil((viewportWidth - 48) / (wins.length * 200)))
    : 1;
  const loopWins = Array.from({ length: copiesPerLoop }, (_, copy) =>
    wins.map((win) => ({ win, filler: copy > 0 })),
  ).flat();

  return (
    <section aria-label="Real-time live wins" className="w-full max-w-full overflow-hidden border-y border-[var(--casino-border)] bg-[var(--casino-surface)] py-1.5 shadow-inner">
      <div className="mx-auto flex h-8 min-w-0 max-w-7xl items-center gap-2 px-3 sm:gap-3 sm:px-4">
        <div className="flex h-6 shrink-0 items-center gap-1 rounded-full border border-amber-300/20 bg-amber-400/10 px-2 text-[9px] font-black tracking-wide text-amber-300 sm:text-[10px]">
          <Trophy className="h-3 w-3" />
          <span>LIVE WINS</span>
        </div>

        {wins.length === 0 ? (
          <p className="truncate text-[10px] leading-none text-slate-400" aria-live="polite">No recent settled wins.</p>
        ) : (
          <div className="min-w-0 flex-1 overflow-hidden" aria-live="polite" aria-relevant="additions text">
            <div className="live-wins-track flex w-max">
              {[0, 1].map((copy) => (
                <div key={copy} aria-hidden={copy === 1} className="flex w-max shrink-0 items-center gap-2 pr-2">
                  {loopWins.map(({ win, filler }, index) => (
                    <article key={`${copy}-${index}-${win.id}`} aria-hidden={copy === 0 && filler ? true : undefined} className="inline-flex h-7 min-w-[200px] shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg border border-[var(--casino-border)] bg-[var(--casino-raised)] px-2 text-[9px] sm:text-[10px]">
                      <span className="font-bold text-slate-200">{win.username}</span>
                      <span className="font-black uppercase text-emerald-300">Won</span>
                      <span className="max-w-[140px] truncate text-amber-200 sm:max-w-[200px]">{win.gameName}</span>
                      <span className="font-black tabular-nums text-amber-300">₹{Number(win.amount).toLocaleString('en-IN', { maximumFractionDigits: 2 })}</span>
                      <time className="text-slate-500" dateTime={win.settledAt}>{recentTime(win.settledAt, now)}</time>
                    </article>
                  ))}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
      <style>{`@keyframes live-wins-scroll { from { transform: translateX(0); } to { transform: translateX(-50%); } } .live-wins-track { animation: live-wins-scroll ${Math.max(18, wins.length * 3)}s linear infinite; }`}</style>
    </section>
  );
};
