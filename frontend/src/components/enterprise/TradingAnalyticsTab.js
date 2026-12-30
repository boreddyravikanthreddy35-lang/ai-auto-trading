import React, { useCallback, useEffect, useState } from "react";
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  Cell,
} from "recharts";
import { Download, RefreshCw, BarChart3, TrendingUp } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

const TOOLTIP_STYLE = {
  backgroundColor: "#0c1118",
  border: "1px solid rgba(148,163,184,0.25)",
  borderRadius: "8px",
  fontSize: "11px",
  color: "#e2e8f0",
};

export function TradingAnalyticsTab({ defaultMode = "PAPER" }) {
  const [mode, setMode] = useState(defaultMode);
  const [granularity, setGranularity] = useState("daily");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.get("/enterprise/analytics", { params: { mode, days: 90 } });
      setData(res.data);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Failed to load trading analytics");
    } finally {
      setLoading(false);
    }
  }, [mode]);

  useEffect(() => {
    load();
  }, [load]);

  const handleExport = async () => {
    try {
      const res = await api.get("/enterprise/analytics/export", {
        params: { mode },
        responseType: "blob",
      });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = `signalforge_${mode.toLowerCase()}_trades.csv`;
      a.click();
      URL.revokeObjectURL(url);
      toast.success(`Exported ${mode} CSV report`);
    } catch {
      toast.error("Failed to export CSV (sign in required)");
    }
  };

  const chartData =
    granularity === "monthly"
      ? (data?.monthly_series || []).map((r) => ({ label: r.month, pnl: r.pnl, trades: r.trades }))
      : granularity === "weekly"
      ? (data?.weekly_series || []).map((r) => ({ label: r.week, pnl: r.pnl, trades: r.trades }))
      : (data?.daily_series || []).map((r) => ({ label: r.date, pnl: r.pnl, trades: r.trades }));

  return (
    <div className="space-y-5" data-testid="enterprise-analytics-tab">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-lg border border-border bg-card p-0.5 text-xs">
            {["PAPER", "LIVE"].map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setMode(m)}
                className={`px-3 py-1 rounded-md font-mono font-semibold transition-colors ${
                  mode === m
                    ? m === "LIVE"
                      ? "bg-[hsl(var(--warning))] text-black"
                      : "bg-primary text-primary-foreground"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {m} ONLY
              </button>
            ))}
          </div>
          <Badge variant="outline" className="text-[10px] font-mono border-border">
            Isolated Environment — Never Mixed
          </Badge>
        </div>

        <div className="flex items-center gap-2">
          <Button size="sm" variant="outline" onClick={handleExport} className="h-8 text-xs">
            <Download className="h-3.5 w-3.5 mr-1.5" /> Export CSV
          </Button>
          <Button size="sm" variant="ghost" onClick={load} disabled={loading} className="h-8 text-xs">
            <RefreshCw className={`h-3.5 w-3.5 mr-1 ${loading ? "animate-spin" : ""}`} /> Refresh
          </Button>
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
        {[
          { label: "Total Trades", value: data?.total_trades ?? 0, sub: `${data?.winning_trades ?? 0}W / ${data?.losing_trades ?? 0}L` },
          { label: "Win Rate", value: `${data?.win_rate_pct ?? 0}%`, sub: `Fees: $${Number(data?.total_fees_usdt || 0).toFixed(2)}` },
          {
            label: "Net Profit",
            value: `$${Number(data?.net_profit_usdt || 0).toFixed(2)}`,
            sub: `Gross +$${Number(data?.gross_profit_usdt || 0).toFixed(2)} / -$${Number(data?.gross_loss_usdt || 0).toFixed(2)}`,
            tone: Number(data?.net_profit_usdt || 0) >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]",
          },
          {
            label: "Profit Factor",
            value: data?.profit_factor != null ? Number(data.profit_factor).toFixed(2) : "—",
            sub: `Max DD: $${Number(data?.max_drawdown_usdt || 0).toFixed(2)}`,
          },
          {
            label: "Avg Win / Loss",
            value: `$${Number(data?.avg_win_usdt || 0).toFixed(2)} / $${Math.abs(Number(data?.avg_loss_usdt || 0)).toFixed(2)}`,
            sub: data?.avg_holding_minutes != null ? `Avg Hold: ${data.avg_holding_minutes}m` : "Avg Hold: —",
          },
        ].map((k) => (
          <Card key={k.label} className="border-border bg-card min-w-0">
            <CardContent className="p-3.5 space-y-1">
              <div className="text-[10px] uppercase tracking-wider text-muted-foreground font-semibold">{k.label}</div>
              <div className={`font-mono text-lg font-bold truncate ${k.tone || "text-foreground"}`}>{k.value}</div>
              <div className="text-[10px] font-mono text-muted-foreground truncate">{k.sub}</div>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* P&L Chart */}
      <Card className="border-border bg-card">
        <CardHeader className="py-3.5 px-5 border-b border-border/60 flex flex-row items-center justify-between gap-2 flex-wrap">
          <div className="flex items-center gap-2">
            <BarChart3 className="h-4 w-4 text-primary" />
            <div>
              <CardTitle className="text-sm font-semibold">{mode} Realized P&L Performance</CardTitle>
              <CardDescription className="text-xs">Verified database transactions only.</CardDescription>
            </div>
          </div>
          <div className="inline-flex rounded-md border border-border bg-background p-0.5 text-[11px]">
            {["daily", "weekly", "monthly"].map((g) => (
              <button
                key={g}
                type="button"
                onClick={() => setGranularity(g)}
                className={`px-2.5 py-1 rounded capitalize ${
                  granularity === g ? "bg-primary/15 text-primary font-semibold" : "text-muted-foreground"
                }`}
              >
                {g}
              </button>
            ))}
          </div>
        </CardHeader>
        <CardContent className="p-4 h-64">
          {chartData.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                <XAxis dataKey="label" tick={{ fill: "#94a3b8", fontSize: 10 }} />
                <YAxis tick={{ fill: "#94a3b8", fontSize: 10 }} />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Bar dataKey="pnl" radius={[4, 4, 0, 0]}>
                  {chartData.map((entry, idx) => (
                    <Cell key={idx} fill={entry.pnl >= 0 ? "#22c55e" : "#ef4444"} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <div className="h-full flex items-center justify-center text-xs text-muted-foreground">
              No closed {mode} trades recorded in this window.
            </div>
          )}
        </CardContent>
      </Card>

      {/* Strategy Performance Comparison */}
      <Card className="border-border bg-card">
        <CardHeader className="py-3.5 px-5 border-b border-border/60">
          <div className="flex items-center gap-2">
            <TrendingUp className="h-4 w-4 text-primary" />
            <CardTitle className="text-sm font-semibold">Strategy-Wise Performance ({mode})</CardTitle>
          </div>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          {(data?.strategy_performance || []).length ? (
            <table className="w-full text-xs font-mono">
              <thead className="bg-muted/30 text-muted-foreground uppercase text-[10px]">
                <tr>
                  <th className="text-left px-4 py-2.5">Strategy</th>
                  <th className="text-right px-4 py-2.5">Trades</th>
                  <th className="text-right px-4 py-2.5">Win Rate</th>
                  <th className="text-right px-4 py-2.5">Fees</th>
                  <th className="text-right px-4 py-2.5">Net P&L</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                {data.strategy_performance.map((s) => (
                  <tr key={s.strategy} className="hover:bg-muted/20">
                    <td className="px-4 py-2.5 font-sans font-medium text-foreground">{s.strategy}</td>
                    <td className="px-4 py-2.5 text-right">{s.trades}</td>
                    <td className="px-4 py-2.5 text-right">{s.win_rate_pct}%</td>
                    <td className="px-4 py-2.5 text-right text-muted-foreground">${Number(s.fees_usdt).toFixed(2)}</td>
                    <td className={`px-4 py-2.5 text-right font-semibold ${s.net_pnl_usdt >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}`}>
                      ${Number(s.net_pnl_usdt).toFixed(2)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <div className="p-6 text-center text-xs text-muted-foreground">No strategy metrics available yet for {mode}.</div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
