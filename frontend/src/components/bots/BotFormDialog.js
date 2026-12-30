import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Plus, Crown, ShieldAlert, ArrowRight } from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger, DialogFooter,
} from "@/components/ui/dialog";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { CoinSelector } from "@/components/CoinSelector";
import { TIMEFRAMES, getBotMode } from "./botUtils";

function buildInitialForm(bot) {
  return {
    name: bot?.name || "AI Bot",
    symbol: bot?.symbol || "BTCUSDT",
    timeframe: bot?.timeframe || "1h",
    model: bot?.model || "claude",
    interval_minutes: bot?.interval_minutes ?? 60,
    size_usd: bot?.size_usd ?? 100,
    min_confidence: bot?.min_confidence ?? 0.65,
    trading_mode: getBotMode(bot),
    live_authorized: Boolean(bot?.live_authorized),
    max_daily_loss: bot?.max_daily_loss ?? 500,
    max_trade_amount: bot?.max_trade_amount ?? Math.max(Number(bot?.size_usd || 100), 500),
    max_open_positions: bot?.max_open_positions ?? 5,
    stop_loss_pct: bot?.stop_loss_pct ?? 2.0,
    take_profit_pct: bot?.take_profit_pct ?? 4.0,
    max_capital_allocation: bot?.max_capital_allocation ?? 10000,
    max_consecutive_failures: bot?.max_consecutive_failures ?? 5,
    active: bot?.active ?? false,
    allow_buy: (bot?.allow_actions || ["BUY", "SELL"]).includes("BUY"),
    allow_sell: (bot?.allow_actions || ["BUY", "SELL"]).includes("SELL"),
  };
}

