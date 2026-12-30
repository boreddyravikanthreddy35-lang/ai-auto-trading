import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { BarChart3, Download, FileText } from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import { SectionCard, InfoStat, Spinner, formatSignedUSD } from "./shared";

export default function ReportsSection({ onStrategiesLoaded }) {
  const [period, setPeriod] = useState("monthly");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = { period };
      if (period === "custom" && dateFrom) params.date_from = dateFrom;
      if (period === "custom" && dateTo) params.date_to = dateTo;
      const { data } = await api.get("/settings/reports", { params });
      setReport(data);
      if (data?.strategies) onStrategiesLoaded?.(data.strategies);
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to load report"));
    } finally {
      setLoading(false);
    }
  }, [period, dateFrom, dateTo, onStrategiesLoaded]);

  useEffect(() => {
    if (period !== "custom") load();
  }, [period, load]);

  const exportFile = async (format) => {
    setExporting(format);
    try {
      const params = { format, period };
      if (period === "custom" && dateFrom) params.date_from = dateFrom;
      if (period === "custom" && dateTo) params.date_to = dateTo;
      const res = await api.get("/settings/reports/export", { params, responseType: "blob" });
      const mime = format === "pdf" ? "application/pdf" : "text/csv";
      const url = window.URL.createObjectURL(new Blob([res.data], { type: mime }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `signalforge-report-${period}.${format}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
      toast.success(`Exported ${format.toUpperCase()} report`);
    } catch (err) {
      toast.error(getErrorMessage(err, "Export failed"));
    } finally {
      setExporting("");
    }
  };

  const s = report?.summary || {};
  const trades = report?.trades || [];

  return (
    <SectionCard
      icon={BarChart3}
      title="Trading Performance & Reports"
      description="Realized profit/loss analytics, strategy breakdown, and downloadable CSV / PDF reports."
      badge={
        <div className="flex flex-wrap gap-1.5">
          <Button variant="outline" size="sm" onClick={() => exportFile("csv")} disabled={!!exporting} data-testid="export-csv-btn">
            {exporting === "csv" ? <Spinner className="mr-1.5" /> : <Download className="h-3.5 w-3.5 mr-1.5" />} CSV
          </Button>
          <Button variant="outline" size="sm" onClick={() => exportFile("pdf")} disabled={!!exporting} data-testid="export-pdf-btn">
            {exporting === "pdf" ? <Spinner className="mr-1.5" /> : <FileText className="h-3.5 w-3.5 mr-1.5" />} PDF
          </Button>
        </div>
      }
      testId="settings-reports-section"
    >
      {/* Period Selector */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-lg border border-border bg-background/60 p-0.5 text-xs">
          {["daily", "weekly", "monthly", "custom"].map((p) => (
            <button
              key={p}
              type="button"
              onClick={() => setPeriod(p)}
              className={`px-3 py-1.5 rounded-md capitalize font-medium transition-colors ${
                period === p ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"
              }`}
            >
              {p}
            </button>
          ))}
        </div>
        {period === "custom" ? (
          <div className="flex flex-wrap items-center gap-2">
            <Input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} className="h-8 text-xs font-mono w-36" />
            <span className="text-xs text-muted-foreground">to</span>
            <Input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} className="h-8 text-xs font-mono w-36" />
            <Button size="sm" onClick={load}>Apply</Button>
          </div>
        ) : null}
      </div>

      {loading ? (
        <div className="text-xs text-muted-foreground flex items-center gap-2 py-4">
          <Spinner /> Generating report…
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <InfoStat label="Total Trades" value={s.total_trades ?? 0} sub={`${s.successful_trades ?? 0} ok · ${s.failed_trades ?? 0} failed`} />
            <InfoStat label="Win Rate" value={`${s.win_rate ?? 0}%`} sub={`${s.closed_positions ?? 0} closed positions`} valueClass="text-primary" />
            <InfoStat label="Gross Profit" value={formatSignedUSD(Math.abs(Number(s.total_profit_usdt ?? 0)), 2)} sub={`Gross Loss: -${formatSignedUSD(Math.abs(Number(s.total_loss_usdt ?? 0)), 2, false)}`} valueClass="text-[hsl(var(--up))]" />
            <InfoStat
              label="Net P&L"
              value={formatSignedUSD(s.net_pnl_usdt ?? 0, 4)}
              valueClass={Number(s.net_pnl_usdt ?? 0) >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--danger))]"}
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <InfoStat
              label="Best-Performing Strategy"
              value={s.best_strategy ? s.best_strategy.name : "N/A"}
              sub={s.best_strategy ? formatSignedUSD(s.best_strategy.pnl_usdt, 4) : "No closed trades in range"}
              valueClass="text-sm text-[hsl(var(--up))]"
            />
            <InfoStat
              label="Worst-Performing Strategy"
              value={s.worst_strategy ? s.worst_strategy.name : "N/A"}
              sub={s.worst_strategy ? formatSignedUSD(s.worst_strategy.pnl_usdt, 4) : "No closed trades in range"}
              valueClass="text-sm text-[hsl(var(--danger))]"
            />
          </div>

          <div className="overflow-x-auto">
            {!trades.length ? (
              <div className="text-xs text-muted-foreground py-4 text-center border border-dashed border-border rounded-lg">
                No closed trades recorded in the selected {period} window.
              </div>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Date</TableHead>
                    <TableHead>Symbol</TableHead>
                    <TableHead>Mode</TableHead>
                    <TableHead>Strategy</TableHead>
                    <TableHead className="text-right">PnL (USDT)</TableHead>
                    <TableHead className="text-right">Fees</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {trades.slice(0, 25).map((t, idx) => (
                    <TableRow key={`${t.symbol}-${idx}`} className="text-xs">
                      <TableCell className="font-mono whitespace-nowrap">
                        {t.closed_at ? new Date(t.closed_at).toLocaleDateString() : "—"}
                      </TableCell>
                      <TableCell className="font-mono font-medium">{t.symbol}</TableCell>
                      <TableCell><Badge variant="outline" className="text-[10px]">{t.mode}</Badge></TableCell>
                      <TableCell className="text-muted-foreground">{t.strategy}</TableCell>
                      <TableCell className={`text-right font-mono tabular-nums ${t.pnl_usdt >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--danger))]"}`}>
                        {formatSignedUSD(t.pnl_usdt, 4)}
                      </TableCell>
                      <TableCell className="text-right font-mono text-muted-foreground">
                        ${Number(t.fees_usdt).toFixed(4)}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </div>
        </>
      )}
    </SectionCard>
  );
}
