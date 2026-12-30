import React, { useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Bot, Info, User } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import {
  formatMoney,
  formatSignedMoney,
  pnlColorClass,
} from "./formatters";

export default function PerformanceAnalyticsSection({ data, loading, mode, currency }) {
  const [periodTab, setPeriodTab] = useState("daily");
  const stats = data?.stats || {};
  const series = data?.[periodTab] || [];
  const cumulative = data?.cumulative || [];
  const aiStats = data?.comparison?.ai || {};
  const manualStats = data?.comparison?.manual || {};

  return (
    <section className="rounded-xl border border-border bg-card overflow-hidden" data-testid="analytics-section">
      <div className="px-4 py-3.5 border-b border-border flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="font-display font-semibold text-base">Performance Analytics</h2>
          <p className="text-xs text-muted-foreground mt-0.5">
            Realized closed-trade P&amp;L analytics separated strictly from unrealized open mark-to-market ({mode} mode).
          </p>
        </div>
        <div className="flex items-center gap-1 rounded-lg border border-border p-0.5 bg-muted/20">
          {["daily", "weekly", "monthly"].map((k) => (
            <button
              key={k}
              type="button"
              onClick={() => setPeriodTab(k)}
              className={`px-3 py-1 rounded-md text-xs capitalize transition-colors ${
                periodTab === k ? "bg-primary/15 text-primary font-medium" : "text-muted-foreground hover:text-foreground"
              }`}
              data-testid={`analytics-period-${k}`}
            >
              {k}
            </button>
          ))}
        </div>
      </div>

      {loading ? (
        <div className="p-6 text-sm text-muted-foreground">Calculating analytics…</div>
      ) : (
        <div className="p-4 space-y-5">
          {/* Core Realized vs Unrealized Stats */}
          <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-6 gap-3">
            <StatMini
              label="Realized P&L"
              value={formatSignedMoney(stats.net_realized_pnl ?? 0, currency)}
              className={pnlColorClass(stats.net_realized_pnl)}
            />
            <StatMini
              label="Unrealized P&L (Open)"
              value={formatSignedMoney(stats.unrealized_pnl ?? 0, currency)}
              className={pnlColorClass(stats.unrealized_pnl)}
              sub="Excluded from charts"
            />
            <StatMini
              label="Win / Loss"
              value={`${stats.winning_trades ?? 0}W / ${stats.losing_trades ?? 0}L`}
              sub={stats.win_rate_pct != null ? `${stats.win_rate_pct}% win rate` : "No closed trades"}
            />
            <StatMini
              label="Avg Win / Loss"
              value={stats.avg_profit_per_win != null ? formatSignedMoney(stats.avg_profit_per_win, currency) : "—"}
              sub={stats.avg_loss_per_loss != null ? `Loss: ${formatSignedMoney(stats.avg_loss_per_loss, currency)}` : "Loss: —"}
              className="text-emerald-400"
            />
            <StatMini
              label="Avg Trade P&L"
              value={stats.avg_trade_pnl != null ? formatSignedMoney(stats.avg_trade_pnl, currency) : "—"}
              className={pnlColorClass(stats.avg_trade_pnl)}
            />
            <StatMini
              label="Total Fees Paid"
              value={formatMoney(stats.total_fees ?? 0, currency, 4)}
              sub={`${stats.total_closed_trades ?? 0} closed trades`}
            />
          </div>

          {/* Charts */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="rounded-lg border border-border/70 bg-background/40 p-3">
              <div className="text-xs font-medium mb-2 capitalize">{periodTab} Realized P&amp;L ({currency})</div>
              {series.length === 0 ? (
                <div className="h-[220px] flex items-center justify-center text-xs text-muted-foreground">
                  No closed trades yet to plot {periodTab} realized P&amp;L.
                </div>
              ) : (
                <div className="h-[220px]">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={series}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                      <XAxis dataKey="period" tick={{ fontSize: 10, fill: "#94a3b8" }} />
                      <YAxis tick={{ fontSize: 10, fill: "#94a3b8" }} width={58} />
                      <ReferenceLine y={0} stroke="rgba(148,163,184,0.35)" />
                      <Tooltip
                        contentStyle={{ backgroundColor: "#0f172a", border: "1px solid #1e293b", fontSize: 12 }}
                        formatter={(v) => [formatSignedMoney(v, currency), "Realized P&L"]}
                      />
                      <Bar dataKey="realized_pnl" radius={[3, 3, 0, 0]}>
                        {series.map((entry) => (
                          <Cell key={entry.period} fill={Number(entry.realized_pnl) >= 0 ? "#10b981" : "#f43f5e"} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>

            <div className="rounded-lg border border-border/70 bg-background/40 p-3">
              <div className="text-xs font-medium mb-2">Cumulative Realized P&amp;L ({currency})</div>
              {cumulative.length === 0 ? (
                <div className="h-[220px] flex items-center justify-center text-xs text-muted-foreground">
                  No closed trades yet to plot cumulative P&amp;L.
                </div>
              ) : (
                <div className="h-[220px]">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={cumulative}>
                      <defs>
                        <linearGradient id="wlCumPnl" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="#22d3ee" stopOpacity={0.35} />
                          <stop offset="95%" stopColor="#22d3ee" stopOpacity={0.02} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                      <XAxis dataKey="date" tick={{ fontSize: 10, fill: "#94a3b8" }} />
                      <YAxis tick={{ fontSize: 10, fill: "#94a3b8" }} width={58} />
                      <ReferenceLine y={0} stroke="rgba(148,163,184,0.35)" />
                      <Tooltip
                        contentStyle={{ backgroundColor: "#0f172a", border: "1px solid #1e293b", fontSize: 12 }}
                        formatter={(v) => [formatSignedMoney(v, currency), "Cumulative P&L"]}
                      />
                      <Area type="monotone" dataKey="cumulative_pnl" stroke="#22d3ee" fill="url(#wlCumPnl)" strokeWidth={2} />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>
          </div>

          {/* AI vs Manual Comparison */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <CompareCard title="AI Auto Trading Performance" icon={<Bot className="h-4 w-4 text-cyan-400" />} stat={aiStats} currency={currency} accent="border-cyan-500/30" />
            <CompareCard title="Manual Spot Trading Performance" icon={<User className="h-4 w-4 text-slate-300" />} stat={manualStats} currency={currency} accent="border-border" />
          </div>

          {/* Methodology Note */}
          <div className="rounded-lg border border-border/60 bg-muted/15 px-3 py-2.5 text-[11px] text-muted-foreground flex items-start gap-2">
            <Info className="h-3.5 w-3.5 text-cyan-400 shrink-0 mt-0.5" />
            <span>{data?.methodology}</span>
          </div>
        </div>
      )}
    </section>
  );
}

function StatMini({ label, value, sub, className = "" }) {
  return (
    <div className="rounded-lg border border-border/60 bg-background/40 px-3 py-2.5">
      <div className="text-[10px] uppercase tracking-wider text-muted-foreground">{label}</div>
      <div className={`text-sm font-mono tabular-nums font-semibold mt-0.5 ${className}`}>{value}</div>
      {sub && <div className="text-[10px] text-muted-foreground mt-0.5">{sub}</div>}
    </div>
  );
}

function CompareCard({ title, icon, stat, currency, accent }) {
  return (
    <div className={`rounded-lg border ${accent} bg-background/40 p-3.5 space-y-2`}>
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2 text-xs font-semibold">{icon}<span>{title}</span></div>
        <Badge variant="outline" className="text-[10px] font-mono">{stat.total_trades ?? 0} closed</Badge>
      </div>
      <div className="grid grid-cols-3 gap-2 text-xs">
        <div>
          <div className="text-[10px] text-muted-foreground">Realized P&amp;L</div>
          <div className={`font-mono font-semibold ${pnlColorClass(stat.realized_pnl)}`}>
            {formatSignedMoney(stat.realized_pnl ?? 0, currency)}
          </div>
        </div>
        <div>
          <div className="text-[10px] text-muted-foreground">Win Rate</div>
          <div className="font-mono font-semibold">
            {stat.win_rate_pct != null ? `${stat.win_rate_pct}%` : "—"}
          </div>
        </div>
        <div>
          <div className="text-[10px] text-muted-foreground">Avg / Fees</div>
          <div className="font-mono text-[11px]">
            {stat.avg_pnl != null ? formatSignedMoney(stat.avg_pnl, currency) : "—"}
          </div>
          <div className="font-mono text-[10px] text-muted-foreground">Fee: {formatMoney(stat.total_fees ?? 0, currency, 4)}</div>
        </div>
      </div>
    </div>
  );
}
