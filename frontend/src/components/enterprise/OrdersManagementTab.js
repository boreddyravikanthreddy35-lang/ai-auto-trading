import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw, Search, XCircle } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { shortDate, symbolToPair } from "@/lib/format";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

const STATUS_CLS = {
  FILLED: "border-[hsl(var(--up))]/40 text-[hsl(var(--up))] bg-[hsl(var(--up))]/10",
  OPEN: "border-primary/40 text-primary bg-primary/10",
  SUBMITTED: "border-sky-400/40 text-sky-400 bg-sky-400/10",
  PARTIALLY_FILLED: "border-[hsl(var(--warning))]/40 text-[hsl(var(--warning))] bg-[hsl(var(--warning))]/10",
  CANCELLED: "border-border text-muted-foreground bg-muted/30",
  REJECTED: "border-[hsl(var(--down))]/40 text-[hsl(var(--down))] bg-[hsl(var(--down))]/10",
  FAILED: "border-[hsl(var(--down))]/40 text-[hsl(var(--down))] bg-[hsl(var(--down))]/10",
};

export function OrdersManagementTab() {
  const [orders, setOrders] = useState([]);
  const [loading, setLoading] = useState(false);
  const [mode, setMode] = useState("ALL");
  const [status, setStatus] = useState("ALL");
  const [symbol, setSymbol] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.get("/enterprise/orders", {
        params: {
          mode,
          status,
          symbol: symbol.trim() || undefined,
          date_from: dateFrom || undefined,
          date_to: dateTo || undefined,
          limit: 150,
        },
      });
      setOrders(res.data?.orders || []);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Failed to load orders");
    } finally {
      setLoading(false);
    }
  }, [mode, status, symbol, dateFrom, dateTo]);

  useEffect(() => {
    load();
  }, [load]);

  const handleCancel = async (id) => {
    try {
      await api.post(`/enterprise/orders/${id}/cancel`);
      toast.success("Order cancelled");
      load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Cancel failed");
    }
  };

  return (
    <Card className="border-border bg-card" data-testid="enterprise-orders-tab">
      <CardHeader className="py-4 px-5 border-b border-border/60 space-y-3">
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <div>
            <CardTitle className="text-base font-semibold">Order Management & Lifecycle ({orders.length})</CardTitle>
            <div className="text-[11px] font-mono text-muted-foreground mt-0.5">
              CREATED → VALIDATED → SUBMITTED → OPEN → PARTIALLY FILLED → FILLED / CANCELLED / REJECTED
            </div>
          </div>
          <Button size="sm" variant="ghost" onClick={load} disabled={loading} className="h-8 text-xs">
            <RefreshCw className={`h-3.5 w-3.5 mr-1 ${loading ? "animate-spin" : ""}`} /> Refresh
          </Button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2">
          <div className="relative">
            <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 top-1/2 -translate-y-1/2" />
            <Input value={symbol} onChange={(e) => setSymbol(e.target.value)} placeholder="Symbol (e.g. BTCUSDT)" className="h-8 pl-8 text-xs bg-background" />
          </div>
          <Select value={mode} onValueChange={setMode}>
            <SelectTrigger className="h-8 text-xs"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="ALL">All Modes</SelectItem>
              <SelectItem value="PAPER">PAPER Only</SelectItem>
              <SelectItem value="LIVE">LIVE Only</SelectItem>
            </SelectContent>
          </Select>
          <Select value={status} onValueChange={setStatus}>
            <SelectTrigger className="h-8 text-xs"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="ALL">All Statuses</SelectItem>
              <SelectItem value="OPEN">OPEN</SelectItem>
              <SelectItem value="FILLED">FILLED</SelectItem>
              <SelectItem value="PARTIALLY_FILLED">PARTIALLY FILLED</SelectItem>
              <SelectItem value="CANCELLED">CANCELLED</SelectItem>
              <SelectItem value="FAILED">FAILED</SelectItem>
            </SelectContent>
          </Select>
          <Input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} className="h-8 text-xs bg-background" />
          <Input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} className="h-8 text-xs bg-background" />
        </div>
      </CardHeader>

      <CardContent className="p-0 overflow-x-auto">
        {!orders.length ? (
          <div className="p-8 text-center text-xs text-muted-foreground">
            {loading ? "Loading orders…" : "No matching orders recorded yet."}
          </div>
        ) : (
          <table className="w-full text-xs font-mono">
            <thead className="bg-muted/30 text-[10px] uppercase text-muted-foreground">
              <tr>
                <th className="text-left px-3 py-2.5">Order ID</th>
                <th className="text-left px-3 py-2.5">Env</th>
                <th className="text-left px-3 py-2.5">Venue</th>
                <th className="text-left px-3 py-2.5">Pair</th>
                <th className="text-left px-3 py-2.5">Side</th>
                <th className="text-right px-3 py-2.5">Fill Price</th>
                <th className="text-right px-3 py-2.5">Filled Qty</th>
                <th className="text-right px-3 py-2.5">Fees</th>
                <th className="text-left px-3 py-2.5">Status</th>
                <th className="text-left px-3 py-2.5">Time</th>
                <th className="text-right px-3 py-2.5">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/50">
              {orders.map((o) => {
                const st = String(o.status || "OPEN").toUpperCase();
                const canCancel = ["NEW", "CREATED", "VALIDATED", "OPEN", "SUBMITTED"].includes(st);
                return (
                  <tr key={o.id} className="hover:bg-muted/20">
                    <td className="px-3 py-2 text-muted-foreground">{String(o.exchange_order_id || o.id).slice(0, 10)}</td>
                    <td className="px-3 py-2">
                      <Badge variant="outline" className={`text-[9px] ${o.mode === "LIVE" ? "border-[hsl(var(--warning))]/50 text-[hsl(var(--warning))]" : "border-primary/40 text-primary"}`}>
                        {o.mode || "PAPER"}
                      </Badge>
                    </td>
                    <td className="px-3 py-2 font-sans text-foreground/90 whitespace-nowrap">{o.exchange_label}</td>
                    <td className="px-3 py-2 font-semibold text-foreground">{symbolToPair(o.symbol)}</td>
                    <td className={`px-3 py-2 font-bold ${o.side === "BUY" ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}`}>{o.side}</td>
                    <td className="px-3 py-2 text-right">{o.filled_price ? Number(o.filled_price).toLocaleString() : "—"}</td>
                    <td className="px-3 py-2 text-right">{o.filled_quantity ? Number(o.filled_quantity).toFixed(6) : "0"}</td>
                    <td className="px-3 py-2 text-right text-muted-foreground">${Number(o.fee_usdt || 0).toFixed(3)}</td>
                    <td className="px-3 py-2">
                      <Badge variant="outline" className={`text-[9px] ${STATUS_CLS[st] || STATUS_CLS.OPEN}`}>{st}</Badge>
                    </td>
                    <td className="px-3 py-2 text-muted-foreground whitespace-nowrap">{shortDate(o.created_at)}</td>
                    <td className="px-3 py-2 text-right">
                      {canCancel ? (
                        <Button size="sm" variant="ghost" className="h-6 px-2 text-[10px] text-[hsl(var(--down))]" onClick={() => handleCancel(o.id)}>
                          <XCircle className="h-3 w-3 mr-1" /> Cancel
                        </Button>
                      ) : (
                        <span className="text-[10px] text-muted-foreground">—</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </CardContent>
    </Card>
  );
}
