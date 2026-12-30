import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Bell, Trash2 } from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { symbolToPair, formatQuotePrice } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

export function LiveAlertDialog({ open, onClose, symbol, currentPrice }) {
  const [condition, setCondition] = useState("above");
  const [threshold, setThreshold] = useState("");
  const [alerts, setAlerts] = useState([]);
  const [busy, setBusy] = useState(false);

  const loadAlerts = useCallback(async () => {
    try {
      const { data } = await api.get("/watch/alerts");
      setAlerts((data?.alerts || []).filter((a) => a.symbol === symbol));
    } catch {
      setAlerts([]);
    }
  }, [symbol]);

  useEffect(() => {
    if (open) {
      loadAlerts();
      if (currentPrice && !threshold) {
        setThreshold(String(currentPrice));
      }
    }
  }, [open, currentPrice, loadAlerts, threshold]);

  const create = async (e) => {
    e.preventDefault();
    if (!threshold || Number.isNaN(Number(threshold))) {
      toast.error("Enter a valid numeric threshold");
      return;
    }
    setBusy(true);
    try {
      await api.post("/watch/alerts", {
        symbol,
        condition,
        threshold: Number(threshold),
        enabled: true,
      });
      toast.success(`Alert created for ${symbolToPair(symbol)}`);
      setThreshold("");
      loadAlerts();
    } catch (err) {
      toast.error(getErrorMessage(err, "Sign in to create price alerts"));
    } finally {
      setBusy(false);
    }
  };

  const toggleAlert = async (a) => {
    try {
      await api.patch(`/watch/alerts/${a.id}`, { enabled: !(a.enabled !== false) });
      loadAlerts();
    } catch (err) {
      toast.error(getErrorMessage(err, "Could not update alert"));
    }
  };

  const removeAlert = async (id) => {
    try {
      await api.delete(`/watch/alerts/${id}`);
      loadAlerts();
      toast.success("Alert deleted");
    } catch (err) {
      toast.error(getErrorMessage(err, "Could not delete alert"));
    }
  };

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose?.()}>
      <DialogContent className="max-w-md" data-testid="live-alert-dialog">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Bell className="h-4 w-4 text-primary" /> Alerts — {symbolToPair(symbol)}
          </DialogTitle>
          <DialogDescription>
            {currentPrice ? `Current price: ${formatQuotePrice(currentPrice, symbol)}. ` : ""}
            Persisted server-side with duplicate-trigger protection.
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={create} className="space-y-3 text-sm">
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <Label htmlFor="alert-cond">Condition</Label>
              <select
                id="alert-cond"
                value={condition}
                onChange={(e) => setCondition(e.target.value)}
                className="flex h-9 w-full rounded-md border border-input bg-background px-2.5 text-xs text-foreground"
              >
                <option value="above">Price Above</option>
                <option value="below">Price Below</option>
                <option value="pct_change_up">24h % Gain ≥</option>
                <option value="pct_change_down">24h % Drop ≥</option>
                <option value="volume_above">24h Volume ≥</option>
              </select>
            </div>
            <div className="space-y-1">
              <Label htmlFor="alert-thr">Threshold</Label>
              <Input
                id="alert-thr"
                type="number"
                step="any"
                required
                value={threshold}
                onChange={(e) => setThreshold(e.target.value)}
                placeholder={currentPrice ? String(currentPrice) : "0.00"}
                className="h-9 font-mono"
              />
            </div>
          </div>
          <Button type="submit" size="sm" className="w-full" disabled={busy} data-testid="create-live-alert-btn">
            {busy ? "Saving…" : "Create Alert"}
          </Button>
        </form>

        <div className="pt-2 border-t border-border space-y-2 max-h-52 overflow-y-auto">
          <div className="text-[11px] uppercase tracking-wider text-muted-foreground font-semibold">
            Saved Alerts ({alerts.length})
          </div>
          {!alerts.length ? (
            <div className="text-xs text-muted-foreground py-2">No alerts configured for {symbolToPair(symbol)}.</div>
          ) : (
            alerts.map((a) => (
              <div key={a.id} className="flex items-center justify-between gap-2 rounded-lg border border-border/70 bg-background/40 px-3 py-2 text-xs">
                <div className="font-mono min-w-0">
                  <div className="text-foreground truncate">{a.condition.replace(/_/g, " ")} {a.threshold}</div>
                  <div className="text-[10px] text-muted-foreground">{a.triggered ? "Triggered" : a.enabled === false ? "Paused" : "Armed"}</div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <Switch checked={a.enabled !== false} onCheckedChange={() => toggleAlert(a)} />
                  <Button variant="ghost" size="icon" className="h-7 w-7 text-[hsl(var(--down))]" onClick={() => removeAlert(a.id)}>
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </div>
            ))
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
