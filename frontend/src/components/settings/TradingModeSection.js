import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { Layers, ShieldAlert, CheckCircle2 } from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { CoinSelector } from "@/components/CoinSelector";
import { SectionCard, ToggleRow, TradingModeBadge, Spinner } from "./shared";

const MODES = [
  {
    id: "PAPER",
    title: "Paper Trading Mode",
    desc: "Simulated isolated sandbox using live market prices. Zero real capital at risk.",
    accent: "border-primary bg-primary/10",
  },
  {
    id: "TESTNET",
    title: "Exchange Testnet Mode",
    desc: "Routes signed test orders to exchange testnet APIs using test funds only.",
    accent: "border-[hsl(var(--warning))] bg-[hsl(var(--warning))]/10",
  },
  {
    id: "LIVE",
    title: "Live Trading Mode",
    desc: "Executes real-money spot orders on your connected exchange. Requires explicit confirmation.",
    accent: "border-[hsl(var(--danger))] bg-[hsl(var(--danger))]/10",
  },
];

export default function TradingModeSection({ tradingMode, onSaved }) {
  const [form, setForm] = useState(
    tradingMode || {
      mode: "PAPER",
      ai_auto_enabled: true,
      manual_trading_enabled: true,
      default_pair: "BTCUSDT",
      default_timeframe: "1h",
      default_order_type: "MARKET",
    }
  );
  const [saving, setSaving] = useState(false);
  const [liveDialogOpen, setLiveDialogOpen] = useState(false);
  const [confirmPhrase, setConfirmPhrase] = useState("");

  useEffect(() => {
    if (tradingMode) setForm(tradingMode);
  }, [tradingMode]);

  const persist = async (payload) => {
    setSaving(true);
    try {
      const { data } = await api.put("/settings/trading-mode", payload);
      toast.success(`Trading Mode saved: ${data.trading_mode.mode}`);
      setLiveDialogOpen(false);
      setConfirmPhrase("");
      await onSaved?.();
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to save trading mode"));
    } finally {
      setSaving(false);
    }
  };

  const handleSave = () => {
    if (form.mode === "LIVE") {
      setLiveDialogOpen(true);
      return;
    }
    persist({ ...form, live_confirmation: "" });
  };

  return (
    <SectionCard
      icon={Layers}
      title="Trading Mode Configuration"
      description="Control Paper, Testnet, or Live execution, default pair, timeframe, and order type."
      badge={<TradingModeBadge mode={tradingMode?.mode || form.mode} />}
      testId="settings-trading-mode-section"
    >
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        {MODES.map((m) => {
          const active = form.mode === m.id;
          return (
            <button
              key={m.id}
              type="button"
              onClick={() => setForm((prev) => ({ ...prev, mode: m.id }))}
              data-testid={`mode-card-${m.id}`}
              className={`rounded-xl border p-4 text-left transition-all ${
                active ? m.accent : "border-border bg-background/40 hover:bg-muted/35"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-display font-semibold text-sm text-foreground">{m.title}</span>
                {active ? <CheckCircle2 className="h-4 w-4 text-foreground shrink-0" /> : null}
              </div>
              <p className="text-xs text-muted-foreground mt-1.5 leading-relaxed">{m.desc}</p>
            </button>
          );
        })}
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <ToggleRow
          label="AI Auto Trading"
          description="Allow automated signal scanning and order execution"
          checked={form.ai_auto_enabled}
          onCheckedChange={(v) => setForm((prev) => ({ ...prev, ai_auto_enabled: v }))}
          testId="toggle-ai-auto"
        />
        <ToggleRow
          label="Manual Trading"
          description="Allow placing manual buy/sell orders from terminal"
          checked={form.manual_trading_enabled}
          onCheckedChange={(v) => setForm((prev) => ({ ...prev, manual_trading_enabled: v }))}
          testId="toggle-manual-trading"
        />
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div>
          <Label>Default Trading Pair</Label>
          <div className="mt-1">
            <CoinSelector
              value={form.default_pair}
              onChange={(sym) => setForm((prev) => ({ ...prev, default_pair: sym }))}
              className="w-full"
            />
          </div>
        </div>
        <div>
          <Label>Default Timeframe</Label>
          <Select value={form.default_timeframe} onValueChange={(v) => setForm((prev) => ({ ...prev, default_timeframe: v }))}>
            <SelectTrigger className="mt-1"><SelectValue /></SelectTrigger>
            <SelectContent>
              {["1m", "5m", "15m", "1h", "4h", "1d"].map((tf) => (
                <SelectItem key={tf} value={tf}>{tf}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div>
          <Label>Default Order Type</Label>
          <Select value={form.default_order_type} onValueChange={(v) => setForm((prev) => ({ ...prev, default_order_type: v }))}>
            <SelectTrigger className="mt-1"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="MARKET">MARKET</SelectItem>
              <SelectItem value="LIMIT">LIMIT</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>

      <div className="flex justify-end pt-2 border-t border-border/60">
        <Button onClick={handleSave} disabled={saving} data-testid="save-trading-mode-btn">
          {saving ? <><Spinner className="mr-2" /> Saving…</> : "Save Trading Mode"}
        </Button>
      </div>

      <Dialog open={liveDialogOpen} onOpenChange={setLiveDialogOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-[hsl(var(--danger))]">
              <ShieldAlert className="h-5 w-5" /> Activate Live Trading Mode?
            </DialogTitle>
            <DialogDescription>
              Live Mode executes real-money spot orders on your configured exchange. Ensure your API key has withdrawals disabled and risk limits are verified.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-2 py-2">
            <Label>Type <span className="font-mono text-foreground">ENABLE LIVE TRADING</span> to confirm</Label>
            <Input
              value={confirmPhrase}
              onChange={(e) => setConfirmPhrase(e.target.value)}
              placeholder="ENABLE LIVE TRADING"
              className="font-mono text-xs"
            />
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setLiveDialogOpen(false)}>Cancel</Button>
            <Button
              variant="destructive"
              disabled={saving || confirmPhrase.trim().toUpperCase() !== "ENABLE LIVE TRADING"}
              onClick={() => persist({ ...form, live_confirmation: confirmPhrase.trim() })}
            >
              {saving ? <><Spinner className="mr-2" /> Activating…</> : "Confirm Live Mode"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </SectionCard>
  );
}
