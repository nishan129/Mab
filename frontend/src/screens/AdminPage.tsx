'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { Activity, ArrowDownLeft, ArrowUpRight, BadgeIndianRupee, BarChart3, ChevronRight, CreditCard, LayoutDashboard, Menu, RefreshCw, Search, ShieldCheck, SlidersHorizontal, Users, X } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { adminService, AdminVerification, AdminDepositItem, AdminPaymentMethod, AdminPaymentMethodInput, AdminPaymentMethodType, AdminTransactionItem, AdminUserItem, AdminWithdrawalItem, MarketAnalysisReport } from '../services/adminService';
import { SystemStats } from '../types';
import { AdminSummary } from '../components/layout/AdminSummary';
import './admin.css';
import { RoadCrossingAdminPanel } from './RoadCrossingAdminPanel';

type Section = 'Overview' | 'Users' | 'Payment Methods' | 'Payments' | 'Transactions' | 'Market Analysis' | 'Road Crossing';
const money = (n?: number) => `₹${Number(n || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const dateTime = (v?: string) => v ? new Date(v).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' }) : '—';
const ageLabel = (v?: string) => {
  if (!v) return '—';
  const minutes = Math.floor(Math.max(0, Date.now() - new Date(v).getTime()) / 60000);
  if (!Number.isFinite(minutes)) return '—';
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor((minutes % 1440) / 60);
  const remainder = minutes % 60;
  return days ? `${days}d ${hours}h` : hours ? `${hours}h ${remainder}m` : `${remainder}m`;
};
const dateInput = (date: Date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
const utcBoundary = (date: string, nextDay = false) => { const value = new Date(`${date}T00:00:00`); if (nextDay) value.setDate(value.getDate() + 1); return value.toISOString(); };
const panel = 'ops-panel';
const inputClass = 'w-full rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-3.5 py-2.5 text-sm text-slate-100 outline-none placeholder:text-slate-500 focus:border-amber-400/60';

export const AdminPage: React.FC = () => {
  const { user } = useAuth();
  const [confirmAction, setConfirmAction] = useState<((verification: AdminVerification | null) => void) | null>(null);
  const requestVerification = () => new Promise<AdminVerification | null>(resolve => setConfirmAction(() => resolve));
  const finishVerification = (verification: AdminVerification | null) => {
    setConfirmAction(null);
    confirmAction?.(verification);
  };
  const [section, setSection] = useState<Section>('Overview');
  const [roadRefresh, setRoadRefresh] = useState(0);
  const [stats, setStats] = useState<SystemStats | null>(null);
  const [users, setUsers] = useState<AdminUserItem[]>([]);
  const [deposits, setDeposits] = useState<AdminDepositItem[]>([]);
  const [paymentMethods, setPaymentMethods] = useState<AdminPaymentMethod[]>([]);
  const [editingPaymentMethod, setEditingPaymentMethod] = useState<AdminPaymentMethod | null | undefined>(undefined);
  const [withdrawals, setWithdrawals] = useState<AdminWithdrawalItem[]>([]);
  const [paymentKind, setPaymentKind] = useState<'DEPOSITS' | 'WITHDRAWALS'>('DEPOSITS');
  const [withdrawalFilter, setWithdrawalFilter] = useState('PENDING');
  const [withdrawalSearch, setWithdrawalSearch] = useState('');
  const [withdrawalMethod, setWithdrawalMethod] = useState('ALL');
  const [withdrawalFrom, setWithdrawalFrom] = useState('');
  const [withdrawalTo, setWithdrawalTo] = useState('');
  const [selectedWithdrawal, setSelectedWithdrawal] = useState<any>(null);
  const [transactions, setTransactions] = useState<AdminTransactionItem[]>([]);
  const [marketReport, setMarketReport] = useState<MarketAnalysisReport | null>(null);
  const [marketFrom, setMarketFrom] = useState(() => { const d = new Date(); d.setDate(d.getDate() - 29); return dateInput(d); });
  const [marketTo, setMarketTo] = useState(() => dateInput(new Date()));
  const [recentUsers, setRecentUsers] = useState<AdminUserItem[]>([]);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [userPage, setUserPage] = useState(1);
  const [userTotal, setUserTotal] = useState(0);
  const [paymentFilter, setPaymentFilter] = useState('ALL');
  const [paymentPage, setPaymentPage] = useState(1);
  const [paymentTotal, setPaymentTotal] = useState(0);
  const [selectedUser, setSelectedUser] = useState<any>(null);
  const [selectedPayment, setSelectedPayment] = useState<AdminDepositItem | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [mobileNav, setMobileNav] = useState(false);

  const loadOverview = useCallback(async () => {
    const [s, recent, tx] = await Promise.all([adminService.getSystemStats(), adminService.listUsers(1, 6), adminService.listTransactions(undefined, 1, 8)]);
    setStats(s); setRecentUsers(recent.users); setTransactions(tx.transactions);
  }, []);
  const loadUsers = useCallback(async () => { setBusy(true); try { const r = await adminService.listUsers(userPage, 50, search, statusFilter); setUsers(r.users); setUserTotal(r.totalCount); } finally { setBusy(false); } }, [search, statusFilter, userPage]);
  const loadPayments = useCallback(async () => { setBusy(true); try { const r = await adminService.listDeposits(paymentFilter, paymentPage); setDeposits(r.deposits); setPaymentTotal(r.totalCount); } finally { setBusy(false); } }, [paymentFilter, paymentPage]);
  const loadPaymentMethods = useCallback(async () => { setBusy(true); try { setPaymentMethods(await adminService.listPaymentMethods()); } finally { setBusy(false); } }, []);
  const loadWithdrawals = useCallback(async () => { setBusy(true); try { setWithdrawals(await adminService.listPendingWithdrawals(withdrawalFilter, withdrawalSearch, withdrawalMethod, withdrawalFrom, withdrawalTo)); } finally { setBusy(false); } }, [withdrawalFilter, withdrawalSearch, withdrawalMethod, withdrawalFrom, withdrawalTo]);
  const loadTransactions = useCallback(async () => { setBusy(true); try { const r = await adminService.listTransactions(undefined, 1, 100); setTransactions(r.transactions); } finally { setBusy(false); } }, []);
  const loadMarketReport = useCallback(async () => { setBusy(true); try { setMarketReport(await adminService.getMarketAnalysis(utcBoundary(marketFrom), utcBoundary(marketTo, true))); } finally { setBusy(false); } }, [marketFrom, marketTo]);

  useEffect(() => { loadOverview().catch((e) => setNotice(e.message || 'Could not load dashboard data')); }, [loadOverview]);
  useEffect(() => { if (section === 'Users') loadUsers().catch((e) => setNotice(e.message || 'Could not load users')); }, [section, loadUsers]);
  useEffect(() => { if (section === 'Payment Methods') loadPaymentMethods().catch((e) => setNotice(e.message || 'Could not load payment methods')); }, [section, loadPaymentMethods]);
  useEffect(() => { if (section === 'Payments') loadPayments().catch((e) => setNotice(e.message || 'Could not load payments')); }, [section, loadPayments]);
  useEffect(() => { if (section === 'Payments' && paymentKind === 'WITHDRAWALS') loadWithdrawals().catch((e) => setNotice(e.message || 'Could not load withdrawals')); }, [section, paymentKind, loadWithdrawals]);
  useEffect(() => { if (section === 'Transactions') loadTransactions().catch((e) => setNotice(e.message || 'Could not load transactions')); }, [section, loadTransactions]);
  useEffect(() => { if (section === 'Market Analysis') loadMarketReport().catch((e) => setNotice(e.message || 'Could not load Market Analysis')); }, [section, loadMarketReport]);
  useEffect(() => {
    const onNewWithdrawal = (event: Event) => { const detail = (event as CustomEvent).detail; setNotice(`New withdrawal ${detail?.orderId || ''}: ${detail?.username || `user #${detail?.userId}`} · ${money(Number(detail?.amount))} · ${detail?.method || ''}`); loadOverview().catch(() => undefined); if (section === 'Payments' && paymentKind === 'WITHDRAWALS') loadWithdrawals().catch(() => undefined); };
    window.addEventListener('withdrawal-request', onNewWithdrawal);
    return () => window.removeEventListener('withdrawal-request', onNewWithdrawal);
  }, [section, paymentKind, loadOverview, loadWithdrawals]);
  useEffect(() => {
    const onUtrSubmitted = (event: Event) => {
      const detail = (event as CustomEvent).detail;
      setNotice(`UTR submitted for deposit ${detail?.orderId || ''}`);
      loadOverview().catch(() => undefined);
      loadPayments().catch(() => undefined);
    };
    window.addEventListener('admin-utr-submitted', onUtrSubmitted);
    return () => window.removeEventListener('admin-utr-submitted', onUtrSubmitted);
  }, [loadOverview, loadPayments]);

  const refresh = async () => { if (section === 'Road Crossing') { setRoadRefresh(version => version + 1); return; } try { await Promise.all([loadOverview(), section === 'Users' ? loadUsers() : Promise.resolve(), section === 'Payment Methods' ? loadPaymentMethods() : Promise.resolve(), section === 'Payments' ? loadPayments() : Promise.resolve(), section === 'Transactions' ? loadTransactions() : Promise.resolve(), section === 'Market Analysis' ? loadMarketReport() : Promise.resolve()]); setNotice('Data refreshed'); } catch (e: any) { setNotice(e.message || 'Refresh failed'); } };
  const savePaymentMethod = async (input: AdminPaymentMethodInput) => {
    try {
      if (editingPaymentMethod) await adminService.updatePaymentMethod(editingPaymentMethod.id, input);
      else await adminService.createPaymentMethod(input);
      setEditingPaymentMethod(undefined);
      setNotice(editingPaymentMethod ? 'Payment method updated' : 'Payment method created');
      await loadPaymentMethods();
    } catch (e: any) { setNotice(e.message || 'Could not save payment method'); }
  };
  const changePaymentMethodStatus = async (method: AdminPaymentMethod) => {
    try { await adminService.setPaymentMethodActive(method.id, !method.isActive); setNotice(`Payment method ${method.isActive ? 'disabled' : 'enabled'}`); await loadPaymentMethods(); }
    catch (e: any) { setNotice(e.message || 'Could not update payment method'); }
  };
  const removePaymentMethod = async (method: AdminPaymentMethod) => {
    if (!window.confirm(`Delete payment method “${method.name}”? Existing deposit records will be retained.`)) return;
    try { await adminService.deletePaymentMethod(method.id); setNotice('Payment method deleted'); await loadPaymentMethods(); }
    catch (e: any) { setNotice(e.message || 'Could not delete payment method'); }
  };
  const updateStatus = async (u: AdminUserItem, status: 'ACTIVE' | 'RESTRICTED' | 'BANNED') => {
    if (!window.confirm(`Set user #${u.id} to ${status}?`)) return;
    const verification = await requestVerification();
    if (!verification) return;
    try { await adminService.updateUserStatus(verification, u.id, status); setNotice(`User #${u.id} updated`); await loadUsers(); await loadOverview(); } catch (e: any) { setNotice(e.message || 'User update failed'); }
  };
  const updateRole = async (u: AdminUserItem) => {
    if (user?.role !== 'SUPER_ADMIN' || user.userId === u.id) return;
    const nextRole = window.prompt('New role (PLAYER, ADMIN, or SUPER_ADMIN):', u.role)?.trim().toUpperCase();
    if (nextRole !== 'PLAYER' && nextRole !== 'ADMIN' && nextRole !== 'SUPER_ADMIN') return;
    if (nextRole === u.role) return;
    const target = nextRole;
    if (!window.confirm(`Change ${u.nickName || u.nickname || `user #${u.id}`} from ${u.role === 'SUPER_ADMIN' ? 'Super Admin' : u.role === 'ADMIN' ? 'Admin' : 'Customer'} to ${target}? This change will be recorded in the audit log.`)) return;
    const verification = await requestVerification();
    if (!verification) return;
    try {
      await adminService.updateUserRole(verification, u.id, nextRole);
      setNotice(`User #${u.id} role changed to ${target}`);
      await Promise.all([loadUsers(), loadOverview()]);
      if (selectedUser?.userId === u.id) await openUser(u.id);
    } catch (e: any) { setNotice(e.message || 'Role update failed'); }
  };
  const openUser = async (id: number) => { try { setSelectedUser(await adminService.getUser(id)); } catch (e: any) { setNotice(e.message || 'Could not load user profile'); } };
  const adjustWallet = async () => {
    if (!selectedUser || selectedUser.userId === user?.userId) return;
    const amountText = window.prompt('Enter wallet adjustment amount. Use a negative value for a debit:');
    if (amountText === null) return;
    const amount = Number(amountText);
    if (!Number.isFinite(amount) || amount === 0) { setNotice('Enter a valid non-zero amount'); return; }
    const reason = window.prompt('Required reason for this wallet adjustment (at least 5 characters):');
    if (!reason || reason.trim().length < 5) { setNotice('A valid reason is required'); return; }
    if (!window.confirm(`Apply ${money(amount)} to user #${selectedUser.userId} cash balance?`)) return;
    const verification = await requestVerification();
    if (!verification) return;
    try { await adminService.adjustWallet(verification, selectedUser.userId, amount, reason.trim()); setNotice('Wallet adjustment recorded with audit trail'); await openUser(selectedUser.userId); await loadOverview(); } catch (e: any) { setNotice(e.message || 'Wallet adjustment failed'); }
  };
  const reviewPayment = async (p: AdminDepositItem, approve: boolean) => {
    let verifiedUtr: string | undefined;
    let verifiedAmount: number | undefined;
    if (approve) {
      const confirmed = window.confirm(`Before approval, verify the payment in your trusted UPI/bank records. Confirm that UTR ${p.utrNumber} is credited for exactly ${money(p.amount)} for order ${p.orderId}.`);
      if (!confirmed) return;
      verifiedUtr = window.prompt('Enter the verified UTR exactly as shown in the bank/UPI record:')?.trim().toUpperCase();
      if (!verifiedUtr || verifiedUtr !== p.utrNumber?.trim().toUpperCase()) { setNotice('Verified UTR does not match the submitted UTR'); return; }
      const amountText = window.prompt(`Enter the amount credited in the payment record (expected ${p.amount.toFixed(2)}):`);
      if (amountText === null) return;
      verifiedAmount = Number(amountText);
      if (!Number.isFinite(verifiedAmount) || verifiedAmount.toFixed(2) !== p.amount.toFixed(2)) { setNotice('Verified payment amount must exactly match the requested amount'); return; }
    }
    const remark = approve ? undefined : window.prompt('Enter the reason for rejection (required):');
    if (!approve && (!remark || remark.trim().length < 5)) { setNotice('A rejection remark of at least 5 characters is required'); return; }
    const verification = await requestVerification();
    if (!verification) return;
    try { await adminService.verifyDepositUtr(verification, p.orderId, approve, remark?.trim(), verifiedUtr, verifiedAmount); setNotice(`Payment ${p.orderId} ${approve ? 'approved and credited' : 'rejected'}`); setSelectedPayment(null); await Promise.all([loadPayments(), loadOverview()]); } catch (e: any) { setNotice(e.message || 'Payment review failed'); }
  };
  const reviewWithdrawal = async (w: AdminWithdrawalItem, approve: boolean) => {
    if (approve && !window.confirm(`Approve withdrawal ${w.orderId} of ${money(w.amount)} for payment? This does not mean the transfer is complete.`)) return;
    const predefined = approve ? undefined : window.prompt('Choose a reason: Incorrect UPI ID, Invalid bank account details, Incorrect IFSC code, Account verification failed, Suspicious transaction, Other');
    const explanation = approve ? undefined : window.prompt('Add a brief explanation (required):');
    const remark = approve ? undefined : `${predefined?.trim() || ''}${explanation?.trim() ? ` — ${explanation.trim()}` : ''}`;
    if (!approve && (!remark || remark.trim().length < 5)) { setNotice('A rejection remark is required'); return; }
    const verification = await requestVerification();
    if (!verification) return;
    try { await adminService.reviewWithdrawal(verification, w.orderId, approve ? 'APPROVE' : 'REJECT', remark?.trim()); setNotice(`Withdrawal ${w.orderId} ${approve ? 'approved for transfer' : 'rejected and refunded'}`); await Promise.all([loadWithdrawals(), loadOverview()]); } catch (e: any) { setNotice(e.message || 'Withdrawal review failed'); }
  };

  const markWithdrawalPaid = async (w: AdminWithdrawalItem) => {
    if (!window.confirm(`Confirm that the transfer for ${w.orderId} was completed and verified, then mark it paid?`)) return;
    const verification = await requestVerification();
    if (!verification) return;
    try { await adminService.markWithdrawalPaid(verification, w.orderId); setNotice(`Withdrawal ${w.orderId} marked paid`); await Promise.all([loadWithdrawals(), loadOverview()]); }
    catch (e: any) { setNotice(e.message || 'Could not mark withdrawal paid'); }
  };
  const processWithdrawal = async (w: AdminWithdrawalItem) => {
    if (!window.confirm(`Start payment processing for withdrawal ${w.orderId}?`)) return;
    const verification = await requestVerification();
    if (!verification) return;
    try { await adminService.processWithdrawal(verification, w.orderId); setNotice(`Withdrawal ${w.orderId} is processing`); await loadWithdrawals(); }
    catch (e: any) { setNotice(e.message || 'Could not start withdrawal processing'); }
  };
  const failWithdrawal = async (w: AdminWithdrawalItem) => {
    const reason = window.prompt('Why did the transfer fail? The reserved funds will be refunded:');
    if (!reason || reason.trim().length < 5) { setNotice('A payment failure reason of at least five characters is required'); return; }
    if (!window.confirm(`Mark transfer ${w.orderId} as failed and refund ${money(w.amount)} to the wallet?`)) return;
    const verification = await requestVerification();
    if (!verification) return;
    try { await adminService.failWithdrawal(verification, w.orderId, reason.trim()); setNotice(`Withdrawal ${w.orderId} failed and was refunded`); await Promise.all([loadWithdrawals(), loadOverview()]); }
    catch (e: any) { setNotice(e.message || 'Could not record failed transfer'); }
  };
  const viewWithdrawal = async (w: AdminWithdrawalItem) => { try { setSelectedWithdrawal(await adminService.getWithdrawal(w.orderId)); } catch (e: any) { setNotice(e.message || 'Could not load withdrawal details'); } };

  const nav: { name: Section; icon: React.ElementType }[] = [
    { name: 'Overview', icon: LayoutDashboard }, { name: 'Users', icon: Users }, { name: 'Payment Methods', icon: CreditCard }, { name: 'Payments', icon: BadgeIndianRupee }, { name: 'Transactions', icon: Activity }, { name: 'Market Analysis', icon: BarChart3 }, { name: 'Road Crossing', icon: ShieldCheck },
  ];
  useEffect(() => {
    if (!mobileNav) return;
    const close = (event: KeyboardEvent) => { if (event.key === 'Escape') setMobileNav(false); };
    document.addEventListener('keydown', close);
    return () => document.removeEventListener('keydown', close);
  }, [mobileNav]);

  return <div className="ops">
    <div className="mx-auto flex max-w-[1600px]">
      <aside aria-label="Admin navigation" className={`ops-side ${mobileNav ? 'fixed inset-0 z-50 flex' : 'hidden'} w-full bg-black/70 xl:static xl:z-auto xl:flex xl:w-64 xl:shrink-0 xl:bg-transparent`} onClick={() => setMobileNav(false)}>
        <div className="ops-sidebar flex h-full w-[min(20rem,88vw)] flex-col overflow-y-auto overscroll-contain border-r border-[var(--casino-border)] bg-[var(--casino-surface)] p-4 pb-[max(1rem,env(safe-area-inset-bottom))] sm:p-5 xl:w-full" onClick={(e) => e.stopPropagation()}>
          <div className="mb-7 flex items-center justify-between sm:mb-9"><div><div className="text-[10px] font-extrabold uppercase tracking-[.2em] text-amber-300">CricX Arena</div><div className="mt-1 text-lg font-black">Admin console</div></div><button className="grid min-h-11 min-w-11 place-items-center rounded-xl border border-[var(--casino-border)] xl:hidden" onClick={() => setMobileNav(false)} aria-label="Close menu"><X /></button></div>
          <nav className="ops-links" aria-label="Administration">{nav.map(({ name, icon: Icon }) => <button key={name} aria-current={section === name ? "page" : undefined} onClick={() => { setSection(name); setMobileNav(false); window.scrollTo({top:0,behavior:"instant"}); }} className="ops-nav-item"><Icon className="h-4 w-4" />{name}{name === 'Payments' && <span className="ops-counts ml-auto flex gap-1.5">{Number(stats?.pendingDepositsWithUtrCount ?? stats?.pendingDepositsCount ?? 0) > 0 && <span title="Deposits with UTR awaiting review" className="rounded-full bg-amber-500 px-1.5 py-0.5 text-[9px] font-black text-black">D {stats?.pendingDepositsWithUtrCount ?? stats?.pendingDepositsCount}</span>}{Number(stats?.pendingWithdrawalsCount || 0) > 0 && <span title="Pending withdrawals" className="rounded-full bg-rose-500 px-1.5 py-0.5 text-[9px] font-black text-white">W {stats?.pendingWithdrawalsCount}</span>}</span>}<ChevronRight className="ml-auto h-4 w-4 opacity-50" /></button>)}</nav>
          <div className="mt-auto rounded-2xl border border-emerald-400/15 bg-emerald-400/5 p-3"><div className="flex items-center gap-2 text-xs font-bold text-emerald-200"><ShieldCheck className="h-4 w-4" />Role protected</div><p className="mt-1 text-[10px] leading-relaxed text-slate-500">Admin actions are authorized on the server and written to the audit log.</p></div>
        </div>
      </aside>

      <div className="ops-content">
        <header className="ops-heading">
          <button onClick={() => setMobileNav(true)} className="ops-menu xl:hidden" aria-label="Open menu" aria-expanded={mobileNav}><Menu size={20}/></button>
          <div>
            <p>Admin console</p>
            <h1>{section}</h1>
          </div>
          <button onClick={refresh} className="ops-refresh" aria-label="Refresh"><RefreshCw size={17}/><span>Refresh</span></button>
        </header>
        {notice && <div role="status" className="mb-5 flex items-start justify-between gap-3 rounded-xl border border-amber-300/20 bg-amber-300/5 px-4 py-3 text-xs text-amber-100"><span className="min-w-0 break-words">{notice}</span><button className="grid min-h-11 min-w-11 shrink-0 place-items-center" aria-label="Dismiss notice" onClick={() => setNotice('')}><X className="h-4 w-4" /></button></div>}

        {section === 'Road Crossing' && <RoadCrossingAdminPanel refreshVersion={roadRefresh} />}
        {section === 'Overview' && <div className="space-y-6">
          <AdminSummary stats={stats} money={money} />
          <section className="grid gap-5 xl:grid-cols-[1fr_1.25fr]"><div className={`${panel} overflow-hidden`}><div className="flex items-center justify-between border-b border-[var(--casino-border)] p-4"><div><h2 className="font-extrabold">Recent registrations</h2><p className="mt-1 text-[10px] text-slate-500">Most recent accounts</p></div><button onClick={() => setSection('Users')} className="text-xs font-bold text-amber-300">View users</button></div><div className="ops-recent divide-y divide-[#202b3c]">{recentUsers.map((u) => <button onClick={() => openUser(u.id)} key={u.id} className="flex w-full items-center gap-3 p-4 text-left hover:bg-white/[.02]"><div className="grid h-9 w-9 place-items-center rounded-xl bg-amber-300/10 text-xs font-black text-amber-200">{(u.nickName || u.nickname || 'U').slice(0, 1).toUpperCase()}</div><div className="min-w-0 flex-1"><p className="truncate text-xs font-bold">{u.nickName || u.nickname || `User #${u.id}`}</p><p className="mt-1 truncate text-[10px] text-slate-500">#{u.id} · {u.mobile || u.email || 'No contact'}</p></div><span className="text-[10px] text-slate-500">{dateTime(u.createdAt)}</span></button>)}</div></div>
          <div className={`${panel} overflow-hidden`}><div className="flex items-center justify-between border-b border-[var(--casino-border)] p-4"><div><h2 className="font-extrabold">Recent transactions</h2><p className="mt-1 text-[10px] text-slate-500">Wallet ledger and payment activity</p></div><button onClick={() => setSection('Transactions')} className="text-xs font-bold text-amber-300">View all</button></div><TransactionRows rows={transactions.slice(0, 8)} onUser={openUser} /></div></section>
        </div>}

        {section === 'Users' && <section className={`${panel} overflow-hidden`}>
          <div className="grid gap-3 border-b border-[var(--casino-border)] p-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center sm:gap-3 sm:p-4"><div className="relative min-w-0"><Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" /><input aria-label="Search users" value={search} onChange={(e) => { setSearch(e.target.value); setUserPage(1); }} placeholder="Name, mobile or user ID" className={`${inputClass} min-h-11 pl-9`} /></div><div className="flex min-w-0 items-center justify-between gap-3 sm:justify-end"><label className="flex items-center gap-2 text-xs text-slate-400"><SlidersHorizontal className="h-4 w-4 shrink-0" /><select aria-label="Account status" value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); setUserPage(1); }} className="min-h-11 min-w-0 rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-3 text-xs"><option value="ALL">All accounts</option><option value="ACTIVE">Active</option><option value="RESTRICTED">Restricted</option><option value="BANNED">Banned</option></select></label><span className="shrink-0 text-[10px] text-slate-500">{userTotal.toLocaleString()} users</span></div></div>
          {busy ? <Loading /> : users.length === 0 ? <Empty text="No users match this search." /> : <>
            <div className="grid gap-3 p-3 xl:hidden">{users.map((u) => <article key={u.id} className="rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] p-3.5"><div className="flex items-start justify-between gap-3"><button className="min-w-0 text-left" onClick={() => openUser(u.id)}><div className="break-words text-sm font-bold text-white">{u.nickName || u.nickname || `User #${u.id}`}</div><div className="mt-1 break-all text-[11px] text-slate-500">#{u.id} · {u.mobile || u.email || '—'}</div></button><Status value={u.status} /></div><div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--casino-border)] pt-3"><div><div className="text-[10px] text-slate-500">{u.role === 'SUPER_ADMIN' ? 'Super Admin' : u.role === 'ADMIN' ? 'Administrator' : 'Customer'} · Wallet balance</div><div className="mt-1 font-mono text-sm font-bold text-emerald-200">{money(u.balance ?? ((u.wallet?.cashBalance || u.cash || 0) + (u.wallet?.bonusBalance || u.bonus || 0)))}</div></div><div className="text-right text-[10px] text-slate-500">Joined<br />{dateTime(u.createdAt)}</div></div><div className="mt-3 grid grid-cols-2 gap-2"><button onClick={() => openUser(u.id)} className="min-h-11 rounded-lg border border-[var(--casino-border)] px-3 py-2 font-bold text-slate-300">Profile</button>{user?.role === 'SUPER_ADMIN' && <button onClick={() => updateRole(u)} className="min-h-11 rounded-lg bg-amber-400/10 px-3 py-2 font-bold text-amber-200">Change role</button>}<button onClick={() => updateStatus(u, u.status === 'ACTIVE' ? 'RESTRICTED' : 'ACTIVE')} className={`col-span-2 min-h-11 rounded-lg px-3 py-2 font-bold ${u.status === 'ACTIVE' ? 'bg-amber-400/10 text-amber-200' : 'bg-emerald-400/10 text-emerald-200'}`}>{u.status === 'ACTIVE' ? 'Deactivate' : 'Activate'}</button></div></article>)}</div>
            <div className="hidden overflow-x-auto xl:block"><table className="ops-users w-full min-w-[900px] text-left text-xs"><thead className="bg-[var(--casino-surface)] text-[10px] uppercase tracking-wider text-slate-500"><tr>{['User','Role','Wallet balance','Joined','Status','Actions'].map(x => <th key={x} className="px-4 py-3">{x}</th>)}</tr></thead><tbody className="divide-y divide-[#202b3c]">{users.map((u) => <tr key={u.id} className="hover:bg-white/[.02]"><td className="px-4 py-3"><button className="text-left" onClick={() => openUser(u.id)}><div className="font-bold text-white">{u.nickName || u.nickname || `User #${u.id}`}</div><div className="mt-1 text-[10px] text-slate-500">#{u.id} · {u.mobile || u.email || '—'}</div></button></td><td className="px-4 py-3"><Status value={u.role === 'PLAYER' ? 'CUSTOMER' : u.role} /></td><td className="px-4 py-3 font-mono font-bold text-emerald-200">{money(u.balance ?? ((u.wallet?.cashBalance || u.cash || 0) + (u.wallet?.bonusBalance || u.bonus || 0)))}</td><td className="px-4 py-3 text-slate-400">{dateTime(u.createdAt)}</td><td className="px-4 py-3"><Status value={u.status} /></td><td className="px-4 py-3"><div className="flex gap-1.5"><button onClick={() => openUser(u.id)} className="min-h-10 rounded-lg border border-[var(--casino-border)] px-2.5 py-1.5 font-bold text-slate-300">Profile</button>{user?.role === 'SUPER_ADMIN' && <button onClick={() => updateRole(u)} className="min-h-10 rounded-lg bg-amber-400/10 px-2.5 py-1.5 font-bold text-amber-200">Change role</button>}<button onClick={() => updateStatus(u, u.status !== 'ACTIVE' ? 'ACTIVE' : 'RESTRICTED')} className="min-h-10 rounded-lg bg-emerald-400/10 px-2.5 py-1.5 font-bold text-emerald-200">{u.status !== 'ACTIVE' ? 'Activate' : 'Deactivate'}</button></div></td></tr>)}</tbody></table></div>
            <div className="flex flex-col gap-3 border-t border-[var(--casino-border)] p-3 text-[10px] text-slate-500 sm:flex-row sm:items-center sm:justify-between"><span>Page {userPage} of {Math.max(1, Math.ceil(userTotal / 50))}</span><div className="grid grid-cols-2 gap-2 sm:flex"><button disabled={userPage <= 1} onClick={() => setUserPage(p => p - 1)} className="min-h-11 rounded-lg border border-[var(--casino-border)] px-3 py-2 font-bold disabled:opacity-40">Previous</button><button disabled={userPage >= Math.ceil(userTotal / 50)} onClick={() => setUserPage(p => p + 1)} className="min-h-11 rounded-lg border border-[var(--casino-border)] px-3 py-2 font-bold disabled:opacity-40">Next</button></div></div>
          </>}
        </section>}

        {section === 'Payment Methods' && <section className="space-y-4">
          <div className={`${panel} flex flex-wrap items-center justify-between gap-3 p-4`}><div><h2 className="font-extrabold">Deposit payment methods</h2><p className="mt-1 text-[10px] text-slate-500">Only enabled methods appear on the user Deposit page.</p></div><button onClick={() => setEditingPaymentMethod(null)} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-amber-300 px-4 py-2.5 text-xs font-black text-[#101713]"><CreditCard className="h-4 w-4" />Add method</button></div>
          {busy ? <section className={panel}><Loading /></section> : paymentMethods.length === 0 ? <section className={panel}><Empty text="No payment methods configured. Add a verified UPI or bank method to accept deposits." /></section> : <div className="grid gap-3 xl:grid-cols-2">{paymentMethods.map((method) => <article key={method.id} className={`${panel} min-w-0 p-4`}><div className="flex items-start gap-3"><div className="grid h-11 w-11 shrink-0 place-items-center overflow-hidden rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)]">{method.logoUrl ? <img src={method.logoUrl} alt="" className="h-full w-full object-contain" /> : <CreditCard className="h-5 w-5 text-amber-300" />}</div><div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-2"><h3 className="break-words font-extrabold">{method.name}</h3><Status value={method.isActive ? 'ACTIVE' : 'DISABLED'} /><span className="rounded-full bg-[var(--casino-surface)] px-2 py-1 text-[9px] font-bold text-slate-400">{method.type}</span></div><p className="mt-1 break-all font-mono text-[10px] text-slate-500">{method.code}</p></div></div><div className="mt-4 grid gap-2 text-xs sm:grid-cols-2"><Detail label="Deposit range" value={`${money(method.minAmount)} – ${money(method.maxAmount)}`} />{method.type === 'UPI' && <Detail label="UPI ID" value={method.upiId || '—'} />}{method.type === 'BANK' && <><Detail label="Account holder" value={method.accountHolder || '—'} /><Detail label="Bank" value={method.bankName || '—'} /><Detail label="Account number" value={method.accountNumber || '—'} /><Detail label="IFSC" value={method.ifscCode || '—'} /></>}{method.type === 'GATEWAY' && <Detail label="Gateway adapter" value={method.gatewayCode || '—'} />}{method.qrCodeUrl && <Detail label="QR image" value="Configured" />}</div>{method.instructions && <p className="mt-3 whitespace-pre-wrap break-words rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] p-3 text-xs leading-relaxed text-slate-300">{method.instructions}</p>}<div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-3"><button onClick={() => setEditingPaymentMethod(method)} className="min-h-11 rounded-xl border border-[var(--casino-border)] px-3 py-2 text-xs font-bold text-slate-200">Edit</button><button onClick={() => changePaymentMethodStatus(method)} className="min-h-11 rounded-xl bg-amber-300/10 px-3 py-2 text-xs font-bold text-amber-200">{method.isActive ? 'Disable' : 'Enable'}</button><button onClick={() => removePaymentMethod(method)} className="col-span-2 min-h-11 rounded-xl border border-rose-400/25 px-3 py-2 text-xs font-bold text-rose-200 sm:col-span-1">Delete</button></div></article>)}</div>}
        </section>}

        {section === 'Payments' && <section className={`${panel} overflow-hidden`}><div className="flex flex-col items-stretch justify-between gap-3 border-b border-[var(--casino-border)] p-3 sm:flex-row sm:items-center sm:p-4"><div><h2 className="font-extrabold">Payment orders</h2><p className="mt-1 text-[10px] text-slate-500">Deposit requests and withdrawal reviews</p></div><div className="grid grid-cols-2 gap-2 sm:flex"><button onClick={() => setPaymentKind('DEPOSITS')} className={`min-h-11 rounded-lg px-3 py-2 text-xs font-bold ${paymentKind === 'DEPOSITS' ? 'bg-amber-300 text-[#101713]' : 'bg-[var(--casino-surface)] text-slate-300'}`}>Deposits</button><button onClick={() => setPaymentKind('WITHDRAWALS')} className={`min-h-11 rounded-lg px-3 py-2 text-xs font-bold ${paymentKind === 'WITHDRAWALS' ? 'bg-amber-300 text-[#101713]' : 'bg-[var(--casino-surface)] text-slate-300'}`}>Withdrawals</button></div></div>
          {paymentKind === 'WITHDRAWALS' ? <>
            <div className="ops-withdraw-filters grid grid-cols-2 items-center gap-2 border-b border-[var(--casino-border)] p-3 sm:flex sm:flex-wrap sm:gap-2 sm:p-4">
              <input aria-label="Search withdrawals" value={withdrawalSearch} onChange={(e) => setWithdrawalSearch(e.target.value)} placeholder="Search user ID or withdrawal ID" className={`${inputClass} col-span-2 min-h-11 sm:col-span-1 sm:max-w-sm`} />
              <select aria-label="Withdrawal status" value={withdrawalFilter} onChange={(e) => setWithdrawalFilter(e.target.value)} className="min-h-11 min-w-0 rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-2 sm:px-3 text-xs"><option value="PENDING">Pending</option><option value="APPROVED">Approved</option><option value="PROCESSING">Processing</option><option value="PAID">Paid</option><option value="REJECTED">Rejected</option><option value="FAILED">Failed</option><option value="ALL">All statuses</option></select>
              <select aria-label="Payout method" value={withdrawalMethod} onChange={(e) => setWithdrawalMethod(e.target.value)} className="min-h-11 min-w-0 rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-2 sm:px-3 text-xs"><option value="ALL">All methods</option><option value="UPI">UPI</option><option value="BANK">Bank</option></select>
              <input aria-label="From date" type="date" value={withdrawalFrom} onChange={(e) => setWithdrawalFrom(e.target.value)} className="min-h-11 min-w-0 rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-2 sm:px-3 text-xs" />
              <input aria-label="To date" type="date" value={withdrawalTo} onChange={(e) => setWithdrawalTo(e.target.value)} className="min-h-11 min-w-0 rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-2 sm:px-3 text-xs" />
              <span className="col-span-2 text-xs text-amber-200 sm:ml-auto sm:col-span-1">{withdrawals.filter(w => w.status === 'IN_REVIEW').length} awaiting review</span>
            </div>
            {busy ? <Loading /> : withdrawals.length === 0 ? <Empty text="No withdrawals match these filters." /> : <><div className="grid gap-3 p-3 xl:hidden">{withdrawals.map(w => <article key={w.orderId} className="rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] p-3.5"><div className="flex items-start justify-between gap-3"><div className="min-w-0"><div className="break-all font-mono text-xs font-bold">{w.orderId}</div><div className="mt-1 text-[11px] text-slate-500">#{w.userId} · {w.username || w.userPhone || "Player"}</div></div><Status value={w.status === "IN_REVIEW" ? "PENDING" : w.status} /></div><div className="mt-3 flex items-center justify-between gap-2 border-t border-[var(--casino-border)] pt-3"><span className="text-[10px] text-slate-500">{w.payoutDestination?.type === "BANK" ? `${w.payoutDestination.bankName || "Bank"} · ${w.payoutDestination.accountNumber} · ${w.payoutDestination.ifsc}` : w.payoutDestination?.upiId || "UPI"}</span><span className="shrink-0 font-mono font-bold text-emerald-200">{money(w.amount)}</span></div><div className="mt-2 text-[10px] text-slate-500">Requested {dateTime(w.createdAt)}</div><div className="mt-3 grid grid-cols-2 gap-2"><button onClick={() => viewWithdrawal(w)} className="min-h-11 rounded-lg border border-[var(--casino-border)] px-2 py-2 font-bold text-slate-300">View</button>{w.status === "IN_REVIEW" && <><button onClick={() => reviewWithdrawal(w, false)} className="min-h-11 rounded-lg border border-rose-400/30 px-2 py-2 font-bold text-rose-200">Reject</button><button onClick={() => reviewWithdrawal(w, true)} className="min-h-11 rounded-lg bg-emerald-300 px-2 py-2 font-black text-[#101713]">Approve</button></>}{w.status === "APPROVED" && <button onClick={() => processWithdrawal(w)} className="min-h-11 rounded-lg bg-amber-300 px-2 py-2 font-black text-[#101713]">Process</button>}{["APPROVED", "PROCESSING"].includes(w.status) && <><button onClick={() => markWithdrawalPaid(w)} className="min-h-11 rounded-lg bg-amber-300 px-2 py-2 font-black text-[#101713]">Mark paid</button><button onClick={() => failWithdrawal(w)} className="min-h-11 rounded-lg border border-rose-400/30 px-2 py-2 font-bold text-rose-200">Failed / refund</button></>}</div></article>)}</div><div className="hidden overflow-x-auto xl:block"><table className="w-full min-w-[950px] text-left text-xs"><thead className="bg-[var(--casino-surface)] text-[10px] uppercase tracking-wider text-slate-500"><tr>{['Withdrawal / User','Amount','Destination','Requested','Status','Actions'].map(x => <th key={x} className="px-4 py-3">{x}</th>)}</tr></thead><tbody className="divide-y divide-[#202b3c]">{withdrawals.map(w => <tr key={w.orderId} className="hover:bg-white/[.02]"><td className="px-4 py-3"><div className="font-mono font-bold">{w.orderId}</div><div className="mt-1 text-[10px] text-slate-500">#{w.userId} · {w.username || w.userPhone || 'Player'}</div></td><td className="px-4 py-3 font-mono font-bold text-emerald-200">{money(w.amount)}</td><td className="px-4 py-3 text-slate-300">{w.payoutDestination?.type} · {w.payoutDestination?.type === 'BANK' ? `${w.payoutDestination.bankName || ''} ${w.payoutDestination.accountNumber} · ${w.payoutDestination.ifsc}` : w.payoutDestination?.upiId}</td><td className="px-4 py-3 text-slate-400">{dateTime(w.createdAt)}</td><td className="px-4 py-3"><Status value={w.status === 'IN_REVIEW' ? 'PENDING' : w.status} /></td><td className="px-4 py-3"><div className="flex gap-1.5"><button onClick={() => viewWithdrawal(w)} className="rounded-lg border border-[var(--casino-border)] px-2.5 py-1.5 font-bold text-slate-300">View</button>{w.status === 'IN_REVIEW' && <><button onClick={() => reviewWithdrawal(w, false)} className="rounded-lg border border-rose-400/30 px-2.5 py-1.5 font-bold text-rose-200">Reject</button><button onClick={() => reviewWithdrawal(w, true)} className="rounded-lg bg-emerald-300 px-2.5 py-1.5 font-black text-[#101713]">Approve</button></>}{w.status === 'APPROVED' && <button onClick={() => processWithdrawal(w)} className="rounded-lg bg-amber-300 px-2.5 py-1.5 font-black text-[#101713]">Process</button>}{['APPROVED', 'PROCESSING'].includes(w.status) && <><button onClick={() => markWithdrawalPaid(w)} className="rounded-lg bg-amber-300 px-2.5 py-1.5 font-black text-[#101713]">Mark paid</button><button onClick={() => failWithdrawal(w)} className="rounded-lg border border-rose-400/30 px-2.5 py-1.5 font-bold text-rose-200">Failed / refund</button></>}</div></td></tr>)}</tbody></table></div></>}
          </> : <>
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--casino-border)] px-3 py-3 sm:px-4"><span className="text-[10px] text-slate-500">{paymentTotal.toLocaleString()} payment {paymentTotal === 1 ? 'order' : 'orders'}</span><select aria-label="Payment status" value={paymentFilter} onChange={(e) => { setPaymentFilter(e.target.value); setPaymentPage(1); }} className="min-h-11 rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-3 py-2.5 text-xs"><option value="ALL">All statuses</option><option value="PENDING">Pending</option><option value="APPROVED">Approved</option><option value="REJECTED">Rejected</option></select></div>
          {busy ? <Loading /> : deposits.length === 0 ? <Empty text="No payment orders found." /> : <><div className="grid gap-3 p-3 xl:hidden">{deposits.map(p => <article key={p.orderId} className="rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] p-3.5"><button onClick={() => setSelectedPayment(p)} className="block min-h-11 w-full text-left"><div className="break-all font-mono text-xs font-bold text-white">{p.orderId}</div><div className="mt-1 text-[11px] text-slate-500">#{p.userId} · {p.username || p.userPhone || "Player"}</div></button><div className="mt-3 flex items-start justify-between gap-2 border-t border-[var(--casino-border)] pt-3"><div className="min-w-0"><div className="break-all font-mono text-xs text-amber-200">{p.utrNumber || "Not submitted"}</div><div className="mt-1 text-[10px] text-slate-500">{p.payChannel} · {dateTime(p.utrSubmittedAt || p.createdAt)} · {ageLabel(p.createdAt)} old</div></div><div className="shrink-0 text-right"><div className="font-mono font-bold text-emerald-200">{money(p.amount)}</div><div className="mt-2"><Status value={p.status} /></div></div></div><div className="mt-3 grid grid-cols-2 gap-2"><button onClick={() => setSelectedPayment(p)} className="min-h-11 rounded-lg border border-[var(--casino-border)] px-3 py-2 font-bold text-slate-300">Details</button>{p.status === "PENDING" && p.utrNumber && <button onClick={() => reviewPayment(p, true)} className="min-h-11 rounded-lg bg-emerald-400 px-3 py-2 font-extrabold text-[#101713]">Approve</button>}</div></article>)}</div><div className="hidden overflow-x-auto xl:block"><table className="ops-deposits w-full min-w-[900px] text-left text-xs"><thead className="bg-[var(--casino-surface)] text-[10px] uppercase tracking-wider text-slate-500"><tr>{['Order / User','Amount','UTR / Channel','Submitted','Age','Status','Actions'].map(x => <th key={x} className="px-4 py-3">{x}</th>)}</tr></thead><tbody className="divide-y divide-[#202b3c]">{deposits.map((p) => <tr key={p.orderId} className="hover:bg-white/[.02]"><td className="px-4 py-3"><button onClick={() => setSelectedPayment(p)} className="text-left"><div className="font-mono font-bold text-white">{p.orderId}</div><div className="mt-1 text-[10px] text-slate-500">#{p.userId} · {p.username || p.userPhone || 'Player'}</div></button></td><td className="px-4 py-3 font-mono font-bold text-emerald-200">{money(p.amount)}</td><td className="px-4 py-3"><div className="font-mono text-amber-200">{p.utrNumber || 'Not submitted'}</div><div className="mt-1 text-[10px] text-slate-500">{p.payChannel}</div></td><td className="px-4 py-3 text-slate-400">{dateTime(p.utrSubmittedAt || p.createdAt)}</td><td className="px-4 py-3 text-slate-300">{ageLabel(p.createdAt)}</td><td className="px-4 py-3"><Status value={p.status} /></td><td className="px-4 py-3"><button onClick={() => setSelectedPayment(p)} className="rounded-lg border border-[var(--casino-border)] px-2.5 py-1.5 font-bold text-slate-300">Details</button>{p.status === 'PENDING' && p.utrNumber && <button onClick={() => reviewPayment(p, true)} className="ml-1.5 rounded-lg bg-emerald-400 px-2.5 py-1.5 font-extrabold text-[#101713]">Approve</button>}</td></tr>)}</tbody></table></div><div className="flex flex-col gap-3 border-t border-[var(--casino-border)] p-3 text-[10px] text-slate-500 sm:flex-row sm:items-center sm:justify-between"><span>Page {paymentPage} of {Math.max(1, Math.ceil(paymentTotal / 50))}</span><div className="grid grid-cols-2 gap-2 sm:flex"><button disabled={paymentPage <= 1} onClick={() => setPaymentPage(p => p - 1)} className="min-h-11 rounded-lg border border-[var(--casino-border)] px-3 py-2 font-bold disabled:opacity-40">Previous</button><button disabled={paymentPage >= Math.ceil(paymentTotal / 50)} onClick={() => setPaymentPage(p => p + 1)} className="min-h-11 rounded-lg border border-[var(--casino-border)] px-3 py-2 font-bold disabled:opacity-40">Next</button></div></div></>}
          </>}
        </section>}

        {section === 'Market Analysis' && <div className="space-y-5">
          <section className={`${panel} flex flex-wrap items-end justify-between gap-3 p-4`}>
            <div><h2 className="font-extrabold">Recorded market activity</h2><p className="mt-1 text-[10px] text-slate-500">Settled wagers and exchange activity</p></div>
            <div className="ops-dates flex flex-wrap items-end gap-2"><label className="text-[10px] text-slate-400">From<input type="date" value={marketFrom} max={marketTo} onChange={(e) => setMarketFrom(e.target.value)} className={`${inputClass} mt-1 block w-auto`} /></label><label className="text-[10px] text-slate-400">To<input type="date" value={marketTo} min={marketFrom} onChange={(e) => setMarketTo(e.target.value)} className={`${inputClass} mt-1 block w-auto`} /></label><button onClick={() => loadMarketReport().catch((e) => setNotice(e.message || 'Could not load Market Analysis'))} className="rounded-xl bg-amber-300 px-4 py-2.5 text-xs font-black text-[#101713]">Apply</button></div>
          </section>
          {busy || !marketReport ? <section className={panel}><Loading /></section> : <>
            <section className="ops-totals grid grid-cols-2 gap-3 xl:grid-cols-4">{[
              ['Settled wagers', marketReport.totals.settledBets.toLocaleString('en-IN')], ['Stake volume', money(marketReport.totals.stake)], ['Player payouts', money(marketReport.totals.payout)], ['Gross gaming revenue', money(marketReport.totals.grossGamingRevenue)],
            ].map(([label, value]) => <div key={label} className={`${panel} p-4`}><div className="text-[11px] font-bold text-slate-400">{label}</div><div className="mt-3 text-lg font-black tabular-nums sm:text-xl">{value}</div></div>)}</section>
            <section className={`${panel} overflow-hidden`}><div className="border-b border-[var(--casino-border)] p-4"><h2 className="font-extrabold">Product performance</h2><p className="mt-1 text-[10px] text-slate-500">Revenue is stake minus payout, except Cricket uses recorded settlement P/L.</p></div><div className="divide-y divide-[var(--casino-border)] md:hidden">{marketReport.products.map((row) => <article key={row.name} className="p-4"><div className="flex items-center justify-between gap-3"><h3 className="font-extrabold">{row.name}</h3><span className="text-[10px] text-slate-400">{row.settledBets.toLocaleString('en-IN')} bets</span></div><div className="mt-3 grid grid-cols-2 gap-2"><Detail label="Stake" value={money(row.stake)} /><Detail label="Payout" value={money(row.payout)} /><div className="col-span-2"><Detail label="Revenue" value={money(row.revenue)} /></div></div></article>)}</div><div className="hidden overflow-x-auto md:block"><table className="w-full min-w-[620px] text-left text-xs"><thead className="bg-[var(--casino-surface)] text-[10px] uppercase tracking-wide text-slate-500"><tr><th className="px-4 py-3">Product</th><th className="px-4 py-3 text-right">Settled bets</th><th className="px-4 py-3 text-right">Stake</th><th className="px-4 py-3 text-right">Payout</th><th className="px-4 py-3 text-right">Revenue</th></tr></thead><tbody className="divide-y divide-[var(--casino-border)]">{marketReport.products.map((row) => <tr key={row.name}><td className="px-4 py-3 font-bold">{row.name}</td><td className="px-4 py-3 text-right">{row.settledBets.toLocaleString('en-IN')}</td><td className="px-4 py-3 text-right tabular-nums">{money(row.stake)}</td><td className="px-4 py-3 text-right tabular-nums">{money(row.payout)}</td><td className={`px-4 py-3 text-right font-black tabular-nums ${row.revenue < 0 ? 'text-rose-200' : 'text-emerald-200'}`}>{money(row.revenue)}</td></tr>)}</tbody></table></div></section>
            <section className="grid gap-4 xl:grid-cols-3"><div className={`${panel} p-4`}><h3 className="text-sm font-extrabold">Cashier activity</h3><div className="mt-3 space-y-2 text-xs"><Detail label="Approved deposits" value={`${marketReport.payments.approvedDeposits.toLocaleString('en-IN')} · ${money(marketReport.payments.depositAmount)}`} /><Detail label="Paid withdrawals" value={`${marketReport.payments.paidWithdrawals.toLocaleString('en-IN')} · ${money(marketReport.payments.withdrawalAmount)}`} /></div></div><div className={`${panel} p-4`}><h3 className="text-sm font-extrabold">Exchange activity</h3><div className="mt-3 space-y-2 text-xs"><Detail label="Recorded fills / matched volume" value={`${marketReport.exchange.fills.toLocaleString('en-IN')} · ${money(marketReport.exchange.matchedVolume)}`} /><Detail label="Commission ledger entries" value={`${marketReport.exchange.commissionEntries.toLocaleString('en-IN')} · ${money(marketReport.exchange.commissions)}`} /></div></div><div className={`${panel} p-4`}><h3 className="text-sm font-extrabold">Current exposure snapshot</h3><div className="mt-3 space-y-2 text-xs"><Detail label="Open exchange orders" value={marketReport.exchange.openOrders.toLocaleString('en-IN')} /><Detail label="Reserved liability" value={money(marketReport.exchange.reservedLiability)} /><Detail label="Current wallet balance" value={money(marketReport.currentWalletBalance)} /></div><p className="mt-2 text-[10px] text-slate-500">Open orders and wallet balance are current snapshots, not date-filtered.</p></div></section>
          </>}
        </div>}
        {section === 'Transactions' && <section className={`${panel} overflow-hidden`}><div className="border-b border-[var(--casino-border)] p-4"><h2 className="font-extrabold">Wallet transactions</h2><p className="mt-1 text-[10px] text-slate-500">Deposits, withdrawals, game outcomes and audited admin adjustments</p></div>{busy ? <Loading /> : <TransactionRows rows={transactions} onUser={openUser} />}</section>}
      </div>
    </div>

    {selectedUser && <Modal title={`User #${selectedUser.userId} · ${selectedUser.nickname || 'Player'}`} onClose={() => setSelectedUser(null)}><div className="space-y-4"><div className="grid grid-cols-2 gap-2 text-xs"><Detail label="Mobile" value={selectedUser.mobile || '—'} /><Detail label="Email" value={selectedUser.email || '—'} /><Detail label="Role" value={selectedUser.role === 'SUPER_ADMIN' ? 'Super Admin' : selectedUser.role === 'ADMIN' ? 'Admin' : 'Customer'} /><Detail label="Status" value={selectedUser.status} /><Detail label="Joined" value={dateTime(selectedUser.createdAt)} /></div>{user?.role === 'SUPER_ADMIN' && <button onClick={() => updateRole({ id: selectedUser.userId, role: selectedUser.role, nickName: selectedUser.nickname, status: selectedUser.status } as AdminUserItem)} className="w-full rounded-xl border border-amber-300/20 bg-amber-300/10 py-2.5 text-xs font-black text-amber-100">Change role</button>}<div className="grid grid-cols-2 gap-2">{[['Cash', selectedUser.wallet?.cashBalance], ['Bonus', selectedUser.wallet?.bonusBalance], ['Total deposited', selectedUser.wallet?.totalDeposited], ['Withdrawn', selectedUser.wallet?.totalWithdrawn]].map(([label, val]) => <div key={label} className="rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] p-3"><div className="text-[10px] text-slate-500">{label}</div><div className="mt-1 font-black">{money(Number(val))}</div></div>)}</div>{selectedUser.userId !== user?.userId && <button onClick={adjustWallet} className="w-full rounded-xl bg-amber-300 py-2.5 text-xs font-black text-[#08111b]">Adjust cash wallet</button>}<h3 className="pt-2 text-sm font-extrabold">Recent transactions</h3><TransactionRows compact rows={selectedUser.transactions || []} onUser={openUser} /></div></Modal>}
    {selectedPayment && <Modal title="Payment request details" onClose={() => setSelectedPayment(null)}><div className="space-y-3 text-xs"><Detail label="Order ID" value={selectedPayment.orderId} /><Detail label="User" value={`#${selectedPayment.userId} · ${selectedPayment.username || selectedPayment.userPhone || 'Player'}`} /><Detail label="Amount" value={`${selectedPayment.currency || 'INR'} ${money(selectedPayment.amount)}`} /><Detail label="Payment channel" value={selectedPayment.payChannel} /><Detail label="UTR / transaction ID" value={selectedPayment.utrNumber || 'Not submitted'} /><Detail label="Gateway reference" value={selectedPayment.gatewayReference || '—'} /><Detail label="Created" value={dateTime(selectedPayment.createdAt)} /><Detail label="UTR submitted" value={dateTime(selectedPayment.utrSubmittedAt)} /><Detail label="Approved at" value={dateTime(selectedPayment.confirmedAt)} /><Detail label="Expires" value={dateTime(selectedPayment.expireTime)} /><Detail label="Status" value={selectedPayment.status} />{selectedPayment.reviewRemark && <Detail label="Admin remark" value={selectedPayment.reviewRemark} />}{selectedPayment.status === 'PENDING' && <div className="grid grid-cols-2 gap-2 pt-2"><button onClick={() => reviewPayment(selectedPayment, false)} className="rounded-xl border border-rose-400/30 bg-rose-400/10 py-2.5 font-black text-rose-200">Reject with remark</button><button disabled={!selectedPayment.utrNumber} onClick={() => reviewPayment(selectedPayment, true)} className="rounded-xl bg-emerald-300 py-2.5 font-black text-[#101713] disabled:cursor-not-allowed disabled:opacity-40">{selectedPayment.utrNumber ? 'Verify & approve' : 'UTR required to approve'}</button></div>}</div></Modal>}
    {selectedWithdrawal && <Modal title="Withdrawal request details" onClose={() => setSelectedWithdrawal(null)}><div className="space-y-3 text-xs"><Detail label="Withdrawal ID" value={selectedWithdrawal.orderId} /><Detail label="User" value={`#${selectedWithdrawal.userId} · ${selectedWithdrawal.username || 'Player'} · ${selectedWithdrawal.userPhone || ''}`} /><Detail label="Email" value={selectedWithdrawal.userEmail || '—'} /><Detail label="Role / account created" value={`${selectedWithdrawal.userRole || '—'} · ${dateTime(selectedWithdrawal.userCreatedAt)}`} /><Detail label="Amount" value={money(selectedWithdrawal.amount)} /><Detail label="Available wallet balance at request" value={money(selectedWithdrawal.availableBalance)} /><Detail label="Requested" value={dateTime(selectedWithdrawal.createdAt)} /><Detail label="Status" value={selectedWithdrawal.status} />{selectedWithdrawal.payoutDestination?.type === 'BANK' ? <><Detail label="Account holder" value={selectedWithdrawal.payoutDestination.holder} /><Detail label="Bank" value={selectedWithdrawal.payoutDestination.bankName || '—'} /><Detail label="Account number" value={selectedWithdrawal.payoutDestination.accountNumber || '—'} /><Detail label="IFSC" value={selectedWithdrawal.payoutDestination.ifsc || '—'} /></> : <Detail label="UPI ID" value={selectedWithdrawal.payoutDestination?.upiId || '—'} />}{selectedWithdrawal.rejectionReason && <Detail label="Rejection reason" value={selectedWithdrawal.rejectionReason} />}</div></Modal>}
    {editingPaymentMethod !== undefined && <PaymentMethodEditor method={editingPaymentMethod} onClose={() => setEditingPaymentMethod(undefined)} onSave={savePaymentMethod} />}
    {confirmAction && <Modal title="Confirm administrator action" onClose={() => finishVerification(null)}>
      <form className="space-y-4" onSubmit={event => {
        event.preventDefault();
        const values = new FormData(event.currentTarget);
        finishVerification({ password: String(values.get('password')), code: String(values.get('code')) });
      }}>
        <label className="block">Password<input className={inputClass} name="password" type="password" autoComplete="current-password" required /></label>
        <label className="block">Authenticator code<input className={inputClass} name="code" inputMode="numeric" pattern="[0-9]{6}" maxLength={6} autoComplete="one-time-code" required /></label>
        <button type="submit" className="w-full rounded-xl bg-amber-300 py-2.5 font-bold text-slate-950">Confirm action</button>
      </form>
    </Modal>}
  </div>;
};

function Status({ value }: { value: string }) { const color = (value === 'ADMIN' || value === 'SUPER_ADMIN') ? 'bg-amber-300/10 text-amber-100' : value === 'CUSTOMER' ? 'bg-slate-300/10 text-slate-200' : value === 'ACTIVE' || value === 'APPROVED' || value === 'SUCCESS' || value === 'COMPLETED' ? 'bg-emerald-300/10 text-emerald-200' : value === 'PENDING' || value === 'IN_REVIEW' || value === 'RESTRICTED' ? 'bg-amber-300/10 text-amber-200' : 'bg-rose-300/10 text-rose-200'; return <span className={`ops-status rounded-full px-2.5 py-1 text-[9px] font-extrabold uppercase tracking-wide ${color}`}>{value}</span>; }
type PaymentMethodFormState = { name: string; type: AdminPaymentMethodType; logoUrl: string; qrCodeUrl: string; instructions: string; upiId: string; accountHolder: string; bankName: string; accountNumber: string; ifscCode: string; minAmount: string; maxAmount: string; isActive: boolean };
function PaymentMethodEditor({ method, onClose, onSave }: { method: AdminPaymentMethod | null; onClose: () => void; onSave: (input: AdminPaymentMethodInput) => Promise<void> }) {
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState<PaymentMethodFormState>(() => ({
    name: method?.name || '', type: method?.type || 'UPI', logoUrl: method?.logoUrl || '', qrCodeUrl: method?.qrCodeUrl || '',
    instructions: method?.instructions || '', upiId: method?.upiId || '', accountHolder: method?.accountHolder || '',
    bankName: method?.bankName || '', accountNumber: method?.accountNumber || '', ifscCode: method?.ifscCode || '',
    minAmount: String(method?.minAmount ?? 100), maxAmount: String(method?.maxAmount ?? 50000), isActive: method?.isActive ?? true,
  }));
  const update = (key: keyof PaymentMethodFormState, value: string | boolean) => setForm((current) => ({ ...current, [key]: value }));
  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    const input: AdminPaymentMethodInput = {
      name: form.name.trim(), type: form.type, logoUrl: form.logoUrl.trim() || null, qrCodeUrl: form.qrCodeUrl.trim() || null,
      instructions: form.instructions.trim() || null, upiId: form.type === 'UPI' ? form.upiId.trim() || null : null,
      accountHolder: form.type === 'BANK' ? form.accountHolder.trim() || null : null,
      bankName: form.type === 'BANK' ? form.bankName.trim() || null : null,
      accountNumber: form.type === 'BANK' ? form.accountNumber.trim() || null : null,
      ifscCode: form.type === 'BANK' ? form.ifscCode.trim().toUpperCase() || null : null,
      gatewayCode: form.type === 'GATEWAY' ? 'STUB_GATEWAY' : null,
      minAmount: Number(form.minAmount), maxAmount: Number(form.maxAmount), isActive: form.isActive,
    };
    setSaving(true);
    try { await onSave(input); } finally { setSaving(false); }
  };
  const field = 'min-h-11 w-full rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-3 py-2.5 text-sm text-slate-100 outline-none focus:border-amber-400/60';
  return <Modal title={method ? 'Edit payment method' : 'Add payment method'} onClose={onClose}><form onSubmit={submit} className="space-y-4">
    <div className="grid gap-3 sm:grid-cols-2"><label className="space-y-1 text-xs text-slate-400"><span>Method name</span><input required minLength={2} maxLength={100} value={form.name} onChange={(e) => update('name', e.target.value)} className={field} placeholder="e.g. Primary UPI" /></label><label className="space-y-1 text-xs text-slate-400"><span>Method type</span><select value={form.type} onChange={(e) => update('type', e.target.value as AdminPaymentMethodType)} className={field}><option value="UPI">UPI</option><option value="BANK">Bank transfer</option><option value="GATEWAY">Payment gateway</option></select></label></div>
    {form.type === 'UPI' && <label className="block space-y-1 text-xs text-slate-400"><span>UPI ID</span><input required maxLength={128} value={form.upiId} onChange={(e) => update('upiId', e.target.value)} className={field} placeholder="merchant@bank" /></label>}
    {form.type === 'BANK' && <div className="grid gap-3 sm:grid-cols-2"><label className="space-y-1 text-xs text-slate-400"><span>Account holder</span><input required maxLength={100} value={form.accountHolder} onChange={(e) => update('accountHolder', e.target.value)} className={field} /></label><label className="space-y-1 text-xs text-slate-400"><span>Bank name</span><input required maxLength={100} value={form.bankName} onChange={(e) => update('bankName', e.target.value)} className={field} /></label><label className="space-y-1 text-xs text-slate-400"><span>Account number</span><input required inputMode="numeric" minLength={8} maxLength={34} value={form.accountNumber} onChange={(e) => update('accountNumber', e.target.value.replace(/\D/g, '').slice(0, 34))} className={field} /></label><label className="space-y-1 text-xs text-slate-400"><span>IFSC</span><input required minLength={11} maxLength={11} value={form.ifscCode} onChange={(e) => update('ifscCode', e.target.value.toUpperCase().slice(0, 11))} className={field} placeholder="ABCD0123456" /></label></div>}
    {form.type === 'GATEWAY' && <div className="rounded-xl border border-amber-300/20 bg-amber-300/5 p-3 text-xs leading-relaxed text-amber-100">Only the existing STUB_GATEWAY adapter is supported, and only when enabled in server configuration. Gateway secrets stay in server configuration and are never stored in this form.</div>}
    <div className="grid gap-3 sm:grid-cols-2"><label className="space-y-1 text-xs text-slate-400"><span>Logo URL (HTTPS or same-site path)</span><input maxLength={500} value={form.logoUrl} onChange={(e) => update('logoUrl', e.target.value)} className={field} placeholder="https://… or /images/…" /></label><label className="space-y-1 text-xs text-slate-400"><span>Payment QR image URL (optional)</span><input maxLength={255} value={form.qrCodeUrl} onChange={(e) => update('qrCodeUrl', e.target.value)} className={field} placeholder="https://… or /api/pay/deposit/qr/…" /></label></div>
    <label className="block space-y-1 text-xs text-slate-400"><span>Deposit instructions</span><textarea maxLength={2000} rows={3} value={form.instructions} onChange={(e) => update('instructions', e.target.value)} className={`${field} resize-y`} placeholder="Instructions shown to users before they submit a deposit" /></label>
    <div className="grid gap-3 sm:grid-cols-2"><label className="space-y-1 text-xs text-slate-400"><span>Minimum deposit (INR)</span><input required type="number" min="0.01" step="0.01" value={form.minAmount} onChange={(e) => update('minAmount', e.target.value)} className={field} /></label><label className="space-y-1 text-xs text-slate-400"><span>Maximum deposit (INR)</span><input required type="number" min="0.01" step="0.01" value={form.maxAmount} onChange={(e) => update('maxAmount', e.target.value)} className={field} /></label></div>
    <label className="flex min-h-11 items-center gap-2 text-xs font-bold text-slate-300"><input type="checkbox" checked={form.isActive} onChange={(e) => update('isActive', e.target.checked)} className="h-4 w-4 accent-amber-400" />Show this method on the Deposit page</label>
    <div className="grid grid-cols-2 gap-2 border-t border-[var(--casino-border)] pt-3"><button type="button" onClick={onClose} className="min-h-11 rounded-xl border border-[var(--casino-border)] px-3 py-2 text-xs font-bold text-slate-300">Cancel</button><button disabled={saving} type="submit" className="min-h-11 rounded-xl bg-amber-300 px-3 py-2 text-xs font-black text-[#101713] disabled:opacity-50">{saving ? 'Saving…' : method ? 'Save changes' : 'Create method'}</button></div>
  </form></Modal>;
}
function Loading() { return <div className="grid min-h-48 place-items-center text-xs text-slate-500"><span className="inline-flex items-center gap-2"><RefreshCw className="h-4 w-4 animate-spin" />Loading records…</span></div>; }
function Empty({ text }: { text: string }) { return <div className="grid min-h-48 place-items-center text-xs text-slate-500">{text}</div>; }
function Detail({ label, value }: { label: string; value: string }) { return <div className="flex items-start justify-between gap-3 rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-3 py-2.5"><span className="text-slate-500">{label}</span><span className="break-all text-right font-bold text-slate-200">{value}</span></div>; }
function TransactionRows({ rows, onUser, compact = false }: { rows: AdminTransactionItem[]; onUser: (id: number) => void; compact?: boolean }) { if (!rows.length) return <Empty text="No transactions recorded." />; return <div className="ops-transactions divide-y divide-[#202b3c]">{rows.map((r) => <div key={r.id} className={`flex items-center gap-3 px-4 ${compact ? 'py-2' : 'py-3'}`}><div className={`grid h-8 w-8 shrink-0 place-items-center rounded-xl ${r.amount < 0 ? 'bg-rose-400/10 text-rose-200' : 'bg-emerald-400/10 text-emerald-200'}`}>{r.amount < 0 ? <ArrowUpRight className="h-4 w-4" /> : <ArrowDownLeft className="h-4 w-4" />}</div><div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-2"><span className="text-[11px] font-extrabold">{r.type.replaceAll('_', ' ')}</span><Status value={r.status} /></div><button onClick={() => onUser(r.userId)} className="mt-1 block max-w-full truncate text-[10px] text-slate-500 hover:text-amber-200">#{r.userId} {r.username || ''} · {r.reference}</button></div><div className="shrink-0 text-right"><div className={`text-xs font-black tabular-nums ${r.amount < 0 ? 'text-rose-200' : 'text-emerald-200'}`}>{money(r.amount)}</div><div className="mt-1 text-[9px] text-slate-500">{dateTime(r.createdAt)}</div></div></div>)}</div>; }
function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  const ref = React.useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return <dialog ref={ref} aria-label={title} className="ops-dialog" onCancel={onClose}
    onClick={event => { if (event.target === ref.current) onClose(); }}>
    <div>
      <header>
        <h2>{title}</h2>
        <button aria-label="Close dialog" onClick={onClose}><X size={19}/></button>
      </header>
      {children}
    </div>
  </dialog>;
}
