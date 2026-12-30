import React, { useMemo, useState } from "react";
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from "recharts";
import {
  RefreshCw,
  Search,
  ChevronDown,
  ChevronUp,
  History,
  BarChart3,
  CheckCircle2,
  AlertTriangle,
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { formatQuotePrice, shortDate, symbolToPair } from "@/lib/format";
import { RejectionExplanationCard } from "./RejectionExplanationCard";

const SEV_BADGE = {
  CRITICAL: "border-[hsl(var(--down))]/50 text-[hsl(var(--down))] bg-[hsl(var(--down))]/10",
  HIGH: "border-orange-500/50 text-orange-400 bg-orange-500/10",
  MEDIUM: "border-[hsl(var(--warning))]/50 text-[hsl(var(--warning))] bg-[hsl(var(--warning))]/10",
  LOW: "border-sky-500/40 text-sky-400 bg-sky-500/10",
};

const TOOLTIP_STYLE = {
  backgroundColor: "#0c1118",
  border: "1px solid rgba(148, 163, 184, 0.25)",
  borderRadius: "8px",
  fontSize: "11px",
  color: "#e2e8f0",
};

export function RejectionAnalyticsPanel({
  rejections = [],
  analytics = null,
  loading = false,
  onRefresh,
  onReevaluateOne,
  onReevaluatePending,
  reevalBusyId = null,
  batchBusy = false,
}) {
  const [search, setSearch] = useState("");
  const [decisionFilter, setDecisionFilter] = useState("ALL");
  const [severityFilter, setSeverityFilter] = useState("ALL");
  const [expandedId, setExpandedId] = useState(null);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rejections.filter((r) => {
      if (decisionFilter !== "ALL" && String(r.final_decision || "").toUpperCase() !== decisionFilter) return false;
      if (severityFilter !== "ALL" && String(r.rejection_severity || "").toUpperCase() !== severityFilter) return false;
      if (
        q &&
        !String(r.symbol || "").toLowerCase().includes(q) &&
        !String(r.primary_rejection_reason || "").toLowerCase().includes(q) &&
        !String(r.primary_rejection_code || "").toLowerCase().includes(q) &&
        !String(r.market_regime || "").toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });
  }, [rejections, search, decisionFilter, severityFilter]);

  const total = analytics?.total_rejections ?? rejections.length;

  return (
    <div className="space-y-6" data-testid="rejection-analytics-panel">
      {/* KPI Summary Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        {[
          { label: "Total Logged", value: total, cls: "text-foreground" },
          { label: "Hard Rejected", value: analytics?.hard_rejected_count ?? 0, cls: "text-[hsl(var(--down))]" },
          { label: "WAIT Setups", value: analytics?.wait_count ?? 0, cls: "text-[hsl(var(--warning))]" },
          { label: "Eligible on Re-eval", value: analytics?.eligible_after_reeval ?? 0, cls: "text-[hsl(var(--up))]" },
          {
            label: "Avg Quality Score",
            value: analytics?.avg_quality_score != null ? `${analytics.avg_quality_score}/100` : "—",
            cls: "text-primary",
          },
        ].map((kpi) => (
          <Card key={kpi.label} className="border-border bg-card">
            <CardContent className="p-4">
              <div className="text-[11px] uppercase tracking-wider text-muted-foreground">{kpi.label}</div>
              <div className={`font-mono text-2xl font-bold mt-1 ${kpi.cls}`}>{kpi.value}</div>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Analytics Charts (real persisted rows only) */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card className="border-border bg-card">
          <CardHeader className="py-3.5 px-5 border-b border-border/60">
            <div className="flex items-center gap-2">
              <BarChart3 className="h-4 w-4 text-primary" />
              <CardTitle className="text-sm font-semibold">Daily Rejection Trend (14d)</CardTitle>
            </div>
            <CardDescription className="text-xs">Stacked counts of hard REJECTED vs WAIT evaluations.</CardDescription>
          </CardHeader>
          <CardContent className="p-4 h-64">
            {analytics?.daily_trend?.length ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={analytics.daily_trend}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                  <XAxis dataKey="date" tick={{ fill: "#94a3b8", fontSize: 10 }} />
                  <YAxis allowDecimals={false} tick={{ fill: "#94a3b8", fontSize: 10 }} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Bar dataKey="REJECTED" stackId="a" fill="#ef4444" radius={[0, 0, 0, 0]} />
                  <Bar dataKey="WAIT" stackId="a" fill="#eab308" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="h-full flex items-center justify-center text-xs text-muted-foreground">
                No rejection trend data recorded yet. Evaluate pairs or run bots to build real history.
              </div>
            )}
          </CardContent>
        </Card>

        <Card className="border-border bg-card">
          <CardHeader className="py-3.5 px-5 border-b border-border/60">
            <CardTitle className="text-sm font-semibold">Top Primary Rejection Reasons</CardTitle>
            <CardDescription className="text-xs">Most frequent blocking rules across your persisted history.</CardDescription>
          </CardHeader>
          <CardContent className="p-4 h-64">
            {analytics?.by_reason?.length ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={analytics.by_reason.slice(0, 6)} layout="vertical" margin={{ left: 16 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                  <XAxis type="number" allowDecimals={false} tick={{ fill: "#94a3b8", fontSize: 10 }} />
                  <YAxis type="category" dataKey="reason" width={140} tick={{ fill: "#cbd5e1", fontSize: 10 }} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Bar dataKey="count" fill="#22d3ee" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="h-full flex items-center justify-center text-xs text-muted-foreground">
                No rejection reasons logged yet.
              </div>
            )}
          </CardContent>
        </Card>

        <Card className="border-border bg-card">
          <CardHeader className="py-3.5 px-5 border-b border-border/60">
            <CardTitle className="text-sm font-semibold">Rejection Distribution by Trading Pair</CardTitle>
          </CardHeader>
          <CardContent className="p-4 h-56">
            {analytics?.by_symbol?.length ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={analytics.by_symbol.slice(0, 8)}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                  <XAxis dataKey="symbol" tick={{ fill: "#94a3b8", fontSize: 10 }} />
                  <YAxis allowDecimals={false} tick={{ fill: "#94a3b8", fontSize: 10 }} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Bar dataKey="count" fill="#f97316" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="h-full flex items-center justify-center text-xs text-muted-foreground">
                No pair distribution yet.
              </div>
            )}
          </CardContent>
        </Card>

        <Card className="border-border bg-card">
          <CardHeader className="py-3.5 px-5 border-b border-border/60">
            <CardTitle className="text-sm font-semibold">Weekly Trend & Most Failed Conditions</CardTitle>
          </CardHeader>
          <CardContent className="p-4 space-y-4">
            {analytics?.weekly_trend?.length ? (
              <div className="flex flex-wrap gap-2">
                {analytics.weekly_trend.map((w) => (
                  <div key={w.week} className="rounded-lg border border-border/70 bg-background/60 px-2.5 py-1.5 text-[10px] font-mono">
                    <div className="text-muted-foreground">{w.week}</div>
                    <div className="text-foreground font-semibold">
                      <span className="text-[hsl(var(--down))]">{w.REJECTED}R</span> / <span className="text-[hsl(var(--warning))]">{w.WAIT}W</span>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="text-xs text-muted-foreground">No weekly data yet.</div>
            )}

            <div className="space-y-1.5 pt-2 border-t border-border/50">
              <div className="text-[11px] font-semibold text-foreground uppercase tracking-wider">Most Frequently Failed Rules</div>
              {analytics?.top_failed_conditions?.length ? (
                <div className="space-y-1.5">
                  {analytics.top_failed_conditions.slice(0, 6).map((fc) => (
                    <div key={fc.condition} className="flex items-center justify-between text-xs bg-muted/20 rounded px-2.5 py-1.5 border border-border/50">
                      <span className="text-foreground/90 truncate pr-2">{fc.condition}</span>
                      <span className="font-mono text-orange-400 font-semibold shrink-0">{fc.count}×</span>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-xs text-muted-foreground">No failed rule counts yet.</div>
              )}
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Persistent Rejection Audit History Table */}
      <Card className="border-border bg-card">
        <CardHeader className="py-4 px-5 border-b border-border/60">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <History className="h-4 w-4 text-primary" />
              <CardTitle className="text-base font-semibold">Persistent Rejection History ({filtered.length})</CardTitle>
            </div>
            <div className="flex items-center gap-2 flex-wrap">
              <Button
                size="sm"
                variant="outline"
                onClick={onReevaluatePending}
                disabled={batchBusy}
                className="h-8 text-xs border-primary/40 text-primary hover:bg-primary/10"
                data-testid="reevaluate-pending-btn"
              >
                <RefreshCw className={`h-3 w-3 mr-1.5 ${batchBusy ? "animate-spin" : ""}`} />
                Re-evaluate Pending
              </Button>
              <Button size="sm" variant="ghost" onClick={onRefresh} disabled={loading} className="h-8 text-xs">
                <RefreshCw className={`h-3 w-3 mr-1 ${loading ? "animate-spin" : ""}`} />
                Refresh
              </Button>
            </div>
          </div>

          <div className="flex flex-col sm:flex-row gap-2 pt-3">
            <div className="relative flex-1">
              <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 top-1/2 -translate-y-1/2" />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search pair, regime, or rejection reason…"
                className="h-8 pl-8 text-xs bg-background"
                data-testid="rejection-history-search"
              />
            </div>
            <Select value={decisionFilter} onValueChange={setDecisionFilter}>
              <SelectTrigger className="w-36 h-8 text-xs"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="ALL">All Decisions</SelectItem>
                <SelectItem value="REJECTED">REJECTED</SelectItem>
                <SelectItem value="WAIT">WAIT</SelectItem>
              </SelectContent>
            </Select>
            <Select value={severityFilter} onValueChange={setSeverityFilter}>
              <SelectTrigger className="w-36 h-8 text-xs"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="ALL">All Severities</SelectItem>
                <SelectItem value="CRITICAL">CRITICAL</SelectItem>
                <SelectItem value="HIGH">HIGH</SelectItem>
                <SelectItem value="MEDIUM">MEDIUM</SelectItem>
                <SelectItem value="LOW">LOW</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </CardHeader>

        <CardContent className="p-0">
          {!filtered.length ? (
            <div className="p-8 text-center text-xs text-muted-foreground">
              {loading ? "Loading persisted rejection history…" : "No rejected/WAIT evaluations match your filter. Sign in and evaluate a live pair to begin logging."}
            </div>
          ) : (
            <div className="divide-y divide-border/60">
              {filtered.map((row) => {
                const open = expandedId === row.id;
                const reStatus = row.reevaluation_status || "PENDING";
                return (
                  <div key={row.id} className="transition-colors hover:bg-muted/20">
                    <div
                      onClick={() => setExpandedId(open ? null : row.id)}
                      className="px-4 py-3.5 flex flex-col lg:flex-row lg:items-center justify-between gap-3 cursor-pointer"
                      data-testid="rejection-history-row"
                    >
                      <div className="space-y-1 min-w-0">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="font-mono font-bold text-sm text-foreground">{symbolToPair(row.symbol)}</span>
                          <Badge variant="outline" className="text-[9px] font-mono border-border">{row.direction}</Badge>
                          <Badge
                            variant="outline"
                            className={`text-[9px] font-mono ${
                              row.final_decision === "WAIT"
                                ? "border-[hsl(var(--warning))]/40 text-[hsl(var(--warning))] bg-[hsl(var(--warning))]/10"
                                : "border-[hsl(var(--down))]/40 text-[hsl(var(--down))] bg-[hsl(var(--down))]/10"
                            }`}
                          >
                            {row.final_decision}
                          </Badge>
                          <Badge variant="outline" className={`text-[9px] font-mono ${SEV_BADGE[row.rejection_severity] || SEV_BADGE.MEDIUM}`}>
                            {row.rejection_severity}
                          </Badge>
                          <Badge
                            variant="outline"
                            className={`text-[9px] font-mono ${
                              reStatus === "ELIGIBLE"
                                ? "border-[hsl(var(--up))]/40 text-[hsl(var(--up))] bg-[hsl(var(--up))]/10"
                                : "border-border text-muted-foreground"
                            }`}
                          >
                            {reStatus === "ELIGIBLE" ? (
                              <span className="inline-flex items-center gap-1"><CheckCircle2 className="h-2.5 w-2.5" /> ELIGIBLE NOW</span>
                            ) : reStatus === "STILL_BLOCKED" ? (
                              <span className="inline-flex items-center gap-1"><AlertTriangle className="h-2.5 w-2.5" /> STILL BLOCKED</span>
                            ) : (
                              "PENDING RE-EVAL"
                            )}
                          </Badge>
                        </div>
                        <div className="text-xs text-muted-foreground truncate max-w-2xl">
                          {row.primary_rejection_reason}
                        </div>
                        <div className="text-[10px] font-mono text-muted-foreground/80">
                          {shortDate(row.created_at)} · Regime: {row.market_regime} · Score: {row.trade_quality_score ?? "—"}/{row.min_required_score ?? 75} ·
                          {" "}Conf: {row.ai_confidence != null ? `${Number(row.ai_confidence).toFixed(1)}%` : "—"} ·
                          {" "}Failed: {(row.failed_conditions || []).length} · Price: {row.current_price ? formatQuotePrice(row.current_price, row.symbol) : "—"}
                        </div>
                      </div>

                      <div className="flex items-center gap-2 shrink-0" onClick={(e) => e.stopPropagation()}>
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={reevalBusyId === row.id}
                          onClick={() => onReevaluateOne(row.id)}
                          className="h-7 px-2.5 text-[11px] border-primary/40 text-primary hover:bg-primary/10"
                        >
                          <RefreshCw className={`h-3 w-3 mr-1 ${reevalBusyId === row.id ? "animate-spin" : ""}`} />
                          Re-evaluate
                        </Button>
                        <Button
                          size="icon"
                          variant="ghost"
                          className="h-7 w-7"
                          onClick={() => setExpandedId(open ? null : row.id)}
                          aria-label="Toggle full explanation"
                        >
                          {open ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                        </Button>
                      </div>
                    </div>

                    {open ? (
                      <div className="px-4 pb-4">
                        <RejectionExplanationCard
                          compact
                          analysis={{
                            symbol: row.symbol,
                            direction: row.direction,
                            current_price: row.current_price,
                            ai_confidence: row.ai_confidence,
                            trade_quality_score: row.trade_quality_score,
                            min_required_score: row.min_required_score,
                            market_regime: row.market_regime,
                            selected_strategy: row.selected_strategy,
                            risk_assessment: row.risk_assessment,
                            primary_rejection: row.primary_rejection,
                            secondary_rejections: row.secondary_rejections,
                            successful_conditions: row.successful_conditions,
                            failed_conditions: row.failed_conditions,
                            required_improvements: row.required_improvements,
                            rejection_severity: row.rejection_severity,
                            rejecting_agents: row.rejecting_agents,
                            final_decision: row.final_decision,
                            data_source: row.source,
                            evaluated_at: row.created_at,
                          }}
                        />
                        {row.reevaluation_summary ? (
                          <div className="mt-2 rounded-lg border border-primary/30 bg-primary/5 p-3 text-[11px] font-mono text-foreground">
                            Last re-eval ({shortDate(row.reevaluation_summary.checked_at)}):{" "}
                            Decision <strong>{row.reevaluation_summary.final_decision}</strong> · Score{" "}
                            <strong>{row.reevaluation_summary.trade_quality_score}/{row.reevaluation_summary.min_required_score}</strong> ·
                            Auto-executed: <strong>NO</strong>
                          </div>
                        ) : null}
                      </div>
                    ) : null}
                  </div>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
