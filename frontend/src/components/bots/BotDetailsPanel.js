import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import {
  Bot as BotIcon, Play, Pause, OctagonX, ShieldCheck, ShieldAlert, CheckCircle2,
  XCircle, AlertTriangle, BarChart3, History, Settings2, Activity, ChevronLeft, ChevronRight, X,
} from "lucide-react";
import {
  ResponsiveContainer, AreaChart, Area, BarChart, Bar, XAxis, YAxis, Tooltip, CartesianGrid,
} from "recharts";
import { api, getErrorMessage } from "@/lib/api";
import { formatUSD } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { BotFormDialog } from "./BotFormDialog";
import {
  AGENT_ORDER, STATUS_META, fmtRelativeNext, fmtTime, getBotMode, getBotStatus, modeBadgeClass,
} from "./botUtils";

export function BotDetailsPanel({ bot, onChange, onClose, onDeleteAsk, onRunNow, runningId }) {
  const [tab, setTab] = useState("overview");
  const [analytics, setAnalytics] = useState(null);
  const [runsData, setRunsData] = useState({ runs: [], total: 0, page: 1, page_size: 12 });
  const [loadingA, setLoadingA] = useState(false);
  const [loadingR, setLoadingR] = useState(false);
  const [perfEnv, setPerfEnv] = useState("paper");

  // Execution history filters
  const [actionFilter, setActionFilter] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("all");
  const [modeFilter, setModeFilter] = useState("all");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [sortOrder, setSortOrder] = useState("desc");
  const [page, setPage] = useState(1);

  // Risk controls form
  const [riskForm, setRiskForm] = useState({});
  const [savingRisk, setSavingRisk] = useState(false);

  const botModeVal = getBotMode(bot);
  useEffect(() => {
    setRiskForm({
      max_trade_amount: bot.max_trade_amount ?? Math.max(Number(bot.size_usd || 100), 500),
      max_daily_loss: bot.max_daily_loss ?? 500,
      max_open_positions: bot.max_open_positions ?? 5,
      stop_loss_pct: bot.stop_loss_pct ?? 2.0,
      take_profit_pct: bot.take_profit_pct ?? 4.0,
      max_capital_allocation: bot.max_capital_allocation ?? 10000,
      max_consecutive_failures: bot.max_consecutive_failures ?? 5,
    });
    setPage(1);
    setPerfEnv(botModeVal === "paper" ? "paper" : "live");
  }, [bot.id, bot.size_usd, bot.max_trade_amount, bot.max_daily_loss, bot.max_open_positions, bot.stop_loss_pct, bot.take_profit_pct, bot.max_capital_allocation, bot.max_consecutive_failures, botModeVal]);

  const loadAnalytics = useCallback(async () => {
    setLoadingA(true);
    try {
      const { data } = await api.get(`/bots/${bot.id}/analytics`);
      setAnalytics(data);
    } catch {
      /* keep silent */
    } finally {
      setLoadingA(false);
    }
  }, [bot.id]);

  const loadRuns = useCallback(async () => {
    setLoadingR(true);
    try {
      const { data } = await api.get(`/bots/${bot.id}/runs`, {
        params: {
          page,
          page_size: 12,
          action: actionFilter !== "ALL" ? actionFilter : undefined,
          status: statusFilter !== "all" ? statusFilter : undefined,
          mode: modeFilter !== "all" ? modeFilter : undefined,
          date_from: dateFrom || undefined,
          date_to: dateTo || undefined,
          sort: sortOrder,
        },
      });
      setRunsData(data);
    } catch {
      /* keep silent */
    } finally {
      setLoadingR(false);
    }
  }, [bot.id, page, actionFilter, statusFilter, modeFilter, dateFrom, dateTo, sortOrder]);

  useEffect(() => {
    loadAnalytics();
  }, [loadAnalytics, bot.last_execution_at]);

  useEffect(() => {
    loadRuns();
  }, [loadRuns, bot.last_execution_at]);

  const handleToggle = async () => {
    try {
      await api.patch(`/bots/${bot.id}`, { active: !bot.active });
      toast.success(bot.active ? "Bot paused" : "Bot resumed on backend schedule");
      onChange?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to update bot status"));
    }
  };

  const handleEmergencyStop = async () => {
    try {
      await api.post(`/bots/${bot.id}/emergency-stop`);
      toast.warning(`Emergency Stop triggered for ${bot.name}`);
      onChange?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Emergency stop failed"));
    }
  };

  const saveRisk = async () => {
    setSavingRisk(true);
    try {
      await api.patch(`/bots/${bot.id}`, {
        max_trade_amount: Number(riskForm.max_trade_amount),
        max_daily_loss: Number(riskForm.max_daily_loss),
        max_open_positions: Number(riskForm.max_open_positions),
        stop_loss_pct: Number(riskForm.stop_loss_pct),
        take_profit_pct: Number(riskForm.take_profit_pct),
        max_capital_allocation: Number(riskForm.max_capital_allocation),
        max_consecutive_failures: Number(riskForm.max_consecutive_failures),
      });
      toast.success("Risk limits saved and enforced on backend");
      onChange?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to save risk limits"));
    } finally {
      setSavingRisk(false);
    }
  };

  const statusKey = getBotStatus(bot);
  const stMeta = STATUS_META[statusKey];
  const mode = getBotMode(bot);
  const latestRun = analytics?.latest_run;
  const latestSig = latestRun?.signal;
  const decision = latestRun?.decision_engine || {};
  const agents = latestRun?.five_agents || {};
  const checks = latestRun?.checks || [];
  const openPositions = analytics?.open_positions || [];
  const perf = perfEnv === "paper" ? (analytics?.paper || {}) : (analytics?.live || {});
  const totalPages = Math.max(1, Math.ceil((runsData.total || 0) / (runsData.page_size || 12)));

  return (
    <div className="rounded-xl border border-border bg-card overflow-hidden" data-testid="bot-details-panel">
      {/* Header */}
      <div className="px-4 py-3.5 border-b border-border flex flex-wrap items-center justify-between gap-2 bg-background/30">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="h-9 w-9 rounded-lg bg-primary/15 border border-primary/30 flex items-center justify-center shrink-0">
            <BotIcon className="h-4.5 w-4.5 text-primary" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="font-display font-semibold text-base truncate">{bot.name}</h2>
              <Badge variant="outline" className={`text-[10px] ${stMeta.badge}`}>
                <span className={`inline-block h-1.5 w-1.5 rounded-full mr-1.5 ${stMeta.dot}`} />
                {stMeta.label}
              </Badge>
              <Badge variant="outline" className={`text-[10px] uppercase ${modeBadgeClass(mode)}`}>
                {mode}
              </Badge>
            </div>
            <div className="text-[11px] text-muted-foreground font-mono">
              {bot.symbol} · {bot.timeframe} · {bot.model === "claude" ? "Claude" : "Gemini"} · Every {bot.interval_minutes}m
            </div>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <Button size="sm" variant="outline" onClick={() => onRunNow(bot)} disabled={runningId === bot.id} className="h-8 text-xs">
            <Play className="h-3.5 w-3.5 mr-1" /> {runningId === bot.id ? "Running…" : "Run Now"}
          </Button>
          <Button size="sm" variant="outline" onClick={handleToggle} className="h-8 text-xs">
            {bot.active ? <><Pause className="h-3.5 w-3.5 mr-1" /> Pause</> : <><Play className="h-3.5 w-3.5 mr-1" /> Resume</>}
          </Button>
          <BotFormDialog
            bot={bot}
            onSaved={() => { onChange?.(); loadAnalytics(); }}
            triggerLabel={<><Settings2 className="h-3.5 w-3.5 mr-1" /> Edit</>}
            triggerVariant="outline"
            triggerSize="sm"
          />
          <Button size="sm" variant="destructive" onClick={handleEmergencyStop} className="h-8 text-xs" data-testid="bot-emergency-stop-btn">
            <OctagonX className="h-3.5 w-3.5 mr-1" /> Stop
          </Button>
          <Button size="icon" variant="ghost" onClick={onClose} className="h-8 w-8"><X className="h-4 w-4" /></Button>
        </div>
      </div>

      {/* Tabs */}
      <div className="px-4 py-2 border-b border-border flex flex-wrap gap-1.5 bg-background/20">
        {[
          { id: "overview", label: "Overview & 5-Agent AI", icon: Activity },
          { id: "performance", label: "Performance", icon: BarChart3 },
          { id: "risk", label: "Risk Controls", icon: ShieldCheck },
          { id: "history", label: `Execution History (${runsData.total || 0})`, icon: History },
        ].map((t) => {
          const Icon = t.icon;
          const active = tab === t.id;
          return (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium flex items-center gap-1.5 transition-colors ${
                active ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground hover:bg-muted/40"
              }`}
            >
              <Icon className="h-3.5 w-3.5" /> {t.label}
            </button>
          );
        })}
      </div>

      {/* Body */}
      <div className="p-4 space-y-4">
        {tab === "overview" && (
          <>
            {/* Section A: Bot Overview & Scheduling */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
              <MetricBox label="Last Attempt" value={fmtTime(bot.last_execution_at)} />
              <MetricBox label="Last Success" value={fmtTime(bot.last_successful_at)} />
              <MetricBox label="Next Scheduled" value={bot.active ? fmtRelativeNext(bot.next_run_at) : "Paused"} sub={bot.next_run_at ? fmtTime(bot.next_run_at) : null} />
              <MetricBox label="Open Positions" value={`${openPositions.length}`} sub={openPositions.length ? openPositions[0].symbol : "Flat"} />
            </div>

            {bot.last_error ? (
              <div className="rounded-lg border border-[hsl(var(--down))]/40 bg-[hsl(var(--down))]/10 p-3 text-xs flex items-start gap-2 text-[hsl(var(--down))]">
                <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                <span><strong>Last Error:</strong> {bot.last_error}</span>
              </div>
            ) : null}

            {/* 7-step pre-trade validation */}
            {checks.length > 0 ? (
              <div className="rounded-lg border border-border bg-background/30 p-3">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground mb-2">
                  Latest 7-Step Pre-Trade Safety Gate
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-1.5 text-[11px]">
                  {checks.map((c, idx) => (
                    <div key={idx} className="flex items-start gap-1.5">
                      {c.passed ? (
                        <CheckCircle2 className="h-3.5 w-3.5 text-[hsl(var(--up))] shrink-0 mt-0.5" />
                      ) : (
                        <XCircle className="h-3.5 w-3.5 text-[hsl(var(--down))] shrink-0 mt-0.5" />
                      )}
                      <span className="text-muted-foreground">
                        <strong className="text-foreground">{c.step}:</strong> {c.detail}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            ) : null}

            {/* Section B: 5-Agent Decision Engine */}
            <div className="rounded-xl border border-border bg-background/30 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="font-display font-semibold text-sm flex items-center gap-2">
                    <ShieldCheck className="h-4 w-4 text-primary" /> 5-Agent AI Decision Engine
                  </div>
                  <div className="text-[11px] text-muted-foreground">
                    Model analytical confidence is NOT a guaranteed probability of trading success.
                  </div>
                </div>
                {latestRun ? (
                  <div className="flex items-center gap-2">
                    <Badge
                      variant="outline"
                      className={`text-xs font-mono ${
                        decision.verdict === "TRADE" || decision.verdict === "BUY" || decision.verdict === "SELL"
                          ? "text-[hsl(var(--up))] border-[hsl(var(--up))]/40"
                          : decision.verdict === "NO TRADE"
                            ? "text-[hsl(var(--down))] border-[hsl(var(--down))]/40"
                            : "text-[hsl(var(--warning))] border-[hsl(var(--warning))]/40"
                      }`}
                    >
                      Final: {latestSig?.action || decision.verdict || "NO TRADE"}
                    </Badge>
                    {latestSig?.confidence !== undefined ? (
                      <Badge variant="outline" className="text-xs font-mono">
                        {Math.round(Number(latestSig.confidence) * 100)}% model score
                      </Badge>
                    ) : null}
                  </div>
                ) : null}
              </div>

              {loadingA && !latestRun ? (
                <div className="text-xs text-muted-foreground py-4 text-center">Loading latest 5-Agent analysis…</div>
              ) : !latestRun ? (
                <div className="text-xs text-muted-foreground py-6 text-center border border-dashed border-border rounded-lg">
                  No execution cycles recorded yet. Click <strong>Run Now</strong> to generate a real 5-Agent analysis.
                </div>
              ) : (
                <>
                  <div className="rounded-lg border border-border/60 bg-card/60 p-3 text-xs space-y-1">
                    <div className="flex flex-wrap justify-between gap-2">
                      <span className="font-medium text-foreground">
                        Risk Validation: <span className="font-mono text-primary">{latestRun.risk_validation || decision.verdict || "—"}</span>
                      </span>
                      <span className="text-muted-foreground font-mono text-[11px]">
                        Signal generated: {fmtTime(latestRun.signal_timestamp || latestRun.created_at)}
                      </span>
                    </div>
                    <p className="text-muted-foreground">
                      {latestRun.skip_reason || decision.reason || latestSig?.reasoning || "Signal evaluated by 5-Agent Engine."}
                    </p>
                  </div>

                  {Object.keys(agents).length > 0 ? (
                    <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-2.5">
                      {AGENT_ORDER.filter((k) => agents[k]).map((key) => {
                        const a = agents[key];
                        const res = String(a.analysis_result || "").toUpperCase();
                        const badgeCls = res === "PASS"
                          ? "text-[hsl(var(--up))] border-[hsl(var(--up))]/40"
                          : res === "FAIL"
                            ? "text-[hsl(var(--down))] border-[hsl(var(--down))]/40"
                            : "text-[hsl(var(--warning))] border-[hsl(var(--warning))]/40";
                        return (
                          <div key={key} className="rounded-lg border border-border bg-card p-3 space-y-1.5 text-xs">
                            <div className="flex items-center justify-between gap-1">
                              <span className="font-semibold text-foreground">{a.name || key}</span>
                              <Badge variant="outline" className={`text-[10px] font-mono ${badgeCls}`}>
                                {res || a.state || "—"}
                              </Badge>
                            </div>
                            <div className="flex items-center justify-between text-[11px] font-mono text-muted-foreground">
                              <span>Vote: <strong className="text-foreground">{a.recommendation || a.state || "—"}</strong></span>
                              {a.confidence !== undefined ? <span>{Math.round(Number(a.confidence))}%</span> : null}
                            </div>
                            <p className="text-[11px] text-muted-foreground leading-snug">
                              {a.explanation || a.rationale || "—"}
                            </p>
                          </div>
                        );
                      })}
                    </div>
                  ) : (
                    <div className="text-xs text-muted-foreground italic">
                      Run a fresh cycle to populate the full per-agent breakdown for this historical record.
                    </div>
                  )}
                </>
              )}
            </div>
          </>
        )}

        {tab === "performance" && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs text-muted-foreground">
                Strictly computed from real persisted executions. Zero fabricated stats.
              </div>
              <div className="inline-flex rounded-lg border border-border bg-background p-0.5 text-xs">
                {[
                  { id: "paper", label: "Paper (Simulated)" },
                  { id: "live", label: "Live / Testnet" },
                ].map((e) => (
                  <button
                    key={e.id}
                    type="button"
                    onClick={() => setPerfEnv(e.id)}
                    className={`px-3 py-1 rounded font-medium ${perfEnv === e.id ? "bg-primary text-primary-foreground" : "text-muted-foreground"}`}
                  >
                    {e.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
              <MetricBox label="Total Trades" value={perf.total_trades ?? 0} sub={`${perf.closed_trades ?? 0} closed`} />
              <MetricBox label="Wins / Losses" value={`${perf.winning_trades ?? 0} / ${perf.losing_trades ?? 0}`} sub={`Win rate ${perf.win_rate ?? 0}%`} />
              <MetricBox
                label="Realized P&L"
                value={formatUSD(perf.realized_pnl || 0)}
                valClass={(perf.realized_pnl || 0) >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}
              />
              <MetricBox
                label="Unrealized P&L"
                value={formatUSD(perf.unrealized_pnl || 0)}
                valClass={(perf.unrealized_pnl || 0) >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}
              />
              <MetricBox label="Max Drawdown" value={formatUSD(perf.max_drawdown || 0)} />
              <MetricBox label="Avg Trade Return" value={formatUSD(perf.avg_trade_return || 0)} />
              <MetricBox label="Total Bot Cycles" value={analytics?.total_runs ?? 0} />
              <MetricBox label="Mode" value={perfEnv === "paper" ? "PAPER" : "LIVE/TESTNET"} />
            </div>

            <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
              <div className="rounded-lg border border-border bg-background/30 p-3">
                <div className="text-xs font-semibold mb-2">Cumulative Realized P&L</div>
                {(perf.pnl_series || []).length === 0 ? (
                  <div className="h-44 flex items-center justify-center text-xs text-muted-foreground">
                    No closed {perfEnv} trades yet for this bot.
                  </div>
                ) : (
                  <div className="h-44">
                    <ResponsiveContainer width="100%" height="100%">
                      <AreaChart data={perf.pnl_series}>
                        <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                        <XAxis dataKey="label" tick={{ fontSize: 10, fill: "#8b949e" }} />
                        <YAxis tick={{ fontSize: 10, fill: "#8b949e" }} />
                        <Tooltip contentStyle={{ background: "#0d1117", border: "1px solid #1f2937", fontSize: 11 }} />
                        <Area type="monotone" dataKey="pnl" stroke="#00d4ff" fill="rgba(0,212,255,0.18)" strokeWidth={2} />
                      </AreaChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </div>

              <div className="rounded-lg border border-border bg-background/30 p-3">
                <div className="text-xs font-semibold mb-2">Execution Activity (14 Days)</div>
                {(analytics?.activity_series || []).length === 0 ? (
                  <div className="h-44 flex items-center justify-center text-xs text-muted-foreground">
                    No bot runs recorded yet.
                  </div>
                ) : (
                  <div className="h-44">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={analytics.activity_series}>
                        <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                        <XAxis dataKey="day" tick={{ fontSize: 10, fill: "#8b949e" }} />
                        <YAxis tick={{ fontSize: 10, fill: "#8b949e" }} allowDecimals={false} />
                        <Tooltip contentStyle={{ background: "#0d1117", border: "1px solid #1f2937", fontSize: 11 }} />
                        <Bar dataKey="executed" stackId="a" fill="#10b981" name="Executed" />
                        <Bar dataKey="skipped" stackId="a" fill="#f59e0b" name="Skipped" />
                        <Bar dataKey="error" stackId="a" fill="#ef4444" name="Error" />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {tab === "risk" && (
          <div className="space-y-4">
            <div className="rounded-lg border border-primary/30 bg-primary/5 p-3 text-xs text-muted-foreground flex items-start gap-2">
              <ShieldAlert className="h-4 w-4 text-primary shrink-0 mt-0.5" />
              <span>All controls below are strictly enforced on the backend before any order is placed. Violations skip the trade and record the exact rejection reason.</span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 text-xs">
              <div>
                <Label>Max Trade Amount (USD)</Label>
                <Input type="number" min="1" value={riskForm.max_trade_amount ?? ""} onChange={(e) => setRiskForm((f) => ({ ...f, max_trade_amount: e.target.value }))} className="mt-1 font-mono" />
              </div>
              <div>
                <Label>Max Daily Loss (USD)</Label>
                <Input type="number" min="0" value={riskForm.max_daily_loss ?? ""} onChange={(e) => setRiskForm((f) => ({ ...f, max_daily_loss: e.target.value }))} className="mt-1 font-mono" />
              </div>
              <div>
                <Label>Max Open Positions</Label>
                <Input type="number" min="1" max="50" value={riskForm.max_open_positions ?? ""} onChange={(e) => setRiskForm((f) => ({ ...f, max_open_positions: e.target.value }))} className="mt-1 font-mono" />
              </div>
              <div>
                <Label>Stop-Loss (%)</Label>
                <Input type="number" min="0.1" step="0.1" value={riskForm.stop_loss_pct ?? ""} onChange={(e) => setRiskForm((f) => ({ ...f, stop_loss_pct: e.target.value }))} className="mt-1 font-mono" />
              </div>
              <div>
                <Label>Take-Profit (%)</Label>
                <Input type="number" min="0.1" step="0.1" value={riskForm.take_profit_pct ?? ""} onChange={(e) => setRiskForm((f) => ({ ...f, take_profit_pct: e.target.value }))} className="mt-1 font-mono" />
              </div>
              <div>
                <Label>Max Capital Allocation (USD)</Label>
                <Input type="number" min="1" value={riskForm.max_capital_allocation ?? ""} onChange={(e) => setRiskForm((f) => ({ ...f, max_capital_allocation: e.target.value }))} className="mt-1 font-mono" />
              </div>
              <div className="sm:col-span-2 lg:col-span-3">
                <Label>Max Consecutive Failed Executions (Auto-Pause)</Label>
                <Input type="number" min="1" max="50" value={riskForm.max_consecutive_failures ?? ""} onChange={(e) => setRiskForm((f) => ({ ...f, max_consecutive_failures: e.target.value }))} className="mt-1 font-mono max-w-xs" />
              </div>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-border/60">
              <Button size="sm" onClick={saveRisk} disabled={savingRisk}>
                {savingRisk ? "Saving…" : "Save Risk Rules"}
              </Button>
              <Button size="sm" variant="destructive" onClick={handleEmergencyStop}>
                <OctagonX className="h-3.5 w-3.5 mr-1.5" /> Emergency Stop This Bot
              </Button>
            </div>
          </div>
        )}

        {tab === "history" && (
          <div className="space-y-3">
            <div className="flex flex-wrap gap-2 items-center text-xs">
              <select value={actionFilter} onChange={(e) => { setActionFilter(e.target.value); setPage(1); }} className="h-8 rounded-md border border-border bg-background px-2">
                <option value="ALL">All Signals</option>
                <option value="BUY">BUY</option>
                <option value="SELL">SELL</option>
                <option value="NO_TRADE">NO TRADE / HOLD</option>
              </select>
              <select value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); setPage(1); }} className="h-8 rounded-md border border-border bg-background px-2">
                <option value="all">All Statuses</option>
                <option value="executed">Executed</option>
                <option value="skipped">Skipped / Rejected</option>
                <option value="error">Failed / Error</option>
              </select>
              <select value={modeFilter} onChange={(e) => { setModeFilter(e.target.value); setPage(1); }} className="h-8 rounded-md border border-border bg-background px-2">
                <option value="all">All Modes</option>
                <option value="paper">Paper</option>
                <option value="live">Live / Testnet</option>
              </select>
              <Input type="date" value={dateFrom} onChange={(e) => { setDateFrom(e.target.value); setPage(1); }} className="h-8 w-36 text-xs bg-background" />
              <Input type="date" value={dateTo} onChange={(e) => { setDateTo(e.target.value); setPage(1); }} className="h-8 w-36 text-xs bg-background" />
              <select value={sortOrder} onChange={(e) => setSortOrder(e.target.value)} className="h-8 rounded-md border border-border bg-background px-2 ml-auto">
                <option value="desc">Newest First</option>
                <option value="asc">Oldest First</option>
              </select>
            </div>

            {loadingR && !runsData.runs.length ? (
              <div className="py-8 text-center text-xs text-muted-foreground">Loading execution history…</div>
            ) : !runsData.runs.length ? (
              <div className="py-8 text-center text-xs text-muted-foreground border border-dashed border-border rounded-lg">
                No executions match the selected filters.
              </div>
            ) : (
              <div className="overflow-x-auto border border-border rounded-lg">
                <table className="w-full text-xs">
                  <thead className="bg-background/50 text-muted-foreground border-b border-border text-left">
                    <tr>
                      <th className="py-2 px-3">Date & Time</th>
                      <th className="py-2 px-2">Signal / Model</th>
                      <th className="py-2 px-2">Conf.</th>
                      <th className="py-2 px-2">Mode</th>
                      <th className="py-2 px-2">Status</th>
                      <th className="py-2 px-2">Result / Reason</th>
                      <th className="py-2 px-3 text-right">P&L</th>
                    </tr>
                  </thead>
                  <tbody>
                    {runsData.runs.map((r) => {
                      const trade = r.execution?.trade;
                      const sig = r.signal || {};
                      const stCls = r.status === "executed"
                        ? "text-[hsl(var(--up))] border-[hsl(var(--up))]/40"
                        : r.status === "error"
                          ? "text-[hsl(var(--down))] border-[hsl(var(--down))]/40"
                          : "text-[hsl(var(--warning))] border-[hsl(var(--warning))]/40";
                      const pnlVal = trade?.realized_pnl ?? r.realized_pnl;
                      return (
                        <tr key={r.id} className="border-b border-border/50 hover:bg-muted/20">
                          <td className="py-2 px-3 font-mono whitespace-nowrap text-muted-foreground">{fmtTime(r.created_at)}</td>
                          <td className="py-2 px-2 font-mono whitespace-nowrap">
                            <span className="font-semibold text-foreground">{sig.action || (r.status === "error" ? "ERROR" : "—")}</span>
                            <span className="text-muted-foreground"> · {r.model}</span>
                          </td>
                          <td className="py-2 px-2 font-mono">{sig.confidence !== undefined ? `${Math.round(Number(sig.confidence) * 100)}%` : "—"}</td>
                          <td className="py-2 px-2 uppercase font-mono text-[10px]">{r.execution_mode || "PAPER"}</td>
                          <td className="py-2 px-2">
                            <Badge variant="outline" className={`text-[10px] uppercase ${stCls}`}>{r.status}</Badge>
                          </td>
                          <td className="py-2 px-2 text-muted-foreground max-w-xs truncate" title={r.skip_reason || r.error || ""}>
                            {trade ? `Filled ${Number(trade.quantity).toFixed(5)} @ $${Number(trade.price).toLocaleString()}` : (r.skip_reason || r.error || "—")}
                          </td>
                          <td className="py-2 px-3 text-right font-mono">
                            {pnlVal !== undefined && pnlVal !== null ? (
                              <span className={pnlVal >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}>{formatUSD(pnlVal)}</span>
                            ) : "—"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}

            <div className="flex items-center justify-between text-xs text-muted-foreground">
              <span>Showing page {page} of {totalPages} ({runsData.total || 0} total)</span>
              <div className="flex gap-1.5">
                <Button size="sm" variant="outline" className="h-7 px-2" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                  <ChevronLeft className="h-3.5 w-3.5" />
                </Button>
                <Button size="sm" variant="outline" className="h-7 px-2" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)}>
                  <ChevronRight className="h-3.5 w-3.5" />
                </Button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function MetricBox({ label, value, sub, valClass = "text-foreground" }) {
  return (
    <div className="rounded-lg border border-border/70 bg-background/40 p-2.5">
      <div className="text-[10px] uppercase tracking-wider text-muted-foreground">{label}</div>
      <div className={`font-mono font-semibold text-sm mt-0.5 truncate ${valClass}`}>{value}</div>
      {sub ? <div className="text-[10px] text-muted-foreground font-mono truncate">{sub}</div> : null}
    </div>
  );
}
