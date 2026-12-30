import React, { useEffect, useState } from "react";
import { ShieldAlert, AlertCircle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

export function StatCard({ label, value, sub, icon: Icon, tone = "default" }) {
  const accent =
    tone === "up"
      ? "text-[hsl(var(--up))]"
      : tone === "down"
        ? "text-[hsl(var(--down))]"
        : tone === "warn"
          ? "text-[hsl(var(--warning))]"
          : "text-primary";
  return (
    <div className="rounded-xl border border-border bg-card p-4 space-y-1.5 min-w-0">
      <div className="flex items-start justify-between gap-2 text-xs text-muted-foreground">
        <span className="leading-snug">{label}</span>
        {Icon ? <Icon className={`h-4 w-4 shrink-0 mt-0.5 ${accent}`} /> : null}
      </div>
      <div className="font-mono font-bold text-xl sm:text-2xl tabular-nums text-foreground break-words">
        {value}
      </div>
      {sub ? <div className="text-[11px] text-muted-foreground leading-snug break-words">{sub}</div> : null}
    </div>
  );
}

export function formatSignedUSD(val, decimals = 2) {
  const n = Number(val ?? 0);
  if (!Number.isFinite(n)) return "$0.00";
  const abs = Math.abs(n).toFixed(decimals);
  if (n < 0) return `-$${abs}`;
  if (n > 0) return `+$${abs}`;
  return `$${abs}`;
}

export async function downloadAdminCsv(apiClient, endpoint, filename) {
  const res = await apiClient.get(endpoint, { responseType: "blob" });
  const url = URL.createObjectURL(res.data);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export function StatusPill({ status }) {
  const s = String(status || "unknown").toLowerCase();
  let cls = "border-border bg-muted/40 text-muted-foreground";
  if (["healthy", "online", "active", "accepted", "paid", "captured", "settled", "completed", "success", "resolved", "configured", "live"].includes(s)) {
    cls = "border-[hsl(var(--up))]/40 bg-[hsl(var(--up))]/10 text-[hsl(var(--up))]";
  } else if (["degraded", "cooldown", "pending", "paused", "in_progress", "warning", "pending_review", "test", "received", "unconfigured", "not_configured"].includes(s)) {
    cls = "border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10 text-[hsl(var(--warning))]";
  } else if (["offline", "suspended", "denied", "failed", "error", "rejected", "cancelled"].includes(s)) {
    cls = "border-[hsl(var(--down))]/40 bg-[hsl(var(--down))]/10 text-[hsl(var(--down))]";
  }
  return (
    <Badge variant="outline" className={`font-mono text-[10px] uppercase whitespace-nowrap ${cls}`}>
      {String(status || "unknown").replace(/_/g, " ")}
    </Badge>
  );
}

export function LoadingBlock() {
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-24 rounded-xl" />)}
      </div>
      <Skeleton className="h-64 rounded-xl" />
    </div>
  );
}

export function ErrorBlock({ message, onRetry }) {
  return (
    <div className="rounded-xl border border-[hsl(var(--down))]/40 bg-[hsl(var(--down))]/10 p-6 flex flex-wrap items-center justify-between gap-3">
      <div className="flex items-center gap-2.5 text-sm text-foreground">
        <AlertCircle className="h-5 w-5 text-[hsl(var(--down))] shrink-0" />
        <span>{message || "Failed to load administrative data."}</span>
      </div>
      {onRetry ? <Button size="sm" variant="outline" onClick={onRetry}>Retry</Button> : null}
    </div>
  );
}

export function EmptyState({ message }) {
  return (
    <div className="rounded-xl border border-dashed border-border bg-card/40 p-8 text-center text-sm text-muted-foreground">
      {message}
    </div>
  );
}

export function fmtDateTime(ts) {
  if (!ts) return "—";
  try {
    return new Date(ts).toLocaleString([], {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return String(ts);
  }
}

export function StepUpDialog({
  open,
  title,
  description,
  twoFactorEnabled,
  requireReason = true,
  confirmLabel = "Authorize Action",
  busy = false,
  onClose,
  onConfirm,
  children,
}) {
  const [reason, setReason] = useState("");
  const [confirmText, setConfirmText] = useState("");
  const [totpCode, setTotpCode] = useState("");

  useEffect(() => {
    if (!open) {
      setReason("");
      setConfirmText("");
      setTotpCode("");
    }
  }, [open]);

  const ready =
    confirmText.trim().toUpperCase() === "CONFIRM" &&
    (!requireReason || reason.trim().length >= 3) &&
    (!twoFactorEnabled || totpCode.trim().length >= 6);

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose?.()}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <ShieldAlert className="h-5 w-5 text-[hsl(var(--warning))]" /> {title}
          </DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        <div className="space-y-3.5 text-sm">
          {children}
          {requireReason ? (
            <div className="space-y-1.5">
              <Label htmlFor="stepup-reason">Audit Reason (recorded immutably)</Label>
              <Input
                id="stepup-reason"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="State why this action is required…"
              />
            </div>
          ) : null}
          <div className="space-y-1.5">
            <Label htmlFor="stepup-confirm">Type <span className="font-mono text-primary">CONFIRM</span> to proceed</Label>
            <Input
              id="stepup-confirm"
              value={confirmText}
              onChange={(e) => setConfirmText(e.target.value)}
              placeholder="CONFIRM"
              className="font-mono"
            />
          </div>
          {twoFactorEnabled ? (
            <div className="space-y-1.5">
              <Label htmlFor="stepup-totp">Admin 2FA Code (6-digit TOTP or backup code)</Label>
              <Input
                id="stepup-totp"
                value={totpCode}
                onChange={(e) => setTotpCode(e.target.value)}
                placeholder="123456"
                className="font-mono"
              />
            </div>
          ) : null}
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="outline" size="sm" onClick={onClose} disabled={busy}>Cancel</Button>
            <Button
              size="sm"
              disabled={!ready || busy}
              onClick={() => onConfirm?.({ reason: reason.trim(), confirm_text: confirmText.trim(), totp_code: totpCode.trim() })}
            >
              {busy ? "Verifying…" : confirmLabel}
            </Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
