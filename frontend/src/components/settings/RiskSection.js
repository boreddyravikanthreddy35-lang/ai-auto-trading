import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { ShieldCheck, RotateCcw, OctagonAlert } from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Slider } from "@/components/ui/slider";
import { Badge } from "@/components/ui/badge";
import { SectionCard, ToggleRow, InfoStat, Spinner } from "./shared";

function SliderField({ label, value, min, max, step = 0.5, unit = "%", onChange }) {
  return (
    <div className="space-y-2 rounded-lg border border-border/60 bg-background/35 p-3">
      <div className="flex items-center justify-between text-xs">
        <span className="text-muted-foreground">{label}</span>
        <span className="font-mono font-semibold text-primary tabular-nums">
          {Number(value).toFixed(step < 1 ? 1 : 0)}{unit}
        </span>
      </div>
      <Slider
        min={min}
        max={max}
        step={step}
        value={[Number(value)]}
        onValueChange={([v]) => onChange(v)}
      />
    </div>
  );
}

export default function RiskSection({ risk, onSaved, onOpenEmergency }) {
  const [form, setForm] = useState(
    risk || {
      max_investment_per_trade_usdt: 100,
      max_daily_investment_usdt: 500,
      max_open_positions: 5,
      risk_per_trade_pct: 2,
      daily_max_loss_pct: 5,
      weekly_max_loss_pct: 12,
      stop_loss_pct: 2.5,
      take_profit_pct: 5,
      trailing_stop_enabled: true,
      trailing_stop_pct: 1.5,
      max_portfolio_exposure_pct: 100,
      auto_suspend_on_loss_limit: true,
      cancel_pending_on_emergency: true,
    }
  );
  const [saving, setSaving] = useState(false);
  const [resetting, setResetting] = useState(false);

  useEffect(() => {
    if (risk) setForm(risk);
  }, [risk]);

  const setField = (key, val) => setForm((prev) => ({ ...prev, [key]: val }));

  const save = async () => {
    setSaving(true);
    try {
      await api.put("/settings/risk", {
        max_investment_per_trade_usdt: Number(form.max_investment_per_trade_usdt),
        max_daily_investment_usdt: Number(form.max_daily_investment_usdt),
        max_open_positions: Number(form.max_open_positions),
        risk_per_trade_pct: Number(form.risk_per_trade_pct),
        daily_max_loss_pct: Number(form.daily_max_loss_pct),
        weekly_max_loss_pct: Number(form.weekly_max_loss_pct),
        stop_loss_pct: Number(form.stop_loss_pct),
        take_profit_pct: Number(form.take_profit_pct),
        trailing_stop_enabled: Boolean(form.trailing_stop_enabled),
        trailing_stop_pct: Number(form.trailing_stop_pct),
        max_portfolio_exposure_pct: Number(form.max_portfolio_exposure_pct),
        auto_suspend_on_loss_limit: Boolean(form.auto_suspend_on_loss_limit),
        cancel_pending_on_emergency: Boolean(form.cancel_pending_on_emergency),
      });
      toast.success("Risk limits saved & enforced on backend");
      await onSaved?.();
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to save risk limits"));
    } finally {
      setSaving(false);
    }
  };

  const resetDefaults = async () => {
    if (!window.confirm("Reset all Risk Management parameters to safe defaults?")) return;
    setResetting(true);
    try {
      await api.post("/settings/risk/reset");
      toast.success("Risk limits reset to defaults");
      await onSaved?.();
    } catch (err) {
      toast.error(getErrorMessage(err, "Reset failed"));
    } finally {
      setResetting(false);
    }
  };

  const rrRatio =
    Number(form.stop_loss_pct) > 0
      ? (Number(form.take_profit_pct) / Number(form.stop_loss_pct)).toFixed(2)
      : "—";
  const riskGrade =
    Number(form.daily_max_loss_pct) <= 5 && Number(form.risk_per_trade_pct) <= 2.5 && Number(rrRatio) >= 1.5
      ? { label: "Conservative / Balanced", cls: "text-[hsl(var(--up))] border-[hsl(var(--up))]/40" }
      : Number(form.daily_max_loss_pct) > 10 || Number(form.stop_loss_pct) > 8
        ? { label: "Aggressive", cls: "text-[hsl(var(--danger))] border-[hsl(var(--danger))]/40" }
        : { label: "Moderate", cls: "text-[hsl(var(--warning))] border-[hsl(var(--warning))]/40" };

  return (
    <SectionCard
      icon={ShieldCheck}
      title="Risk Management"
      description="Hard capital protection validated on the backend before every automated order."
      badge={<Badge variant="outline" className={riskGrade.cls}>{riskGrade.label}</Badge>}
      testId="settings-risk-section"
    >
      {/* Real-time summary */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <InfoStat label="Max Per Trade" value={`$${Number(form.max_investment_per_trade_usdt || 0).toFixed(0)}`} sub={`Daily cap $${Number(form.max_daily_investment_usdt || 0).toFixed(0)}`} />
        <InfoStat label="Reward : Risk" value={`1 : ${rrRatio}`} valueClass={Number(rrRatio) >= 1.5 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--warning))]"} sub={`SL ${form.stop_loss_pct}% / TP ${form.take_profit_pct}%`} />
        <InfoStat label="Loss Circuit Breaker" value={`${form.daily_max_loss_pct}% / day`} sub={`${form.weekly_max_loss_pct}% / week`} valueClass="text-[hsl(var(--danger))]" />
        <InfoStat label="Exposure & Slots" value={`${form.max_portfolio_exposure_pct}%`} sub={`Max ${form.max_open_positions} open trades`} valueClass="text-primary" />
      </div>

      {/* Numeric caps */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div>
          <Label>Max Investment per Trade (USDT)</Label>
          <Input type="number" min="1" step="1" value={form.max_investment_per_trade_usdt} onChange={(e) => setField("max_investment_per_trade_usdt", e.target.value)} className="mt-1 font-mono text-xs" data-testid="risk-max-per-trade" />
        </div>
        <div>
          <Label>Max Daily Investment (USDT)</Label>
          <Input type="number" min="1" step="1" value={form.max_daily_investment_usdt} onChange={(e) => setField("max_daily_investment_usdt", e.target.value)} className="mt-1 font-mono text-xs" />
        </div>
        <div>
          <Label>Max Open Positions</Label>
          <Input type="number" min="1" max="50" value={form.max_open_positions} onChange={(e) => setField("max_open_positions", e.target.value)} className="mt-1 font-mono text-xs" />
        </div>
      </div>

      {/* Percentage sliders */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <SliderField label="Risk per Trade" value={form.risk_per_trade_pct} min={0.5} max={15} step={0.5} onChange={(v) => setField("risk_per_trade_pct", v)} />
        <SliderField label="Maximum Portfolio Exposure" value={form.max_portfolio_exposure_pct} min={10} max={100} step={5} onChange={(v) => setField("max_portfolio_exposure_pct", v)} />
        <SliderField label="Daily Maximum Loss Limit" value={form.daily_max_loss_pct} min={1} max={30} step={0.5} onChange={(v) => setField("daily_max_loss_pct", v)} />
        <SliderField label="Weekly Maximum Loss Limit" value={form.weekly_max_loss_pct} min={2} max={50} step={1} onChange={(v) => setField("weekly_max_loss_pct", v)} />
        <SliderField label="Stop-Loss Percentage" value={form.stop_loss_pct} min={0.5} max={25} step={0.5} onChange={(v) => setField("stop_loss_pct", v)} />
        <SliderField label="Take-Profit Percentage" value={form.take_profit_pct} min={1} max={50} step={0.5} onChange={(v) => setField("take_profit_pct", v)} />
        {form.trailing_stop_enabled ? (
          <SliderField label="Trailing Stop-Loss" value={form.trailing_stop_pct} min={0.5} max={15} step={0.5} onChange={(v) => setField("trailing_stop_pct", v)} />
        ) : null}
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <ToggleRow
          label="Trailing Stop-Loss"
          description="Lock in gains dynamically as positions reach new peaks"
          checked={form.trailing_stop_enabled}
          onCheckedChange={(v) => setField("trailing_stop_enabled", v)}
        />
        <ToggleRow
          label="Auto-Suspend on Loss Limit"
          description="Pause AI trader automatically if daily or weekly loss caps trigger"
          checked={form.auto_suspend_on_loss_limit}
          onCheckedChange={(v) => setField("auto_suspend_on_loss_limit", v)}
        />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-border/60">
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" onClick={resetDefaults} disabled={resetting}>
            <RotateCcw className="h-3.5 w-3.5 mr-1.5" /> {resetting ? "Resetting…" : "Reset to Default"}
          </Button>
          <Button variant="destructive" size="sm" onClick={() => onOpenEmergency?.()}>
            <OctagonAlert className="h-3.5 w-3.5 mr-1.5" /> Emergency Kill Switch
          </Button>
        </div>
        <Button onClick={save} disabled={saving} data-testid="save-risk-btn">
          {saving ? <><Spinner className="mr-2" /> Saving…</> : "Save Risk Changes"}
        </Button>
      </div>
    </SectionCard>
  );
}
