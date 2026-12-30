import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Sparkles, RefreshCw, LineChart, Brain, Cpu, AlertTriangle, CheckCircle2 } from "lucide-react";
import { api } from "@/lib/api";
import { shortDate } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { SignalCard, SignalCardSkeleton } from "@/components/SignalCard";
import { ChatDrawer } from "@/components/ChatDrawer";
import { EmptyState, ErrorState } from "@/components/States";
import { CoinSelector } from "@/components/CoinSelector";

const TIMEFRAMES = ["5m", "15m", "1h", "4h", "1d"];

const DEFAULT_MODELS = [
  { key: "consensus", display_name: "Multi-Model Consensus (Recommended)", mode_label: "ENSEMBLE", configured: true },
  { key: "gemini", display_name: "Gemini 2.5 Pro", mode_label: "LIVE LLM", configured: true },
  { key: "gemini_flash", display_name: "Gemini 2.5 Flash", mode_label: "LIVE LLM", configured: true },
  { key: "gemini_next", display_name: "Gemini 3.1 Pro", mode_label: "LIVE LLM", configured: true },
  { key: "gemma_quant", display_name: "Gemma 4 31B", mode_label: "LIVE LLM", configured: true },
  { key: "quant_ml", display_name: "Adaptive Quant ML", mode_label: "CALIBRATED ML", configured: true },
  { key: "claude", display_name: "Claude Sonnet 4.5", mode_label: "QUANT FALLBACK", configured: false },
  { key: "openai", display_name: "GPT-4.1", mode_label: "QUANT FALLBACK", configured: false },
  { key: "deepseek", display_name: "DeepSeek R1", mode_label: "QUANT FALLBACK", configured: false },
  { key: "both", display_name: "Compare Claude vs Gemini", mode_label: "COMPARE", configured: true },
];

