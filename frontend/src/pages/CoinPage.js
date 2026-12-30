import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { ArrowLeft, RefreshCw, Sparkles, Bell, ChartArea, ChartCandlestick, BarChart2, Activity } from "lucide-react";
import { api } from "@/lib/api";
import { formatUSD, formatQuotePrice, formatPercent, clsxColor, formatCompact, symbolToPair, isNationalSymbol, formatFeedLabel } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue
} from "@/components/ui/select";
import { PriceChart, DayRangeBar, CandleDeltaBarChart } from "@/components/Charts";
import { CoinSelector } from "@/components/CoinSelector";
import { useLiveMarket } from "@/hooks/useLiveMarket";
import { useCoinCatalog } from "@/hooks/useCoinCatalog";
import { ErrorState } from "@/components/States";
import { SignalCard, SignalCardSkeleton } from "@/components/SignalCard";

const SYMBOL_TO_CG = {
  BTCUSDT: "bitcoin", ETHUSDT: "ethereum", SOLUSDT: "solana",
  BNBUSDT: "binancecoin", XRPUSDT: "ripple", ADAUSDT: "cardano",
  DOGEUSDT: "dogecoin", AVAXUSDT: "avalanche-2", DOTUSDT: "polkadot",
  LINKUSDT: "chainlink", MATICUSDT: "polygon-ecosystem-token", LTCUSDT: "litecoin",
};

const TIMEFRAMES = [
  { label: "1m", value: "1m" },
  { label: "5m", value: "5m" },
  { label: "15m", value: "15m" },
  { label: "1h", value: "1h" },
  { label: "4h", value: "4h" },
  { label: "1d", value: "1d" },
];

const CHART_MODES = [
  { id: "area", label: "Pulse Area", icon: ChartArea },
  { id: "candles", label: "Pro Candles", icon: ChartCandlestick },
  { id: "bars", label: "OHLC Bars", icon: BarChart2 },
  { id: "change_bars", label: "Bar Δ %", icon: Activity },
];

