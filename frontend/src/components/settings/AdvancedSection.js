import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { SlidersHorizontal } from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { SectionCard, ToggleRow, Spinner } from "./shared";

export default function AdvancedSection({ advanced, onSaved }) {
  const [form, setForm] = useState(
    advanced || {
      trading_frequency_sec: 60,
      max_orders_per_hour: 12,
      slippage_tolerance_pct: 0.5,
      maker_fee_pct: 0.1,
      taker_fee_pct: 0.1,
      market_orders_enabled: true,
      limit_orders_enabled: true,
      order_timeout_sec: 30,
      auto_reconnect: true,
      trading_schedule_enabled: false,
      schedule_start_utc: "00:00",
      schedule_end_utc: "23:59",
      maintenance_notifications: true,
    }
  );
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (advanced) setForm(advanced);
  }, [advanced]);

  const setField = (k, v) => setForm((p) => ({ ...p, [k]: v }));

  const save = async () => {
    setSaving(true);
    try {
      await api.put("/settings/advanced", {
        ...form,
        trading_frequency_sec: Number(form.trading_frequency_sec),
        max_orders_per_hour: Number(form.max_orders_per_hour),
        slippage_tolerance_pct: Number(form.slippage_tolerance_pct),
        maker_fee_pct: Number(form.maker_fee_pct),
        taker_fee_pct: Number(form.taker_fee_pct),
        order_timeout_sec: Number(form.order_timeout_sec),
      });
      toast.success("Advanced trading settings saved");
      await onSaved?.();
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to save advanced settings"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <SectionCard
      icon={SlidersHorizontal}
      title="Advanced Trading Settings"
      description="Tune execution frequency, order rate limits, slippage, fees, timeouts, and UTC schedule."
      badge={<Badge variant="outline" className="font-mono text-xs">{form.trading_frequency_sec}s cycle</Badge>}
      testId="settings-advanced-section"
    >
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
        <div>
          <Label>Trading Frequency (seconds)</Label>
          <Input type="number" min="15" max="3600" value={form.trading_frequency_sec} onChange={(e) => setField("trading_frequency_sec", e.target.value)} className="mt-1 font-mono text-xs" />
        </div>
        <div>
          <Label>Max Orders per Hour</Label>
          <Input type="number" min="1" max="200" value={form.max_orders_per_hour} onChange={(e) => setField("max_orders_per_hour", e.target.value)} className="mt-1 font-mono text-xs" />
        </div>
        <div>
          <Label>Order Execution Timeout (sec)</Label>
          <Input type="number" min="5" max="300" value={form.order_timeout_sec} onChange={(e) => setField("order_timeout_sec", e.target.value)} className="mt-1 font-mono text-xs" />
        </div>
        <div>
          <Label>Slippage Tolerance (%)</Label>
          <Input type="number" min="0.05" max="10" step="0.05" value={form.slippage_tolerance_pct} onChange={(e) => setField("slippage_tolerance_pct", e.target.value)} className="mt-1 font-mono text-xs" />
        </div>
        <div>
          <Label>Maker Fee (%)</Label>
          <Input type="number" min="0" max="2" step="0.01" value={form.maker_fee_pct} onChange={(e) => setField("maker_fee_pct", e.target.value)} className="mt-1 font-mono text-xs" />
        </div>
        <div>
          <Label>Taker Fee (%)</Label>
          <Input type="number" min="0" max="2" step="0.01" value={form.taker_fee_pct} onChange={(e) => setField("taker_fee_pct", e.target.value)} className="mt-1 font-mono text-xs" />
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <ToggleRow label="Market Orders Enabled" description="Allow immediate market-price execution" checked={form.market_orders_enabled} onCheckedChange={(v) => setField("market_orders_enabled", v)} />
        <ToggleRow label="Limit Orders Enabled" description="Allow resting limit orders at target prices" checked={form.limit_orders_enabled} onCheckedChange={(v) => setField("limit_orders_enabled", v)} />
        <ToggleRow label="Exchange Auto-Reconnection" description="Automatically recover from transient upstream timeouts" checked={form.auto_reconnect} onCheckedChange={(v) => setField("auto_reconnect", v)} />
        <ToggleRow label="Maintenance Notifications" description="Alert ahead of exchange/API maintenance windows" checked={form.maintenance_notifications} onCheckedChange={(v) => setField("maintenance_notifications", v)} />
      </div>

      <div className="rounded-xl border border-border/70 bg-background/35 p-4 space-y-3">
        <ToggleRow
          label="Restrict Trading Schedule (UTC)"
          description="Only allow automated entries during the specified UTC time window"
          checked={form.trading_schedule_enabled}
          onCheckedChange={(v) => setField("trading_schedule_enabled", v)}
        />
        {form.trading_schedule_enabled ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
            <div>
              <Label>Start Time (UTC)</Label>
              <Input type="time" value={form.schedule_start_utc} onChange={(e) => setField("schedule_start_utc", e.target.value)} className="mt-1 font-mono text-xs" />
            </div>
            <div>
              <Label>End Time (UTC)</Label>
              <Input type="time" value={form.schedule_end_utc} onChange={(e) => setField("schedule_end_utc", e.target.value)} className="mt-1 font-mono text-xs" />
            </div>
          </div>
        ) : null}
      </div>

      <div className="flex justify-end pt-2 border-t border-border/60">
        <Button onClick={save} disabled={saving} data-testid="save-advanced-btn">
          {saving ? <><Spinner className="mr-2" /> Saving…</> : "Save Advanced Settings"}
        </Button>
      </div>
    </SectionCard>
  );
}
