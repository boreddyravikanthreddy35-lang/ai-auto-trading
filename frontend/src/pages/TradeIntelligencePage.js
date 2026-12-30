import React, { useState, useEffect, useCallback } from "react";
import { toast } from "sonner";
import {
  Brain,
  Zap,
  CheckCircle2,
  XCircle,
  RefreshCw,
  Layers,
  ShieldCheck,
  Compass,
  GitCompare,
  History,
  HelpCircle,
  AlertTriangle,
  Users,
  SlidersHorizontal,
  Scale,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { CoinSelector } from "@/components/CoinSelector";
import { RejectionExplanationCard } from "@/components/intelligence/RejectionExplanationCard";
import { RejectionAnalyticsPanel } from "@/components/intelligence/RejectionAnalyticsPanel";
import { useAuth } from "@/context/AuthContext";
import { api } from "@/lib/api";
import { formatQuotePrice, shortDate, symbolToPair } from "@/lib/format";

const TIMEFRAMES = ["15m", "1h", "4h", "1d"];
const MODELS = [
  { value: "technical", label: "Quantitative (Live)" },
  { value: "gemini", label: "Gemini AI" },
  { value: "claude", label: "Claude AI" },
];

function statusTone(val) {
  const v = String(val || "").toUpperCase();
  if (["BUY", "APPROVED", "PASSED", "FILLED", "LOW", "PASS"].includes(v)) {
    return "border-[hsl(var(--up))]/40 bg-[hsl(var(--up))]/10 text-[hsl(var(--up))]";
  }
  if (["REJECTED", "FAILED", "SELL", "FAIL", "HIGH"].includes(v)) {
    return "border-[hsl(var(--down))]/40 bg-[hsl(var(--down))]/10 text-[hsl(var(--down))]";
  }
  if (["WAIT", "WARN", "MEDIUM", "PARTIALLY FILLED"].includes(v)) {
    return "border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10 text-[hsl(var(--warning))]";
  }
  return "border-border bg-muted/30 text-muted-foreground";
}

export default function TradeIntelligencePage() {
  const { user } = useAuth();
  const [symbol, setSymbol] = useState("BTCUSDT");
  const [timeframe, setTimeframe] = useState("1h");
  const [model, setModel] = useState("technical");
  const [activeTab, setActiveTab] = useState("rejection");
  const [loading, setLoading] = useState(false);
  const [evalResp, setEvalResp] = useState(null);
  const [errorMsg, setErrorMsg] = useState(null);

  const [rejections, setRejections] = useState([]);
  const [analytics, setAnalytics] = useState(null);
  const [histLoading, setHistLoading] = useState(false);
  const [reevalBusyId, setReevalBusyId] = useState(null);
  const [batchBusy, setBatchBusy] = useState(false);

  const loadHistoryAndAnalytics = useCallback(async () => {
    if (!user) return;
    setHistLoading(true);
    try {
      const [rejRes, anaRes] = await Promise.all([
        api.get("/ai-decisions/rejections", { params: { limit: 150 } }),
        api.get("/ai-decisions/rejections/analytics", { params: { days: 30 } }),
      ]);
      setRejections(rejRes.data?.rejections || []);
      setAnalytics(anaRes.data || null);
    } catch {
      /* keep silent if unauth or empty */
    } finally {
      setHistLoading(false);
    }
  }, [user]);

  const runAnalysis = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const { data } = await api.post("/ai-decisions/evaluate", {
        symbol,
        timeframe,
        model,
        persist_rejection: Boolean(user),
      });
      setEvalResp(data);
      if (user) {
        loadHistoryAndAnalytics();
      }
    } catch (e) {
      const detail = e?.response?.data?.detail || "Failed to evaluate live market data.";
      setErrorMsg(detail);
      toast.error(detail);
    } finally {
      setLoading(false);
    }
  }, [symbol, timeframe, model, user, loadHistoryAndAnalytics]);

  useEffect(() => {
    runAnalysis();
  }, [runAnalysis]);

  useEffect(() => {
    if (user) loadHistoryAndAnalytics();
  }, [user, loadHistoryAndAnalytics]);

  const handleReevaluateCurrent = async () => {
    if (!evalResp?.rejection_id) {
      await runAnalysis();
      toast.success(`Re-evaluated ${symbolToPair(symbol)} on live market data`);
      return;
    }
    setReevalBusyId(evalResp.rejection_id);
    try {
      const { data } = await api.post(`/ai-decisions/rejections/${evalResp.rejection_id}/reevaluate`);
      setEvalResp((prev) => ({
        ...prev,
        data_source: data.data_source,
        indicators: data.indicators,
        signal: data.signal,
        trade_intelligence: data.trade_intelligence,
        evaluated_at: data.reevaluation_summary?.checked_at,
      }));
      if (data.became_eligible) {
        toast.success(`${symbolToPair(data.symbol)} is now ELIGIBLE (no order auto-executed).`);
      } else {
        toast.info(`${symbolToPair(data.symbol)} remains ${data.reevaluation_summary?.final_decision}.`);
      }
      loadHistoryAndAnalytics();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Re-evaluation failed");
    } finally {
      setReevalBusyId(null);
    }
  };

  const handleReevaluateOne = async (rejectionId) => {
    setReevalBusyId(rejectionId);
    try {
      const { data } = await api.post(`/ai-decisions/rejections/${rejectionId}/reevaluate`);
      if (data.became_eligible) {
        toast.success(`${symbolToPair(data.symbol)} flipped to ELIGIBLE (no order auto-executed).`);
      } else {
        toast.info(`${symbolToPair(data.symbol)} remains ${data.reevaluation_summary?.final_decision}.`);
      }
      loadHistoryAndAnalytics();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Re-evaluation failed");
    } finally {
      setReevalBusyId(null);
    }
  };

  const handleReevaluatePending = async () => {
    setBatchBusy(true);
    try {
      const { data } = await api.post("/ai-decisions/rejections/reevaluate-pending");
      const elig = (data.results || []).filter((x) => x.became_eligible).length;
      toast.success(`Re-evaluated ${data.checked} pending setup(s) · ${elig} became eligible (no auto-execution).`);
      loadHistoryAndAnalytics();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Batch re-evaluation failed");
    } finally {
      setBatchBusy(false);
    }
  };

  const intel = evalResp?.trade_intelligence || null;
  const statuses = intel?.statuses || {};
  const breakdown = intel?.rejection_score_breakdown || null;
  const rejectionAnalysis = intel?.rejection_analysis || null;
  const agentsMap = intel?.five_agents || {};
  const tradingMemory = intel?.trading_memory || analytics?.trading_memory || null;

  return (
    <div className="px-4 md:px-6 lg:px-8 py-6 space-y-6 pb-24">
      {/* Header Banner */}
      <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 flex-wrap">
            <div className="h-9 w-9 rounded-lg bg-primary/10 border border-primary/30 flex items-center justify-center">
              <Brain className="h-5 w-5 text-primary" />
            </div>
            <h1 className="font-display font-bold text-2xl tracking-tight">
              Adaptive AI Trade Rejection Intelligence
            </h1>
            <Badge variant="outline" className="border-primary/40 text-primary text-[11px] font-mono">
              Decision Audit Engine
            </Badge>
          </div>
          <p className="text-sm text-muted-foreground mt-1">
            Live market regime analysis, 5-Agent decision audit, de-correlated scoring, counterfactual scenarios, and persistent rejection analytics.
          </p>
        </div>

        {/* Live Controls */}
        <div className="flex items-center gap-2.5 flex-wrap">
          <CoinSelector
            value={symbol}
            onChange={setSymbol}
            testId="trade-intel-symbol-select"
            className="w-52"
          />
          <Select value={timeframe} onValueChange={setTimeframe}>
            <SelectTrigger className="w-20 h-9 text-xs"><SelectValue /></SelectTrigger>
            <SelectContent>
              {TIMEFRAMES.map((t) => <SelectItem key={t} value={t}>{t}</SelectItem>)}
            </SelectContent>
          </Select>
          <Select value={model} onValueChange={setModel}>
            <SelectTrigger className="w-40 h-9 text-xs"><SelectValue /></SelectTrigger>
            <SelectContent>
              {MODELS.map((m) => <SelectItem key={m.value} value={m.value}>{m.label}</SelectItem>)}
            </SelectContent>
          </Select>
          <Button size="sm" onClick={runAnalysis} disabled={loading} className="h-9" data-testid="evaluate-pair-btn">
            {loading ? <RefreshCw className="h-3.5 w-3.5 animate-spin mr-1.5" /> : <Zap className="h-3.5 w-3.5 mr-1.5" />}
            Evaluate Live
          </Button>
        </div>
      </div>

      {/* Live Error State */}
      {errorMsg ? (
        <Card className="border-[hsl(var(--down))]/40 bg-[hsl(var(--down))]/10">
          <CardContent className="p-4 flex items-center gap-2 text-xs text-[hsl(var(--down))]">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>{errorMsg}</span>
          </CardContent>
        </Card>
      ) : null}

      {/* Loading Skeleton */}
      {loading && !intel ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((i) => (
            <Card key={i} className="border-border bg-card">
              <CardContent className="p-5 space-y-2 animate-pulse">
                <div className="h-3 w-24 bg-muted rounded" />
                <div className="h-6 w-32 bg-muted rounded" />
                <div className="h-3 w-full bg-muted/60 rounded" />
              </CardContent>
            </Card>
          ))}
        </div>
      ) : null}

      {intel ? (
        <>
          {/* 4-Layer Status Separation Strip (Req 10) */}
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-3" data-testid="status-separation-strip">
            {[
              { label: "AI Recommendation", value: statuses.ai_recommendation || "WAIT", sub: "Signal direction" },
              { label: "Strategy Validation", value: statuses.strategy_validation || "FAILED", sub: intel.strategy_selector?.strategy || "—" },
              { label: "Risk Validation", value: statuses.risk_validation || "REJECTED", sub: `R:R 1:${Number(intel.decision_engine?.rr_ratio || 0).toFixed(2)}` },
              { label: "Execution Status", value: statuses.execution_status || "NOT SUBMITTED", sub: "No order placed" },
              { label: "Final Decision", value: statuses.final_decision || "WAIT", sub: `Score ${intel.trade_quality?.score ?? 0}/${intel.trade_quality?.min_required_score ?? 75}` },
            ].map((item) => (
              <Card key={item.label} className="border-border bg-card">
                <CardContent className="p-3.5 space-y-1.5">
                  <div className="text-[10px] uppercase tracking-wider text-muted-foreground font-semibold">{item.label}</div>
                  <Badge variant="outline" className={`text-xs font-mono font-bold px-2.5 py-0.5 ${statusTone(item.value)}`}>
                    {item.value}
                  </Badge>
                  <div className="text-[10px] text-muted-foreground truncate">{item.sub}</div>
                </CardContent>
              </Card>
            ))}
          </div>

          {/* Market Regime + Strategy Selector + Risk Engine Context */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <Card className="border-border bg-card">
              <CardHeader className="py-3.5 px-5 border-b border-border/60">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Compass className="h-4 w-4 text-primary" />
                    <CardTitle className="text-sm font-semibold">Market Regime Detector</CardTitle>
                  </div>
                  <Badge variant="outline" className="border-primary/40 text-primary text-[10px] font-mono">
                    {intel.regime_detector?.confidence}% Conf
                  </Badge>
                </div>
              </CardHeader>
              <CardContent className="p-4 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs text-muted-foreground">Active Regime</span>
                  <span className="font-mono font-bold text-sm text-foreground">{intel.regime_detector?.regime}</span>
                </div>
                <p className="text-xs text-muted-foreground leading-relaxed">{intel.regime_detector?.description}</p>
              </CardContent>
            </Card>

            <Card className="border-border bg-card">
              <CardHeader className="py-3.5 px-5 border-b border-border/60">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Layers className="h-4 w-4 text-primary" />
                    <CardTitle className="text-sm font-semibold">Strategy Selector</CardTitle>
                  </div>
                  <Badge variant="outline" className="border-primary/40 text-primary text-[10px] font-mono">
                    {intel.strategy_selector?.type}
                  </Badge>
                </div>
              </CardHeader>
              <CardContent className="p-4 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs text-muted-foreground shrink-0">Strategy</span>
                  <span className="font-mono font-bold text-xs text-foreground truncate">{intel.strategy_selector?.strategy}</span>
                </div>
                <p className="text-xs text-muted-foreground leading-relaxed">{intel.strategy_selector?.rationale}</p>
              </CardContent>
            </Card>

            <Card className="border-border bg-card">
              <CardHeader className="py-3.5 px-5 border-b border-border/60">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <ShieldCheck className="h-4 w-4 text-primary" />
                    <CardTitle className="text-sm font-semibold">Risk Engine Guard</CardTitle>
                  </div>
                  <Badge variant="outline" className={`text-[10px] font-mono ${statusTone(intel.risk_engine?.status)}`}>
                    {intel.risk_engine?.status}
                  </Badge>
                </div>
              </CardHeader>
              <CardContent className="p-4 space-y-2 text-xs">
                <div className="flex justify-between font-mono">
                  <span className="text-muted-foreground">Live Price</span>
                  <span className="text-foreground font-semibold">
                    {evalResp?.indicators?.price ? formatQuotePrice(evalResp.indicators.price, symbol) : "—"}
                  </span>
                </div>
                <div className="flex justify-between font-mono">
                  <span className="text-muted-foreground">Max / Proposed Risk</span>
                  <span className="text-foreground">
                    ${intel.risk_engine?.max_loss_usd} / ${intel.risk_engine?.proposed_loss_usd}
                  </span>
                </div>
                <p className="text-[11px] text-muted-foreground">
                  Risk approval alone does <strong>not</strong> authorize a trade if strategy rules fail.
                </p>
              </CardContent>
            </Card>
          </div>

          {/* Quick Jump Action Pills */}
          <div className="flex items-center gap-2 flex-wrap">
            {[
              { tab: "rejection", label: "View Full Explanation", icon: AlertTriangle },
              { tab: "agents", label: "View Agent Analysis", icon: Users },
              { tab: "scores", label: "View Indicator Breakdown", icon: SlidersHorizontal },
              { tab: "counterfactual", label: "View Counterfactual Analysis", icon: GitCompare },
              { tab: "history", label: "View Rejection History", icon: History },
            ].map((b) => {
              const Icon = b.icon;
              return (
                <Button
                  key={b.tab}
                  size="sm"
                  variant={activeTab === b.tab ? "default" : "outline"}
                  onClick={() => setActiveTab(b.tab)}
                  className="h-8 text-xs"
                >
                  <Icon className="h-3.5 w-3.5 mr-1.5" />
                  {b.label}
                </Button>
              );
            })}
            <span className="ml-auto text-[10px] font-mono text-muted-foreground">
              Feed: {evalResp?.data_source || "live"} · {evalResp?.evaluated_at ? shortDate(evalResp.evaluated_at) : ""}
            </span>
          </div>

          {/* Main Audit Tabs */}
          <Tabs value={activeTab} onValueChange={setActiveTab} className="w-full">
            <TabsList className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 h-auto min-h-10 gap-1 p-1">
              <TabsTrigger value="rejection" className="text-xs">Why Not?</TabsTrigger>
              <TabsTrigger value="agents" className="text-xs">5-Agent Audit</TabsTrigger>
              <TabsTrigger value="counterfactual" className="text-xs">Counterfactual (4)</TabsTrigger>
              <TabsTrigger value="scores" className="text-xs">Score Breakdown</TabsTrigger>
              <TabsTrigger value="history" className="text-xs">History & Charts</TabsTrigger>
              <TabsTrigger value="memory" className="text-xs">Memory & Conflict</TabsTrigger>
            </TabsList>

            {/* Tab 1: Full Rejection Explanation */}
            <TabsContent value="rejection" className="mt-4">
              <RejectionExplanationCard
                analysis={rejectionAnalysis}
                onReevaluate={handleReevaluateCurrent}
                reevaluating={loading || (evalResp?.rejection_id && reevalBusyId === evalResp.rejection_id)}
              />
            </TabsContent>

            {/* Tab 2: Individual 5-Agent Explanations */}
            <TabsContent value="agents" className="mt-4">
              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4" data-testid="five-agent-audit-grid">
                {Object.entries(agentsMap).map(([key, ag]) => (
                  <Card
                    key={key}
                    className={`border bg-card ${ag.caused_rejection ? "border-orange-500/50" : "border-border"}`}
                  >
                    <CardHeader className="py-3.5 px-4 border-b border-border/60">
                      <div className="flex items-center justify-between gap-2">
                        <div>
                          <CardTitle className="text-sm font-semibold">{ag.name || key.toUpperCase()}</CardTitle>
                          <div className="text-[11px] text-muted-foreground mt-0.5">{ag.question}</div>
                        </div>
                        <div className="text-right shrink-0">
                          <div className="font-mono text-lg font-bold text-foreground">{ag.score}/100</div>
                          <div className="text-[10px] font-mono text-muted-foreground">Conf {ag.confidence ?? ag.score}%</div>
                        </div>
                      </div>
                      <div className="flex items-center gap-1.5 flex-wrap pt-2">
                        <Badge variant="outline" className={`text-[9px] font-mono ${statusTone(ag.recommendation)}`}>
                          Rec: {ag.recommendation || ag.state}
                        </Badge>
                        <Badge variant="outline" className={`text-[9px] font-mono ${statusTone(ag.analysis_result)}`}>
                          {ag.analysis_result || ag.state}
                        </Badge>
                        {ag.caused_rejection ? (
                          <Badge variant="outline" className="text-[9px] font-mono border-orange-500/50 bg-orange-500/15 text-orange-400">
                            Caused Rejection
                          </Badge>
                        ) : null}
                      </div>
                    </CardHeader>
                    <CardContent className="p-4 space-y-3 text-xs">
                      <p className="text-foreground/90 leading-relaxed">{ag.explanation || ag.rationale}</p>
                      {(ag.passed_conditions || []).length > 0 ? (
                        <div className="space-y-1">
                          <div className="text-[10px] font-mono uppercase text-[hsl(var(--up))] font-semibold">Passed</div>
                          {ag.passed_conditions.map((p, i) => (
                            <div key={i} className="flex items-start gap-1.5 text-[11px] text-muted-foreground">
                              <CheckCircle2 className="h-3 w-3 text-[hsl(var(--up))] shrink-0 mt-0.5" />
                              <span>{p}</span>
                            </div>
                          ))}
                        </div>
                      ) : null}
                      {(ag.failed_conditions || []).length > 0 ? (
                        <div className="space-y-1">
                          <div className="text-[10px] font-mono uppercase text-[hsl(var(--down))] font-semibold">Failed</div>
                          {ag.failed_conditions.map((f, i) => (
                            <div key={i} className="flex items-start gap-1.5 text-[11px] text-muted-foreground">
                              <XCircle className="h-3 w-3 text-[hsl(var(--down))] shrink-0 mt-0.5" />
                              <span>{f}</span>
                            </div>
                          ))}
                        </div>
                      ) : null}
                    </CardContent>
                  </Card>
                ))}
              </div>
            </TabsContent>

            {/* Tab 3: 4-Path Counterfactual Scenario Engine */}
            <TabsContent value="counterfactual" className="mt-4">
              <Card className="border-border bg-card">
                <CardHeader className="py-4 px-5 border-b border-border/60">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <GitCompare className="h-4 w-4 text-primary" />
                      <CardTitle className="text-base font-semibold">Counterfactual Scenario Comparison (4 Paths)</CardTitle>
                    </div>
                    <div className="flex items-center gap-2 flex-wrap">
                      <Badge variant="outline" className="border-amber-500/40 bg-amber-500/10 text-amber-400 text-[10px] font-mono">
                        Estimated Scenarios — Not Actual Results
                      </Badge>
                      <Badge variant="outline" className="border-primary/40 text-primary text-[10px] font-mono">
                        Optimal: {intel.counterfactual_engine?.optimal_decision}
                      </Badge>
                    </div>
                  </div>
                  <CardDescription className="text-xs mt-1">
                    {intel.counterfactual_engine?.disclaimer}
                  </CardDescription>
                </CardHeader>
                <CardContent className="p-5 space-y-4">
                  <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
                    {(intel.counterfactual_engine?.scenarios || []).map((s, idx) => {
                      const isBest = intel.counterfactual_engine?.optimal_decision === s.action;
                      return (
                        <div
                          key={idx}
                          className={`p-4 rounded-xl border flex flex-col justify-between gap-3 ${
                            isBest ? "border-primary/50 bg-primary/10" : "border-border/80 bg-background/50"
                          }`}
                        >
                          <div className="space-y-2">
                            <div className="flex items-center justify-between gap-1">
                              <span className="font-semibold text-xs font-mono text-foreground">{s.action}</span>
                              {isBest ? (
                                <Badge variant="outline" className="text-[9px] bg-primary/15 border-primary text-primary">OPTIMAL</Badge>
                              ) : null}
                            </div>
                            <p className="text-[11px] text-muted-foreground leading-relaxed">{s.reason || s.description}</p>
                          </div>
                          <div className="pt-3 border-t border-border/50 space-y-1.5 text-[11px] font-mono">
                            <div className="flex justify-between gap-2">
                              <span className="text-muted-foreground">Est. Entry:</span>
                              <span className="text-foreground text-right">{s.estimated_entry || "—"}</span>
                            </div>
                            <div className="flex justify-between gap-2">
                              <span className="text-muted-foreground">Potential Risk:</span>
                              <span className="text-[hsl(var(--down))] text-right">{s.potential_risk || s.risk}</span>
                            </div>
                            <div className="flex justify-between gap-2">
                              <span className="text-muted-foreground">Potential Reward:</span>
                              <span className="text-[hsl(var(--up))] text-right">{s.potential_reward || s.reward || "—"}</span>
                            </div>
                            <div className="flex justify-between gap-2">
                              <span className="text-muted-foreground">Est. R:R:</span>
                              <span className="text-cyan-400">{s.rr_ratio ? `1:${Number(s.rr_ratio).toFixed(2)}` : "N/A"}</span>
                            </div>
                            {s.required_confirmation ? (
                              <div className="pt-1.5 text-[10px] text-muted-foreground font-sans border-t border-border/40">
                                <strong className="text-foreground">Confirm:</strong> {s.required_confirmation}
                              </div>
                            ) : null}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                  <p className="text-xs text-muted-foreground leading-relaxed border-l-2 border-primary/40 pl-3">
                    <span className="font-semibold text-foreground">Rationale:</span> {intel.counterfactual_engine?.rationale}
                  </p>
                </CardContent>
              </Card>
            </TabsContent>

            {/* Tab 4: De-Correlated Rejection Score Breakdown */}
            <TabsContent value="scores" className="mt-4">
              <Card className="border-border bg-card">
                <CardHeader className="py-4 px-5 border-b border-border/60">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Scale className="h-4 w-4 text-primary" />
                      <CardTitle className="text-base font-semibold">De-Correlated Rejection Score Breakdown</CardTitle>
                    </div>
                    <Badge variant="outline" className={`font-mono text-xs ${breakdown?.passes_threshold ? statusTone("PASSED") : statusTone("FAILED")}`}>
                      Weighted Score: {breakdown?.final_score ?? intel.trade_quality?.score}/100 (Min {breakdown?.required_threshold ?? 75})
                    </Badge>
                  </div>
                  <CardDescription className="text-xs mt-1">{breakdown?.double_count_note}</CardDescription>
                </CardHeader>
                <CardContent className="p-5 space-y-4">
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    {(breakdown?.components || []).map((c) => (
                      <div key={c.key} className="p-3.5 rounded-xl border border-border/70 bg-background/50 space-y-2">
                        <div className="flex items-center justify-between gap-2 text-xs">
                          <span className="font-semibold text-foreground">{c.label}</span>
                          <div className="flex items-center gap-1.5 font-mono">
                            <span className="text-muted-foreground">{c.weight_pct}% wt</span>
                            <Badge variant="outline" className={`text-[9px] px-1.5 py-0 ${c.passed ? statusTone("PASS") : statusTone("FAIL")}`}>
                              {c.score}/{c.threshold}
                            </Badge>
                          </div>
                        </div>
                        <Progress value={c.score} className="h-2 bg-muted" />
                        <div className="flex items-center justify-between text-[10px] font-mono text-muted-foreground">
                          <span>Contribution: <strong className="text-foreground">{c.contribution}</strong> pts</span>
                          <span>{c.passed ? "Meets threshold" : "Below threshold"}</span>
                        </div>
                        <p className="text-[11px] text-muted-foreground leading-snug">{c.explanation}</p>
                      </div>
                    ))}
                  </div>
                </CardContent>
              </Card>
            </TabsContent>

            {/* Tab 5: Persistent Rejection History & Analytics */}
            <TabsContent value="history" className="mt-4">
              <RejectionAnalyticsPanel
                rejections={rejections}
                analytics={analytics}
                loading={histLoading}
                onRefresh={loadHistoryAndAnalytics}
                onReevaluateOne={handleReevaluateOne}
                onReevaluatePending={handleReevaluatePending}
                reevalBusyId={reevalBusyId}
                batchBusy={batchBusy}
              />
            </TabsContent>

            {/* Tab 6: Real Trading Memory & Model Uncertainty */}
            <TabsContent value="memory" className="mt-4 space-y-4">
              <Card className="border-border bg-card">
                <CardHeader className="py-4 px-5 border-b border-border/60">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <History className="h-4 w-4 text-primary" />
                      <CardTitle className="text-base font-semibold">Real Trading Memory (No Synthetic Win Rates)</CardTitle>
                    </div>
                    <Badge variant="outline" className="text-[10px] font-mono border-border">
                      {tradingMemory?.data_status || "EMPTY"}
                    </Badge>
                  </div>
                  <CardDescription className="text-xs mt-1">{tradingMemory?.note}</CardDescription>
                </CardHeader>
                <CardContent className="p-5 space-y-4">
                  {tradingMemory?.regime_performance?.length ? (
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                      {tradingMemory.regime_performance.map((item) => (
                        <div key={item.regime} className="p-4 rounded-xl border border-border/70 bg-background/50 space-y-1.5">
                          <div className="text-xs text-muted-foreground font-mono">{item.regime}</div>
                          <div className="font-mono text-2xl font-bold text-primary">
                            {item.win_rate}% <span className="text-xs font-normal text-muted-foreground">win rate</span>
                          </div>
                          <div className="text-[11px] font-mono text-muted-foreground">
                            {item.trades} closed trade(s) · Net PnL: ${item.net_pnl}
                          </div>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="p-5 rounded-xl border border-border/70 bg-background/40 text-xs text-muted-foreground">
                      No closed trades have been recorded for your account yet. Real regime win rates populate automatically once trades close.
                    </div>
                  )}

                  {tradingMemory?.recent_lessons?.length ? (
                    <div className="space-y-1.5">
                      <div className="text-xs font-semibold text-foreground">Observed Patterns from Rejection History</div>
                      {tradingMemory.recent_lessons.map((l, i) => (
                        <div key={i} className="text-xs text-muted-foreground bg-muted/20 border border-border/50 rounded-lg px-3 py-2">
                          {l}
                        </div>
                      ))}
                    </div>
                  ) : null}
                </CardContent>
              </Card>

              <Card className="border-border bg-card">
                <CardHeader className="py-4 px-5 border-b border-border/60">
                  <div className="flex items-center gap-2">
                    <HelpCircle className="h-4 w-4 text-primary" />
                    <CardTitle className="text-base font-semibold">Sub-Model Disagreement & Uncertainty Gauge</CardTitle>
                  </div>
                </CardHeader>
                <CardContent className="p-5 space-y-4">
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-center">
                    {[
                      { name: "Trend Model", val: intel.uncertainty_gauge?.trend_model },
                      { name: "Momentum Model", val: intel.uncertainty_gauge?.momentum_model },
                      { name: "Sentiment Model", val: intel.uncertainty_gauge?.sentiment_model },
                    ].map((m) => (
                      <div key={m.name} className="p-3.5 rounded-lg border border-border bg-background/50">
                        <div className="text-xs text-muted-foreground">{m.name}</div>
                        <Badge variant="outline" className={`mt-2 font-mono font-bold text-sm px-3 py-0.5 ${statusTone(m.val)}`}>
                          {m.val}
                        </Badge>
                      </div>
                    ))}
                  </div>
                  <div className="p-4 rounded-xl border border-border bg-muted/20 space-y-1.5">
                    <div className="flex items-center justify-between text-xs font-semibold">
                      <span>Uncertainty: <span className="font-mono text-primary">{intel.uncertainty_gauge?.uncertainty}</span></span>
                      <span>Consensus Confidence: <span className="font-mono text-foreground">{intel.uncertainty_gauge?.model_confidence}%</span></span>
                    </div>
                    <p className="text-xs text-muted-foreground leading-relaxed">{intel.uncertainty_gauge?.reason}</p>
                  </div>
                </CardContent>
              </Card>
            </TabsContent>
          </Tabs>
        </>
      ) : null}
    </div>
  );
}