export default function CoinPage() {
  const { symbol } = useParams();
  const upperSym = (symbol || "").toUpperCase();
  const nav = useNavigate();

  const [meta, setMeta] = useState(null);
  const [tf, setTf] = useState("1h");
  const [chartType, setChartType] = useState("candles");
  const [barMode, setBarMode] = useState("pct");
  const [chartData, setChartData] = useState(null);
  const [chartErr, setChartErr] = useState(null);
  const [busy, setBusy] = useState(false);

  const [model, setModel] = useState("claude");
  const [signalRes, setSignalRes] = useState(null);
  const [signalBusy, setSignalBusy] = useState(false);

  const liveSymbols = useMemo(() => (upperSym ? [upperSym] : []), [upperSym]);
  const live = useLiveMarket({ symbols: liveSymbols, intervalMs: 2500, enabled: Boolean(upperSym) });
  const liveTicker = live.bySymbol?.[upperSym] || live.tickers?.[0] || null;
  const catalog = useCoinCatalog();

  const matchedCatalog = useMemo(() => {
    const baseClean = upperSym.replace(/USDT$|INR$/i, "").toLowerCase();
    return (
      catalog.coins.find((c) => c.symbol === upperSym) ||
      catalog.coins.find((c) => String(c.base || "").toLowerCase() === baseClean) ||
      null
    );
  }, [catalog.coins, upperSym]);

  const cgId = SYMBOL_TO_CG[upperSym] || matchedCatalog?.coingecko_id || null;

  const loadMeta = useCallback(async () => {
    if (!cgId) {
      setMeta({ name: liveTicker?.name || matchedCatalog?.name || upperSym, symbol: upperSym });
      return;
    }
    try {
      const { data } = await api.get(`/market/coin/${cgId}`);
      setMeta(data);
    } catch {
      setMeta({ name: liveTicker?.name || matchedCatalog?.name || upperSym, symbol: upperSym });
    }
  }, [cgId, upperSym, liveTicker?.name, matchedCatalog?.name]);

  const loadChart = useCallback(async ({ silent = false } = {}) => {
    if (!silent) {
      setBusy(true);
      setChartErr(null);
    }
    try {
      const { data } = await api.get("/market/klines", {
        params: { symbol: upperSym, interval: tf, limit: 300, with_indicators: true, live: true },
      });
      setChartData(data);
      setChartErr(null);
    } catch (e) {
      if (!silent) setChartErr(e?.response?.data?.detail || "Chart data unavailable");
    } finally {
      if (!silent) setBusy(false);
    }
  }, [upperSym, tf]);

  useEffect(() => { loadMeta(); }, [loadMeta]);
  useEffect(() => {
    loadChart({ silent: false });
    const id = setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      loadChart({ silent: true });
    }, 12000);
    return () => clearInterval(id);
  }, [loadChart]);

  const generateSignal = async () => {
    if (signalBusy) return;
    setSignalBusy(true); setSignalRes(null);
    try {
      const { data } = await api.post("/ai/signal", { symbol: upperSym, timeframe: tf, model });
      setSignalRes(data);
      toast.success("AI signal generated");
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Signal failed");
    } finally { setSignalBusy(false); }
  };

  const addAlert = async () => {
    const price = chartData?.indicators?.price || liveTicker?.price || meta?.current_price;
    if (!price) return toast.error("Price unavailable");
    const ccy = isNationalSymbol(upperSym) ? "₹" : "$";
    const thStr = prompt(`Alert threshold for ${upperSym} (current: ${ccy}${price})`, price.toFixed(price >= 1 ? 2 : 6));
    if (!thStr) return;
    const threshold = parseFloat(thStr);
    if (!threshold || isNaN(threshold)) return toast.error("Invalid threshold");
    const condition = threshold > price ? "above" : "below";
    try {
      await api.post("/watch/alerts", { symbol: upperSym, threshold, condition });
      toast.success(`Alert set: ${upperSym} ${condition} ${ccy}${threshold}`);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Failed to create alert");
    }
  };

  const overlays = useMemo(() => {
    const s = chartData?.indicator_series;
    return s ? { sma_20: s.sma_20 || [], sma_50: s.sma_50 || [] } : {};
  }, [chartData]);

  const ind = chartData?.indicators;

  return (
    <div className="px-4 md:px-6 lg:px-8 py-6">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <div className="flex items-center gap-3">
          <Button variant="ghost" size="icon" onClick={() => nav(-1)} data-testid="back-button"><ArrowLeft className="h-4 w-4" /></Button>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              {meta?.image ? <img src={meta.image} alt="" className="h-7 w-7 rounded-full" /> : null}
              <h1 className="font-display font-semibold text-2xl md:text-3xl tracking-tight" data-testid="coin-title">
                {meta?.name || liveTicker?.name || upperSym}
              </h1>
              <Badge variant="outline" className="text-xs uppercase tracking-wider">{symbolToPair(upperSym)}</Badge>
              <Badge variant="secondary" className="text-[10px] uppercase tracking-wider">
                {isNationalSymbol(upperSym) ? "India INR" : "Global USDT"}
              </Badge>
            </div>
            <div className="mt-1 text-sm text-muted-foreground">{meta?.market_cap_rank ? `Rank #${meta.market_cap_rank}` : "Live Pair"} · Feed: {formatFeedLabel(chartData?.source || live.source)}</div>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <CoinSelector
            value={upperSym}
            onChange={(nextSym) => nav(`/coin/${nextSym}`)}
            testId="coin-page-selector"
            className="w-56"
          />
          <Button variant="outline" size="sm" onClick={() => nav(`/spot-trading?symbol=${upperSym}`)} data-testid="quick-spot-trade">
            Spot Trade
          </Button>
          <Button variant="outline" size="sm" onClick={addAlert} data-testid="quick-add-alert"><Bell className="h-4 w-4 mr-2" /> Add alert</Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              loadChart({ silent: false });
              live.refreshNow();
            }}
            data-testid="refresh-chart"
          >
            <RefreshCw className="h-4 w-4 mr-2" /> Refresh
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 md:gap-6">
        {/* Chart column */}
        <section className="lg:col-span-8">
          <div className="rounded-xl border border-border bg-card p-4">
            <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
              <div>
                <div className="flex items-center gap-2 text-xs uppercase tracking-wider text-muted-foreground">
                  <span>Price</span>
                  {liveTicker ? (
                    <span className="inline-flex items-center gap-1 text-[10px] text-[hsl(var(--up))] font-medium">
                      <span className="h-1.5 w-1.5 rounded-full bg-[hsl(var(--up))] animate-pulse" />
                      LIVE
                    </span>
                  ) : null}
                </div>
                <div className="flex flex-wrap items-baseline gap-3">
                  <div
                    key={`${upperSym}-${liveTicker?.tickSeq || 0}`}
                    className={`font-mono tabular-nums text-2xl font-semibold rounded px-1 -ml-1 ${
                      liveTicker?.tickDir === "up"
                        ? "flash-up"
                        : liveTicker?.tickDir === "down"
                          ? "flash-down"
                          : ""
                    }`}
                    data-testid="coin-current-price"
                  >
                    {formatQuotePrice(liveTicker?.price ?? ind?.price ?? meta?.current_price, upperSym)}
                  </div>
                  {(liveTicker?.price_change_percent ?? ind?.pct_change_24h) != null ? (
                    <div className={`text-sm font-mono ${clsxColor(liveTicker?.price_change_percent ?? ind?.pct_change_24h)}`}>
                      {liveTicker?.price_change != null ? `${liveTicker.price_change >= 0 ? "+" : ""}${formatQuotePrice(liveTicker.price_change, upperSym)} (` : ""}
                      {formatPercent(liveTicker?.price_change_percent ?? ind?.pct_change_24h)}
                      {liveTicker?.price_change != null ? ")" : ""} <span className="text-muted-foreground">24h</span>
                    </div>
                  ) : null}
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <div className="flex flex-wrap items-center gap-1 rounded-lg border border-border bg-background/50 p-0.5">
                  {CHART_MODES.map((m) => {
                    const Icon = m.icon;
                    return (
                      <button
                        key={m.id}
                        type="button"
                        onClick={() => setChartType(m.id)}
                        data-testid={`coin-chart-mode-${m.id}`}
                        className={`flex items-center gap-1 px-2 py-1 rounded-md text-xs transition-colors ${
                          chartType === m.id
                            ? "bg-primary text-primary-foreground font-medium"
                            : "text-muted-foreground hover:text-foreground"
                        }`}
                      >
                        <Icon className="h-3.5 w-3.5" />
                        {m.label}
                      </button>
                    );
                  })}
                </div>
                <Select value={tf} onValueChange={setTf}>
                  <SelectTrigger className="w-24" data-testid="coin-chart-timeframe-select"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {TIMEFRAMES.map((t) => (
                      <SelectItem key={t.value} value={t.value}>{t.label}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>

            {liveTicker ? (
              <div className="mb-3 rounded-lg border border-border/70 bg-background/40 p-2.5">
                <DayRangeBar
                  low={liveTicker.low_24h}
                  high={liveTicker.high_24h}
                  current={liveTicker.price}
                  open={liveTicker.open_price}
                  symbol={upperSym}
                />
              </div>
            ) : null}

            <div className="mt-2 border-t border-border pt-3" data-testid="chart-container">
              {chartErr ? (
                <ErrorState message={chartErr} onRetry={() => loadChart({ silent: false })} />
              ) : busy && !chartData ? (
                <Skeleton className="w-full h-[420px]" />
              ) : chartData?.candles?.length ? (
                <PriceChart
                  candles={chartData.candles}
                  overlays={overlays}
                  height={420}
                  chartType={chartType}
                  baselinePrice={liveTicker?.open_price}
                  livePrice={liveTicker?.price}
                  fitTrigger={`${upperSym}:${tf}`}
                />
              ) : (
                <div className="h-[420px] flex items-center justify-center text-sm text-muted-foreground">No chart data.</div>
              )}
            </div>

            {/* Indicators strip */}
            {ind ? (
              <div className="mt-4 grid grid-cols-2 md:grid-cols-4 gap-3" data-testid="indicators-strip">
                <Stat label="RSI 14" value={ind.rsi_14?.toFixed?.(2)} tone={ind.rsi_14 > 70 ? "warn" : ind.rsi_14 < 30 ? "warn" : "neutral"} />
                <Stat label="SMA 20" value={formatQuotePrice(ind.sma_20, upperSym)} tone="neutral" />
                <Stat label="SMA 50" value={formatQuotePrice(ind.sma_50, upperSym)} tone="neutral" />
                <Stat label="MACD" value={ind.macd?.toFixed?.(4)} tone={ind.macd >= 0 ? "up" : "down"} />
              </div>
            ) : null}
          </div>

          {chartData?.candles?.length ? (
            <div className="rounded-xl border border-border bg-card p-4 mt-4" data-testid="coin-bar-analysis">
              <div className="flex items-center justify-between gap-2 mb-3">
                <div>
                  <div className="font-display font-semibold text-base">Bar Graph Price-Change Analysis ({tf})</div>
                  <div className="text-xs text-muted-foreground">Recent 24 bars momentum & volume comparison</div>
                </div>
                <div className="flex items-center rounded-lg border border-border bg-background/60 p-0.5 text-xs">
                  <button
                    type="button"
                    onClick={() => setBarMode("pct")}
                    className={`px-2.5 py-1 rounded ${barMode === "pct" ? "bg-muted text-foreground font-medium" : "text-muted-foreground"}`}
                  >
                    Change %
                  </button>
                  <button
                    type="button"
                    onClick={() => setBarMode("volume")}
                    className={`px-2.5 py-1 rounded ${barMode === "volume" ? "bg-muted text-foreground font-medium" : "text-muted-foreground"}`}
                  >
                    Volume
                  </button>
                </div>
              </div>
              <CandleDeltaBarChart
                candles={chartData.candles}
                livePrice={liveTicker?.price}
                mode={barMode}
                height={200}
                count={24}
                symbol={upperSym}
              />
            </div>
          ) : null}

          {meta?.description ? (
            <div className="rounded-xl border border-border bg-card p-4 mt-4">
              <div className="font-display font-semibold mb-1">About {meta.name}</div>
              <p className="text-sm text-muted-foreground leading-relaxed">{meta.description}</p>
            </div>
          ) : null}
        </section>

        {/* AI signal column */}
        <section className="lg:col-span-4">
          <div className="rounded-xl border border-border bg-card p-4">
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-primary" />
              <div className="font-display font-semibold">AI Trading Signal</div>
            </div>
            <div className="mt-3">
              <div className="text-xs text-muted-foreground mb-1">Model</div>
              <Select value={model} onValueChange={setModel}>
                <SelectTrigger data-testid="signal-model-select"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="claude">Claude Sonnet 4.5</SelectItem>
                  <SelectItem value="gemini">Gemini 2.5 Pro</SelectItem>
                  <SelectItem value="both">Both (compare)</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <Button className="w-full mt-3" onClick={generateSignal} disabled={signalBusy} data-testid="signal-generate-button">
              {signalBusy ? <><span className="h-4 w-4 border-2 border-primary-foreground border-t-transparent rounded-full animate-spin mr-2" /> Analyzing…</> : <><Sparkles className="h-4 w-4 mr-2" /> Generate signal ({tf})</>}
            </Button>

            <div className="mt-4 space-y-3">
              {signalBusy ? (
                <>
                  <SignalCardSkeleton />
                  {model === "both" ? <SignalCardSkeleton /> : null}
                </>
              ) : signalRes?.results?.length ? (
                signalRes.results.map((r, i) => (
                  <SignalCard key={i} result={r} symbol={signalRes.symbol} timeframe={signalRes.timeframe} signalId={signalRes.id} indicators={signalRes.indicators} />
                ))
              ) : (
                <div className="text-xs text-muted-foreground">Choose a model and generate a signal to see AI reasoning here.</div>
              )}
            </div>
          </div>

          {meta && (meta.market_cap || meta.total_volume) ? (
            <div className="rounded-xl border border-border bg-card p-4 mt-4">
              <div className="font-display font-semibold mb-2">Key stats (Global USD)</div>
              <div className="space-y-2 text-sm">
                <Row label="Market cap" value={formatCompact(meta.market_cap)} />
                <Row label="24h volume" value={formatCompact(meta.total_volume)} />
                <Row label="24h high" value={formatUSD(meta.high_24h)} />
                <Row label="24h low" value={formatUSD(meta.low_24h)} />
                <Row label="7d change" value={formatPercent(meta.price_change_percentage_7d)} valueClass={clsxColor(meta.price_change_percentage_7d)} />
                <Row label="ATH" value={formatUSD(meta.ath)} />
                <Row label="ATL" value={formatUSD(meta.atl)} />
              </div>
            </div>
          ) : null}
        </section>
      </div>
    </div>
  );
}

function Stat({ label, value, tone }) {
  const toneClass = tone === "up" ? "text-[hsl(var(--up))]" : tone === "down" ? "text-[hsl(var(--down))]" : tone === "warn" ? "text-[hsl(var(--warning))]" : "text-foreground";
  return (
    <div className="rounded-lg border border-border/70 bg-background/40 px-3 py-2.5">
      <div className="text-[11px] uppercase tracking-wider text-muted-foreground">{label}</div>
      <div className={`mt-1 font-mono tabular-nums text-sm font-medium ${toneClass}`}>{value ?? "—"}</div>
    </div>
  );
}

function Row({ label, value, valueClass = "" }) {
  return (
    <div className="flex justify-between items-center">
      <div className="text-muted-foreground">{label}</div>
      <div className={`font-mono tabular-nums ${valueClass}`}>{value ?? "—"}</div>
    </div>
  );
}
