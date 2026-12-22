import { ArrowDownLeft, Clock3, Users, Wallet } from 'lucide-react';
import type { SystemStats } from '../../types';

type Segment = readonly [label: string, count: number | undefined, color: string];

function Breakdown({ title, segments }: { title: string; segments: Segment[] }) {
  const complete = segments.every(([,count]) => count != null);
  const total = segments.reduce((sum, [,count]) => sum + (count ?? 0), 0);
  return <div className="ops-panel ops-chart">
    <h2>{title}</h2>
    <div className="ops-bar" aria-hidden>
      {complete && total > 0 && segments.map(([label, count, color]) =>
        <span key={label} style={{ width: ((count ?? 0) / total * 100) + '%', background: color }}/>)}
    </div>
    <dl>
      {segments.map(([label, count, color]) => <div key={label}>
        <dt><i style={{ background: color }}/>{label}</dt>
        <dd>{count?.toLocaleString('en-IN') ?? '—'}</dd>
      </div>)}
    </dl>
  </div>;
}

export function AdminSummary({ stats, money }: { stats: SystemStats | null; money: (value: number) => string }) {
  const metrics = [
    ['Registered users', stats?.totalUsers?.toLocaleString('en-IN'), Users, '#b196ff'],
    ['Pending payments', stats?.pendingPaymentsCount, Clock3, '#ffca72'],
    ['Deposits approved', stats?.totalDepositsAmount != null ? money(stats.totalDepositsAmount) : null, ArrowDownLeft, '#4de0af'],
    ['Wallet balance', stats?.totalWalletBalance != null ? money(stats.totalWalletBalance) : null, Wallet, '#7aceff'],
  ] as const;
  return <section className="ops-summary" aria-label="System metrics">
    {metrics.map(([name, value, Icon, color]) => <div className="ops-panel ops-metric" key={name}>
      <div><Icon size={19} color={color}/>{name}</div>
      <strong>{value ?? '—'}</strong>
    </div>)}
    <Breakdown title="Account activity" segments={[
      ['Active', stats?.activeUsers, '#a883ff'], ['Inactive', stats?.inactiveUsers, '#687092'],
    ]}/>
    <Breakdown title="Payment status" segments={[
      ['Approved', stats?.approvedPaymentsCount, '#45d7aa'],
      ['Pending', stats?.pendingPaymentsCount, '#ffca72'],
      ['Rejected', stats?.rejectedPaymentsCount, '#ff7893'],
    ]}/>
  </section>;
}
