import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { MoreVertical, Radio } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import './AviatorPage.css';

type Message = Record<string, any>;
type GameState = { conn: boolean; phase: string; rid: number; growth: number; wait: number; countdown: number; countdown_total: number; elapsed: number; history: number[]; online: number; balance: number; mine: any[]; list: any[]; count: number; total: number; top: any[]; crash: number | null; wagering_enabled: boolean };
type ConnectionStatus = 'connecting' | 'connected' | 'reconnecting' | 'failed';
const initial: GameState = { conn: false, phase: 'waiting', rid: 0, growth: .1, wait: 6, countdown: 6, countdown_total: 6, elapsed: 0, history: [], online: 0, balance: 0, mine: [], list: [], count: 0, total: 0, top: [], crash: null, wagering_enabled: false };
const money = (n: number) => `₹${Number(n || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const resultColor = (n: number) => n < 2 ? 'text-sky-400' : n < 10 ? 'text-violet-400' : 'text-fuchsia-400';

export const AviatorPage: React.FC = () => {
  const { isAuthenticated, isLoading, wallet } = useAuth();
  const navigate = useNavigate();
  const [s, setS] = useState(initial);
  const [toast, setToast] = useState('');
  const [connectionStatus, setConnectionStatus] = useState<ConnectionStatus>('connecting');
  const [tab, setTab] = useState('All Bets');
  const ws = useRef<WebSocket | null>(null);
  const sync = useRef({ elapsed: 0, at: 0 });
  const [now, setNow] = useState(0);
  const multiplier = s.phase === 'running' ? Math.exp(s.growth * (sync.current.elapsed + Math.max(0, now - sync.current.at) / 1000)) : s.phase === 'crashed' ? s.crash || 1 : 1;

  useEffect(() => { if (!isLoading && !isAuthenticated) navigate('/login', { replace: true }); }, [isAuthenticated, isLoading, navigate]);
  useEffect(() => {
    if (!isAuthenticated) return;
    let stopped = false;
    let retryTimer: ReturnType<typeof setTimeout>;
    let connectTimer: ReturnType<typeof setTimeout>;
    let stableTimer: ReturnType<typeof setTimeout>;
    let retryAttempt = 0;
    const connect = () => {
      if (stopped) return;
      setConnectionStatus(retryAttempt ? 'reconnecting' : 'connecting');
      const scheme = location.protocol === 'https:' ? 'wss:' : 'ws:';
      const endpoint = new URL('/api/v1/aviator/ws', window.location.href);
      endpoint.protocol = scheme;
      const socket = new WebSocket(endpoint.toString());
      ws.current = socket;
      connectTimer = setTimeout(() => {
        if (socket.readyState === WebSocket.CONNECTING) socket.close();
      }, 10000);
      socket.onopen = () => {
        clearTimeout(connectTimer);
        setS(v => ({ ...v, conn: true }));
        setConnectionStatus('connected');
        setToast('');
        clearTimeout(stableTimer);
        stableTimer = setTimeout(() => { retryAttempt = 0; }, 10000);
      };
      socket.onclose = (event) => {
        clearTimeout(connectTimer);
        clearTimeout(stableTimer);
        setS(v => ({ ...v, conn: false }));
        if (stopped) return;
        if (event.code === 1008 || event.code === 4401 || event.code === 4403) {
          setConnectionStatus('failed');
          setToast('Round server rejected the connection. Check sign-in, region eligibility, and allowed origin.');
          return;
        }
        setConnectionStatus('reconnecting');
        setToast('Round server disconnected; reconnecting…');
        const delay = Math.min(30000, 500 * (2 ** Math.min(retryAttempt, 6))) + Math.floor(Math.random() * 500);
        retryAttempt += 1;
        retryTimer = setTimeout(connect, delay);
      };
      socket.onerror = () => {
        setConnectionStatus('reconnecting');
        setToast('Round server connection failed; retrying…');
        socket.close();
      };
      socket.onmessage = (event) => {
        let d: Message; try { d = JSON.parse(event.data); } catch { return; }
        if (d.t === 'state') { sync.current = { elapsed: d.elapsed || 0, at: performance.now() }; setS(v => ({ ...v, ...d, conn: true })); }
        else if (d.t === 'tick') sync.current = { elapsed: d.e, at: performance.now() };
        else if (d.t === 'me') setS(v => ({ ...v, balance: d.balance, mine: d.mine || [], wagering_enabled: false }));
        else if (d.t === 'bets') setS(v => ({ ...v, list: d.list || [], count: d.count || 0, total: d.total || 0 }));
        else if (d.t === 'top') setS(v => ({ ...v, top: d.top || [] }));
        else if (d.t === 'err') setToast(d.msg);
      };
    };
    connect();
    const animation = () => { setNow(performance.now()); frame = requestAnimationFrame(animation); };
    let frame = requestAnimationFrame(animation);
    return () => { stopped = true; clearTimeout(retryTimer); clearTimeout(connectTimer); clearTimeout(stableTimer); cancelAnimationFrame(frame); ws.current?.close(); ws.current = null; };
  }, [isAuthenticated]);

  useEffect(() => { if (!toast) return; const id = setTimeout(() => setToast(''), 3000); return () => clearTimeout(id); }, [toast]);
  const plot = useMemo(() => {
    const progress = ['waiting', 'betting'].includes(s.phase) ? 0 : Math.min(1, Math.log(Math.max(multiplier, 1)) / Math.log(10));
    return { x: 24 + progress * 300, y: 226 - Math.pow(progress, .8) * 150 };
  }, [multiplier, s.phase]);
  const availableBalance = s.conn ? s.balance : Number(wallet?.balance || 0);
  if (isLoading || !isAuthenticated) return <div className="min-h-[60vh]" />;

  return <main className="aviator-page min-h-screen bg-[#0e0e0e] text-white">
    <div className="aviator-shell">
      <header className="aviator-header">
        <div className="aviator-brand" aria-label="Aviator">Aviator</div>
      </header>

      <div className="aviator-history-strip" aria-label="Recent multipliers">
        {s.history.slice(0, 9).map((m, i) => <span key={`${s.rid}-${i}`} className={resultColor(m)}>{m.toFixed(2)}x</span>)}
        <span className="aviator-history-more">···</span>
      </div>

      <section className={`aviator-stage ${s.phase === 'running' ? 'aviator-flying' : ''} ${s.phase === 'crashed' ? 'aviator-crashed' : ''}`}>
        <svg className="aviator-flight-path" viewBox="0 0 360 300" preserveAspectRatio="none" aria-hidden="true">
          <path d={`M0 300 Q ${plot.x * .56} 295 ${plot.x} ${plot.y} L ${plot.x} 300 Z`} className="aviator-flight-fill"/>
          <path d={`M0 300 Q ${plot.x * .56} 295 ${plot.x} ${plot.y}`} className="aviator-flight-line"/>
        </svg>
        {['waiting', 'betting'].includes(s.phase) && <div className="aviator-center aviator-waiting"><div className="aviator-wordmark">Aviator</div><div>{s.phase === 'betting' ? 'ROUND STARTING' : 'WAITING FOR NEXT ROUND'}</div><div className="aviator-countdown"><i style={{ width: `${Math.max(0, Math.min(100, (s.countdown / Math.max(s.countdown_total, .01)) * 100))}%` }}/></div></div>}
        {s.phase === 'running' && <div className="aviator-center aviator-multiplier">{multiplier.toFixed(2)}x</div>}
        {s.phase === 'crashed' && <div className="aviator-center aviator-crash-text"><span>FLEW AWAY!</span><strong>{(s.crash || 1).toFixed(2)}x</strong></div>}
        <img className={`aviator-plane ${s.phase === 'crashed' ? 'aviator-plane-gone' : ''}`} src="/images/games/aviator-plane.png" alt="" style={['waiting', 'betting'].includes(s.phase) ? { left: 4, bottom: 4, width: 92 } : { left: `${Math.min(76, 3 + Math.log(Math.max(multiplier, 1)) * 18)}%`, bottom: `${Math.min(60, 2 + Math.log(Math.max(multiplier, 1)) * 22)}%`, width: 92 }}/>
        <div className="aviator-online"><Radio size={13}/><span>{s.online}</span></div>
        {connectionStatus !== 'connected' && <div className={`aviator-connection-state ${connectionStatus}`} role="status" aria-live="polite">{connectionStatus === 'connecting' ? 'Connecting to round server…' : connectionStatus === 'reconnecting' ? 'Reconnecting to round server…' : 'Round server connection rejected'}</div>}
      </section>

      <div className="aviator-panels">
        <BetPanel panel={0}/>
        <BetPanel panel={1}/>
      </div>

      <section className="aviator-bets-card">
        <div className="aviator-tabs">{['All Bets', 'Previous', 'Top'].map(x => <button key={x} onClick={() => setTab(x)} className={tab === x ? 'active' : ''}>{x}</button>)}</div>
        {tab === 'All Bets' ? <>
          <div className="aviator-bets-summary"><div><b>{s.count}</b><span>Bets</span></div><div><b>{money(s.total)}</b><span>Total win</span></div></div>
          {s.list.map((b, i) => <div key={i} className="aviator-bet-row"><span>{b.u}</span><span>{money(b.a)}</span><span>{b.m ? `${Number(b.m).toFixed(2)}x` : '—'}</span><span>{b.m ? money(b.p) : '—'}</span></div>)}
        </> : tab === 'Previous' ? <div className="aviator-results">{s.history.map((m, i) => <span key={i} className={resultColor(m)}>{m.toFixed(2)}x</span>)}</div>
          : s.top.length ? s.top.map((w, i) => <div key={i} className="aviator-bet-row"><span>{w.u}</span><span>{Number(w.m).toFixed(2)}x</span><span>{money(w.p)}</span></div>) : <div className="aviator-empty">No winners yet</div>}
        <p className="aviator-legal-note">Cash wagering is unavailable in this deployment.</p>
      </section>
    </div>
    {toast && <div role="status" className="aviator-toast">{toast}</div>}
  </main>;
};

const BetPanel: React.FC<{ panel: number }> = ({ panel }) => {
  const [amount, setAmount] = useState(100);
  const [mode, setMode] = useState<'Bet' | 'Auto'>('Bet');
  const setClamped = (value: number) => setAmount(Math.max(1, Math.min(5000, Math.round(value))));
  return <section className="aviator-panel">
    <div className="aviator-mode-tabs">{(['Bet', 'Auto'] as const).map(x => <button key={x} onClick={() => setMode(x)} className={mode === x ? 'active' : ''}>{x}</button>)}</div>
    <div className="aviator-panel-controls">
      <div className="aviator-stake-controls">
        <div className="aviator-amount-stepper"><button aria-label="Decrease bet by ₹100" onClick={() => setClamped(amount - 100)}>−</button><strong>{money(amount)}</strong><button aria-label="Increase bet by ₹100" onClick={() => setClamped(amount + 100)}>+</button></div>
        <div className="aviator-quick-bets">{[500, 1000, 2000].map(value => <button key={value} onClick={() => setClamped(value)}>{value}</button>)}</div>
        <span className="aviator-limits">Min ₹1 · Max ₹5,000</span>
      </div>
      <button className="aviator-action unavailable" disabled aria-label="Cash wagering unavailable">
        <span>Unavailable</span><small>Cash wagering disabled</small>
      </button>
    </div>
    {mode === 'Auto' && <div className="aviator-auto-row">Auto Cash Out at <input aria-label="Auto cashout multiplier" defaultValue="2.00" inputMode="decimal"/>x</div>}
  </section>;
};