export default function SignalsPage() {
  const [symbol, setSymbol] = useState("BTCUSDT");
  const [tf, setTf] = useState("1h");
  const [model, setModel] = useState("consensus");
  const [models, setModels] = useState(DEFAULT_MODELS);
  const [calibration, setCalibration] = useState(null);
  const [training, setTraining] = useState(false);

  const [busy, setBusy] = useState(false);
  const [currentResult, setCurrentResult] = useState(null);

  const [history, setHistory] = useState(null);
  const [historyErr, setHistoryErr] = useState(null);

  const loadMeta = useCallback(async () => {
    try {
      const [mRes, cRes] = await Promise.all([
        api.get("/ai/models"),
        api.get("/ai/calibration"),
      ]);
      if (Array.isArray(mRes.data?.models) && mRes.data.models.length) {
        setModels(mRes.data.models);
      }
      if (cRes.data?.calibration) {
        setCalibration(cRes.data.calibration);
      }
    } catch { /* fallback defaults stay visible */ }
  }, []);

  const loadHistory = useCallback(async () => {
    setHistoryErr(null);
    try {
      const { data } = await api.get("/ai/history", { params: { limit: 25 } });
      setHistory(data.signals || []);
    } catch (e) {
      setHistoryErr(e?.response?.data?.detail || "Failed to load history");
    }
  }, []);

  useEffect(() => {
    loadMeta();
    loadHistory();
  }, [loadMeta, loadHistory]);

  const generate = async () => {
    if (busy) return;
    setBusy(true);
    setCurrentResult(null);
    try {
      const { data } = await api.post("/ai/signal", { symbol, timeframe: tf, model });
      setCurrentResult(data);
      if (data?.calibration) setCalibration(data.calibration);
      toast.success("Signal generated with Trade Intelligence & ML calibration");
      loadHistory();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Signal failed");
    } finally {
      setBusy(false);
    }
  };

  const runCalibration = async () => {
    if (training) return;
    setTraining(true);
    try {
      const { data } = await api.post("/ai/train");
      if (data?.calibration) setCalibration(data.calibration);
      toast.success(data?.message || "Calibration complete");
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Calibration failed");
    } finally {
      setTraining(false);
    }
  };

  const activeModelMeta = models.find((m) => m.key === model);
  const cs = currentResult?.consensus_summary;

  return (
    <div className="px-4 md:px-6 lg:px-8 py-6 pb-24 space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display font-semibold text-2xl md:text-3xl tracking-tight">AI Trading Signals</h1>
          <p className="text-sm text-muted-foreground mt-1">
            Multi-model reasoning (Gemini 2.5 Pro/Flash, Gemini 3.1 Pro, Gemma 4 31B, Adaptive Quant ML &amp; optional Claude/GPT/DeepSeek) grounded in 5-Agent Trade Intelligence.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <ChatDrawer mode="market" signalId="market" triggerLabel="Ask AI Analyst" triggerVariant="default" />
          <Button variant="outline" size="sm" onClick={runCalibration} disabled={training} data-testid="ai-train-btn">
            <Cpu className={`h-4 w-4 mr-1.5 ${training ? "animate-spin" : ""}`} />
            {training ? "Calibrating…" : "Train / Re-Calibrate"}
          </Button>
          <Button variant="outline" size="sm" onClick={() => { loadHistory(); loadMeta(); }} data-testid="refresh-history-btn">
            <RefreshCw className="h-4 w-4 mr-1.5" /> Refresh
          </Button>
        </div>
      </div>

      {/* Trade Intelligence Continuous Calibration Strip */}
      <div className="rounded-xl border border-primary/25 bg-card p-4 space-y-2.5" data-testid="ai-calibration-strip">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-primary">
            <Brain className="h-4 w-4" /> Trade Intelligence Continuous Calibration
          </div>
          <Badge variant="outline" className="font-mono text-[10px]">
            {calibration?.status === "ACTIVE" ? "CALIBRATION ACTIVE" : "COLLECTING SAMPLES"}
          </Badge>
        </div>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-2.5 text-xs">
          <MiniStat label="Graded Past Signals" value={calibration?.total_graded ?? 0} />
          <MiniStat
            label="Real Historical Hit Rate"
            value={calibration?.overall_hit_rate_pct != null ? `${calibration.overall_hit_rate_pct}%` : "Collecting…"}
            cls={calibration?.overall_hit_rate_pct >= 55 ? "text-[hsl(var(--up))]" : "text-foreground"}
          />
          <MiniStat label="Best Model (n ≥ 3)" value={calibration?.best_model || "Pending data"} />
          <MiniStat
            label="Active Live Models"
            value={models.filter((m) => m.configured && m.provider !== "ensemble").length}
            cls="text-primary"
          />
        </div>
        {calibration?.adaptive_weights ? (
          <div className="flex flex-wrap gap-1.5 pt-0.5 text-[10px] font-mono text-muted-foreground">
            <span className="font-sans uppercase tracking-wider mr-1">Adaptive Weights:</span>
            {Object.entries(calibration.adaptive_weights).map(([k, v]) => (
              <span key={k} className="px-1.5 py-0.5 rounded border border-border bg-background/60">
                {k}: {Number(v).toFixed(2)}x
              </span>
            ))}
          </div>
        ) : null}
        <p className="text-[11px] text-muted-foreground leading-relaxed">
          {calibration?.disclaimer ||
            "Past matured signals are graded against real subsequent market prices to calibrate quantitative factor weights. External LLMs are not retrained; past hit rates never guarantee future profits."}
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 md:gap-6">
        {/* Generator + result */}
        <section className="lg:col-span-8 space-y-4">
          <div className="rounded-xl border border-border bg-card p-4">
            <div className="flex items-center gap-2 mb-3">
              <Sparkles className="h-4 w-4 text-primary" />
              <div className="font-display font-semibold">Generate Signal</div>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div>
                <div className="text-xs text-muted-foreground mb-1">Symbol (Global &amp; India)</div>
                <CoinSelector value={symbol} onChange={setSymbol} testId="signals-symbol-select" className="w-full" />
              </div>
              <div>
                <div className="text-xs text-muted-foreground mb-1">Timeframe</div>
                <Select value={tf} onValueChange={setTf}>
                  <SelectTrigger data-testid="signal-timeframe-select"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {TIMEFRAMES.map((t) => <SelectItem key={t} value={t}>{t}</SelectItem>)}
                  </SelectContent>
                </Select>
              </div>
              <div>
                <div className="text-xs text-muted-foreground mb-1">AI Model</div>
                <Select value={model} onValueChange={setModel}>
                  <SelectTrigger data-testid="signal-model-select"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {models.map((m) => (
                      <SelectItem key={m.key} value={m.key}>
                        {m.display_name} [{m.mode_label}]
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>
            {activeModelMeta?.description ? (
              <div className="mt-2.5 text-[11px] text-muted-foreground">{activeModelMeta.description}</div>
            ) : null}
            <Button className="mt-4 w-full md:w-auto" onClick={generate} disabled={busy} data-testid="signal-generate-button">
              {busy ? (
                <><span className="h-4 w-4 border-2 border-primary-foreground border-t-transparent rounded-full animate-spin mr-2" /> Analyzing markets &amp; calibrating…</>
              ) : (
                <><Sparkles className="h-4 w-4 mr-2" /> Generate signal</>
              )}
            </Button>
          </div>

          {/* Multi-Model Consensus Summary */}
          {!busy && cs ? (
            <div
              className={`rounded-xl border p-4 space-y-2.5 ${
                cs.has_disagreement
                  ? "border-[hsl(var(--warning))]/45 bg-[hsl(var(--warning))]/10"
                  : "border-primary/40 bg-primary/5"
              }`}
              data-testid="consensus-summary-banner"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 font-display font-semibold text-sm">
                  {cs.has_disagreement ? (
                    <AlertTriangle className="h-4 w-4 text-[hsl(var(--warning))]" />
                  ) : (
                    <CheckCircle2 className="h-4 w-4 text-primary" />
                  )}
                  Multi-Model Consensus: <span className="font-mono text-primary">{cs.winning_action}</span>
                </div>
                <div className="flex flex-wrap gap-1.5 text-[11px] font-mono">
                  <Badge variant="outline" className="text-[hsl(var(--up))] border-[hsl(var(--up))]/40">BUY: {cs.votes?.BUY ?? 0}</Badge>
                  <Badge variant="outline">HOLD: {cs.votes?.HOLD ?? 0}</Badge>
                  <Badge variant="outline" className="text-[hsl(var(--down))] border-[hsl(var(--down))]/40">SELL: {cs.votes?.SELL ?? 0}</Badge>
                  <Badge variant="outline" className="text-primary border-primary/40">{cs.agreement_pct}% agreement</Badge>
                </div>
              </div>
              <div className="text-xs text-muted-foreground">
                {cs.summary} ({cs.live_llm_models}/{cs.total_models} live LLM vote(s) + calibrated ML.)
              </div>
            </div>
          ) : null}

          {busy ? (
            <div className={`grid gap-4 ${model === "both" || model === "consensus" ? "grid-cols-1" : "grid-cols-1"}`}>
              <SignalCardSkeleton />
              {model === "both" || model === "consensus" ? <SignalCardSkeleton /> : null}
            </div>
          ) : currentResult ? (
            <div className="space-y-4" data-testid="model-comparison-tabs">
              {(currentResult.results || []).map((r, i) => (
                <div key={i} data-testid={`model-comparison-${r.model_key}-panel`}>
                  <SignalCard
                    result={r}
                    symbol={currentResult.symbol}
                    timeframe={currentResult.timeframe}
                    signalId={currentResult.id}
                    indicators={currentResult.indicators}
                  />
                </div>
              ))}
            </div>
          ) : null}
        </section>

        {/* History (clickable!) */}
        <section className="lg:col-span-4">
          <div className="rounded-xl border border-border bg-card">
            <div className="px-4 py-3 border-b border-border flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <LineChart className="h-4 w-4 text-primary" />
                <div className="font-display font-semibold">Your recent signals</div>
              </div>
              <span className="text-[10px] text-muted-foreground">Click to inspect</span>
            </div>
            {historyErr ? (
              <div className="p-4"><ErrorState message={historyErr} onRetry={loadHistory} /></div>
            ) : history === null ? (
              <div className="p-4 text-sm text-muted-foreground">Loading…</div>
            ) : history.length === 0 ? (
              <div className="p-4"><EmptyState title="No signals yet" description="Generate your first signal to see full details here." /></div>
            ) : (
              <div className="divide-y divide-border/60 max-h-[680px] overflow-y-auto" data-testid="signal-history-list">
                {history.map((h) => {
                  const csRow = h.consensus_summary;
                  const first = h.results?.[0]?.signal;
                  const action = csRow?.winning_action || first?.action || "—";
                  const selected = currentResult?.id === h.id;
                  return (
                    <button
                      type="button"
                      key={h.id}
                      onClick={() => setCurrentResult(h)}
                      className={`w-full text-left px-4 py-3 text-sm transition-colors hover:bg-muted/25 ${selected ? "bg-primary/10 border-l-2 border-primary" : ""}`}
                    >
                      <div className="flex items-center justify-between">
                        <div className="font-semibold">
                          {h.symbol} <span className="text-xs text-muted-foreground uppercase">{h.timeframe}</span>
                        </div>
                        <Badge variant="outline" className={actionCls(action)}>{action}</Badge>
                      </div>
                      <div className="text-xs text-muted-foreground mt-1">
                        {h.model} · {shortDate(h.created_at)}
                        {h.results?.length > 1 ? ` · ${h.results.length} models` : ""}
                      </div>
                      {first?.reasoning ? <div className="mt-1 text-xs text-muted-foreground line-clamp-2">{first.reasoning}</div> : null}
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}

function MiniStat({ label, value, cls = "text-foreground" }) {
  return (
    <div className="rounded-lg border border-border bg-background/50 p-2.5">
      <div className="text-[10px] uppercase text-muted-foreground">{label}</div>
      <div className={`font-mono text-sm font-bold mt-0.5 truncate ${cls}`}>{value}</div>
    </div>
  );
}

function actionCls(a) {
  if (a === "BUY") return "text-[hsl(var(--up))] border-[hsl(var(--up))]/40";
  if (a === "SELL") return "text-[hsl(var(--down))] border-[hsl(var(--down))]/40";
  return "text-muted-foreground";
}
