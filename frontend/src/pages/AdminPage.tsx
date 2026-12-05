import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Activity, ArrowDownLeft, ArrowUpRight, BadgeIndianRupee, Check, ChevronRight, CircleDollarSign, Clock3, LayoutDashboard, LogOut, Menu, RefreshCw, Search, ShieldCheck, SlidersHorizontal, UserRound, Users, Wallet, X } from 'lucide-react';
import { adminService, AdminDepositItem, AdminTransactionItem, AdminUserItem, AdminWithdrawalItem } from '../services/adminService';
import { SystemStats } from '../types';

type Section = 'Overview' | 'Users' | 'Payments' | 'Transactions';
const money = (n?: number) => `₹${Number(n || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const dateTime = (v?: string) => v ? new Date(v).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' }) : '—';
const panel = 'rounded-2xl border border-[var(--casino-border)] bg-[var(--casino-raised)]';
const inputClass = 'w-full rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-3.5 py-2.5 text-sm text-slate-100 outline-none placeholder:text-slate-500 focus:border-amber-400/60';

export const AdminPage: React.FC = () => {
  const [section, setSection] = useState<Section>('Overview');
  const [stats, setStats] = useState<SystemStats | null>(null);
  const [users, setUsers] = useState<AdminUserItem[]>([]);
  const [deposits, setDeposits] = useState<AdminDepositItem[]>([]);
  const [withdrawals, setWithdrawals] = useState<AdminWithdrawalItem[]>([]);
  const [paymentKind, setPaymentKind] = useState<'DEPOSITS' | 'WITHDRAWALS'>('DEPOSITS');
  const [withdrawalFilter, setWithdrawalFilter] = useState('PENDING');
  const [withdrawalSearch, setWithdrawalSearch] = useState('');
  const [withdrawalMethod, setWithdrawalMethod] = useState('ALL');
  const [withdrawalFrom, setWithdrawalFrom] = useState('');
  const [withdrawalTo, setWithdrawalTo] = useState('');
  const [selectedWithdrawal, setSelectedWithdrawal] = useState<any>(null);
  const [transactions, setTransactions] = useState<AdminTransactionItem[]>([]);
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
  const loadWithdrawals = useCallback(async () => { setBusy(true); try { setWithdrawals(await adminService.listPendingWithdrawals(withdrawalFilter, withdrawalSearch, withdrawalMethod, withdrawalFrom, withdrawalTo)); } finally { setBusy(false); } }, [withdrawalFilter, withdrawalSearch, withdrawalMethod, withdrawalFrom, withdrawalTo]);
  const loadTransactions = useCallback(async () => { setBusy(true); try { const r = await adminService.listTransactions(undefined, 1, 100); setTransactions(r.transactions); } finally { setBusy(false); } }, []);

  useEffect(() => { loadOverview().catch((e) => setNotice(e.message || 'Could not load dashboard data')); }, [loadOverview]);
  useEffect(() => { if (section === 'Users') loadUsers().catch((e) => setNotice(e.message || 'Could not load users')); }, [section, loadUsers]);
  useEffect(() => { if (section === 'Payments') loadPayments().catch((e) => setNotice(e.message || 'Could not load payments')); }, [section, loadPayments]);
  useEffect(() => { if (section === 'Payments' && paymentKind === 'WITHDRAWALS') loadWithdrawals().catch((e) => setNotice(e.message || 'Could not load withdrawals')); }, [section, paymentKind, loadWithdrawals]);
  useEffect(() => { if (section === 'Transactions') loadTransactions().catch((e) => setNotice(e.message || 'Could not load transactions')); }, [section, loadTransactions]);
  useEffect(() => {
    const onNewWithdrawal = (event: Event) => { const detail = (event as CustomEvent).detail; setNotice(`New withdrawal ${detail?.orderId || ''}: ${detail?.username || `user #${detail?.userId}`} · ${money(Number(detail?.amount))} · ${detail?.method || ''}`); loadOverview().catch(() => undefined); if (section === 'Payments' && paymentKind === 'WITHDRAWALS') loadWithdrawals().catch(() => undefined); };
    window.addEventListener('withdrawal-request', onNewWithdrawal);
    return () => window.removeEventListener('withdrawal-request', onNewWithdrawal);
  }, [section, paymentKind, loadOverview, loadWithdrawals]);

  const refresh = async () => { try { await Promise.all([loadOverview(), section === 'Users' ? loadUsers() : Promise.resolve(), section === 'Payments' ? loadPayments() : Promise.resolve(), section === 'Transactions' ? loadTransactions() : Promise.resolve()]); setNotice('Data refreshed'); } catch (e: any) { setNotice(e.message || 'Refresh failed'); } };
  const updateStatus = async (u: AdminUserItem, status: 'ACTIVE' | 'RESTRICTED' | 'BANNED') => {
    if (!window.confirm(`Set user #${u.id} to ${status}?`)) return;
    try { await adminService.updateUserStatus(u.id, status); setNotice(`User #${u.id} updated`); await loadUsers(); await loadOverview(); } catch (e: any) { setNotice(e.message || 'User update failed'); }
  };
  const updateRole = async (u: AdminUserItem) => {
    const nextRole = u.role === 'ADMIN' ? 'PLAYER' : 'ADMIN';
    const target = nextRole === 'ADMIN' ? 'Admin' : 'Customer';
    if (!window.confirm(`Change ${u.nickName || u.nickname || `user #${u.id}`} from ${u.role === 'ADMIN' ? 'Admin' : 'Customer'} to ${target}? This change will be recorded in the audit log.`)) return;
    try {
      await adminService.updateUserRole(u.id, nextRole);
      setNotice(`User #${u.id} role changed to ${target}`);
      await Promise.all([loadUsers(), loadOverview()]);
      if (selectedUser?.userId === u.id) await openUser(u.id);
    } catch (e: any) { setNotice(e.message || 'Role update failed'); }
  };
  const openUser = async (id: number) => { try { setSelectedUser(await adminService.getUser(id)); } catch (e: any) { setNotice(e.message || 'Could not load user profile'); } };
  const adjustWallet = async () => {
    const amountText = window.prompt('Enter wallet adjustment amount. Use a negative value for a debit:');
    if (amountText === null) return;
    const amount = Number(amountText);
    if (!Number.isFinite(amount) || amount === 0) { setNotice('Enter a valid non-zero amount'); return; }
    const reason = window.prompt('Required reason for this wallet adjustment (at least 5 characters):');
    if (!reason || reason.trim().length < 5) { setNotice('A valid reason is required'); return; }
    if (!window.confirm(`Apply ${money(amount)} to user #${selectedUser.userId} cash balance?`)) return;
    try { await adminService.adjustWallet(selectedUser.userId, amount, reason.trim()); setNotice('Wallet adjustment recorded with audit trail'); await openUser(selectedUser.userId); await loadOverview(); } catch (e: any) { setNotice(e.message || 'Wallet adjustment failed'); }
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
    try { await adminService.verifyDepositUtr(p.orderId, approve, remark?.trim(), verifiedUtr, verifiedAmount); setNotice(`Payment ${p.orderId} ${approve ? 'approved and credited' : 'rejected'}`); setSelectedPayment(null); await Promise.all([loadPayments(), loadOverview()]); } catch (e: any) { setNotice(e.message || 'Payment review failed'); }
  };
  const reviewWithdrawal = async (w: AdminWithdrawalItem, approve: boolean) => {
    if (approve && !window.confirm(`Approve withdrawal ${w.orderId} of ${money(w.amount)} for payment? This does not mean the transfer is complete.`)) return;
    const predefined = approve ? undefined : window.prompt('Choose a reason: Incorrect UPI ID, Invalid bank account details, Incorrect IFSC code, Account verification failed, Suspicious transaction, Other');
    const explanation = approve ? undefined : window.prompt('Add a brief explanation (required):');
    const remark = approve ? undefined : `${predefined?.trim() || ''}${explanation?.trim() ? ` — ${explanation.trim()}` : ''}`;
    if (!approve && (!remark || remark.trim().length < 5)) { setNotice('A rejection remark is required'); return; }
    try { await adminService.reviewWithdrawal(w.orderId, approve ? 'APPROVE' : 'REJECT', remark?.trim()); setNotice(`Withdrawal ${w.orderId} ${approve ? 'approved for transfer' : 'rejected and refunded'}`); await Promise.all([loadWithdrawals(), loadOverview()]); } catch (e: any) { setNotice(e.message || 'Withdrawal review failed'); }
  };

  const markWithdrawalPaid = async (w: AdminWithdrawalItem) => {
    if (!window.confirm(`Confirm that the transfer for ${w.orderId} was completed and verified, then mark it paid?`)) return;
    try { await adminService.markWithdrawalPaid(w.orderId); setNotice(`Withdrawal ${w.orderId} marked paid`); await Promise.all([loadWithdrawals(), loadOverview()]); }
    catch (e: any) { setNotice(e.message || 'Could not mark withdrawal paid'); }
  };
  const processWithdrawal = async (w: AdminWithdrawalItem) => {
    if (!window.confirm(`Start payment processing for withdrawal ${w.orderId}?`)) return;
    try { await adminService.processWithdrawal(w.orderId); setNotice(`Withdrawal ${w.orderId} is processing`); await loadWithdrawals(); }
    catch (e: any) { setNotice(e.message || 'Could not start withdrawal processing'); }
  };
  const failWithdrawal = async (w: AdminWithdrawalItem) => {
    const reason = window.prompt('Why did the transfer fail? The reserved funds will be refunded:');
    if (!reason || reason.trim().length < 5) { setNotice('A payment failure reason of at least five characters is required'); return; }
    if (!window.confirm(`Mark transfer ${w.orderId} as failed and refund ${money(w.amount)} to the wallet?`)) return;
    try { await adminService.failWithdrawal(w.orderId, reason.trim()); setNotice(`Withdrawal ${w.orderId} failed and was refunded`); await Promise.all([loadWithdrawals(), loadOverview()]); }
    catch (e: any) { setNotice(e.message || 'Could not record failed transfer'); }
  };
  const viewWithdrawal = async (w: AdminWithdrawalItem) => { try { setSelectedWithdrawal(await adminService.getWithdrawal(w.orderId)); } catch (e: any) { setNotice(e.message || 'Could not load withdrawal details'); } };

  const nav: { name: Section; icon: React.ElementType }[] = [
    { name: 'Overview', icon: LayoutDashboard }, { name: 'Users', icon: Users }, { name: 'Payments', icon: BadgeIndianRupee }, { name: 'Transactions', icon: Activity },
  ];
  const cards = useMemo(() => [
    ['Registered users', stats?.totalUsers, Users, 'text-amber-300'], ['Active users', stats?.activeUsers, UserRound, 'text-emerald-300'], ['Inactive users', stats?.inactiveUsers, ShieldCheck, 'text-amber-300'],
    ['Deposits approved', money(stats?.totalDepositsAmount), ArrowDownLeft, 'text-emerald-300'], ['Pending payments', stats?.pendingPaymentsCount, Clock3, 'text-amber-300'], ['Payments approved', stats?.approvedPaymentsCount, Check, 'text-emerald-300'], ['Payments rejected', stats?.rejectedPaymentsCount, X, 'text-rose-300'], ['Wallet balance', money(stats?.totalWalletBalance), Wallet, 'text-amber-300'],
  ] as const, [stats]);

  return <div className="min-h-[calc(100vh-72px)] bg-[var(--casino-surface)] text-slate-100">
    <div className="mx-auto flex max-w-[1600px]">
      <aside className={`${mobileNav ? 'fixed inset-0 z-50 flex' : 'hidden'} w-full bg-black/70 md:static md:z-auto md:flex md:w-64 md:shrink-0 md:bg-transparent`} onClick={() => setMobileNav(false)}>
        <div className="flex h-full w-72 flex-col border-r border-[var(--casino-border)] bg-[var(--casino-surface)] p-5 md:w-full" onClick={(e) => e.stopPropagation()}>
          <div className="mb-9 flex items-center justify-between"><div><div className="text-[10px] font-extrabold uppercase tracking-[.2em] text-amber-300">Control Center</div><div className="mt-1 text-lg font-black">Admin Console</div></div><button className="md:hidden" onClick={() => setMobileNav(false)} aria-label="Close menu"><X /></button></div>
          <div className="space-y-1">{nav.map(({ name, icon: Icon }) => <button key={name} onClick={() => { setSection(name); setMobileNav(false); }} className={`flex w-full items-center gap-3 rounded-xl px-3.5 py-3 text-left text-sm font-bold transition ${section === name ? 'bg-amber-300 text-[#101713]' : 'text-slate-400 hover:bg-[var(--casino-raised)] hover:text-white'}`}><Icon className="h-4 w-4" />{name}{name === 'Payments' && Number(stats?.pendingWithdrawalsCount || 0) > 0 && <span className="rounded-full bg-rose-500 px-1.5 py-0.5 text-[9px] font-black text-white">{stats?.pendingWithdrawalsCount}</span>}<ChevronRight className="ml-auto h-4 w-4 opacity-50" /></button>)}</div>
          <div className="mt-auto rounded-2xl border border-emerald-400/15 bg-emerald-400/5 p-3"><div className="flex items-center gap-2 text-xs font-bold text-emerald-200"><ShieldCheck className="h-4 w-4" />Role protected</div><p className="mt-1 text-[10px] leading-relaxed text-slate-500">Admin actions are authorized on the server and written to the audit log.</p></div>
        </div>
      </aside>

      <main className="min-w-0 flex-1 p-4 sm:p-6 lg:p-8">
        <header className="mb-7 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3"><button onClick={() => setMobileNav(true)} className="rounded-xl border border-[var(--casino-border)] p-2 md:hidden" aria-label="Open menu"><Menu className="h-5 w-5" /></button><div><p className="text-[10px] font-extrabold uppercase tracking-[.18em] text-amber-300">Operations / {section}</p><h1 className="mt-1 text-2xl font-black tracking-tight sm:text-3xl">{section === 'Overview' ? 'Good day, Admin' : section}</h1><p className="mt-1 text-xs text-slate-400">Manage real accounts, payment requests, and wallet records.</p></div></div>
          <button onClick={refresh} className="inline-flex items-center gap-2 rounded-xl border border-[var(--casino-border)] bg-[var(--casino-raised)] px-3.5 py-2.5 text-xs font-bold text-slate-200 hover:bg-[var(--casino-raised)]"><RefreshCw className="h-3.5 w-3.5" />Refresh</button>
        </header>
        {notice && <div className="mb-5 flex items-center justify-between rounded-xl border border-amber-300/20 bg-amber-300/5 px-4 py-3 text-xs text-amber-100"><span>{notice}</span><button onClick={() => setNotice('')}><X className="h-4 w-4" /></button></div>}

        {section === 'Overview' && <div className="space-y-6">
          <section className="grid grid-cols-2 gap-3 xl:grid-cols-3">{cards.map(([label, value, Icon, color]) => <div key={label} className={`${panel} p-4 sm:p-5`}><div className="flex items-center justify-between"><span className="text-[11px] font-bold text-slate-400">{label}</span><Icon className={`h-4 w-4 ${color}`} /></div><div className="mt-3 text-xl font-black tabular-nums sm:text-2xl">{value ?? '—'}</div></div>)}</section>
          <section className="grid gap-5 xl:grid-cols-[1fr_1.25fr]"><div className={`${panel} overflow-hidden`}><div className="flex items-center justify-between border-b border-[var(--casino-border)] p-4"><div><h2 className="font-extrabold">Recent registrations</h2><p className="mt-1 text-[10px] text-slate-500">Latest accounts from the database</p></div><button onClick={() => setSection('Users')} className="text-xs font-bold text-amber-300">View users</button></div><div className="divide-y divide-[#202b3c]">{recentUsers.map((u) => <button onClick={() => openUser(u.id)} key={u.id} className="flex w-full items-center gap-3 p-4 text-left hover:bg-white/[.02]"><div className="grid h-9 w-9 place-items-center rounded-xl bg-amber-300/10 text-xs font-black text-amber-200">{(u.nickName || u.nickname || 'U').slice(0, 1).toUpperCase()}</div><div className="min-w-0 flex-1"><p className="truncate text-xs font-bold">{u.nickName || u.nickname || `User #${u.id}`}</p><p className="mt-1 text-[10px] text-slate-500">#{u.id} · {u.mobile || u.email || 'No contact'}</p></div><span className="text-[10px] text-slate-500">{dateTime(u.createdAt)}</span></button>)}</div></div>
          <div className={`${panel} overflow-hidden`}><div className="flex items-center justify-between border-b border-[var(--casino-border)] p-4"><div><h2 className="font-extrabold">Recent transactions</h2><p className="mt-1 text-[10px] text-slate-500">Wallet ledger and payment activity</p></div><button onClick={() => setSection('Transactions')} className="text-xs font-bold text-amber-300">View all</button></div><TransactionRows rows={transactions.slice(0, 8)} onUser={openUser} /></div></section>
        </div>}

        {section === 'Users' && <section className={`${panel} overflow-hidden`}>
          <div className="flex flex-wrap items-center gap-3 border-b border-[var(--casino-border)] p-4"><div className="relative min-w-[220px] flex-1"><Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" /><input value={search} onChange={(e) => { setSearch(e.target.value); setUserPage(1); }} placeholder="Search name, mobile, or user ID" className={`${inputClass} pl-9`} /></div><div className="flex items-center gap-2 text-slate-400"><SlidersHorizontal className="h-4 w-4" /><select value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); setUserPage(1); }} className="rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-3 py-2.5 text-xs"><option value="ALL">All accounts</option><option value="ACTIVE">Active</option><option value="RESTRICTED">Restricted</option><option value="BANNED">Banned</option></select></div><span className="text-[10px] text-slate-500">{userTotal.toLocaleString()} users</span></div>
          {busy ? <Loading /> : users.length === 0 ? <Empty text="No users match this search." /> : <><div className="overflow-x-auto"><table className="w-full min-w-[900px] text-left text-xs"><thead className="bg-[var(--casino-surface)] text-[10px] uppercase tracking-wider text-slate-500"><tr>{['User','Role','Wallet balance','Joined','Status','Actions'].map(x => <th key={x} className="px-4 py-3">{x}</th>)}</tr></thead><tbody className="divide-y divide-[#202b3c]">{users.map((u) => <tr key={u.id} className="hover:bg-white/[.02]"><td className="px-4 py-3"><button className="text-left" onClick={() => openUser(u.id)}><div className="font-bold text-white">{u.nickName || u.nickname || `User #${u.id}`}</div><div className="mt-1 text-[10px] text-slate-500">#{u.id} · {u.mobile || u.email || '—'}</div></button></td><td className="px-4 py-3"><Status value={u.role === 'ADMIN' ? 'ADMIN' : 'CUSTOMER'} /></td><td className="px-4 py-3 font-mono font-bold text-emerald-200">{money(u.balance ?? ((u.wallet?.cashBalance || u.cash || 0) + (u.wallet?.bonusBalance || u.bonus || 0)))}</td><td className="px-4 py-3 text-slate-400">{dateTime(u.createdAt)}</td><td className="px-4 py-3"><Status value={u.status} /></td><td className="px-4 py-3"><div className="flex gap-1.5"><button onClick={() => openUser(u.id)} className="rounded-lg border border-[var(--casino-border)] px-2.5 py-1.5 font-bold text-slate-300">Profile</button><button onClick={() => updateRole(u)} className={`rounded-lg px-2.5 py-1.5 font-bold ${u.role === 'ADMIN' ? 'bg-amber-400/10 text-amber-200' : 'bg-amber-400/10 text-amber-200'}`}>{u.role === 'ADMIN' ? 'Make Customer' : 'Promote Admin'}</button>{u.status !== 'ACTIVE' ? <button onClick={() => updateStatus(u, 'ACTIVE')} className="rounded-lg bg-emerald-400/10 px-2.5 py-1.5 font-bold text-emerald-200">Activate</button> : <button onClick={() => updateStatus(u, 'RESTRICTED')} className="rounded-lg bg-amber-400/10 px-2.5 py-1.5 font-bold text-amber-200">Deactivate</button>}</div></td></tr>)}</tbody></table></div><div className="flex items-center justify-between border-t border-[var(--casino-border)] p-3 text-[10px] text-slate-500"><span>Page {userPage} of {Math.max(1, Math.ceil(userTotal / 50))}</span><div className="flex gap-2"><button disabled={userPage <= 1} onClick={() => setUserPage(p => p - 1)} className="rounded-lg border border-[var(--casino-border)] px-3 py-1.5 font-bold disabled:opacity-40">Previous</button><button disabled={userPage >= Math.ceil(userTotal / 50)} onClick={() => setUserPage(p => p + 1)} className="rounded-lg border border-[var(--casino-border)] px-3 py-1.5 font-bold disabled:opacity-40">Next</button></div></div></>}
        </section>}

        {section === 'Payments' && <section className={`${panel} overflow-hidden`}><div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--casino-border)] p-4"><div><h2 className="font-extrabold">Payment orders</h2><p className="mt-1 text-[10px] text-slate-500">Deposit requests and withdrawal reviews</p></div><div className="flex gap-2"><button onClick={() => setPaymentKind('DEPOSITS')} className={`rounded-lg px-3 py-2 text-xs font-bold ${paymentKind === 'DEPOSITS' ? 'bg-amber-300 text-[#101713]' : 'bg-[var(--casino-surface)] text-slate-300'}`}>Deposits</button><button onClick={() => setPaymentKind('WITHDRAWALS')} className={`rounded-lg px-3 py-2 text-xs font-bold ${paymentKind === 'WITHDRAWALS' ? 'bg-amber-300 text-[#101713]' : 'bg-[var(--casino-surface)] text-slate-300'}`}>Withdrawals</button></div></div>
          {paymentKind === 'WITHDRAWALS' ? <>
            <div className="flex flex-wrap items-center gap-2 border-b border-[var(--casino-border)] p-4">
              <input value={withdrawalSearch} onChange={(e) => setWithdrawalSearch(e.target.value)} placeholder="Search user ID or withdrawal ID" className={`${inputClass} max-w-sm`} />
              <select value={withdrawalFilter} onChange={(e) => setWithdrawalFilter(e.target.value)} className="rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-3 py-2.5 text-xs"><option value="PENDING">Pending</option><option value="APPROVED">Approved</option><option value="PROCESSING">Processing</option><option value="PAID">Paid</option><option value="REJECTED">Rejected</option><option value="FAILED">Failed</option><option value="ALL">All statuses</option></select>
              <select value={withdrawalMethod} onChange={(e) => setWithdrawalMethod(e.target.value)} className="rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-3 py-2.5 text-xs"><option value="ALL">All methods</option><option value="UPI">UPI</option><option value="BANK">Bank</option></select>
              <input aria-label="From date" type="date" value={withdrawalFrom} onChange={(e) => setWithdrawalFrom(e.target.value)} className="rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-3 py-2.5 text-xs" />
              <input aria-label="To date" type="date" value={withdrawalTo} onChange={(e) => setWithdrawalTo(e.target.value)} className="rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-3 py-2.5 text-xs" />
              <span className="ml-auto text-xs text-amber-200">{withdrawals.filter(w => w.status === 'IN_REVIEW').length} awaiting review</span>
            </div>
            {busy ? <Loading /> : withdrawals.length === 0 ? <Empty text="No withdrawals match these filters." /> : <div className="overflow-x-auto"><table className="w-full min-w-[950px] text-left text-xs"><thead className="bg-[var(--casino-surface)] text-[10px] uppercase tracking-wider text-slate-500"><tr>{['Withdrawal / User','Amount','Destination','Requested','Status','Actions'].map(x => <th key={x} className="px-4 py-3">{x}</th>)}</tr></thead><tbody className="divide-y divide-[#202b3c]">{withdrawals.map(w => <tr key={w.orderId} className="hover:bg-white/[.02]"><td className="px-4 py-3"><div className="font-mono font-bold">{w.orderId}</div><div className="mt-1 text-[10px] text-slate-500">#{w.userId} · {w.username || w.userPhone || 'Player'}</div></td><td className="px-4 py-3 font-mono font-bold text-emerald-200">{money(w.amount)}</td><td className="px-4 py-3 text-slate-300">{w.payoutDestination?.type} · {w.payoutDestination?.type === 'BANK' ? `${w.payoutDestination.bankName || ''} ${w.payoutDestination.accountNumber} · ${w.payoutDestination.ifsc}` : w.payoutDestination?.upiId}</td><td className="px-4 py-3 text-slate-400">{dateTime(w.createdAt)}</td><td className="px-4 py-3"><Status value={w.status === 'IN_REVIEW' ? 'PENDING' : w.status} /></td><td className="px-4 py-3"><div className="flex gap-1.5"><button onClick={() => viewWithdrawal(w)} className="rounded-lg border border-[var(--casino-border)] px-2.5 py-1.5 font-bold text-slate-300">View</button>{w.status === 'IN_REVIEW' && <><button onClick={() => reviewWithdrawal(w, false)} className="rounded-lg border border-rose-400/30 px-2.5 py-1.5 font-bold text-rose-200">Reject</button><button onClick={() => reviewWithdrawal(w, true)} className="rounded-lg bg-emerald-300 px-2.5 py-1.5 font-black text-[#101713]">Approve</button></>}{w.status === 'APPROVED' && <button onClick={() => processWithdrawal(w)} className="rounded-lg bg-amber-300 px-2.5 py-1.5 font-black text-[#101713]">Process</button>}{['APPROVED', 'PROCESSING'].includes(w.status) && <><button onClick={() => markWithdrawalPaid(w)} className="rounded-lg bg-amber-300 px-2.5 py-1.5 font-black text-[#101713]">Mark paid</button><button onClick={() => failWithdrawal(w)} className="rounded-lg border border-rose-400/30 px-2.5 py-1.5 font-bold text-rose-200">Failed / refund</button></>}</div></td></tr>)}</tbody></table></div>}
          </> : <>
          <div className="flex items-center justify-between border-b border-[var(--casino-border)] px-4 py-3"><span className="text-[10px] text-slate-500">{paymentTotal.toLocaleString()} payment orders</span><select value={paymentFilter} onChange={(e) => { setPaymentFilter(e.target.value); setPaymentPage(1); }} className="rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-3 py-2.5 text-xs"><option value="ALL">All statuses</option><option value="PENDING">Pending</option><option value="APPROVED">Approved</option><option value="REJECTED">Rejected</option></select></div>
          {busy ? <Loading /> : deposits.length === 0 ? <Empty text="No payment orders found." /> : <><div className="overflow-x-auto"><table className="w-full min-w-[850px] text-left text-xs"><thead className="bg-[var(--casino-surface)] text-[10px] uppercase tracking-wider text-slate-500"><tr>{['Order / User','Amount','UTR / Channel','Submitted','Status','Actions'].map(x => <th key={x} className="px-4 py-3">{x}</th>)}</tr></thead><tbody className="divide-y divide-[#202b3c]">{deposits.map((p) => <tr key={p.orderId} className="hover:bg-white/[.02]"><td className="px-4 py-3"><button onClick={() => setSelectedPayment(p)} className="text-left"><div className="font-mono font-bold text-white">{p.orderId}</div><div className="mt-1 text-[10px] text-slate-500">#{p.userId} · {p.username || p.userPhone || 'Player'}</div></button></td><td className="px-4 py-3 font-mono font-bold text-emerald-200">{money(p.amount)}</td><td className="px-4 py-3"><div className="font-mono text-amber-200">{p.utrNumber || 'Not submitted'}</div><div className="mt-1 text-[10px] text-slate-500">{p.payChannel}</div></td><td className="px-4 py-3 text-slate-400">{dateTime(p.utrSubmittedAt || p.createdAt)}</td><td className="px-4 py-3"><Status value={p.status} /></td><td className="px-4 py-3"><button onClick={() => setSelectedPayment(p)} className="rounded-lg border border-[var(--casino-border)] px-2.5 py-1.5 font-bold text-slate-300">Details</button>{p.status === 'PENDING' && p.utrNumber && <button onClick={() => reviewPayment(p, true)} className="ml-1.5 rounded-lg bg-emerald-400 px-2.5 py-1.5 font-extrabold text-[#101713]">Approve</button>}</td></tr>)}</tbody></table></div><div className="flex items-center justify-between border-t border-[var(--casino-border)] p-3 text-[10px] text-slate-500"><span>Page {paymentPage} of {Math.max(1, Math.ceil(paymentTotal / 50))}</span><div className="flex gap-2"><button disabled={paymentPage <= 1} onClick={() => setPaymentPage(p => p - 1)} className="rounded-lg border border-[var(--casino-border)] px-3 py-1.5 font-bold disabled:opacity-40">Previous</button><button disabled={paymentPage >= Math.ceil(paymentTotal / 50)} onClick={() => setPaymentPage(p => p + 1)} className="rounded-lg border border-[var(--casino-border)] px-3 py-1.5 font-bold disabled:opacity-40">Next</button></div></div></>}
          </>}
        </section>}

        {section === 'Transactions' && <section className={`${panel} overflow-hidden`}><div className="border-b border-[var(--casino-border)] p-4"><h2 className="font-extrabold">Wallet transactions</h2><p className="mt-1 text-[10px] text-slate-500">Deposits, withdrawals, game outcomes and audited admin adjustments</p></div>{busy ? <Loading /> : <TransactionRows rows={transactions} onUser={openUser} />}</section>}
      </main>
    </div>

    {selectedUser && <Modal title={`User #${selectedUser.userId} · ${selectedUser.nickname || 'Player'}`} onClose={() => setSelectedUser(null)}><div className="space-y-4"><div className="grid grid-cols-2 gap-2 text-xs"><Detail label="Mobile" value={selectedUser.mobile || '—'} /><Detail label="Email" value={selectedUser.email || '—'} /><Detail label="Role" value={selectedUser.role === 'ADMIN' ? 'Admin' : 'Customer'} /><Detail label="Status" value={selectedUser.status} /><Detail label="Joined" value={dateTime(selectedUser.createdAt)} /></div><button onClick={() => updateRole({ id: selectedUser.userId, role: selectedUser.role, nickName: selectedUser.nickname, status: selectedUser.status } as AdminUserItem)} className="w-full rounded-xl border border-amber-300/20 bg-amber-300/10 py-2.5 text-xs font-black text-amber-100">{selectedUser.role === 'ADMIN' ? 'Change role to Customer' : 'Promote to Admin'}</button><div className="grid grid-cols-2 gap-2">{[['Cash', selectedUser.wallet?.cashBalance], ['Bonus', selectedUser.wallet?.bonusBalance], ['Total deposited', selectedUser.wallet?.totalDeposited], ['Withdrawn', selectedUser.wallet?.totalWithdrawn]].map(([label, val]) => <div key={label} className="rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] p-3"><div className="text-[10px] text-slate-500">{label}</div><div className="mt-1 font-black">{money(Number(val))}</div></div>)}</div><button onClick={adjustWallet} className="w-full rounded-xl bg-amber-300 py-2.5 text-xs font-black text-[#08111b]">Adjust cash wallet</button><h3 className="pt-2 text-sm font-extrabold">Recent transactions</h3><TransactionRows compact rows={selectedUser.transactions || []} onUser={openUser} /></div></Modal>}
    {selectedPayment && <Modal title="Payment request details" onClose={() => setSelectedPayment(null)}><div className="space-y-3 text-xs"><Detail label="Order ID" value={selectedPayment.orderId} /><Detail label="User" value={`#${selectedPayment.userId} · ${selectedPayment.username || selectedPayment.userPhone || 'Player'}`} /><Detail label="Amount" value={`${selectedPayment.currency || 'INR'} ${money(selectedPayment.amount)}`} /><Detail label="Payment channel" value={selectedPayment.payChannel} /><Detail label="UTR / transaction ID" value={selectedPayment.utrNumber || 'Not submitted'} /><Detail label="Gateway reference" value={selectedPayment.gatewayReference || '—'} /><Detail label="Created" value={dateTime(selectedPayment.createdAt)} /><Detail label="UTR submitted" value={dateTime(selectedPayment.utrSubmittedAt)} /><Detail label="Approved at" value={dateTime(selectedPayment.confirmedAt)} /><Detail label="Expires" value={dateTime(selectedPayment.expireTime)} /><Detail label="Status" value={selectedPayment.status} />{selectedPayment.reviewRemark && <Detail label="Admin remark" value={selectedPayment.reviewRemark} />}{selectedPayment.status === 'PENDING' && <div className="grid grid-cols-2 gap-2 pt-2"><button onClick={() => reviewPayment(selectedPayment, false)} className="rounded-xl border border-rose-400/30 bg-rose-400/10 py-2.5 font-black text-rose-200">Reject with remark</button><button disabled={!selectedPayment.utrNumber} onClick={() => reviewPayment(selectedPayment, true)} className="rounded-xl bg-emerald-300 py-2.5 font-black text-[#101713] disabled:cursor-not-allowed disabled:opacity-40">{selectedPayment.utrNumber ? 'Verify & approve' : 'UTR required to approve'}</button></div>}</div></Modal>}
    {selectedWithdrawal && <Modal title="Withdrawal request details" onClose={() => setSelectedWithdrawal(null)}><div className="space-y-3 text-xs"><Detail label="Withdrawal ID" value={selectedWithdrawal.orderId} /><Detail label="User" value={`#${selectedWithdrawal.userId} · ${selectedWithdrawal.username || 'Player'} · ${selectedWithdrawal.userPhone || ''}`} /><Detail label="Email" value={selectedWithdrawal.userEmail || '—'} /><Detail label="Role / account created" value={`${selectedWithdrawal.userRole || '—'} · ${dateTime(selectedWithdrawal.userCreatedAt)}`} /><Detail label="Amount" value={money(selectedWithdrawal.amount)} /><Detail label="Available wallet balance at request" value={money(selectedWithdrawal.availableBalance)} /><Detail label="Requested" value={dateTime(selectedWithdrawal.createdAt)} /><Detail label="Status" value={selectedWithdrawal.status} />{selectedWithdrawal.payoutDestination?.type === 'BANK' ? <><Detail label="Account holder" value={selectedWithdrawal.payoutDestination.holder} /><Detail label="Bank" value={selectedWithdrawal.payoutDestination.bankName || '—'} /><Detail label="Account number" value={selectedWithdrawal.payoutDestination.accountNumber || '—'} /><Detail label="IFSC" value={selectedWithdrawal.payoutDestination.ifsc || '—'} /></> : <Detail label="UPI ID" value={selectedWithdrawal.payoutDestination?.upiId || '—'} />}{selectedWithdrawal.rejectionReason && <Detail label="Rejection reason" value={selectedWithdrawal.rejectionReason} />}</div></Modal>}
  </div>;
};

function Status({ value }: { value: string }) { const color = value === 'ADMIN' ? 'bg-amber-300/10 text-amber-100' : value === 'CUSTOMER' ? 'bg-slate-300/10 text-slate-200' : value === 'ACTIVE' || value === 'APPROVED' || value === 'SUCCESS' || value === 'COMPLETED' ? 'bg-emerald-300/10 text-emerald-200' : value === 'PENDING' || value === 'IN_REVIEW' || value === 'RESTRICTED' ? 'bg-amber-300/10 text-amber-200' : 'bg-rose-300/10 text-rose-200'; return <span className={`rounded-full px-2.5 py-1 text-[9px] font-extrabold uppercase tracking-wide ${color}`}>{value}</span>; }
function Loading() { return <div className="grid min-h-48 place-items-center text-xs text-slate-500"><span className="inline-flex items-center gap-2"><RefreshCw className="h-4 w-4 animate-spin" />Loading records…</span></div>; }
function Empty({ text }: { text: string }) { return <div className="grid min-h-48 place-items-center text-xs text-slate-500">{text}</div>; }
function Detail({ label, value }: { label: string; value: string }) { return <div className="flex items-start justify-between gap-3 rounded-xl border border-[var(--casino-border)] bg-[var(--casino-surface)] px-3 py-2.5"><span className="text-slate-500">{label}</span><span className="break-all text-right font-bold text-slate-200">{value}</span></div>; }
function TransactionRows({ rows, onUser, compact = false }: { rows: AdminTransactionItem[]; onUser: (id: number) => void; compact?: boolean }) { if (!rows.length) return <Empty text="No transactions recorded." />; return <div className="divide-y divide-[#202b3c]">{rows.map((r) => <div key={r.id} className={`flex items-center gap-3 px-4 ${compact ? 'py-2' : 'py-3'}`}><div className={`grid h-8 w-8 shrink-0 place-items-center rounded-xl ${r.amount < 0 ? 'bg-rose-400/10 text-rose-200' : 'bg-emerald-400/10 text-emerald-200'}`}>{r.amount < 0 ? <ArrowUpRight className="h-4 w-4" /> : <ArrowDownLeft className="h-4 w-4" />}</div><div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-2"><span className="text-[11px] font-extrabold">{r.type.replaceAll('_', ' ')}</span><Status value={r.status} /></div><button onClick={() => onUser(r.userId)} className="mt-1 block max-w-full truncate text-[10px] text-slate-500 hover:text-amber-200">#{r.userId} {r.username || ''} · {r.reference}</button></div><div className="shrink-0 text-right"><div className={`text-xs font-black tabular-nums ${r.amount < 0 ? 'text-rose-200' : 'text-emerald-200'}`}>{money(r.amount)}</div><div className="mt-1 text-[9px] text-slate-500">{dateTime(r.createdAt)}</div></div></div>)}</div>; }
function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) { return <div className="fixed inset-0 z-[100] grid place-items-center bg-black/70 p-3 backdrop-blur-sm" onClick={onClose}><div onClick={(e) => e.stopPropagation()} className="max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-2xl border border-[var(--casino-border)] bg-[var(--casino-raised)] p-4 shadow-2xl sm:p-5"><div className="mb-4 flex items-center justify-between gap-4"><h2 className="font-black">{title}</h2><button onClick={onClose} className="rounded-lg border border-[var(--casino-border)] p-1.5 text-slate-400 hover:text-white"><X className="h-4 w-4" /></button></div>{children}</div></div>; }
