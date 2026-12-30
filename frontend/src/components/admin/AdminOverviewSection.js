import React from "react";
import {
  Users,
  Activity,
  CreditCard,
  IndianRupee,
  Bot,
  Sparkles,
  FileCheck2,
  ShieldAlert,
  Server,
} from "lucide-react";
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from "recharts";
import { StatCard, StatusPill, LoadingBlock, ErrorBlock } from "@/components/admin/AdminShared";

export function AdminOverviewSection({ data, loading, error, onRetry, onJump }) {
  if (loading && !data) return <LoadingBlock />;
  if (error) return <ErrorBlock message={error} onRetry={onRetry} />;
  if (!data) return null;

  const m = data.metrics || {};
  const h = data.system_health || {};
  const compliance = m.total_users ? Math.round((m.policies_accepted_current / m.total_users) * 100) : 0;

  return (
    <div className="space-y-6" data-testid="admin-overview-section">
      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
        <StatCard
          label="Total Registered Users"
          value={m.total_users ?? 0}
          sub={`${m.active_users_7d ?? 0} active (7d)`}
          icon={Users}
        />
        <StatCard
          label="Paid Subscriptions"
          value={m.total_subscriptions ?? 0}
          sub={`Free: ${m.free_subscribers ?? Math.max(0, (m.total_users ?? 0) - (m.total_subscriptions ?? 0))} · Pro: ${m.pro_subscribers ?? 0} · Elite: ${m.elite_subscribers ?? 0}`}
          icon={CreditCard}
          tone="up"
        />
        <StatCard
          label="Verified Revenue (INR)"
          value={`₹${Number(m.revenue_inr_verified || 0).toLocaleString("en-IN")}`}
          sub={`Credited: ${Number(m.revenue_usdt_credited || 0).toFixed(2)} USDT`}
          icon={IndianRupee}
          tone="up"
        />
        <StatCard
          label="Policy Compliance"
          value={`${compliance}%`}
          sub={`${m.policies_accepted_current ?? 0} / ${m.total_users ?? 0} accepted v${m.policy_version}`}
          icon={FileCheck2}
          tone={compliance === 100 ? "up" : "warn"}
        />
        <StatCard
          label="AI Signals Logged"
          value={m.total_signal_runs ?? 0}
          sub={`${m.signals_24h ?? 0} in last 24h · ${m.risk_rejections ?? 0} risk blocks`}
          icon={Sparkles}
        />
        <StatCard
          label="Active Bots / AI Traders"
          value={`${m.active_bots ?? 0} / ${m.active_ai_traders ?? 0}`}
          sub="Scheduled bots / AI Auto Trader"
          icon={Bot}
        />
        <StatCard
          label="Payment Transactions"
          value={m.payments_total ?? 0}
          sub={`Paid ${m.payments_paid ?? 0} · Pending ${m.payments_pending ?? 0} · Failed ${m.payments_failed ?? 0}`}
          icon={Activity}
          tone={m.payments_failed > 0 ? "warn" : "default"}
        />
        <StatCard
          label="Security Alerts"
          value={m.denied_admin_attempts ?? 0}
          sub={`${m.open_inquiries ?? 0} open support ticket(s)`}
          icon={ShieldAlert}
          tone={m.denied_admin_attempts > 0 ? "down" : "up"}
        />
      </div>

      {/* System Health + Chart */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-8 rounded-xl border border-border bg-card p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-display font-semibold text-base">7-Day Platform Activity (Real DB Records)</h2>
              <p className="text-xs text-muted-foreground">AI signal runs, payment records, and new user signups (UTC)</p>
            </div>
          </div>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.activity_series || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                <XAxis dataKey="date" tick={{ fill: "#94a3b8", fontSize: 11 }} />
                <YAxis allowDecimals={false} tick={{ fill: "#94a3b8", fontSize: 11 }} />
                <Tooltip
                  contentStyle={{ background: "#0d131a", border: "1px solid #1e293b", borderRadius: 8, fontSize: 12 }}
                />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="signals" name="AI Signals" fill="#22d3ee" radius={[4, 4, 0, 0]} />
                <Bar dataKey="payments" name="Payments" fill="#2bb873" radius={[4, 4, 0, 0]} />
                <Bar dataKey="signups" name="Signups" fill="#f59e0b" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="lg:col-span-4 rounded-xl border border-border bg-card p-5 space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 font-display font-semibold text-base">
              <Server className="h-4 w-4 text-primary" /> System Health
            </div>
            <StatusPill status={h.status} />
          </div>
          <div className="space-y-2.5 text-xs">
            <div className="flex justify-between border-b border-border/60 pb-2">
              <span className="text-muted-foreground">Uptime</span>
              <span className="font-mono text-foreground">{Math.floor((h.uptime_seconds || 0) / 60)}m {(h.uptime_seconds || 0) % 60}s</span>
            </div>
            <div className="flex justify-between border-b border-border/60 pb-2">
              <span className="text-muted-foreground">AI Models Online</span>
              <span className="font-mono text-foreground">{h.ai_models_online ?? 0}</span>
            </div>
            <div className="flex justify-between border-b border-border/60 pb-2">
              <span className="text-muted-foreground">Market Feeds Degraded</span>
              <span className="font-mono text-foreground">{h.market_sources_degraded ?? 0}</span>
            </div>
            {Object.entries(h.gateways || {}).map(([gw, info]) => (
              <div key={gw} className="flex items-center justify-between">
                <span className="capitalize text-muted-foreground">{gw}</span>
                <StatusPill status={info.configured ? (info.mode || "configured") : "unconfigured"} />
              </div>
            ))}
          </div>
          <div className="pt-2 flex flex-wrap gap-2">
            <button type="button" onClick={() => onJump?.("policies")} className="text-xs text-primary hover:underline">
              View Policy Acceptances →
            </button>
            <button type="button" onClick={() => onJump?.("system")} className="text-xs text-primary hover:underline">
              Full Health Monitor →
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
