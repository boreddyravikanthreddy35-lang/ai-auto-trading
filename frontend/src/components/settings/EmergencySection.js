import React, { useState } from "react";
import { toast } from "sonner";
import { OctagonAlert, PlayCircle, ShieldCheck, AlertTriangle } from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { Badge } from "@/components/ui/badge";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { SectionCard, InfoStat, Spinner } from "./shared";

export default function EmergencySection({ risk, aiStatus, onRefresh }) {
  const isStopped = Boolean(risk?.emergency_stop_active);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [reason, setReason] = useState("Manual Emergency Stop activated from Settings");
  const [cancelPending, setCancelPending] = useState(true);
  const [closePositions, setClosePositions] = useState(false);
  const [busy, setBusy] = useState(false);
  const [lastResult, setLastResult] = useState(null);

  const activateStop = async () => {
    setBusy(true);
    try {
      const { data } = await api.post("/settings/emergency-stop", {
        reason: reason.trim(),
        cancel_pending_orders: cancelPending,
        close_open_positions: closePositions,
      });
      setLastResult(data);
      setDialogOpen(false);
      toast.warning("EMERGENCY STOP ACTIVATED — all automated orders halted");
      await onRefresh?.();
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to activate Emergency Stop"));
    } finally {
      setBusy(false);
    }
  };

  const resumeTrading = async () => {
    if (!window.confirm("Clear Emergency Stop lock? The AI trader will stay STOPPED until you explicitly start it.")) return;
    setBusy(true);
    try {
      await api.post("/settings/emergency-stop/resume");
      setLastResult(null);
      toast.success("Emergency Stop cleared — you may safely restart trading when ready");
      await onRefresh?.();
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to clear Emergency Stop"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <SectionCard
      icon={OctagonAlert}
      title="Emergency Protection / Kill Switch"
      description="Immediately halt new automated orders, cancel eligible pending orders, and inspect open positions."
      badge={
        isStopped ? (
          <Badge variant="outline" className="border-[hsl(var(--danger))]/60 bg-[hsl(var(--danger))]/15 text-[hsl(var(--danger))] font-mono">
            ● KILL SWITCH ACTIVE
          </Badge>
        ) : (
          <Badge variant="outline" className="border-[hsl(var(--up))]/40 text-[hsl(var(--up))] font-mono">
            ● Armed &amp; Ready
          </Badge>
        )
      }
      accent
      testId="settings-emergency-section"
    >
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <InfoStat label="AI Trader Status" value={aiStatus?.trader_status || "STOPPED"} valueClass={isStopped ? "text-[hsl(var(--danger))]" : "text-primary"} />
        <InfoStat label="Open Positions" value={aiStatus?.open_positions_count ?? 0} sub="Kept open unless you opt to close" />
        <InfoStat label="Pending Orders" value={aiStatus?.pending_orders_count ?? 0} sub="Eligible for instant cancellation" />
      </div>

      {isStopped ? (
        <div className="rounded-xl border border-[hsl(var(--danger))]/50 bg-[hsl(var(--danger))]/10 p-4 space-y-2 text-xs">
          <div className="flex items-center gap-2 font-semibold text-[hsl(var(--danger))] text-sm">
            <AlertTriangle className="h-4 w-4" /> Emergency Stop is Active
          </div>
          <div className="text-foreground">Reason: {risk?.emergency_stop_reason || "Manual Emergency Stop"}</div>
          <div className="text-muted-foreground font-mono">
            Activated at: {risk?.emergency_stop_at ? new Date(risk.emergency_stop_at).toLocaleString() : "—"}
          </div>
        </div>
      ) : (
        <div className="rounded-lg border border-border/70 bg-background/35 p-3.5 text-xs text-muted-foreground flex items-start gap-2.5">
          <ShieldCheck className="h-4 w-4 text-primary shrink-0 mt-0.5" />
          <div>
            Activating Emergency Stop <strong className="text-foreground">never auto-closes open positions</strong> unless you explicitly check the box in the confirmation dialog. Existing open positions remain visible and under your manual control.
          </div>
        </div>
      )}

      <div className="flex flex-wrap gap-3">
        <Button
          variant="destructive"
          onClick={() => setDialogOpen(true)}
          disabled={busy}
          data-testid="emergency-stop-btn"
        >
          <OctagonAlert className="h-4 w-4 mr-2" /> Activate Emergency Stop
        </Button>
        {isStopped ? (
          <Button variant="outline" onClick={resumeTrading} disabled={busy} data-testid="emergency-resume-btn">
            <PlayCircle className="h-4 w-4 mr-2" /> Clear Emergency Lock
          </Button>
        ) : null}
      </div>

      {lastResult ? (
        <div className="rounded-xl border border-border bg-background/40 p-4 text-xs space-y-2">
          <div className="font-semibold text-foreground">Emergency Stop Report</div>
          <div className="text-muted-foreground font-mono">
            Pending Orders Canceled: <span className="text-foreground">{lastResult.canceled_pending_orders}</span> ·{" "}
            Positions Closed: <span className="text-foreground">{(lastResult.closed_positions || []).length}</span> ·{" "}
            Remaining Open: <span className="text-foreground">{(lastResult.open_positions || []).length}</span>
          </div>
          {(lastResult.open_positions || []).length > 0 ? (
            <div className="space-y-1 pt-1">
              {lastResult.open_positions.map((p) => (
                <div key={`${p.mode}-${p.symbol}`} className="flex justify-between font-mono border-t border-border/50 pt-1">
                  <span>{p.symbol} ({p.mode})</span>
                  <span>Qty: {Number(p.quantity || 0).toFixed(6)} · Cost: ${Number(p.total_invested_usdt || 0).toFixed(2)}</span>
                </div>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}

      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-[hsl(var(--danger))]">
              <OctagonAlert className="h-5 w-5" /> Confirm Emergency Stop
            </DialogTitle>
            <DialogDescription>
              This immediately halts all new automated orders across your AI Auto Trader engine.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3 py-2 text-xs">
            <div>
              <Label>Reason (logged for audit trail)</Label>
              <Input value={reason} onChange={(e) => setReason(e.target.value)} className="mt-1 text-xs" />
            </div>
            <label className="flex items-center gap-2 cursor-pointer">
              <Checkbox checked={cancelPending} onCheckedChange={(v) => setCancelPending(Boolean(v))} />
              <span>Cancel all eligible PENDING orders</span>
            </label>
            <label className="flex items-start gap-2 cursor-pointer rounded-lg border border-[hsl(var(--danger))]/35 bg-[hsl(var(--danger))]/5 p-2.5">
              <Checkbox checked={closePositions} onCheckedChange={(v) => setClosePositions(Boolean(v))} className="mt-0.5" />
              <div>
                <div className="font-medium text-foreground">Also liquidate ALL open positions immediately (optional)</div>
                <div className="text-muted-foreground">Leave unchecked to keep existing positions open for manual exit.</div>
              </div>
            </label>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDialogOpen(false)}>Cancel</Button>
            <Button variant="destructive" onClick={activateStop} disabled={busy} data-testid="confirm-emergency-stop-btn">
              {busy ? <><Spinner className="mr-2" /> Stopping…</> : "Confirm Emergency Stop"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </SectionCard>
  );
}
