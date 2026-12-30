import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import {
  Activity,
  AlertTriangle,
  ArrowDownUp,
  BarChart2,
  CandlestickChart,
  ChartArea,
  ChartCandlestick,
  Lock,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import {
  clsxColor,
  formatFeedLabel,
  formatINR,
  formatPercent,
  formatQuotePrice,
  formatUSD,
  isNationalSymbol,
  shortDate,
  symbolToPair,
} from "@/lib/format";
import { useLiveMarket } from "@/hooks/useLiveMarket";
import { PriceChart } from "@/components/Charts";
import { CoinSelector } from "@/components/CoinSelector";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

const TIMEFRAMES = [
  { label: "1m", value: "1m" },
  { label: "5m", value: "5m" },
  { label: "15m", value: "15m" },
  { label: "1h", value: "1h" },
  { label: "4h", value: "4h" },
  { label: "1d", value: "1d" },
];

const CHART_MODES = [
  { id: "candles", label: "Candles", icon: ChartCandlestick },
  { id: "area", label: "Area", icon: ChartArea },
  { id: "bars", label: "Bars", icon: BarChart2 },
  { id: "change_bars", label: "Δ %", icon: Activity },
];

function splitSymbol(sym) {
  const s = String(sym || "BTCUSDT").toUpperCase();
  if (s.endsWith("INR") && s.length > 3) return [s.slice(0, -3), "INR"];
  if (s.endsWith("USDT") && s.length > 4) return [s.slice(0, -4), "USDT"];
  return [s, "USDT"];
}

export default function SpotTradingPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const initialSym = (searchParams.get("symbol") || "BTCUSDT").toUpperCase();

  const [symbol, setSymbol] = useState(initialSym);
  const [mode, setMode] = useState("PAPER"); // PAPER | TESTNET | LIVE
  const [tf, setTf] = useState("15m");
  const [chartType, setChartType] = useState("candles");

  const [dash, setDash] = useState(null);
  const [dashLoading, setDashLoading] = useState(true);
  const [chartData, setChartData] = useState(null);
  const [chartLoading, setChartLoading] = useState(true);
  const [book, setBook] = useState({ available: false, bids: [], asks: [] });
  const [marketTrades, setMarketTrades] = useState({ available: false, trades: [] });
  const [bookTab, setBookTab] = useState("book");

  // Manual Order Ticket state
  const initialSide = (searchParams.get("side") || "").toUpperCase();
  const [side, setSide] = useState(initialSide === "SELL" ? "SELL" : "BUY");
  const [orderType, setOrderType] = useState("MARKET"); // MARKET | LIMIT | STOP_LIMIT
  const [amountMode, setAmountMode] = useState("quote"); // quote | base
  const [amountInput, setAmountInput] = useState("100");
  const [limitPriceInput, setLimitPriceInput] = useState("");
  const [stopPriceInput, setStopPriceInput] = useState("");
  const [liveConfirmed, setLiveConfirmed] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [syncing, setSyncing] = useState(false);

  const liveSymbols = useMemo(() => [symbol], [symbol]);
  const live = useLiveMarket({ symbols: liveSymbols, intervalMs: 2500, enabled: Boolean(symbol) });
  const liveTicker = live.bySymbol?.[symbol] || live.tickers?.[0] || null;
  const [baseAsset, quoteAsset] = useMemo(() => splitSymbol(symbol), [symbol]);
  const isInr = quoteAsset === "INR";

  const handleSymbolChange = (nextSym) => {
    const clean = String(nextSym || "BTCUSDT").toUpperCase();
    setSymbol(clean);
    setLimitPriceInput("");
    setStopPriceInput("");
    setSearchParams((prev) => {
      const n = new URLSearchParams(prev);
      n.set("symbol", clean);
      return n;
    }, { replace: true });
  };

  const loadDashboard = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setDashLoading(true);
    try {
      const { data } = await api.get("/spot/dashboard", { params: { symbol, mode } });
      setDash(data);
    } catch (e) {
      if (!silent) toast.error(getErrorMessage(e, "Failed to load spot desk"));
    } finally {
      if (!silent) setDashLoading(false);
    }
  }, [symbol, mode]);

  const loadChart = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setChartLoading(true);
    try {
      const { data } = await api.get("/market/klines", {
        params: { symbol, interval: tf, limit: 240, with_indicators: true, live: true },
      });
      setChartData(data);
    } catch {
      /* retain last chart */
    } finally {
      if (!silent) setChartLoading(false);
    }
  }, [symbol, tf]);

  const loadOrderBook = useCallback(async () => {
    try {
      const [dRes, tRes] = await Promise.allSettled([
        api.get("/market/depth", { params: { symbol, limit: 12 } }),
        api.get("/market/trades", { params: { symbol, limit: 20 } }),
      ]);
      if (dRes.status === "fulfilled") setBook(dRes.value.data || { available: false, bids: [], asks: [] });
      if (tRes.status === "fulfilled") setMarketTrades(tRes.value.data || { available: false, trades: [] });
    } catch {
      /* non-fatal */
    }
  }, [symbol]);

  useEffect(() => { loadDashboard({ silent: false }); }, [loadDashboard]);
  useEffect(() => { loadChart({ silent: false }); }, [loadChart]);
  useEffect(() => {
    loadOrderBook();
    const id = setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      loadOrderBook();
      loadDashboard({ silent: true });
    }, 6000);
    return () => clearInterval(id);
  }, [loadOrderBook, loadDashboard]);

  const currentPrice = Number(liveTicker?.price ?? chartData?.indicators?.price ?? 0);
  const inrRate = Number(dash?.inr_per_usdt || 88);
  const feeRate = Number(dash?.fee_rate || 0.001);

  // Sync default Limit Price on tab switch when blank
  useEffect(() => {
    if ((orderType === "LIMIT" || orderType === "STOP_LIMIT") && !limitPriceInput && currentPrice > 0) {
      setLimitPriceInput(currentPrice >= 1 ? currentPrice.toFixed(2) : currentPrice.toFixed(6));
    }
  }, [orderType, currentPrice, limitPriceInput]);

  // Reset mode-incompatible options cleanly
  useEffect(() => {
    if (mode !== "PAPER" && orderType === "STOP_LIMIT") setOrderType("MARKET");
    setLiveConfirmed(false);
  }, [mode, orderType]);

  const paperSum = dash?.paper_summary || {};
  const holdings = useMemo(() => dash?.holdings || [], [dash?.holdings]);
  const openOrders = useMemo(() => dash?.open_orders || [], [dash?.open_orders]);
  const orderHistory = useMemo(() => dash?.order_history || [], [dash?.order_history]);
  const trades = useMemo(() => dash?.trades || [], [dash?.trades]);

  // Available balances for currently selected symbol + side
  const availableQuoteUsdt = useMemo(() => {
    if (mode === "PAPER") return Number(paperSum.cash_usdt || 0);
    const exBal = (dash?.exchange_balances || []).find((b) => b.asset === quoteAsset);
    if (exBal) return Number(exBal.available || 0);
    return 0;
  }, [mode, paperSum.cash_usdt, dash?.exchange_balances, quoteAsset]);

  const availableBaseQty = useMemo(() => {
    if (mode === "PAPER") {
      const h = holdings.find((item) => item.symbol === symbol);
      return Number(h?.available || 0);
    }
    const exBal = (dash?.exchange_balances || []).find((b) => b.asset === baseAsset);
    return Number(exBal?.available || 0);
  }, [mode, holdings, dash?.exchange_balances, symbol, baseAsset]);

  const activeExecPrice = useMemo(() => {
    if (orderType === "MARKET") return currentPrice;
    const lp = parseFloat(limitPriceInput);
    return lp > 0 ? lp : currentPrice;
  }, [orderType, limitPriceInput, currentPrice]);

  const parsedAmount = parseFloat(amountInput) || 0;
  const estQuoteCost = useMemo(() => {
    if (parsedAmount <= 0) return 0;
    if (amountMode === "quote") return parsedAmount;
    return activeExecPrice > 0 ? parsedAmount * activeExecPrice : 0;
  }, [parsedAmount, amountMode, activeExecPrice]);

  const estBaseQty = useMemo(() => {
    if (parsedAmount <= 0) return 0;
    if (amountMode === "base") return parsedAmount;
    return activeExecPrice > 0 ? parsedAmount / activeExecPrice : 0;
  }, [parsedAmount, amountMode, activeExecPrice]);

  const estFee = estQuoteCost * feeRate;
  const kycOk = Boolean(dash?.live_trading_eligible);
  const liveVenueReady = Boolean(dash?.exchange_status?.binance_spot?.configured && dash?.exchange_status?.binance_spot?.enabled);
  const testnetVenueReady = Boolean(dash?.exchange_status?.binance_testnet?.configured && dash?.exchange_status?.binance_testnet?.enabled);

  const liveBlockedReason = useMemo(() => {
    if (dash?.emergency_stop_active) return "Global Emergency STOP is active. Clear Kill Switch first.";
    if (dash && dash.manual_trading_enabled === false) return "Manual Trading is disabled in Settings -> Trading Mode.";
    if (mode === "LIVE") {
      if (!kycOk) return dash?.kyc_reason || "Complete Crypto Trading Account KYC approval at /trading-account first.";
      if (!liveVenueReady) return "Configure and enable your Binance Spot API keys in Settings -> Exchanges.";
      if (isInr) return "Live Binance Spot executes *USDT pairs. Switch to a *USDT pair or use Paper Spot for *INR practice.";
    }
    if (mode === "TESTNET") {
      if (!testnetVenueReady) return "Configure and enable Binance Testnet API keys in Settings -> Exchanges.";
      if (isInr) return "Binance Testnet executes *USDT pairs. Switch to a *USDT pair or use Paper Spot.";
    }
    return "";
  }, [dash, mode, kycOk, liveVenueReady, testnetVenueReady, isInr]);

  const handlePercentClick = (pct) => {
    const ratio = pct / 100;
    if (side === "BUY") {
      const availQuote = mode === "PAPER" && isInr ? availableQuoteUsdt * inrRate : availableQuoteUsdt;
      const spend = availQuote * ratio * (1 - feeRate);
      if (amountMode === "quote") {
        setAmountInput(spend > 0 ? spend.toFixed(2) : "0");
      } else if (activeExecPrice > 0) {
        setAmountInput(spend > 0 ? (spend / activeExecPrice).toFixed(6) : "0");
      }
    } else {
      const qty = availableBaseQty * ratio;
      if (amountMode === "base") {
        setAmountInput(qty > 0 ? qty.toFixed(6) : "0");
      } else if (activeExecPrice > 0) {
        setAmountInput(qty > 0 ? (qty * activeExecPrice).toFixed(2) : "0");
      }
    }
  };

  const handleSubmitOrder = async (e) => {
    e?.preventDefault?.();
    if (submitting || liveBlockedReason) return;
    if (parsedAmount <= 0) {
      toast.error("Enter a valid order amount");
      return;
    }
    if (mode === "LIVE" && !liveConfirmed) {
      toast.error("Check the explicit real-money Live Order confirmation box first");
      return;
    }
    const payload = {
      symbol,
      side,
      order_type: orderType,
      mode,
      user_confirmed: mode === "LIVE" ? liveConfirmed : true,
    };
    if (amountMode === "quote") payload.quote_amount = parsedAmount;
    else payload.quantity = parsedAmount;

    if (orderType === "LIMIT" || orderType === "STOP_LIMIT") {
      const lp = parseFloat(limitPriceInput);
      if (!lp || lp <= 0) return toast.error("Enter a valid Limit Price");
      payload.limit_price = lp;
    }
    if (orderType === "STOP_LIMIT") {
      const sp = parseFloat(stopPriceInput);
      if (!sp || sp <= 0) return toast.error("Enter a valid Stop Price");
      payload.stop_price = sp;
    }

    setSubmitting(true);
    try {
      const { data } = await api.post("/spot/order", payload);
      const ord = data?.order || {};
      const msgStatus = ord.status === "OPEN" ? "OPEN (Limit Book)" : ord.status || "SUBMITTED";
      toast.success(`[${mode}] ${ord.side} ${symbolToPair(symbol)} ${msgStatus} · ${Number(ord.quantity || 0).toFixed(6)} ${baseAsset} @ ${formatQuotePrice(ord.average_fill_price, symbol)}`);
      setLiveConfirmed(false);
      await loadDashboard({ silent: true });
    } catch (err) {
      toast.error(getErrorMessage(err, "Spot order failed"));
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancelOrder = async (orderId) => {
    try {
      await api.post(`/spot/orders/${orderId}/cancel`);
      toast.success("Order cancelled");
      await loadDashboard({ silent: true });
    } catch (err) {
      toast.error(getErrorMessage(err, "Cancel failed"));
    }
  };

  const handleSyncOrders = async () => {
    setSyncing(true);
    try {
      const { data } = await api.post("/spot/orders/sync", { mode });
      toast.info(`Synced ${data.checked || 0} open order(s) (${data.filled || 0} filled)`);
      await loadDashboard({ silent: true });
    } catch (err) {
      toast.error(getErrorMessage(err, "Sync failed"));
    } finally {
      setSyncing(false);
    }
  };

  const quickSellHolding = (holding) => {
    handleSymbolChange(holding.symbol);
    setSide("SELL");
    setOrderType("MARKET");
    setAmountMode("base");
    setAmountInput(String(holding.available));
  };

  const overlays = useMemo(() => {
    const s = chartData?.indicator_series;
    return s ? { sma_20: s.sma_20 || [], sma_50: s.sma_50 || [] } : {};
  }, [chartData]);
  const ind = chartData?.indicators;

  const maxAskQty = useMemo(() => Math.max(0.0001, ...(book.asks || []).map((a) => Number(a[1] || 0))), [book.asks]);
  const maxBidQty = useMemo(() => Math.max(0.0001, ...(book.bids || []).map((b) => Number(b[1] || 0))), [book.bids]);

  return (
    <div className="px-4 md:px-6 lg:px-8 py-5 pb-24 space-y-5 w-full max-w-full overflow-x-hidden" data-testid="spot-trading-page">
      {/* Header & Environment Switcher */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display font-semibold text-2xl md:text-3xl tracking-tight flex items-center gap-2.5">
            <CandlestickChart className="h-6 w-6 text-primary" />
            Manual Spot Trading Desk
          </h1>
          <p className="text-xs text-muted-foreground mt-0.5">
            Place manual Market, Limit, and Stop-Limit Spot orders with live order book depth across National (INR) &amp; Global (USDT) pairs.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-border bg-card p-1 text-xs">
            {[
              { id: "PAPER", label: "Paper Spot (Sim)" },
              { id: "TESTNET", label: "Testnet" },
              { id: "LIVE", label: "Live Exchange" },
            ].map((m) => (
              <button
                key={m.id}
                type="button"
                onClick={() => setMode(m.id)}
                data-testid={`spot-mode-${m.id.toLowerCase()}-btn`}
                className={`px-3 py-1.5 rounded-md font-medium transition-colors flex items-center gap-1.5 ${
                  mode === m.id
                    ? m.id === "LIVE"
                      ? "bg-[hsl(var(--warning))] text-black font-semibold"
                      : "bg-primary text-primary-foreground font-semibold"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {m.id === "LIVE" && !kycOk ? <Lock className="h-3 w-3" /> : null}
                {m.label}
              </button>
            ))}
          </div>

          <Button variant="outline" size="sm" onClick={handleSyncOrders} disabled={syncing} className="h-8 text-xs">
            <RefreshCw className={`h-3.5 w-3.5 mr-1.5 ${syncing ? "animate-spin" : ""}`} /> Sync Orders
          </Button>
        </div>
      </div>

      {/* Mode / Security Banner */}
      <div
        className={`rounded-xl border px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs ${
          mode === "LIVE"
            ? "border-[hsl(var(--warning))]/50 bg-[hsl(var(--warning))]/10"
            : "border-primary/35 bg-primary/8"
        }`}
      >
        <div className="flex items-center gap-2">
          <ShieldCheck className={`h-4 w-4 shrink-0 ${mode === "LIVE" ? "text-[hsl(var(--warning))]" : "text-primary"}`} />
          {mode === "PAPER" ? (
            <span>
              <strong className="text-foreground">SIMULATED PAPER SPOT:</strong> Instant Market fills + GTC Limit/Stop-Limit matching on live price feeds using isolated Paper Cash ({formatUSD(paperSum.cash_usdt || 0)}). Zero real funds touched.
            </span>
          ) : mode === "TESTNET" ? (
            <span>
              <strong className="text-foreground">EXCHANGE TESTNET SANDBOX:</strong> Routes real signed Market/Limit orders to connected Binance Testnet keys ({testnetVenueReady ? "Keys Active" : "Keys Not Ready"}).
            </span>
          ) : (
            <span>
              <strong className="text-foreground">LIVE EXCHANGE SPOT:</strong> Real-money execution via KYC-verified account &amp; Binance Spot API ({kycOk ? "KYC Approved" : "KYC Pending"} · {liveVenueReady ? "Keys Active" : "Keys Not Ready"}).
            </span>
          )}
        </div>
        <div className="flex items-center gap-2">
          {!kycOk && mode === "LIVE" ? (
            <Link to="/trading-account">
              <Button size="sm" variant="outline" className="h-7 text-[11px] border-[hsl(var(--warning))]/50 text-[hsl(var(--warning))]">
                Complete KYC →
              </Button>
            </Link>
          ) : null}
          {mode !== "PAPER" && ((mode === "LIVE" && !liveVenueReady) || (mode === "TESTNET" && !testnetVenueReady)) ? (
            <Link to="/settings?tab=exchanges">
              <Button size="sm" variant="outline" className="h-7 text-[11px]">
                Configure Exchange Keys →
              </Button>
            </Link>
          ) : null}
        </div>
      </div>

      {/* Live Pair Ticker Strip */}
      <div className="rounded-xl border border-border bg-card p-3.5 flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <CoinSelector value={symbol} onChange={handleSymbolChange} testId="spot-pair-selector" className="w-56" />
          <div>
            <div className="text-[11px] text-muted-foreground flex items-center gap-1.5">
              <span>Last Price</span>
              {liveTicker ? <span className="h-1.5 w-1.5 rounded-full bg-[hsl(var(--up))] animate-pulse" /> : null}
            </div>
            <div
              className={`font-mono text-xl font-bold tabular-nums ${
                liveTicker?.tickDir === "up" ? "text-[hsl(var(--up))]" : liveTicker?.tickDir === "down" ? "text-[hsl(var(--down))]" : ""
              }`}
              data-testid="spot-last-price"
            >
              {currentPrice > 0 ? formatQuotePrice(currentPrice, symbol) : "—"}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-5 text-xs font-mono">
          <div>
            <div className="text-[10px] text-muted-foreground uppercase">24h Change</div>
            <div className={clsxColor(liveTicker?.price_change_percent)}>
              {formatPercent(liveTicker?.price_change_percent)}
            </div>
          </div>
          <div>
            <div className="text-[10px] text-muted-foreground uppercase">24h High</div>
            <div>{liveTicker?.high_24h ? formatQuotePrice(liveTicker.high_24h, symbol) : "—"}</div>
          </div>
          <div>
            <div className="text-[10px] text-muted-foreground uppercase">24h Low</div>
            <div>{liveTicker?.low_24h ? formatQuotePrice(liveTicker.low_24h, symbol) : "—"}</div>
          </div>
          <div>
            <div className="text-[10px] text-muted-foreground uppercase">Feed</div>
            <div className="text-muted-foreground font-sans">{formatFeedLabel(chartData?.source || live.source)}</div>
          </div>
        </div>
      </div>

      {/* Main 3-Column Trading Workspace */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
        {/* Left/Center: Chart & Portfolio Tabs (xl:col-span-6) */}
        <div className="xl:col-span-6 space-y-4">
          <div className="rounded-xl border border-border bg-card p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <div className="flex items-center gap-1 rounded-lg border border-border bg-background/60 p-0.5">
                {CHART_MODES.map((m) => {
                  const Icon = m.icon;
                  return (
                    <button
                      key={m.id}
                      type="button"
                      onClick={() => setChartType(m.id)}
                      className={`flex items-center gap-1 px-2 py-1 rounded text-xs ${
                        chartType === m.id ? "bg-primary text-primary-foreground font-medium" : "text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      <Icon className="h-3.5 w-3.5" />
                      {m.label}
                    </button>
                  );
                })}
              </div>
              <Select value={tf} onValueChange={setTf}>
                <SelectTrigger className="w-24 h-8 text-xs"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {TIMEFRAMES.map((t) => (
                    <SelectItem key={t.value} value={t.value}>{t.label}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            {chartLoading && !chartData ? (
              <Skeleton className="w-full h-[380px]" />
            ) : chartData?.candles?.length ? (
              <PriceChart
                candles={chartData.candles}
                overlays={overlays}
                height={380}
                chartType={chartType}
                baselinePrice={liveTicker?.open_price}
                livePrice={liveTicker?.price}
                fitTrigger={`${symbol}:${tf}`}
              />
            ) : (
              <div className="h-[380px] flex items-center justify-center text-xs text-muted-foreground">
                Chart data unavailable for {symbol}.
              </div>
            )}

            {ind ? (
              <div className="mt-3 pt-2.5 border-t border-border/60 grid grid-cols-4 gap-2 text-[11px] font-mono">
                <div><span className="text-muted-foreground">RSI14:</span> <span className="font-semibold">{ind.rsi_14?.toFixed?.(1) ?? "—"}</span></div>
                <div><span className="text-muted-foreground">SMA20:</span> <span>{ind.sma_20 ? formatQuotePrice(ind.sma_20, symbol) : "—"}</span></div>
                <div><span className="text-muted-foreground">SMA50:</span> <span>{ind.sma_50 ? formatQuotePrice(ind.sma_50, symbol) : "—"}</span></div>
                <div><span className="text-muted-foreground">MACD:</span> <span className={ind.macd >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}>{ind.macd?.toFixed?.(3) ?? "—"}</span></div>
              </div>
            ) : null}
          </div>

          {/* Orders / Holdings / History Panel */}
          <div className="rounded-xl border border-border bg-card p-3.5">
            <Tabs defaultValue="open" className="w-full">
              <TabsList className="grid grid-cols-4 w-full h-9 text-xs">
                <TabsTrigger value="open" data-testid="spot-tab-open">Open ({openOrders.length})</TabsTrigger>
                <TabsTrigger value="holdings" data-testid="spot-tab-holdings">Holdings ({holdings.length})</TabsTrigger>
                <TabsTrigger value="orders" data-testid="spot-tab-history">Orders ({orderHistory.length})</TabsTrigger>
                <TabsTrigger value="trades" data-testid="spot-tab-trades">Trades ({trades.length})</TabsTrigger>
              </TabsList>

              <TabsContent value="open" className="mt-3">
                {openOrders.length === 0 ? (
                  <div className="py-6 text-center text-xs text-muted-foreground">No open Limit or Stop-Limit orders in {mode} mode.</div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs">
                      <thead>
                        <tr className="text-left text-muted-foreground border-b border-border">
                          <th className="py-2 pr-2">Pair</th>
                          <th className="py-2 pr-2">Side</th>
                          <th className="py-2 pr-2">Type</th>
                          <th className="py-2 pr-2">Limit</th>
                          <th className="py-2 pr-2">Qty</th>
                          <th className="py-2 pr-2">Status</th>
                          <th className="py-2 text-right">Action</th>
                        </tr>
                      </thead>
                      <tbody>
                        {openOrders.map((o) => (
                          <tr key={o.id} className="border-b border-border/40 font-mono">
                            <td className="py-2 pr-2 font-semibold">{symbolToPair(o.symbol)}</td>
                            <td className={`py-2 pr-2 font-semibold ${o.side === "BUY" ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}`}>{o.side}</td>
                            <td className="py-2 pr-2 text-muted-foreground">{o.order_type}</td>
                            <td className="py-2 pr-2">{formatQuotePrice(o.limit_price, o.symbol)}</td>
                            <td className="py-2 pr-2">{Number(o.quantity || 0).toFixed(6)}</td>
                            <td className="py-2 pr-2"><Badge variant="outline" className="text-[10px]">{o.status}</Badge></td>
                            <td className="py-2 text-right">
                              <Button size="sm" variant="ghost" className="h-6 px-2 text-[11px] text-[hsl(var(--down))]" onClick={() => handleCancelOrder(o.id)}>
                                <XCircle className="h-3 w-3 mr-1" /> Cancel
                              </Button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </TabsContent>

              <TabsContent value="holdings" className="mt-3">
                {dashLoading && !dash ? (
                  <Skeleton className="h-24 w-full" />
                ) : holdings.length === 0 ? (
                  <div className="py-6 text-center text-xs text-muted-foreground">No spot holdings in {mode} mode yet.</div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs">
                      <thead>
                        <tr className="text-left text-muted-foreground border-b border-border">
                          <th className="py-2 pr-2">Asset</th>
                          <th className="py-2 pr-2">Available</th>
                          <th className="py-2 pr-2">Avg Entry</th>
                          <th className="py-2 pr-2">Value</th>
                          <th className="py-2 pr-2">Unrealized P&amp;L</th>
                          <th className="py-2 text-right">Sell</th>
                        </tr>
                      </thead>
                      <tbody>
                        {holdings.map((h) => (
                          <tr key={h.symbol + h.asset} className="border-b border-border/40 font-mono">
                            <td className="py-2 pr-2 font-semibold">{h.asset}</td>
                            <td className="py-2 pr-2">
                              {Number(h.available || 0).toFixed(6)}
                              {h.locked > 0 ? <span className="text-muted-foreground block text-[10px]">Locked: {Number(h.locked).toFixed(6)}</span> : null}
                            </td>
                            <td className="py-2 pr-2">{h.avg_price != null ? formatQuotePrice(h.avg_price, h.symbol) : "—"}</td>
                            <td className="py-2 pr-2">{formatUSD(h.value_usdt)}</td>
                            <td className={`py-2 pr-2 ${h.unrealized_pnl_usdt == null ? "text-muted-foreground" : h.unrealized_pnl_usdt >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}`}>
                              {h.unrealized_pnl_usdt == null ? "Exchange synced" : `${h.unrealized_pnl_usdt >= 0 ? "+" : ""}${formatUSD(h.unrealized_pnl_usdt)}`}
                            </td>
                            <td className="py-2 text-right">
                              {h.asset !== "USDT" && h.available > 0 ? (
                                <Button size="sm" variant="outline" className="h-6 px-2 text-[10px]" onClick={() => quickSellHolding(h)}>
                                  Quick Sell
                                </Button>
                              ) : null}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </TabsContent>

              <TabsContent value="orders" className="mt-3">
                {orderHistory.length === 0 ? (
                  <div className="py-6 text-center text-xs text-muted-foreground">No historical orders in {mode} mode yet.</div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs">
                      <thead>
                        <tr className="text-left text-muted-foreground border-b border-border">
                          <th className="py-2 pr-2">Time</th>
                          <th className="py-2 pr-2">Pair</th>
                          <th className="py-2 pr-2">Side</th>
                          <th className="py-2 pr-2">Price</th>
                          <th className="py-2 pr-2">Qty</th>
                          <th className="py-2 pr-2">Status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {orderHistory.map((o) => (
                          <tr key={o.id} className="border-b border-border/40 font-mono">
                            <td className="py-2 pr-2 text-muted-foreground font-sans">{shortDate(o.created_at)}</td>
                            <td className="py-2 pr-2">{symbolToPair(o.symbol)}</td>
                            <td className={`py-2 pr-2 font-semibold ${o.side === "BUY" ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}`}>{o.side}</td>
                            <td className="py-2 pr-2">{formatQuotePrice(o.average_fill_price, o.symbol)}</td>
                            <td className="py-2 pr-2">{Number(o.filled_quantity || o.quantity || 0).toFixed(6)}</td>
                            <td className="py-2 pr-2">
                              <Badge variant="outline" className="text-[10px]">{o.status}</Badge>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </TabsContent>

              <TabsContent value="trades" className="mt-3">
                {trades.length === 0 ? (
                  <div className="py-6 text-center text-xs text-muted-foreground">No executed trades in {mode} mode yet.</div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs">
                      <thead>
                        <tr className="text-left text-muted-foreground border-b border-border">
                          <th className="py-2 pr-2">Time</th>
                          <th className="py-2 pr-2">Pair</th>
                          <th className="py-2 pr-2">Side</th>
                          <th className="py-2 pr-2">Price</th>
                          <th className="py-2 pr-2">Fee</th>
                          <th className="py-2 text-right">Realized P&amp;L</th>
                        </tr>
                      </thead>
                      <tbody>
                        {trades.map((t, i) => (
                          <tr key={t.id || i} className="border-b border-border/40 font-mono">
                            <td className="py-2 pr-2 text-muted-foreground font-sans">{shortDate(t.created_at)}</td>
                            <td className="py-2 pr-2">{symbolToPair(t.symbol)}</td>
                            <td className={`py-2 pr-2 font-semibold ${t.side === "BUY" ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}`}>{t.side}</td>
                            <td className="py-2 pr-2">{formatQuotePrice(t.price, t.symbol)}</td>
                            <td className="py-2 pr-2 text-muted-foreground">${Number(t.fee || 0).toFixed(4)}</td>
                            <td className={`py-2 text-right ${(t.realized_pnl || 0) > 0 ? "text-[hsl(var(--up))]" : (t.realized_pnl || 0) < 0 ? "text-[hsl(var(--down))]" : "text-muted-foreground"}`}>
                              {t.side === "SELL" ? `${t.realized_pnl >= 0 ? "+" : ""}${formatUSD(t.realized_pnl)}` : "—"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </TabsContent>
            </Tabs>
          </div>
        </div>

        {/* Middle: Live Order Book & Market Trades (xl:col-span-3) */}
        <div className="xl:col-span-3 rounded-xl border border-border bg-card p-3.5 space-y-3" data-testid="spot-order-book">
          <div className="flex items-center justify-between">
            <div className="inline-flex rounded-lg border border-border bg-background p-0.5 text-xs">
              <button
                type="button"
                onClick={() => setBookTab("book")}
                className={`px-2.5 py-1 rounded ${bookTab === "book" ? "bg-primary text-primary-foreground font-medium" : "text-muted-foreground"}`}
              >
                Order Book
              </button>
              <button
                type="button"
                onClick={() => setBookTab("tape")}
                className={`px-2.5 py-1 rounded ${bookTab === "tape" ? "bg-primary text-primary-foreground font-medium" : "text-muted-foreground"}`}
              >
                Market Trades
              </button>
            </div>
            <span className="text-[10px] text-muted-foreground font-mono">Click price → Limit</span>
          </div>

          {bookTab === "book" ? (
            !book.available ? (
              <div className="py-12 text-center text-xs text-muted-foreground">{book.reason || "Order book unavailable right now."}</div>
            ) : (
              <div className="space-y-2 text-[11px] font-mono">
                <div className="flex justify-between text-muted-foreground px-1">
                  <span>Price ({quoteAsset})</span>
                  <span>Amount ({baseAsset})</span>
                </div>
                <div className="space-y-0.5">
                  {(book.asks || []).slice(0, 8).reverse().map(([px, q], idx) => (
                    <button
                      key={`ask-${idx}`}
                      type="button"
                      onClick={() => {
                        setLimitPriceInput(String(px));
                        if (orderType === "MARKET") setOrderType("LIMIT");
                      }}
                      className="relative w-full flex justify-between items-center px-1.5 py-0.5 rounded hover:bg-muted/50 text-left overflow-hidden"
                    >
                      <span
                        className="absolute right-0 top-0 bottom-0 bg-[hsl(var(--down))]/12 pointer-events-none"
                        style={{ width: `${Math.min(100, (Number(q) / maxAskQty) * 100)}%` }}
                      />
                      <span className="relative text-[hsl(var(--down))]">{Number(px).toFixed(px >= 10 ? 2 : 5)}</span>
                      <span className="relative text-muted-foreground">{Number(q).toFixed(4)}</span>
                    </button>
                  ))}
                </div>

                <div className="py-1.5 px-2 rounded bg-muted/40 border border-border/60 text-center font-semibold text-sm">
                  {currentPrice > 0 ? formatQuotePrice(currentPrice, symbol) : "—"}
                </div>

                <div className="space-y-0.5">
                  {(book.bids || []).slice(0, 8).map(([px, q], idx) => (
                    <button
                      key={`bid-${idx}`}
                      type="button"
                      onClick={() => {
                        setLimitPriceInput(String(px));
                        if (orderType === "MARKET") setOrderType("LIMIT");
                      }}
                      className="relative w-full flex justify-between items-center px-1.5 py-0.5 rounded hover:bg-muted/50 text-left overflow-hidden"
                    >
                      <span
                        className="absolute right-0 top-0 bottom-0 bg-[hsl(var(--up))]/12 pointer-events-none"
                        style={{ width: `${Math.min(100, (Number(q) / maxBidQty) * 100)}%` }}
                      />
                      <span className="relative text-[hsl(var(--up))]">{Number(px).toFixed(px >= 10 ? 2 : 5)}</span>
                      <span className="relative text-muted-foreground">{Number(q).toFixed(4)}</span>
                    </button>
                  ))}
                </div>
              </div>
            )
          ) : !marketTrades.available ? (
            <div className="py-12 text-center text-xs text-muted-foreground">{marketTrades.reason || "Recent market trades unavailable."}</div>
          ) : (
            <div className="space-y-1 max-h-[390px] overflow-y-auto text-[11px] font-mono">
              <div className="flex justify-between text-muted-foreground px-1 pb-1 border-b border-border/50">
                <span>Price</span>
                <span>Qty ({baseAsset})</span>
              </div>
              {(marketTrades.trades || []).slice(0, 20).map((t) => (
                <div key={t.id} className="flex justify-between px-1 py-0.5">
                  <span className={t.side === "buy" ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}>
                    {Number(t.price).toFixed(t.price >= 10 ? 2 : 5)}
                  </span>
                  <span className="text-muted-foreground">{Number(t.qty).toFixed(5)}</span>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Right: Manual Spot Order Ticket (xl:col-span-3) */}
        <div className="xl:col-span-3 rounded-xl border border-border bg-card p-4 space-y-4" data-testid="spot-order-ticket">
          <div className="grid grid-cols-2 gap-1.5 bg-background p-1 rounded-lg border border-border">
            <button
              type="button"
              onClick={() => setSide("BUY")}
              data-testid="spot-side-buy-btn"
              className={`py-2 rounded-md text-xs font-semibold transition-colors ${
                side === "BUY" ? "bg-[hsl(var(--up))] text-black" : "text-muted-foreground hover:text-foreground"
              }`}
            >
              BUY {baseAsset}
            </button>
            <button
              type="button"
              onClick={() => setSide("SELL")}
              data-testid="spot-side-sell-btn"
              className={`py-2 rounded-md text-xs font-semibold transition-colors ${
                side === "SELL" ? "bg-[hsl(var(--down))] text-white" : "text-muted-foreground hover:text-foreground"
              }`}
            >
              SELL {baseAsset}
            </button>
          </div>

          <div className="flex gap-1 border-b border-border pb-2 text-xs">
            {[
              { id: "MARKET", label: "Market" },
              { id: "LIMIT", label: "Limit" },
              ...(mode === "PAPER" ? [{ id: "STOP_LIMIT", label: "Stop-Limit" }] : []),
            ].map((ot) => (
              <button
                key={ot.id}
                type="button"
                onClick={() => setOrderType(ot.id)}
                data-testid={`spot-ordertype-${ot.id.toLowerCase()}-btn`}
                className={`px-2.5 py-1 rounded-md font-medium ${
                  orderType === ot.id ? "bg-primary/15 text-primary border border-primary/40" : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {ot.label}
              </button>
            ))}
          </div>

          {/* Available Balance Box */}
          <div className="rounded-lg border border-border/70 bg-background/50 p-2.5 text-xs font-mono space-y-1">
            <div className="flex justify-between">
              <span className="text-muted-foreground">{side === "BUY" ? "Available Quote" : `Available ${baseAsset}`}</span>
              <span className="font-semibold text-foreground">
                {side === "BUY"
                  ? mode === "PAPER" && isInr
                    ? formatINR(availableQuoteUsdt * inrRate)
                    : `${availableQuoteUsdt.toLocaleString("en-US", { maximumFractionDigits: 2 })} ${quoteAsset}`
                  : `${availableBaseQty.toFixed(6)} ${baseAsset}`}
              </span>
            </div>
            {mode === "PAPER" && (
              <div className="flex justify-between text-[10px] text-muted-foreground">
                <span>Paper P&amp;L (R / U)</span>
                <span>
                  {Number(paperSum.realized_pnl || 0) >= 0 ? "+" : ""}{formatUSD(paperSum.realized_pnl || 0)} / {Number(paperSum.unrealized_pnl || 0) >= 0 ? "+" : ""}{formatUSD(paperSum.unrealized_pnl || 0)}
                </span>
              </div>
            )}
          </div>

          {liveBlockedReason ? (
            <div className="rounded-lg border border-[hsl(var(--warning))]/50 bg-[hsl(var(--warning))]/10 p-3 text-xs space-y-2">
              <div className="flex items-start gap-2 text-[hsl(var(--warning))] font-semibold">
                <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                <span>{liveBlockedReason}</span>
              </div>
            </div>
          ) : null}

          <form onSubmit={handleSubmitOrder} className="space-y-3">
            {orderType === "STOP_LIMIT" && (
              <div>
                <Label className="text-xs">Stop Trigger Price ({quoteAsset})</Label>
                <Input
                  type="number"
                  step="any"
                  value={stopPriceInput}
                  onChange={(e) => setStopPriceInput(e.target.value)}
                  className="mt-1 font-mono text-xs h-9"
                  placeholder={currentPrice ? String(currentPrice) : "0.00"}
                />
              </div>
            )}

            {(orderType === "LIMIT" || orderType === "STOP_LIMIT") && (
              <div>
                <div className="flex items-center justify-between">
                  <Label className="text-xs">Limit Price ({quoteAsset})</Label>
                  <button
                    type="button"
                    onClick={() => currentPrice > 0 && setLimitPriceInput(String(currentPrice))}
                    className="text-[10px] text-primary hover:underline font-mono"
                  >
                    Use Live Price
                  </button>
                </div>
                <Input
                  type="number"
                  step="any"
                  value={limitPriceInput}
                  onChange={(e) => setLimitPriceInput(e.target.value)}
                  data-testid="spot-limit-price-input"
                  className="mt-1 font-mono text-xs h-9"
                />
              </div>
            )}

            <div>
              <div className="flex items-center justify-between">
                <Label className="text-xs">{amountMode === "quote" ? `Total (${quoteAsset})` : `Quantity (${baseAsset})`}</Label>
                <button
                  type="button"
                  onClick={() => setAmountMode((m) => (m === "quote" ? "base" : "quote"))}
                  className="inline-flex items-center gap-1 text-[10px] text-primary hover:underline"
                >
                  <ArrowDownUp className="h-3 w-3" />
                  Switch to {amountMode === "quote" ? baseAsset : quoteAsset}
                </button>
              </div>
              <Input
                type="number"
                step="any"
                min="0"
                value={amountInput}
                onChange={(e) => setAmountInput(e.target.value)}
                data-testid="spot-amount-input"
                className="mt-1 font-mono text-sm h-9"
              />
              <div className="grid grid-cols-4 gap-1.5 mt-2">
                {[25, 50, 75, 100].map((pct) => (
                  <button
                    key={pct}
                    type="button"
                    onClick={() => handlePercentClick(pct)}
                    className="py-1 rounded border border-border bg-muted/40 text-[11px] font-mono hover:border-primary"
                  >
                    {pct}%
                  </button>
                ))}
              </div>
            </div>

            <div className="rounded-lg border border-border/60 bg-background/40 p-2.5 text-[11px] font-mono space-y-1">
              <div className="flex justify-between">
                <span className="text-muted-foreground">Est. {baseAsset}</span>
                <span>{estBaseQty.toFixed(6)} {baseAsset}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Est. Total</span>
                <span>{isInr ? formatINR(estQuoteCost) : formatUSD(estQuoteCost)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Est. Fee (0.10%)</span>
                <span>{isInr ? formatINR(estFee) : formatUSD(estFee)}</span>
              </div>
            </div>

            {mode === "LIVE" && !liveBlockedReason && (
              <label className="flex items-start gap-2 text-[11px] text-muted-foreground cursor-pointer">
                <input
                  type="checkbox"
                  checked={liveConfirmed}
                  onChange={(e) => setLiveConfirmed(e.target.checked)}
                  data-testid="spot-live-confirm-checkbox"
                  className="mt-0.5"
                />
                <span>I confirm placing a real-money {side} order on my connected Live Exchange Spot account.</span>
              </label>
            )}

            <Button
              type="submit"
              disabled={submitting || Boolean(liveBlockedReason) || (mode === "LIVE" && !liveConfirmed)}
              data-testid="spot-submit-order-btn"
              className={`w-full font-semibold ${
                side === "BUY"
                  ? "bg-[hsl(var(--up))] text-black hover:bg-[hsl(var(--up))]/90"
                  : "bg-[hsl(var(--down))] text-white hover:bg-[hsl(var(--down))]/90"
              }`}
            >
              {submitting ? "Executing…" : `${side} ${baseAsset} (${mode === "PAPER" ? "Paper" : mode})`}
            </Button>
          </form>
        </div>
      </div>
    </div>
  );
}
