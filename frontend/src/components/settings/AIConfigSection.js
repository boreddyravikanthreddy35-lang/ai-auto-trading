import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { Brain, Activity } from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Slider } from "@/components/ui/slider";
import { Badge } from "@/components/ui/badge";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { SectionCard, ToggleRow, InfoStat, Spinner, formatSignedUSD } from "./shared";

const STRATEGIES = [
  { id: "adaptive_ai", label: "Adaptive AI (Auto-Regime)" },
  { id: "momentum_trend", label: "Momentum / Trend Following" },
  { id: "mean_reversion", label: "Mean Reversion" },
  { id: "breakout_volatility", label: "Volatility Breakout" },
];

const MODELS = [
  { id: "quant_ensemble", label: "Quant Multi-Factor + 5-Agent Engine" },
  { id: "claude", label: "Claude Sonnet 4.5 + Quant Fallback" },
  { id: "gemini", label: "Gemini 2.5 Pro + Quant Fallback" },
];

export default function AIConfigSection({ aiConfig, aiStatus, strategiesPerf = [], onSaved }) {
  const [form, setForm] = useState(
    aiConfig || {
      ai_trading_enabled: true,
      strategy: "adaptive_ai",
      model_key: "quant_ensemble",
      technical_analysis_enabled: true,
      sentiment_analysis_enabled: true,
      trend_analysis_enabled: true,
      confidence_threshold: 65,
      buy_signal_threshold: 68,
      sell_signal_threshold: 42,
      auto_execute_enabled: true,
    }
  );
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (aiConfig) setForm(aiConfig);
  }, [aiConfig]);

  const setField = (k, v) => setForm((p) => ({ ...p, [k]: v }));

  const save = async () => {
    setSaving(true);
    try {
      await api.put("/settings/ai-config", {
        ...form,
        confidence_threshold: Number(form.confidence_threshold),
        buy_signal_threshold: Number(form.buy_signal_threshold),
        sell_signal_threshold: Number(form.sell_signal_threshold),
      });
      toast.success("AI trading configuration updated");
      await onSaved?.();
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to save AI configuration"));
    } finally {
      setSaving(false);
    }
  };

  const modelLabel = MODELS.find((m) => m.id === form.model_key)?.label || form.model_key;
  const stratLabel = STRATEGIES.find((s) => s.id === form.strategy)?.label || form.strategy;
  const traderState = aiStatus?.trader_status || "STOPPED";

  return (
    <div className="space-y-5">
      <SectionCard
        icon={Brain}
        title="AI Trading Configuration"
        description="Select AI model, strategy, signal filters, thresholds, and automated execution rules."
        badge={
          <Badge
            variant="outline"
            className={
              traderState === "ACTIVE"
                ? "text-[hsl(var(--up))] border-[hsl(var(--up))]/40"
                : "text-muted-foreground"
            }
          >
            Status: {traderState}
          </Badge>
        }
        testId="settings-ai-section"
      >
        {/* Live status overview */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <InfoStat label="AI Model" value={form.model_key.toUpperCase()} sub={modelLabel.split("+")[0]} valueClass="text-sm text-primary" />
          <InfoStat label="Active Strategy" value={stratLabel.split("(")[0].trim()} valueClass="text-xs font-sans text-foreground" />
          <InfoStat label="Min Confidence" value={`${form.confidence_threshold}%`} sub={`Buy ≥ ${form.buy_signal_threshold} · Sell ≤ ${form.sell_signal_threshold}`} />
          <InfoStat
            label="Last AI Analysis"
            value={aiStatus?.last_cycle_at ? new Date(aiStatus.last_cycle_at).toLocaleTimeString() : "—"}
            sub={aiStatus?.last_cycle_summary ? `Scanned ${aiStatus.last_cycle_summary.scanned ?? 0} coins` : "No recent cycle"}
            valueClass="text-sm"
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <Label>AI Strategy Selection</Label>
            <Select value={form.strategy} onValueChange={(v) => setField("strategy", v)}>
              <SelectTrigger className="mt-1"><SelectValue /></SelectTrigger>
              <SelectContent>
                {STRATEGIES.map((s) => (
                  <SelectItem key={s.id} value={s.id}>{s.label}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div>
            <Label>AI Model Selection</Label>
            <Select value={form.model_key} onValueChange={(v) => setField("model_key", v)}>
              <SelectTrigger className="mt-1"><SelectValue /></SelectTrigger>
              <SelectContent>
                {MODELS.map((m) => (
                  <SelectItem key={m.id} value={m.id}>{m.label}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </div>

        {/* Toggles */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <ToggleRow label="AI Trading Engine" description="Master ON/OFF switch for automated AI analysis" checked={form.ai_trading_enabled} onCheckedChange={(v) => setField("ai_trading_enabled", v)} testId="toggle-ai-enabled" />
          <ToggleRow label="Automated Trade Execution" description="Execute approved orders automatically without manual click" checked={form.auto_execute_enabled} onCheckedChange={(v) => setField("auto_execute_enabled", v)} />
          <ToggleRow label="Technical Analysis (RSI/MACD/EMA/BB)" description="Enable deterministic indicator + Trade Intelligence checks" checked={form.technical_analysis_enabled} onCheckedChange={(v) => setField("technical_analysis_enabled", v)} />
          <ToggleRow label="Market Sentiment Analysis" description="Factor sentiment & volatility extremes into confidence" checked={form.sentiment_analysis_enabled} onCheckedChange={(v) => setField("sentiment_analysis_enabled", v)} />
          <ToggleRow label="Market Trend Analysis" description="Align entries with higher-timeframe SMA20/SMA50 direction" checked={form.trend_analysis_enabled} onCheckedChange={(v) => setField("trend_analysis_enabled", v)} />
        </div>

        {/* Threshold sliders */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          {[
            { k: "confidence_threshold", label: "AI Confidence Threshold", min: 30, max: 95 },
            { k: "buy_signal_threshold", label: "Buy Signal Threshold", min: 40, max: 95 },
            { k: "sell_signal_threshold", label: "Sell Signal Threshold", min: 5, max: 70 },
          ].map((item) => (
            <div key={item.k} className="space-y-2 rounded-lg border border-border/60 bg-background/35 p-3">
              <div className="flex justify-between text-xs">
                <span className="text-muted-foreground">{item.label}</span>
                <span className="font-mono font-semibold text-primary">{form[item.k]}/100</span>
              </div>
              <Slider min={item.min} max={item.max} step={1} value={[Number(form[item.k])]} onValueChange={([v]) => setField(item.k, v)} />
            </div>
          ))}
        </div>

        <div className="flex justify-end pt-2 border-t border-border/60">
          <Button onClick={save} disabled={saving} data-testid="save-ai-config-btn">
            {saving ? <><Spinner className="mr-2" /> Saving…</> : "Save AI Configuration"}
          </Button>
        </div>
      </SectionCard>

      <SectionCard
        icon={Activity}
        title="Strategy Performance Monitoring"
        description="Realized net P&L grouped by detected market regime/strategy across your closed trades."
      >
        {!strategiesPerf.length ? (
          <div className="text-xs text-muted-foreground">No closed AI positions yet — performance metrics appear automatically after completed trades.</div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            {strategiesPerf.map((sp) => (
              <InfoStat
                key={sp.strategy}
                label={sp.strategy}
                value={formatSignedUSD(sp.net_pnl_usdt, 4)}
                sub={sp.trades !== undefined ? `${sp.trades} trade(s) · ${sp.win_rate ?? sp.win_rate_pct ?? 0}% win` : undefined}
                valueClass={Number(sp.net_pnl_usdt) >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--danger))]"}
              />
            ))}
          </div>
        )}
      </SectionCard>
    </div>
  );
}
