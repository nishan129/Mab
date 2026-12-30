import React, { useEffect, useState } from 'react';
import { RefreshCw, X } from 'lucide-react';
import { CricketMatch } from '../../types';
import { cricketService } from '../../services/cricketService';
import { Modal } from '../layout/Modal';

interface CricketFantasyModalProps {
  match: CricketMatch;
  onClose: () => void;
}

function squadPlayers(value: any, team = '', found: any[] = []): any[] {
  if (Array.isArray(value)) {
    for (const item of value) squadPlayers(item, team, found);
  } else if (value && typeof value === 'object') {
    const currentTeam = String(value.teamName || value.team || (value.name && !value.id ? value.name : team));
    if (value.id && value.name) found.push({ ...value, team: currentTeam });
    for (const [key, item] of Object.entries(value)) {
      if (['players', 'squad', 'teamInfo'].includes(key) || Array.isArray(item)) squadPlayers(item, currentTeam, found);
    }
  }
  return found.filter((player, index) => found.findIndex((candidate) => candidate.id === player.id) === index);
}

export const CricketFantasyModal: React.FC<CricketFantasyModalProps> = ({ match, onClose }) => {
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const result = await cricketService.getFantasyData(match.id);
        if (active) { setData(result); setError(''); }
      } catch (e: any) {
        if (active) setError(e?.message || 'Could not load verified fantasy data.');
      } finally {
        if (active) setLoading(false);
      }
    };
    void load();
    // The API returns the database-cached snapshot; provider calls are throttled server-side.
    const timer = window.setInterval(() => { void load(); }, 60_000);
    return () => { active = false; window.clearInterval(timer); };
  }, [match.id]);

  const totals = Array.isArray(data?.points?.totals) ? data.points.totals : [];
  const innings = Array.isArray(data?.scorecard?.scorecard)
    ? data.scorecard.scorecard
    : Array.isArray(data?.scorecard?.innings) ? data.scorecard.innings : [];
  const players = squadPlayers(data?.squad);

  return (
    <Modal labelledBy="cricket-fantasy-title" onDismiss={onClose}>
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/80 p-3 backdrop-blur-sm" onClick={onClose}>
      <section className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-3xl border border-[var(--casino-border)] bg-[var(--casino-raised)] p-4 text-white shadow-2xl sm:p-6" onClick={(event) => event.stopPropagation()}>
        <header className="mb-4 flex items-start justify-between gap-3 border-b border-[var(--casino-border)] pb-4">
          <div>
            <div className="text-[10px] font-black uppercase tracking-widest text-emerald-300">Verified CricketData Fantasy Feed</div>
            <h2 id="cricket-fantasy-title" className="mt-1 text-lg font-black">{match.home.name} vs {match.away.name}</h2>
            <p className="mt-1 text-xs text-slate-400">{match.tournament} · {match.statusText}</p>
          </div>
          <button aria-label="Close fantasy data" onClick={onClose} className="rounded-xl p-2 text-slate-400 hover:bg-white/10 hover:text-white"><X className="h-5 w-5" /></button>
        </header>

        {loading && !data && <div className="flex items-center gap-2 py-10 text-sm text-slate-300"><RefreshCw className="h-4 w-4 animate-spin" /> Loading provider data…</div>}
        {error && <div className="mb-4 rounded-xl border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200">{error}</div>}
        {data?.errors && Object.entries(data.errors).map(([key, value]) => <div key={key} className="mb-3 rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-100">{key}: {String(value)}</div>)}

        <div className="mb-5 flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[var(--casino-raised)] px-3 py-2 text-[11px] text-slate-300">
          <span>Source data refreshed: {data?.syncedAt ? new Date(data.syncedAt).toLocaleString() : 'not available yet'}</span>
          <span>Next provider refresh: {data?.nextRefreshAt ? new Date(data.nextRefreshAt).toLocaleString() : 'pending'}</span>
        </div>

        <div className="grid gap-5 sm:grid-cols-2">
          <div>
            <h3 className="mb-2 text-sm font-extrabold">Live fantasy points</h3>
            {totals.length ? <div className="max-h-72 space-y-1 overflow-y-auto">
              {totals.map((player: any, index: number) => <div key={player.id || `${player.name}-${index}`} className="flex items-center justify-between rounded-lg bg-[var(--casino-raised)] px-3 py-2 text-xs">
                <span className="font-semibold">{player.name || 'Player'}</span><span className="font-black text-emerald-300">{Number(player.points ?? 0)} pts</span>
              </div>)}
            </div> : <p className="rounded-xl bg-[var(--casino-raised)] p-3 text-xs text-slate-400">Provider has not published fantasy points for this match yet.</p>}
          </div>

          <div>
            <h3 className="mb-2 text-sm font-extrabold">Innings scorecards</h3>
            {innings.length ? <div className="space-y-2">
              {innings.map((inning: any, index: number) => {
                const totalsRow = inning?.totals || {};
                const batting = Array.isArray(inning?.batting) ? inning.batting : [];
                const bowling = Array.isArray(inning?.bowling) ? inning.bowling : [];
                return <div key={`${inning?.inning || 'inning'}-${index}`} className="rounded-xl bg-[var(--casino-raised)] p-3 text-xs">
                  <div className="font-bold text-amber-100">{inning?.inning || `Innings ${index + 1}`}</div>
                  <div className="mt-1 text-slate-300">{totalsRow.R != null ? `${totalsRow.R}/${totalsRow.W ?? '—'} · ${totalsRow.O ?? '—'} overs` : 'Scorecard available'}</div>
                  {batting.length > 0 && <div className="mt-2 space-y-1 border-t border-[var(--casino-border)] pt-2">
                    <div className="text-[9px] font-black uppercase tracking-wider text-slate-500">Batting</div>
                    {batting.map((item: any, row: number) => <div key={item?.batsman?.id || item?.id || `${item?.batsman?.name || item?.name}-${row}`} className="flex justify-between gap-2 text-[10px]">
                      <span className="truncate text-slate-200">{item?.batsman?.name || item?.name || 'Batter'}</span>
                      <span className="shrink-0 text-slate-400">{item?.r ?? item?.runs ?? '—'} runs · {item?.b ?? item?.balls ?? '—'} balls</span>
                    </div>)}
                  </div>}
                  {bowling.length > 0 && <div className="mt-2 space-y-1 border-t border-[var(--casino-border)] pt-2">
                    <div className="text-[9px] font-black uppercase tracking-wider text-slate-500">Bowling</div>
                    {bowling.map((item: any, row: number) => <div key={item?.bowler?.id || item?.id || `${item?.bowler?.name || item?.name}-${row}`} className="flex justify-between gap-2 text-[10px]">
                      <span className="truncate text-slate-200">{item?.bowler?.name || item?.name || 'Bowler'}</span>
                      <span className="shrink-0 text-slate-400">{item?.w ?? item?.wickets ?? 0} wickets · {item?.r ?? item?.runs ?? '—'} runs</span>
                    </div>)}
                  </div>}
                </div>;
              })}
            </div> : <p className="rounded-xl bg-[var(--casino-raised)] p-3 text-xs text-slate-400">No scorecard innings have been published yet.</p>}
          </div>
        </div>

        <div className="mt-5 rounded-xl border border-[var(--casino-border)] p-3">
          <h3 className="mb-1 text-sm font-extrabold">Match squad</h3>
          {Array.isArray(data?.squad) && data.squad.length === 0
            ? <p className="text-xs text-slate-400">The provider has not announced squad data for this match.</p>
            : players.length ? <div className="mt-2 grid max-h-56 grid-cols-1 gap-1 overflow-y-auto sm:grid-cols-2">
              {players.map((player: any) => <div key={player.id} className="rounded-lg bg-[var(--casino-raised)] px-3 py-2 text-xs">
                <div className="font-bold">{player.name}</div><div className="mt-0.5 text-[10px] text-slate-400">{player.team}{player.role ? ` · ${player.role}` : ''}</div>
              </div>)}
            </div> : <p className="text-xs text-slate-400">Squad data is not available yet.</p>}
        </div>
      </section>
    </div>
    </Modal>
  );
};
