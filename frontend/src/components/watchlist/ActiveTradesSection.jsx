import React, { useState } from "react";
import { toast } from "sonner";
import {
  AlertTriangle,
  Bot,
  Eye,
  Lock,
  Shield,
  SlidersHorizontal,
  User,
  XCircle,
} from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { formatQuotePrice, symbolToPair } from "@/lib/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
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
  formatSignedMoney,
  formatSignedPct,
  pnlColorClass,
} from "./formatters";

export default function ActiveTradesSection({
  items = [],
  loading = false,
  error = null,
  originTab,
  onOriginTabChange,
  mode,
  currency,
  dataStale,
  onRefresh,
}) {
  const [detailPos, setDetailPos] = useState(null);
  const [riskPos, setRiskPos] = useState(null);
  const [slInput, setSlInput] = useState("");
  const [tpInput, setTpInput] = useState("");
  const [savingRisk, setSavingRisk] = useState(false);

  const [closePos, setClosePos] = useState(null);
  const [closeConfirmed, setCloseConfirmed] = useState(false);
  const [closeIdemKey, setCloseIdemKey] = useState("");
  const [closing, setClosing] = useState(false);

  const openRiskModal = (pos) => {
    setRiskPos(pos);
    setSlInput(pos.stop_loss != null ? String(pos.stop_loss) : "");
    setTpInput(pos.take_profit != null ? String(pos.take_profit) : "");
  };

  const openCloseModal = (pos) => {
    setClosePos(pos);
    setCloseConfirmed(mode !== "LIVE");
    setCloseIdemKey(`${pos.id}_${Date.now()}`);
  };

  const saveRisk = async () => {
    if (!riskPos) return;
    const payload = { mode };
    if (slInput.trim() !== "") payload.stop_loss = Number(slInput);
    if (tpInput.trim() !== "") payload.take_profit = Number(tpInput);
    if (payload.stop_loss == null && payload.take_profit == null) {
      toast.error("Enter a Stop-Loss and/or Take-Profit price.");
      return;
    }
    setSavingRisk(true);
    try {
      await api.patch(`/trading-dashboard/active-trades/${encodeURIComponent(riskPos.id)}/risk`, payload);
      toast.success(`Risk settings updated for ${symbolToPair(riskPos.symbol)}`);
      setRiskPos(null);
      onRefresh?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to update risk settings"));
    } finally {
      setSavingRisk(false);
    }
  };

  const submitClose = async () => {
    if (!closePos || closing) return;
    if (mode === "LIVE" && !closeConfirmed) {
      toast.error("Please confirm closing this LIVE position.");
      return;
    }
    setClosing(true);
    try {
      await api.post(`/trading-dashboard/active-trades/${encodeURIComponent(closePos.id)}/close`, {
        mode,
        record_source: closePos.record_source,
        user_confirmed: mode === "LIVE" ? closeConfirmed : true,
        idempotency_key: closeIdemKey,
      });
      toast.success(`Closed ${symbolToPair(closePos.symbol)} (${mode})`);
      setClosePos(null);
      onRefresh?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to close position"));
    } finally {
      setClosing(false);
    }
  };

  return (
    <section className="rounded-xl border border-border bg-card overflow-hidden" data-testid="active-trades-section">
      <div className="px-4 py-3.5 border-b border-border flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="font-display font-semibold text-base flex items-center gap-2">
            Active Trades
            <Badge variant="outline" className="text-[10px] font-mono">{items.length}</Badge>
            <Badge
              variant="outline"
              className={`text-[10px] uppercase ${
                mode === "LIVE"
                  ? "border-rose-500/40 text-rose-400"
                  : mode === "TESTNET"
                  ? "border-amber-500/40 text-amber-300"
                  : "border-cyan-500/40 text-cyan-300"
              }`}
            >
              {mode}
            </Badge>
          </h2>
          <p className="text-xs text-muted-foreground mt-0.5">
            Open positions sourced from verified backend records. Unrealized P&amp;L is mark-to-market.
          </p>
        </div>

        <Tabs value={originTab} onValueChange={onOriginTabChange}>
          <TabsList className="h-8">
            <TabsTrigger value="ALL" className="text-xs px-3 h-7" data-testid="active-tab-all">All Trades</TabsTrigger>
            <TabsTrigger value="AI" className="text-xs px-3 h-7" data-testid="active-tab-ai">AI Auto Trades</TabsTrigger>
            <TabsTrigger value="MANUAL" className="text-xs px-3 h-7" data-testid="active-tab-manual">Manual Trades</TabsTrigger>
          </TabsList>
        </Tabs>
      </div>

      {dataStale && (
        <div className="px-4 py-2 bg-amber-500/10 border-b border-amber-500/20 text-xs text-amber-300 flex items-center gap-2">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
          Some live market tickers are temporarily unavailable — stale positions fall back to entry price and are marked accordingly.
        </div>
      )}

      {error ? (
        <div className="p-6 text-sm text-rose-400 flex items-center justify-between gap-3">
          <span>{error}</span>
          <Button variant="outline" size="sm" onClick={onRefresh}>Retry</Button>
        </div>
      ) : loading ? (
        <div className="p-6 text-sm text-muted-foreground">Loading active positions…</div>
      ) : items.length === 0 ? (
        <div className="p-8 text-center">
          <div className="text-sm font-medium">No open {originTab === "ALL" ? "" : originTab === "AI" ? "AI Auto " : "Manual "}positions in {mode} mode</div>
          <p className="text-xs text-muted-foreground mt-1">
            {mode === "LIVE"
              ? "Live positions appear here only after verified exchange order execution."
              : "Start AI Auto Trader or place a manual Spot order to see active positions here."}
          </p>
        </div>
      ) : (
        <>
          {/* Desktop Table */}
          <div className="hidden lg:block overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-border/70 text-[11px] uppercase tracking-wider text-muted-foreground bg-muted/20">
                  <th className="py-2.5 px-3 text-left font-medium">Symbol / Market</th>
                  <th className="py-2.5 px-3 text-left font-medium">Origin / Strategy</th>
                  <th className="py-2.5 px-3 text-left font-medium">Side</th>
                  <th className="py-2.5 px-3 text-right font-medium">Entry</th>
                  <th className="py-2.5 px-3 text-right font-medium">Current</th>
                  <th className="py-2.5 px-3 text-right font-medium">Qty / Capital</th>
                  <th className="py-2.5 px-3 text-right font-medium">Unrealized P&amp;L</th>
                  <th className="py-2.5 px-3 text-right font-medium">SL / TP</th>
                  <th className="py-2.5 px-3 text-left font-medium">Exchange / Opened</th>
                  <th className="py-2.5 px-3 text-right font-medium">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                {items.map((pos) => (
                  <tr key={pos.id} className="hover:bg-muted/25 transition-colors" data-testid={`active-trade-${pos.symbol}`}>
                    <td className="py-3 px-3">
                      <div className="font-semibold text-foreground">{symbolToPair(pos.symbol)}</div>
                      <div className="flex items-center gap-1 mt-0.5">
                        <Badge variant="outline" className="text-[9px] px-1 py-0 uppercase">{pos.market}</Badge>
                        <Badge variant="outline" className="text-[9px] px-1 py-0">{pos.status}</Badge>
                      </div>
                    </td>
                    <td className="py-3 px-3">
                      <div className="flex items-center gap-1.5">
                        {pos.trade_origin === "AI" ? (
                          <Badge className="bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 text-[10px] px-1.5 py-0 gap-1">
                            <Bot className="h-3 w-3" /> AI
                          </Badge>
                        ) : (
                          <Badge className="bg-slate-500/15 text-slate-300 border border-slate-500/30 text-[10px] px-1.5 py-0 gap-1">
                            <User className="h-3 w-3" /> Manual
                          </Badge>
                        )}
                        <span className="font-medium truncate max-w-[140px]">{pos.bot_name || "Manual Spot"}</span>
                      </div>
                      <div className="text-[11px] text-muted-foreground mt-0.5 truncate max-w-[180px]">{pos.strategy}</div>
                    </td>
                    <td className="py-3 px-3">
                      <Badge
                        variant="outline"
                        className={`text-[10px] font-mono ${
                          pos.direction === "SHORT"
                            ? "border-rose-500/40 text-rose-400"
                            : "border-emerald-500/40 text-emerald-400"
                        }`}
                      >
                        {pos.direction}
                      </Badge>
                    </td>
                    <td className="py-3 px-3 text-right font-mono tabular-nums">
                      {formatQuotePrice(pos.entry_price, pos.symbol)}
                    </td>
                    <td className="py-3 px-3 text-right font-mono tabular-nums">
                      <div>{formatQuotePrice(pos.current_price, pos.symbol)}</div>
                      {pos.price_stale && <div className="text-[10px] text-amber-400">STALE</div>}
                    </td>
                    <td className="py-3 px-3 text-right font-mono tabular-nums">
                      <div>{formatQty(pos.quantity)}</div>
                      <div className="text-[11px] text-muted-foreground">{formatMoney(pos.allocated_capital, currency)}</div>
                    </td>
                    <td className={`py-3 px-3 text-right font-mono tabular-nums font-medium ${pnlColorClass(pos.unrealized_pnl)}`}>
                      <div>{formatSignedMoney(pos.unrealized_pnl, currency)}</div>
                      <div className="text-[11px]">{formatSignedPct(pos.unrealized_pnl_pct)}</div>
                    </td>
                    <td className="py-3 px-3 text-right font-mono tabular-nums text-[11px]">
                      <div className="text-rose-400">SL: {pos.stop_loss ? formatQuotePrice(pos.stop_loss, pos.symbol) : "—"}</div>
                      <div className="text-emerald-400">TP: {pos.take_profit ? formatQuotePrice(pos.take_profit, pos.symbol) : "—"}</div>
                    </td>
                    <td className="py-3 px-3">
                      <div className="text-foreground">{pos.exchange_label}</div>
                      <div className="text-[11px] text-muted-foreground">{pos.account} · {formatShortTime(pos.opened_at)}</div>
                    </td>
                    <td className="py-3 px-3 text-right">
                      <div className="flex items-center justify-end gap-1">
                        <Button variant="ghost" size="icon" className="h-7 w-7" title="View Details" onClick={() => setDetailPos(pos)}>
                          <Eye className="h-3.5 w-3.5" />
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon"
                          className="h-7 w-7"
                          disabled={!pos.can_edit_risk}
                          title={pos.can_edit_risk ? "Edit SL / TP Risk Settings" : pos.edit_risk_disabled_reason}
                          onClick={() => openRiskModal(pos)}
                          data-testid={`edit-risk-${pos.symbol}`}
                        >
                          {pos.can_edit_risk ? <SlidersHorizontal className="h-3.5 w-3.5 text-cyan-400" /> : <Lock className="h-3.5 w-3.5 text-muted-foreground/50" />}
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          className="h-7 text-[11px] px-2 border-rose-500/40 text-rose-400 hover:bg-rose-500/10"
                          disabled={!pos.can_close}
                          title={pos.can_close ? `Close ${symbolToPair(pos.symbol)}` : pos.close_disabled_reason}
                          onClick={() => openCloseModal(pos)}
                          data-testid={`close-pos-${pos.symbol}`}
                        >
                          Close
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Mobile Card Layout */}
          <div className="lg:hidden divide-y divide-border/60">
            {items.map((pos) => (
              <div key={pos.id} className="p-4 space-y-2.5">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="font-semibold flex items-center gap-1.5">
                      <span>{symbolToPair(pos.symbol)}</span>
                      <Badge variant="outline" className="text-[9px] px-1 py-0">{pos.direction}</Badge>
                      <Badge variant="outline" className="text-[9px] px-1 py-0">{pos.trade_origin}</Badge>
                    </div>
                    <div className="text-[11px] text-muted-foreground mt-0.5">
                      {pos.bot_name || "Manual Spot"} · {pos.exchange_label}
                    </div>
                  </div>
                  <div className={`text-right font-mono tabular-nums text-xs font-semibold ${pnlColorClass(pos.unrealized_pnl)}`}>
                    <div>{formatSignedMoney(pos.unrealized_pnl, currency)}</div>
                    <div>{formatSignedPct(pos.unrealized_pnl_pct)}</div>
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-2 text-[11px] font-mono">
                  <div className="rounded-md bg-muted/30 p-2">
                    <div className="text-muted-foreground font-sans">Entry / Live</div>
                    <div>{formatQuotePrice(pos.entry_price, pos.symbol)} → {formatQuotePrice(pos.current_price, pos.symbol)}</div>
                  </div>
                  <div className="rounded-md bg-muted/30 p-2">
                    <div className="text-muted-foreground font-sans">Qty / Capital</div>
                    <div>{formatQty(pos.quantity)} · {formatMoney(pos.allocated_capital, currency)}</div>
                  </div>
                </div>
                <div className="flex items-center justify-between text-[11px] font-mono">
                  <span className="text-rose-400">SL: {pos.stop_loss ? formatQuotePrice(pos.stop_loss, pos.symbol) : "—"}</span>
                  <span className="text-emerald-400">TP: {pos.take_profit ? formatQuotePrice(pos.take_profit, pos.symbol) : "—"}</span>
                </div>
                {!pos.can_edit_risk && (
                  <p className="text-[10px] text-muted-foreground">{pos.edit_risk_disabled_reason}</p>
                )}
                <div className="flex gap-2 pt-1">
                  <Button variant="outline" size="sm" className="h-7 text-xs flex-1" onClick={() => setDetailPos(pos)}>Details</Button>
                  <Button variant="outline" size="sm" className="h-7 text-xs flex-1" disabled={!pos.can_edit_risk} onClick={() => openRiskModal(pos)}>Edit Risk</Button>
                  <Button variant="outline" size="sm" className="h-7 text-xs flex-1 border-rose-500/40 text-rose-400" disabled={!pos.can_close} onClick={() => openCloseModal(pos)}>Close</Button>
                </div>
              </div>
            ))}
          </div>
        </>
      )}

      {/* Details Dialog */}
      <Dialog open={Boolean(detailPos)} onOpenChange={(o) => !o && setDetailPos(null)}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              {detailPos && symbolToPair(detailPos.symbol)}
              {detailPos && <Badge variant="outline" className="text-[10px]">{detailPos.trade_origin} · {detailPos.mode}</Badge>}
            </DialogTitle>
            <DialogDescription>Verified position record &amp; execution provenance.</DialogDescription>
          </DialogHeader>
          {detailPos && (
            <div className="space-y-3 text-xs">
              <div className="grid grid-cols-2 gap-2.5">
                <InfoTile label="Account" value={detailPos.account} />
                <InfoTile label="Exchange" value={detailPos.exchange_label} />
                <InfoTile label="Bot / Strategy" value={`${detailPos.bot_name || "Manual"} (${detailPos.strategy})`} />
                <InfoTile label="Opened At" value={formatShortTime(detailPos.opened_at)} />
                <InfoTile label="Entry Price" value={formatQuotePrice(detailPos.entry_price, detailPos.symbol)} mono />
                <InfoTile label="Current Price" value={`${formatQuotePrice(detailPos.current_price, detailPos.symbol)}${detailPos.price_stale ? " (STALE)" : ""}`} mono />
                <InfoTile label="Allocated Capital" value={formatMoney(detailPos.allocated_capital, currency)} mono />
                <InfoTile label="Unrealized P&L" value={`${formatSignedMoney(detailPos.unrealized_pnl, currency)} (${formatSignedPct(detailPos.unrealized_pnl_pct)})`} mono className={pnlColorClass(detailPos.unrealized_pnl)} />
                <InfoTile label="Entry Order ID" value={detailPos.entry_order_id || "—"} mono />
                <InfoTile label="Exchange Order ID" value={detailPos.exchange_order_id || "N/A (Paper)"} mono />
              </div>
              {detailPos.entry_score != null && (
                <div className="rounded-lg border border-border bg-muted/20 p-3">
                  <div className="font-medium text-cyan-300">AI Entry Score: {detailPos.entry_score}/100 · Regime: {detailPos.entry_regime || "—"}</div>
                  {detailPos.entry_reason && <p className="text-muted-foreground mt-1">{detailPos.entry_reason}</p>}
                </div>
              )}
              {!detailPos.can_edit_risk && (
                <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-amber-300 flex gap-2">
                  <Shield className="h-4 w-4 shrink-0 mt-0.5" />
                  <span>{detailPos.edit_risk_disabled_reason}</span>
                </div>
              )}
            </div>
          )}
        </DialogContent>
      </Dialog>

      {/* Edit Risk Settings Dialog */}
      <Dialog open={Boolean(riskPos)} onOpenChange={(o) => !o && setRiskPos(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Edit Risk Settings — {riskPos && symbolToPair(riskPos.symbol)}</DialogTitle>
            <DialogDescription>
              Updates backend Stop-Loss &amp; Take-Profit triggers monitored by the AI engine.
            </DialogDescription>
          </DialogHeader>
          {riskPos && (
            <div className="space-y-4 text-xs">
              <div className="rounded-lg bg-muted/30 p-3 font-mono flex justify-between">
                <span>Entry: {formatQuotePrice(riskPos.entry_price, riskPos.symbol)}</span>
                <span>Current: {formatQuotePrice(riskPos.current_price, riskPos.symbol)}</span>
              </div>
              <div>
                <Label>Stop-Loss Price ({riskPos.quote_currency})</Label>
                <Input type="number" step="any" value={slInput} onChange={(e) => setSlInput(e.target.value)} className="mt-1 font-mono" data-testid="risk-sl-input" />
              </div>
              <div>
                <Label>Take-Profit Price ({riskPos.quote_currency})</Label>
                <Input type="number" step="any" value={tpInput} onChange={(e) => setTpInput(e.target.value)} className="mt-1 font-mono" data-testid="risk-tp-input" />
              </div>
            </div>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setRiskPos(null)}>Cancel</Button>
            <Button onClick={saveRisk} disabled={savingRisk} data-testid="risk-save-btn">
              {savingRisk ? "Saving…" : "Save Risk Rules"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Close Position Confirmation Dialog */}
      <Dialog open={Boolean(closePos)} onOpenChange={(o) => !o && setClosePos(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-rose-400">
              <XCircle className="h-5 w-5" />
              Close Position — {closePos && symbolToPair(closePos.symbol)}
            </DialogTitle>
            <DialogDescription>
              Places a MARKET SELL exit in <strong>{mode}</strong> mode with duplicate-click idempotency protection.
            </DialogDescription>
          </DialogHeader>
          {closePos && (
            <div className="space-y-3 text-xs">
              <div className="rounded-lg border border-border bg-muted/20 p-3 space-y-1 font-mono">
                <div className="flex justify-between"><span>Quantity:</span><span>{formatQty(closePos.quantity)}</span></div>
                <div className="flex justify-between"><span>Est. Value:</span><span>{formatMoney(closePos.current_value, currency)}</span></div>
                <div className="flex justify-between"><span>Est. Unrealized P&amp;L:</span><span className={pnlColorClass(closePos.unrealized_pnl)}>{formatSignedMoney(closePos.unrealized_pnl, currency)}</span></div>
              </div>
              {mode === "LIVE" && (
                <label className="flex items-start gap-2 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={closeConfirmed}
                    onChange={(e) => setCloseConfirmed(e.target.checked)}
                    className="mt-0.5"
                    data-testid="live-close-confirm-checkbox"
                  />
                  <span className="text-rose-200">
                    I confirm closing this real-money <strong>LIVE</strong> exchange position at current market price.
                  </span>
                </label>
              )}
            </div>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setClosePos(null)}>Cancel</Button>
            <Button
              variant="destructive"
              onClick={submitClose}
              disabled={closing || (mode === "LIVE" && !closeConfirmed)}
              data-testid="confirm-close-pos-btn"
            >
              {closing ? "Closing…" : mode === "LIVE" ? "Confirm Live Close" : "Close Position"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </section>
  );
}

function InfoTile({ label, value, mono = false, className = "" }) {
  return (
    <div className="rounded-lg border border-border/60 bg-muted/20 px-3 py-2">
      <div className="text-[10px] uppercase tracking-wider text-muted-foreground">{label}</div>
      <div className={`text-xs mt-0.5 break-all ${mono ? "font-mono tabular-nums" : ""} ${className}`}>{value}</div>
    </div>
  );
}
