import { useCallback, useEffect, useRef, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { roadCrossingService } from '../services/roadCrossingService';
import type { RoadAdminStatus } from '../services/roadCrossingService';

const easyRulesetId = 'road-crossing-easy-v1';
const money = (minor: unknown) => typeof minor === 'number' ? `₹${(minor / 100).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : '—';
const panel = 'rounded-2xl border border-[var(--casino-border)] bg-[var(--casino-raised)] p-4 sm:p-6';
const errorMessage = (error: unknown) => error instanceof Error ? error.message : 'The server could not complete the request.';

export function RoadCrossingAdminPanel({ refreshVersion }: { refreshVersion: number }) {
  const { user } = useAuth();
  const [status, setStatus] = useState<RoadAdminStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [reason, setReason] = useState('');
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const requestId = useRef(0);
  const actionInProgress = useRef(false);

  const refreshStatus = useCallback(async () => {
    const id = ++requestId.current;
    setLoading(true);
    setError('');
    try {
      const data = await roadCrossingService.adminStatus();
      if (id === requestId.current) setStatus(data);
    } catch (err) {
      if (id === requestId.current) { setStatus(null); setError(errorMessage(err)); }
    } finally {
      if (id === requestId.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!actionInProgress.current) void refreshStatus();
    return () => { requestId.current += 1; };
  }, [refreshStatus, refreshVersion, user?.userId]);

  const ruleset = status?.rulesets.find(row => row.id === easyRulesetId);
  const submitted = ruleset?.submittedBy != null && Boolean(ruleset.submittedAt);
  const approved = submitted && ruleset?.approvedBy != null && Boolean(ruleset.approvedAt)
    && ruleset.approvedBy !== ruleset.submittedBy;
  const canSubmit = Boolean(ruleset && (['DRAFT', 'PAUSED', 'RETIRED'].includes(ruleset.status)
    || (ruleset.status === 'ACTIVE' && (!approved || status?.gameStatus !== 'ACTIVE'))
    || (ruleset.status === 'PENDING_APPROVAL' && !submitted)));
  const canApprove = Boolean(ruleset?.status === 'PENDING_APPROVAL' && submitted && (user?.role === 'ADMIN' || user?.role === 'SUPER_ADMIN')
    && ruleset.submittedBy !== user.userId);
  const ready = (user?.role === 'ADMIN' || user?.role === 'SUPER_ADMIN') && !busy && !loading && reason.trim().length >= 3 && reason.trim().length <= 500;

  const run = async (action: 'submit' | 'approve') => {
    if (!ruleset || !ready || actionInProgress.current || (action === 'submit' ? !canSubmit : !canApprove)) return;
    if (action === 'approve' && !window.confirm('Confirm independent review and authorization of this ruleset for paid play. Approval can activate wagers for eligible users.')) return;
    actionInProgress.current = true;
    setBusy(true);
    setError('');
    setNotice('');
    let outcomeError = '';
    try {
      if (action === 'submit') await roadCrossingService.submitRuleset(ruleset.id, reason.trim());
      else await roadCrossingService.approveRuleset(ruleset.id, reason.trim());
      setNotice(action === 'submit' ? 'Submitted for independent approval.' : 'Ruleset approval recorded. See the current server availability below.');
      setReason('');
    } catch (err) {
      outcomeError = errorMessage(err);
    } finally {
      await refreshStatus();
      if (outcomeError) setError(outcomeError);
      actionInProgress.current = false;
      setBusy(false);
    }
  };

  return <section className={`${panel} space-y-5`} aria-label="Road Crossing ruleset management">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h2 className="text-lg font-extrabold">Pay Mode activation</h2>
        <p className="mt-1 text-sm text-slate-400">Review the stored Easy ruleset and submit or approve it through the existing administrator workflow.</p></div>
      <button type="button" disabled={busy || loading} onClick={() => void refreshStatus()} className="rounded-xl border border-[var(--casino-border)] px-4 py-2 text-sm font-bold disabled:opacity-40">Refresh status</button>
    </div>
    {error && <p role="alert" className="rounded-xl border border-rose-400/30 bg-rose-400/10 p-3 text-sm text-rose-100">{error}</p>}
    {notice && <p role="status" className="rounded-xl border border-emerald-400/30 bg-emerald-400/10 p-3 text-sm text-emerald-100">{notice}</p>}
    {loading && <p role="status" className="text-sm text-slate-400">Loading current server status…</p>}
    {!status && !loading && <p className="text-sm text-slate-400">Current production authorization could not be verified. Refresh status before making changes.</p>}
    {status && <>
      <div className="grid gap-3 text-sm sm:grid-cols-3">
        {[['Pay Mode', status.wageringEnabled ? 'AVAILABLE' : 'LOCKED'], ['Wagering configuration', status.wageringConfigured ? 'ENABLED' : 'PAUSED'], ['Game catalog', status.gameStatus ?? 'MISSING']].map(([label, value]) => <div key={label} className="rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] p-3"><p className="text-xs text-slate-400">{label}</p><p className="mt-2 font-extrabold">{value}</p></div>)}
      </div>
      {status.availabilityReason && <p className="text-sm text-amber-200">{status.availabilityReason}</p>}
      {!ruleset && <p role="alert" className="text-sm text-rose-200">The database has no {easyRulesetId} record. Verify the Road Crossing migration and startup seeding on the API server.</p>}
      {ruleset && <>
        <div className="rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="break-all font-bold">{ruleset.id}</h3><span className="rounded-lg bg-amber-300/10 px-2.5 py-1 text-xs font-bold text-amber-100">{ruleset.status}</span></div>
          <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2">
            {[['Minimum stake', money(ruleset.terms.minimum_stake_minor)], ['Maximum stake', money(ruleset.terms.maximum_stake_minor)],
              ['Submitted by', ruleset.submittedBy != null ? `Admin #${ruleset.submittedBy}` : '—'], ['Approved by', ruleset.approvedBy != null ? `Admin #${ruleset.approvedBy}` : '—']].map(([label, value]) => <div key={label}><dt className="text-xs text-slate-400">{label}</dt><dd className="mt-1 font-semibold">{value}</dd></div>)}
          </dl>
          <p className="mt-3 text-xs text-slate-400">Ruleset hash</p><p className="mt-1 break-all font-mono text-xs">{ruleset.hash}</p>
          <details className="mt-4"><summary className="cursor-pointer text-sm font-semibold text-amber-200">Review full ruleset terms</summary><pre className="mt-3 max-h-80 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-black/20 p-3 text-xs">{JSON.stringify(ruleset.terms, null, 2)}</pre></details>
        </div>
        {ruleset.status === 'PENDING_APPROVAL' && submitted && !canApprove && <p className="rounded-xl border border-amber-300/20 p-3 text-sm text-amber-100">Awaiting an independent administrator. The administrator who submitted this ruleset cannot approve it.</p>}
        {status.wageringEnabled && approved && <p className="text-sm text-emerald-200">The server confirms Pay Mode is available for eligible users.</p>}
        {(canSubmit || canApprove) && <div className="space-y-3">
          <label htmlFor="road-approval-reason" className="block text-sm font-bold">{canApprove ? 'Independent review and authorization reason' : 'Submission reason'}</label>
          <textarea id="road-approval-reason" value={reason} onChange={event => setReason(event.target.value)} maxLength={500} rows={3} disabled={busy || loading}
            className="w-full rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] p-3 text-sm text-slate-100" />
          <button type="button" disabled={!ready} onClick={() => void run(canApprove ? 'approve' : 'submit')}
            className="rounded-xl bg-amber-300 px-4 py-3 text-sm font-extrabold text-[#101713] disabled:opacity-40">{busy ? 'Saving…' : canApprove ? 'Approve reviewed ruleset' : 'Submit for independent review'}</button>
        </div>}
      </>}
    </>}
  </section>;
}