export function BotFormDialog({
  bot,
  onSaved,
  triggerLabel = <><Plus className="h-4 w-4 mr-1.5" /> New bot</>,
  triggerVariant = "default",
  triggerSize,
  disabledByLimit = false,
  currentCount = 0,
  maxBots = 0,
  planName = "Pro",
}) {
  const isEdit = Boolean(bot);
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState(() => buildInitialForm(bot));

  useEffect(() => {
    if (open) setForm(buildInitialForm(bot));
  }, [open, bot]);

  const update = (k, v) => setForm((f) => ({ ...f, [k]: v }));

  // Graceful subscription-limit guard (never opens a broken creation form)
  if (!isEdit && disabledByLimit) {
    return (
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogTrigger asChild>
          <Button variant="outline" size={triggerSize || "sm"} data-testid="bot-limit-reached-btn" className="border-primary/40 text-primary">
            <Crown className="h-4 w-4 mr-1.5" /> Bot limit reached ({currentCount}/{maxBots === -1 ? "∞" : maxBots})
          </Button>
        </DialogTrigger>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Crown className="h-5 w-5 text-primary" /> Plan Bot Limit Reached
            </DialogTitle>
          </DialogHeader>
          <div className="space-y-3 text-sm text-muted-foreground">
            <div className="rounded-lg border border-primary/30 bg-primary/5 p-3 font-mono text-xs text-foreground">
              Active Bots: {currentCount} / {maxBots === -1 ? "Unlimited" : maxBots} ({planName} Plan)
            </div>
            <p>
              {maxBots === 0
                ? "Your current plan does not include scheduled AI trading bots. Upgrade to Pro (3 bots) or Elite (unlimited) to create bots."
                : `Your ${planName} plan allows up to ${maxBots} bots. Delete an existing bot or upgrade to Elite for unlimited bots.`}
            </p>
          </div>
          <DialogFooter className="gap-2">
            <Button variant="outline" onClick={() => setOpen(false)}>Close</Button>
            <Link to="/pricing" onClick={() => setOpen(false)}>
              <Button>Upgrade Plan <ArrowRight className="h-4 w-4 ml-1.5" /></Button>
            </Link>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    );
  }

  const submit = async () => {
    const name = String(form.name || "").trim();
    if (!name) return toast.error("Bot name is required");
    if (!form.allow_buy && !form.allow_sell) return toast.error("Allow at least BUY or SELL");
    const size = Number(form.size_usd);
    const interval = Number(form.interval_minutes);
    const minConf = Number(form.min_confidence);
    if (!size || size <= 0) return toast.error("Trade amount must be greater than 0");
    if (!interval || interval < 1 || interval > 1440) return toast.error("Interval must be between 1 and 1440 minutes");
    if (isNaN(minConf) || minConf < 0 || minConf > 1) return toast.error("Min confidence must be between 0 and 1");
    if (form.trading_mode === "live" && !form.live_authorized) {
      return toast.error("Confirm explicit Live Trading authorization before saving");
    }

    const payload = {
      name,
      symbol: String(form.symbol || "BTCUSDT").toUpperCase(),
      timeframe: form.timeframe,
      model: form.model,
      interval_minutes: interval,
      size_usd: size,
      min_confidence: minConf,
      allow_actions: [form.allow_buy ? "BUY" : null, form.allow_sell ? "SELL" : null].filter(Boolean),
      trading_mode: form.trading_mode,
      use_testnet: form.trading_mode === "testnet",
      live_authorized: form.trading_mode === "live" ? Boolean(form.live_authorized) : false,
      max_daily_loss: Math.max(0, Number(form.max_daily_loss || 0)),
      max_trade_amount: Math.max(size, Number(form.max_trade_amount || size)),
      max_open_positions: Math.max(1, Number(form.max_open_positions || 5)),
      stop_loss_pct: Math.max(0.1, Number(form.stop_loss_pct || 2.0)),
      take_profit_pct: Math.max(0.1, Number(form.take_profit_pct || 4.0)),
      max_capital_allocation: Math.max(size, Number(form.max_capital_allocation || 10000)),
      max_consecutive_failures: Math.max(1, Number(form.max_consecutive_failures || 5)),
      active: Boolean(form.active),
    };

    setSaving(true);
    try {
      if (isEdit) {
        await api.patch(`/bots/${bot.id}`, payload);
        toast.success("Bot updated and schedule synced");
      } else {
        await api.post("/bots", payload);
        toast.success("Bot created");
      }
      setOpen(false);
      onSaved?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to save bot"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant={triggerVariant} size={triggerSize || (isEdit ? "sm" : "sm")} data-testid="bot-form-open">
          {triggerLabel}
        </Button>
      </DialogTrigger>
      <DialogContent className="max-w-xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{isEdit ? `Edit Bot — ${bot.name}` : "Create AI Trading Bot"}</DialogTitle>
        </DialogHeader>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
          <div className="sm:col-span-2">
            <Label>Bot Name</Label>
            <Input value={form.name} onChange={(e) => update("name", e.target.value)} className="mt-1" maxLength={60} data-testid="bot-name-input" />
          </div>
          <div>
            <Label>Trading Pair (Global & India)</Label>
            <CoinSelector value={form.symbol} onChange={(v) => update("symbol", v)} testId="bot-symbol-select" className="mt-1 w-full" />
          </div>
          <div>
            <Label>Market Timeframe</Label>
            <Select value={form.timeframe} onValueChange={(v) => update("timeframe", v)}>
              <SelectTrigger className="mt-1"><SelectValue /></SelectTrigger>
              <SelectContent>
                {TIMEFRAMES.map((t) => <SelectItem key={t} value={t}>{t}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
          <div>
            <Label>AI Model</Label>
            <Select value={form.model} onValueChange={(v) => update("model", v)}>
              <SelectTrigger className="mt-1" data-testid="bot-model-select"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="claude">Claude Sonnet</SelectItem>
                <SelectItem value="gemini">Gemini Pro</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div>
            <Label>Execution Interval (minutes)</Label>
            <Input type="number" min="1" max="1440" value={form.interval_minutes} onChange={(e) => update("interval_minutes", e.target.value)} className="mt-1 font-mono" />
          </div>
          <div>
            <Label>Trade Amount (USD)</Label>
            <Input type="number" min="1" step="any" value={form.size_usd} onChange={(e) => update("size_usd", e.target.value)} className="mt-1 font-mono" data-testid="bot-size-input" />
          </div>
          <div>
            <Label>Min AI Confidence ({Math.round(Number(form.min_confidence || 0) * 100)}%)</Label>
            <Input type="number" min="0" max="1" step="0.05" value={form.min_confidence} onChange={(e) => update("min_confidence", e.target.value)} className="mt-1 font-mono" />
          </div>

          <div className="sm:col-span-2">
            <Label>Trading Mode (Paper & Live Strictly Isolated)</Label>
            <div className="grid grid-cols-3 gap-2 mt-1.5">
              {[
                { id: "paper", label: "Paper", desc: "Simulated cash" },
                { id: "testnet", label: "Testnet", desc: "Testnet API keys" },
                { id: "live", label: "Live", desc: "Requires Spot keys" },
              ].map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => update("trading_mode", m.id)}
                  className={`rounded-lg border p-2 text-left transition-colors ${
                    form.trading_mode === m.id ? "border-primary bg-primary/10" : "border-border bg-background/40 hover:border-primary/40"
                  }`}
                >
                  <div className="font-semibold text-xs text-foreground">{m.label}</div>
                  <div className="text-[10px] text-muted-foreground">{m.desc}</div>
                </button>
              ))}
            </div>
          </div>

          {form.trading_mode === "live" ? (
            <div className="sm:col-span-2 rounded-lg border border-[hsl(var(--down))]/40 bg-[hsl(var(--down))]/10 p-3 space-y-2">
              <div className="flex items-start gap-2 text-[hsl(var(--down))] font-medium">
                <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5" />
                <span>Live trading requires verified Spot API credentials in Settings. Note: Automated live Spot fills run via the AI Auto Trader isolated vault — bots never simulate live fills.</span>
              </div>
              <label className="flex items-center gap-2 cursor-pointer text-foreground">
                <input type="checkbox" checked={form.live_authorized} onChange={(e) => update("live_authorized", e.target.checked)} />
                I explicitly authorize Live Trading mode checks for this bot
              </label>
            </div>
          ) : null}

          <div className="sm:col-span-2 pt-2 border-t border-border/60 font-semibold text-foreground">Risk Management Settings</div>
          <div>
            <Label>Max Trade Amount (USD)</Label>
            <Input type="number" min="1" step="any" value={form.max_trade_amount} onChange={(e) => update("max_trade_amount", e.target.value)} className="mt-1 font-mono" />
          </div>
          <div>
            <Label>Max Daily Loss (USD)</Label>
            <Input type="number" min="0" step="any" value={form.max_daily_loss} onChange={(e) => update("max_daily_loss", e.target.value)} className="mt-1 font-mono" />
          </div>
          <div>
            <Label>Stop-Loss (%)</Label>
            <Input type="number" min="0.1" max="50" step="0.1" value={form.stop_loss_pct} onChange={(e) => update("stop_loss_pct", e.target.value)} className="mt-1 font-mono" />
          </div>
          <div>
            <Label>Take-Profit (%)</Label>
            <Input type="number" min="0.1" max="200" step="0.1" value={form.take_profit_pct} onChange={(e) => update("take_profit_pct", e.target.value)} className="mt-1 font-mono" />
          </div>
          <div>
            <Label>Max Capital Allocation (USD)</Label>
            <Input type="number" min="1" step="any" value={form.max_capital_allocation} onChange={(e) => update("max_capital_allocation", e.target.value)} className="mt-1 font-mono" />
          </div>
          <div>
            <Label>Max Open Positions</Label>
            <Input type="number" min="1" max="50" value={form.max_open_positions} onChange={(e) => update("max_open_positions", e.target.value)} className="mt-1 font-mono" />
          </div>
          <div className="sm:col-span-2">
            <Label>Max Consecutive Failures (Auto-Pause)</Label>
            <Input type="number" min="1" max="50" value={form.max_consecutive_failures} onChange={(e) => update("max_consecutive_failures", e.target.value)} className="mt-1 font-mono" />
          </div>

          <div className="sm:col-span-2 flex items-center gap-4 pt-1">
            <label className="flex items-center gap-2 cursor-pointer text-sm">
              <input type="checkbox" checked={form.allow_buy} onChange={(e) => update("allow_buy", e.target.checked)} />
              Allow BUY
            </label>
            <label className="flex items-center gap-2 cursor-pointer text-sm">
              <input type="checkbox" checked={form.allow_sell} onChange={(e) => update("allow_sell", e.target.checked)} />
              Allow SELL
            </label>
          </div>

          <div className="sm:col-span-2 flex items-center justify-between rounded-lg border border-border p-3">
            <div>
              <div className="text-sm font-medium text-foreground">Enable scheduled execution</div>
              <div className="text-xs text-muted-foreground">Runs automatically on backend every {form.interval_minutes} min.</div>
            </div>
            <Switch checked={form.active} onCheckedChange={(v) => update("active", v)} data-testid="bot-active-switch" />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
          <Button onClick={submit} disabled={saving} data-testid="bot-form-submit">
            {saving ? "Saving…" : isEdit ? "Save Changes" : "Create Bot"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
