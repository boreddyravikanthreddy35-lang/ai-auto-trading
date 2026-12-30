import React, { useState } from "react";
import { toast } from "sonner";
import { AlertCircle, XCircle } from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { formatQuotePrice, symbolToPair } from "@/lib/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  formatMoney,
  formatQty,
  formatShortTime,
  orderStatusBadgeClass,
} from "./formatters";

const STATUS_TABS = [
  { key: "ALL", label: "All" },
  { key: "PENDING", label: "Pending" },
  { key: "PARTIALLY_FILLED", label: "Partial" },
  { key: "FILLED", label: "Filled" },
  { key: "CANCELLED", label: "Cancelled" },
  { key: "REJECTED", label: "Rejected" },
  { key: "EXPIRED", label: "Expired" },
];

export default function OrderHistorySection({
  data,
  loading,
  error,
  statusFilter,
  onStatusFilterChange,
  mode,
  currency,
  onRefresh,
}) {
  const [cancelOrder, setCancelOrder] = useState(null);
  const [confirmLive, setConfirmLive] = useState(false);
  const [cancelling, setCancelling] = useState(false);

  const items = data?.items || [];
  const counts = data?.status_counts || {};

  const submitCancel = async () => {
    if (!cancelOrder || cancelling) return;
    if (mode === "LIVE" && !confirmLive) {
      toast.error("Please confirm cancelling this LIVE order.");
      return;
    }
    setCancelling(true);
    try {
      await api.post(`/trading-dashboard/orders/${encodeURIComponent(cancelOrder.id)}/cancel`, {
        mode,
        user_confirmed: mode === "LIVE" ? confirmLive : true,
      });
      toast.success(`Order ${symbolToPair(cancelOrder.symbol)} cancelled`);
      setCancelOrder(null);
      onRefresh?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to cancel order"));
    } finally {
      setCancelling(false);
    }
  };

  return (
    <section className="rounded-xl border border-border bg-card overflow-hidden" data-testid="order-history-section">
      <div className="px-4 py-3.5 border-b border-border flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-display font-semibold text-base">Order History</h2>
            <p className="text-xs text-muted-foreground mt-0.5">
              Separate lifecycle view for pending, filled, partially filled, cancelled, rejected, and expired orders ({mode} mode).
            </p>
          </div>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {STATUS_TABS.map((tab) => {
            const active = statusFilter === tab.key;
            const c = counts[tab.key] ?? 0;
            return (
              <button
                key={tab.key}
                type="button"
                onClick={() => onStatusFilterChange(tab.key)}
                data-testid={`order-tab-${tab.key.toLowerCase()}`}
                className={`px-2.5 py-1 rounded-md text-xs border transition-colors flex items-center gap-1.5 ${
                  active
                    ? "bg-primary/15 text-primary border-primary/40 font-medium"
                    : "border-border text-muted-foreground hover:text-foreground"
                }`}
              >
                <span>{tab.label}</span>
                <span className="font-mono text-[10px] opacity-80">{c}</span>
              </button>
            );
          })}
        </div>
      </div>

      {error ? (
        <div className="p-6 text-sm text-rose-400 flex items-center justify-between">
          <span>{error}</span>
          <Button variant="outline" size="sm" onClick={onRefresh}>Retry</Button>
        </div>
      ) : loading ? (
        <div className="p-6 text-sm text-muted-foreground">Loading order history…</div>
      ) : items.length === 0 ? (
        <div className="p-8 text-center text-sm text-muted-foreground">
          No {statusFilter === "ALL" ? "" : statusFilter.replace("_", " ").toLowerCase() + " "}orders in {mode} mode.
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-border/70 text-[11px] uppercase tracking-wider text-muted-foreground bg-muted/20">
                <th className="py-2.5 px-3 text-left font-medium">Created</th>
                <th className="py-2.5 px-3 text-left font-medium">Symbol</th>
                <th className="py-2.5 px-3 text-left font-medium">Side / Type</th>
                <th className="py-2.5 px-3 text-left font-medium">Origin</th>
                <th className="py-2.5 px-3 text-right font-medium">Filled / Qty</th>
                <th className="py-2.5 px-3 text-right font-medium">Price / Value</th>
                <th className="py-2.5 px-3 text-left font-medium">Status</th>
                <th className="py-2.5 px-3 text-left font-medium">Exchange ID / Reason</th>
                <th className="py-2.5 px-3 text-right font-medium">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/50">
              {items.slice(0, 60).map((o) => (
                <tr key={`${o.record_source}_${o.id}`} className="hover:bg-muted/25">
                  <td className="py-2.5 px-3 whitespace-nowrap font-mono text-[11px] text-muted-foreground">
                    {formatShortTime(o.created_at)}
                  </td>
                  <td className="py-2.5 px-3 font-medium">{symbolToPair(o.symbol)}</td>
                  <td className="py-2.5 px-3 font-mono">
                    <span className={o.side === "BUY" ? "text-emerald-400" : "text-rose-400"}>{o.side}</span>
                    <span className="text-muted-foreground ml-1.5 text-[10px]">{o.order_type}</span>
                  </td>
                  <td className="py-2.5 px-3">
                    <Badge variant="outline" className="text-[9px] px-1 py-0">{o.trade_origin}</Badge>
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono tabular-nums">
                    {formatQty(o.filled_quantity)} / {formatQty(o.quantity)}
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono tabular-nums">
                    <div>{o.price ? formatQuotePrice(o.price, o.symbol) : "MKT"}</div>
                    <div className="text-[10px] text-muted-foreground">{formatMoney(o.quote_amount, currency)}</div>
                  </td>
                  <td className="py-2.5 px-3">
                    <Badge variant="outline" className={`text-[9px] px-1.5 py-0 ${orderStatusBadgeClass(o.status)}`}>
                      {o.status.replace("_", " ")}
                    </Badge>
                  </td>
                  <td className="py-2.5 px-3 text-[11px] max-w-[240px]">
                    {o.exchange_order_id && <div className="font-mono text-cyan-400 truncate">#{o.exchange_order_id}</div>}
                    {o.rejection_reason ? (
                      <div className="text-rose-400 flex items-start gap-1 mt-0.5">
                        <AlertCircle className="h-3 w-3 shrink-0 mt-0.5" />
                        <span className="line-clamp-2">{o.rejection_reason}</span>
                      </div>
                    ) : (
                      !o.exchange_order_id && <span className="text-muted-foreground">{o.exchange_label}</span>
                    )}
                  </td>
                  <td className="py-2.5 px-3 text-right">
                    {o.can_cancel ? (
                      <Button
                        variant="outline"
                        size="sm"
                        className="h-6 text-[10px] px-2 border-rose-500/40 text-rose-400"
                        onClick={() => { setCancelOrder(o); setConfirmLive(mode !== "LIVE"); }}
                      >
                        Cancel
                      </Button>
                    ) : (
                      <span className="text-[10px] text-muted-foreground">—</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Dialog open={Boolean(cancelOrder)} onOpenChange={(o) => !o && setCancelOrder(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-rose-400">
              <XCircle className="h-5 w-5" /> Cancel Open Order
            </DialogTitle>
            <DialogDescription>
              Cancel {cancelOrder?.side} {cancelOrder && symbolToPair(cancelOrder.symbol)} ({mode} mode).
            </DialogDescription>
          </DialogHeader>
          {mode === "LIVE" && (
            <label className="flex items-start gap-2 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs cursor-pointer">
              <input type="checkbox" checked={confirmLive} onChange={(e) => setConfirmLive(e.target.checked)} className="mt-0.5" />
              <span className="text-rose-200">I confirm cancelling this real-money LIVE exchange order.</span>
            </label>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setCancelOrder(null)}>Keep Order</Button>
            <Button variant="destructive" onClick={submitCancel} disabled={cancelling || (mode === "LIVE" && !confirmLive)}>
              {cancelling ? "Cancelling…" : "Confirm Cancel"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </section>
  );
}
