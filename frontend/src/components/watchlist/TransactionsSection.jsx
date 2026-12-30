import React, { useState } from "react";
import { toast } from "sonner";
import { ArrowUpDown, Bot, Download, Search, User } from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { formatQuotePrice, symbolToPair } from "@/lib/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  formatMoney,
  formatQty,
  formatShortTime,
  formatSignedMoney,
  orderStatusBadgeClass,
  pnlColorClass,
} from "./formatters";

export default function TransactionsSection({
  data,
  loading,
  error,
  mode,
  currency,
  filters,
  onFiltersChange,
  onRefresh,
}) {
  const [exporting, setExporting] = useState("");
  const items = data?.items || [];
  const total = data?.total || 0;
  const page = data?.page || 1;
  const totalPages = data?.total_pages || 1;

  const toggleSort = (col) => {
    const nextDir = filters.sort_by === col && filters.sort_dir === "desc" ? "asc" : "desc";
    onFiltersChange({ ...filters, sort_by: col, sort_dir: nextDir, page: 1 });
  };

  const downloadExport = async (fmt) => {
    setExporting(fmt);
    try {
      const resp = await api.get("/trading-dashboard/transactions/export", {
        params: {
          format: fmt,
          mode,
          currency,
          date_from: filters.date_from || undefined,
          date_to: filters.date_to || undefined,
          symbol: filters.symbol || undefined,
          exchange: filters.exchange !== "all" ? filters.exchange : undefined,
          account: filters.account !== "all" ? filters.account : undefined,
          origin: filters.origin,
          outcome: filters.outcome,
          status: filters.status !== "ALL" ? filters.status : undefined,
          search: filters.search || undefined,
        },
        responseType: "blob",
      });
      const blob = new Blob([resp.data], { type: fmt === "pdf" ? "application/pdf" : "text/csv;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `signalforge-transactions-${mode.toLowerCase()}.${fmt}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      toast.success(`Exported ${fmt.toUpperCase()} transaction report`);
    } catch (e) {
      toast.error(getErrorMessage(e, `Failed to export ${fmt.toUpperCase()}`));
    } finally {
      setExporting("");
    }
  };

  return (
    <section className="rounded-xl border border-border bg-card overflow-hidden" data-testid="transactions-section">
      <div className="px-4 py-3.5 border-b border-border flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <div>
          <h2 className="font-display font-semibold text-base flex items-center gap-2">
            Past Transactions &amp; Trade History
            <Badge variant="outline" className="text-[10px] font-mono">{total}</Badge>
          </h2>
          <p className="text-xs text-muted-foreground mt-0.5">
            Executed fills with gross P&amp;L, fees, net realized P&amp;L, and exchange execution references ({mode} mode).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            className="h-8 text-xs"
            onClick={() => downloadExport("csv")}
            disabled={Boolean(exporting)}
            data-testid="tx-export-csv"
          >
            <Download className="h-3.5 w-3.5 mr-1.5" /> {exporting === "csv" ? "Exporting…" : "CSV"}
          </Button>
          <Button
            variant="outline"
            size="sm"
            className="h-8 text-xs"
            onClick={() => downloadExport("pdf")}
            disabled={Boolean(exporting)}
            data-testid="tx-export-pdf"
          >
            <Download className="h-3.5 w-3.5 mr-1.5" /> {exporting === "pdf" ? "Exporting…" : "PDF"}
          </Button>
        </div>
      </div>

      {/* Filters Toolbar */}
      <div className="px-4 py-3 border-b border-border/60 bg-muted/15 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2">
        <div className="relative">
          <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 top-2.5" />
          <Input
            value={filters.search}
            onChange={(e) => onFiltersChange({ ...filters, search: e.target.value, page: 1 })}
            placeholder="Search symbol, ID, bot…"
            className="h-8 pl-8 text-xs"
            data-testid="tx-search-input"
          />
        </div>
        <Input
          value={filters.symbol}
          onChange={(e) => onFiltersChange({ ...filters, symbol: e.target.value.toUpperCase(), page: 1 })}
          placeholder="Symbol filter (e.g. BTC)"
          className="h-8 text-xs font-mono"
        />
        <Select value={filters.origin} onValueChange={(v) => onFiltersChange({ ...filters, origin: v, page: 1 })}>
          <SelectTrigger className="h-8 text-xs"><SelectValue placeholder="Origin" /></SelectTrigger>
          <SelectContent>
            <SelectItem value="ALL">All Origins (AI + Manual)</SelectItem>
            <SelectItem value="AI">AI Auto Trades Only</SelectItem>
            <SelectItem value="MANUAL">Manual Trades Only</SelectItem>
          </SelectContent>
        </Select>
        <Select value={filters.outcome} onValueChange={(v) => onFiltersChange({ ...filters, outcome: v, page: 1 })}>
          <SelectTrigger className="h-8 text-xs"><SelectValue placeholder="Outcome" /></SelectTrigger>
          <SelectContent>
            <SelectItem value="ALL">All Outcomes</SelectItem>
            <SelectItem value="PROFIT">Profitable Only</SelectItem>
            <SelectItem value="LOSS">Loss-Making Only</SelectItem>
          </SelectContent>
        </Select>
        <Select value={filters.status} onValueChange={(v) => onFiltersChange({ ...filters, status: v, page: 1 })}>
          <SelectTrigger className="h-8 text-xs"><SelectValue placeholder="Status" /></SelectTrigger>
          <SelectContent>
            <SelectItem value="ALL">All Statuses</SelectItem>
            <SelectItem value="FILLED">Filled</SelectItem>
          </SelectContent>
        </Select>
      </div>

      {error ? (
        <div className="p-6 text-sm text-rose-400 flex items-center justify-between">
          <span>{error}</span>
          <Button variant="outline" size="sm" onClick={onRefresh}>Retry</Button>
        </div>
      ) : loading ? (
        <div className="p-6 text-sm text-muted-foreground">Loading transactions…</div>
      ) : items.length === 0 ? (
        <div className="p-8 text-center text-sm text-muted-foreground">
          No matching transactions recorded in {mode} mode for the selected filters.
        </div>
      ) : (
        <>
          <div className="hidden lg:block overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-border/70 text-[11px] uppercase tracking-wider text-muted-foreground bg-muted/20">
                  <th className="py-2.5 px-3 text-left font-medium">
                    <button type="button" onClick={() => toggleSort("created_at")} className="inline-flex items-center gap-1 hover:text-foreground">
                      Timestamp <ArrowUpDown className="h-3 w-3" />
                    </button>
                  </th>
                  <th className="py-2.5 px-3 text-left font-medium">Tx / Order Ref</th>
                  <th className="py-2.5 px-3 text-left font-medium">
                    <button type="button" onClick={() => toggleSort("symbol")} className="inline-flex items-center gap-1 hover:text-foreground">
                      Symbol <ArrowUpDown className="h-3 w-3" />
                    </button>
                  </th>
                  <th className="py-2.5 px-3 text-left font-medium">Type / Strategy</th>
                  <th className="py-2.5 px-3 text-left font-medium">Side</th>
                  <th className="py-2.5 px-3 text-right font-medium">Entry / Exit</th>
                  <th className="py-2.5 px-3 text-right font-medium">
                    <button type="button" onClick={() => toggleSort("quantity")} className="inline-flex items-center gap-1 hover:text-foreground">
                      Qty <ArrowUpDown className="h-3 w-3" />
                    </button>
                  </th>
                  <th className="py-2.5 px-3 text-right font-medium">Gross P&amp;L</th>
                  <th className="py-2.5 px-3 text-right font-medium">
                    <button type="button" onClick={() => toggleSort("fees")} className="inline-flex items-center gap-1 hover:text-foreground">
                      Fees <ArrowUpDown className="h-3 w-3" />
                    </button>
                  </th>
                  <th className="py-2.5 px-3 text-right font-medium">
                    <button type="button" onClick={() => toggleSort("net_pnl")} className="inline-flex items-center gap-1 hover:text-foreground">
                      Net P&amp;L <ArrowUpDown className="h-3 w-3" />
                    </button>
                  </th>
                  <th className="py-2.5 px-3 text-left font-medium">Status / Venue</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                {items.map((t) => (
                  <tr key={`${t.record_source}_${t.id}`} className="hover:bg-muted/25">
                    <td className="py-2.5 px-3 whitespace-nowrap text-muted-foreground font-mono text-[11px]">
                      {formatShortTime(t.created_at)}
                    </td>
                    <td className="py-2.5 px-3 font-mono text-[11px]">
                      <div className="truncate max-w-[110px]" title={t.id}>{String(t.id || "").slice(0, 10)}…</div>
                      {t.exchange_order_id ? (
                        <div className="text-[10px] text-cyan-400 truncate max-w-[110px]" title={t.exchange_order_id}>
                          Ex: {t.exchange_order_id}
                        </div>
                      ) : (
                        <div className="text-[10px] text-muted-foreground truncate max-w-[110px]" title={t.execution_ref}>
                          Ref: {String(t.execution_ref || "—").slice(0, 10)}
                        </div>
                      )}
                    </td>
                    <td className="py-2.5 px-3 font-medium">{symbolToPair(t.symbol)}</td>
                    <td className="py-2.5 px-3">
                      <div className="flex items-center gap-1">
                        {t.trade_origin === "AI" ? (
                          <Badge className="bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 text-[9px] px-1 py-0 gap-0.5"><Bot className="h-2.5 w-2.5" /> AI</Badge>
                        ) : (
                          <Badge className="bg-slate-500/15 text-slate-300 border border-slate-500/30 text-[9px] px-1 py-0 gap-0.5"><User className="h-2.5 w-2.5" /> Manual</Badge>
                        )}
                        <span className="text-[11px] truncate max-w-[115px]">{t.bot_name || t.strategy}</span>
                      </div>
                    </td>
                    <td className="py-2.5 px-3">
                      <span className={`font-mono font-semibold ${t.direction === "BUY" || t.direction === "LONG" ? "text-emerald-400" : "text-rose-400"}`}>
                        {t.direction}
                      </span>
                    </td>
                    <td className="py-2.5 px-3 text-right font-mono tabular-nums text-[11px]">
                      <div>{t.entry_price ? formatQuotePrice(t.entry_price, t.symbol) : "—"}</div>
                      {t.exit_price && <div className="text-muted-foreground">→ {formatQuotePrice(t.exit_price, t.symbol)}</div>}
                    </td>
                    <td className="py-2.5 px-3 text-right font-mono tabular-nums">{formatQty(t.quantity)}</td>
                    <td className={`py-2.5 px-3 text-right font-mono tabular-nums ${pnlColorClass(t.gross_pnl)}`}>
                      {t.gross_pnl != null ? formatSignedMoney(t.gross_pnl, currency) : "—"}
                    </td>
                    <td className="py-2.5 px-3 text-right font-mono tabular-nums text-muted-foreground">
                      {formatMoney(t.fees, currency, 4)}
                    </td>
                    <td className={`py-2.5 px-3 text-right font-mono tabular-nums font-medium ${pnlColorClass(t.net_pnl)}`}>
                      {t.net_pnl != null ? formatSignedMoney(t.net_pnl, currency) : "—"}
                    </td>
                    <td className="py-2.5 px-3">
                      <Badge variant="outline" className={`text-[9px] px-1.5 py-0 ${orderStatusBadgeClass(t.status)}`}>{t.status}</Badge>
                      <div className="text-[10px] text-muted-foreground mt-0.5 truncate max-w-[130px]">{t.exchange_label}</div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Mobile Cards */}
          <div className="lg:hidden divide-y divide-border/60">
            {items.map((t) => (
              <div key={`${t.record_source}_${t.id}`} className="p-3.5 text-xs space-y-1.5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-1.5 font-medium">
                    <span>{symbolToPair(t.symbol)}</span>
                    <span className={t.direction === "BUY" ? "text-emerald-400 font-mono" : "text-rose-400 font-mono"}>{t.direction}</span>
                    <Badge variant="outline" className="text-[9px] px-1 py-0">{t.trade_origin}</Badge>
                  </div>
                  <span className={`font-mono font-semibold ${pnlColorClass(t.net_pnl)}`}>
                    {t.net_pnl != null ? formatSignedMoney(t.net_pnl, currency) : "—"}
                  </span>
                </div>
                <div className="flex items-center justify-between text-[11px] text-muted-foreground font-mono">
                  <span>Qty {formatQty(t.quantity)} · Fee {formatMoney(t.fees, currency, 4)}</span>
                  <span>{formatShortTime(t.created_at)}</span>
                </div>
              </div>
            ))}
          </div>

          {/* Pagination */}
          <div className="px-4 py-2.5 border-t border-border/60 flex items-center justify-between text-xs text-muted-foreground">
            <span>
              Page {page} of {totalPages} · {total} record(s)
            </span>
            <div className="flex items-center gap-1.5">
              <Button
                variant="outline"
                size="sm"
                className="h-7 text-xs"
                disabled={page <= 1}
                onClick={() => onFiltersChange({ ...filters, page: Math.max(1, page - 1) })}
              >
                Prev
              </Button>
              <Button
                variant="outline"
                size="sm"
                className="h-7 text-xs"
                disabled={page >= totalPages}
                onClick={() => onFiltersChange({ ...filters, page: Math.min(totalPages, page + 1) })}
              >
                Next
              </Button>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
