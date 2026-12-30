import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  BarChart2,
  ChartArea,
  ChartCandlestick,
  ChartLine,
  Pause,
  Play,
  RefreshCw,
  ArrowUpRight,
  Maximize2,
  Minimize2,
  Star,
  Bell,
  SlidersHorizontal,
} from "lucide-react";

import { api, getErrorMessage } from "@/lib/api";
import { formatQuotePrice, formatPercent, formatCompact, clsxColor, symbolToPair, isNationalSymbol, formatFeedLabel } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import {
  PriceChart,
  OscillatorPanel,
  DayRangeBar,
  MarketChangeBarChart,
  CandleDeltaBarChart,
} from "@/components/Charts";

const CHART_MODES = [
  { id: "candles", label: "Candles", icon: ChartCandlestick },
  { id: "line", label: "Line", icon: ChartLine },
  { id: "area", label: "Area", icon: ChartArea },
  { id: "bars", label: "OHLC", icon: BarChart2 },
  { id: "change_bars", label: "Bar Δ %", icon: Activity },
];

const TIMEFRAME_MAP = {
  "1m": { interval: "1m", limit: 120 },
  "5m": { interval: "5m", limit: 120 },
  "15m": { interval: "15m", limit: 120 },
  "30m": { interval: "30m", limit: 120 },
  "1H": { interval: "1h", limit: 120 },
  "4H": { interval: "4h", limit: 120 },
  "1D": { interval: "1d", limit: 120 },
  "1W": { interval: "1w", limit: 52 },
};
const TIMEFRAMES = Object.keys(TIMEFRAME_MAP);

const INDICATOR_TOGGLES = [
  { id: "sma_20", label: "SMA 20", dot: "bg-cyan-400" },
  { id: "sma_50", label: "SMA 50", dot: "bg-amber-400" },
  { id: "ema_12", label: "EMA 12", dot: "bg-violet-400" },
  { id: "ema_26", label: "EMA 26", dot: "bg-pink-400" },
  { id: "vwap", label: "VWAP", dot: "bg-sky-400" },
  { id: "bb", label: "BB", dot: "bg-slate-400" },
];

const TickerChip = React.memo(function TickerChip({ ticker, selected, onSelect }) {
  const pct = Number(ticker.price_change_percent || 0);
  const flashCls =
    ticker.tickDir === "up" ? "flash-up" : ticker.tickDir === "down" ? "flash-down" : "";
  return (
    <button
      type="button"
      onClick={() => onSelect(ticker.symbol)}
      data-testid={`live-chip-${ticker.symbol}`}
      className={`shrink-0 rounded-xl border px-3 py-2 text-left transition-colors min-w-[146px] ${
        selected ? "border-primary bg-primary/10" : "border-border bg-card hover:bg-muted/40"
      }`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="font-display font-semibold text-xs uppercase">
          {ticker.base}
          <span className="text-muted-foreground font-normal">
            /{ticker.quote || (isNationalSymbol(ticker.symbol) ? "INR" : "USDT")}
          </span>
        </span>
        <span className={`text-[11px] font-mono tabular-nums ${clsxColor(pct)}`}>
          {formatPercent(pct)}
        </span>
      </div>
      <div
        className={`mt-1 flex items-center justify-between gap-2 rounded px-1 -mx-1 font-mono tabular-nums text-sm font-medium ${flashCls}`}
      >
        <span>{formatQuotePrice(ticker.price, ticker.symbol)}</span>
        {ticker.tickDir !== "flat" ? (
          <span
            className={`text-[10px] ${
              ticker.tickDir === "up" ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"
            }`}
          >
            {ticker.tickDir === "up" ? "▲" : "▼"}
          </span>
        ) : null}
      </div>
    </button>
  );
});

export function LiveMarketPanel({
  live,
  selectedSymbol = "BTCUSDT",
  onSelectSymbol,
  coinImages = {},
  intervalMs = 3500,
  onIntervalChange,
  chartHeight = 420,
  isFavorite = false,
  onToggleFavorite,
  onOpenAlert,
  onIndicatorsChange,
}) {
  const [chartType, setChartType] = useState("candles");
  const [timeframe, setTimeframe] = useState("1H");
  const [barSort, setBarSort] = useState("change");
  const [candleBarMode, setCandleBarMode] = useState("pct");
  const [showVolume, setShowVolume] = useState(true);
  const [showGrid, setShowGrid] = useState(true);
  const [showRsi, setShowRsi] = useState(false);
  const [showMacd, setShowMacd] = useState(false);
  const [enabledIndicators, setEnabledIndicators] = useState({
    sma_20: true,
    sma_50: true,
    ema_12: false,
    ema_26: false,
    vwap: false,
    bb: false,
  });
  const [fullscreen, setFullscreen] = useState(false);

  const [candles, setCandles] = useState([]);
  const [rawSeries, setRawSeries] = useState({});
  const [klineSource, setKlineSource] = useState(null);
  const [chartBusy, setChartBusy] = useState(true);
  const [chartError, setChartError] = useState(null);
  const klineInFlightRef = useRef(false);

  useEffect(() => {
    if (!fullscreen) return;
    const onKey = (e) => {
      if (e.key === "Escape") setFullscreen(false);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [fullscreen]);

  const overlays = useMemo(() => {
    const out = {};
    for (const k of ["sma_20", "sma_50", "ema_12", "ema_26", "vwap"]) {
      out[k] = enabledIndicators[k] ? rawSeries[k] || [] : [];
    }
    out.bb_upper = enabledIndicators.bb ? rawSeries.bb_upper || [] : [];
    out.bb_mid = enabledIndicators.bb ? rawSeries.bb_mid || [] : [];
    out.bb_lower = enabledIndicators.bb ? rawSeries.bb_lower || [] : [];
    return out;
  }, [enabledIndicators, rawSeries]);

  const tickers = useMemo(() => live?.tickers || [], [live?.tickers]);
  const [pinnedTicker, setPinnedTicker] = useState(null);

  useEffect(() => {
    const found = live?.bySymbol?.[selectedSymbol];
    if (found) {
      setPinnedTicker(found);
      return;
    }
    let cancelled = false;
    if (selectedSymbol) {
      api
        .get("/market/live", { params: { symbols: selectedSymbol } })
        .then(({ data }) => {
          if (cancelled) return;
          const first = data?.tickers?.[0];
          if (first) setPinnedTicker(first);
        })
        .catch(() => {});
    }
    return () => {
      cancelled = true;
    };
  }, [live?.bySymbol, selectedSymbol]);

  const fallbackSameQuote = useMemo(() => {
    if (!selectedSymbol) return tickers[0] || null;
    const wantInr = isNationalSymbol(selectedSymbol);
    return tickers.find((t) => isNationalSymbol(t.symbol) === wantInr) || null;
  }, [tickers, selectedSymbol]);

  const activeTicker =
    live?.bySymbol?.[selectedSymbol] ||
    (pinnedTicker?.symbol === selectedSymbol ? pinnedTicker : null) ||
    fallbackSameQuote;
  const activeSymbol = selectedSymbol || activeTicker?.symbol || "BTCUSDT";
  const stripTickers = useMemo(() => {
    const slice = tickers.slice(0, 24);
    if (activeTicker && !slice.some((t) => t.symbol === activeTicker.symbol)) {
      return [activeTicker, ...slice.slice(0, 23)];
    }
    return slice;
  }, [tickers, activeTicker]);

  const barTickers = useMemo(() => {
    const slice = tickers.slice(0, 18);
    if (activeTicker && !slice.some((t) => t.symbol === activeTicker.symbol)) {
      return [activeTicker, ...slice.slice(0, 17)];
    }
    return slice;
  }, [tickers, activeTicker]);

  const loadKlines = useCallback(
    async ({ silent = false } = {}) => {
      if (!activeSymbol || klineInFlightRef.current) return;
      klineInFlightRef.current = true;
      if (!silent) setChartBusy(true);
      try {
        const tfCfg = TIMEFRAME_MAP[timeframe] || TIMEFRAME_MAP["1H"];
        const { data } = await api.get("/market/klines", {
          params: {
            symbol: activeSymbol,
            interval: tfCfg.interval,
            limit: tfCfg.limit,
            with_indicators: true,
            live: true,
          },
        });
        setCandles(data?.candles || []);
        setRawSeries(data?.indicator_series || {});
        setKlineSource(data?.source || null);
        setChartError(null);
        onIndicatorsChange?.({
          indicators: data?.indicators || null,
          source: data?.source || null,
          timeframe,
        });
      } catch (e) {
        if (!silent) setChartError(getErrorMessage(e, "Failed to load chart bars"));
      } finally {
        klineInFlightRef.current = false;
        setChartBusy(false);
      }
    },
    [activeSymbol, timeframe, onIndicatorsChange]
  );

  useEffect(() => {
    setCandles([]);
    loadKlines({ silent: false });
  }, [loadKlines]);

  useEffect(() => {
    if (!live?.isLive) return;
    const id = setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      loadKlines({ silent: true });
    }, 12000);
    return () => clearInterval(id);
  }, [live?.isLive, loadKlines]);

  const breadth = useMemo(() => {
    if (live?.breadth && typeof live.breadth.total === "number" && live.breadth.total > 0) {
      return {
        up: Number(live.breadth.up || 0),
        down: Number(live.breadth.down || 0),
        total: Number(live.breadth.total || 0),
        upPct: Number(live.breadth.up_pct ?? ((live.breadth.up / live.breadth.total) * 100)),
      };
    }
    if (!tickers.length) return { up: 0, down: 0, total: 0, upPct: 50 };
    const up = tickers.filter((t) => Number(t.price_change_percent || 0) >= 0).length;
    const down = tickers.length - up;
    return { up, down, total: tickers.length, upPct: (up / tickers.length) * 100 };
  }, [live?.breadth, tickers]);

  const lastUpdatedText = useMemo(() => {
    if (!live?.timestamp) return "—";
    return new Date(live.timestamp).toLocaleTimeString("en-US", {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hour12: false,
    });
  }, [live?.timestamp]);

  const selectCoin = useCallback((sym) => {
    if (onSelectSymbol && sym) onSelectSymbol(sym);
  }, [onSelectSymbol]);

  const activeImg = activeTicker ? coinImages[activeTicker.base] : null;
  const activePct = Number(activeTicker?.price_change_percent || 0);
  const activeChg = Number(activeTicker?.price_change || 0);
  const activeTickClass =
    activeTicker?.tickDir === "up"
      ? "flash-up"
      : activeTicker?.tickDir === "down"
        ? "flash-down"
        : "";

  const connState = live?.connectionState || (live?.isLive ? "connected" : "reconnecting");
  const isStale = Boolean(live?.isStale);
  const connDotCls =
    connState === "disconnected"
      ? "bg-[hsl(var(--down))]"
      : connState === "reconnecting" || isStale || !live?.isLive
        ? "bg-[hsl(var(--warning))]"
        : "bg-[hsl(var(--up))] animate-pulse";
  const connLabel = !live?.isLive
    ? "Feed Paused"
    : connState === "disconnected"
      ? "Market Disconnected"
      : connState === "reconnecting" || isStale
        ? "Reconnecting / Delayed"
        : "Market Connected";
  const latestCandle = candles.length ? candles[candles.length - 1] : null;

  return (
    <section className="space-y-4 mb-6" data-testid="live-market-panel">
      {/* Control bar + Market Breadth */}
      <div className="rounded-xl border border-border bg-card px-4 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex items-center gap-2" data-testid="market-connection-status">
            <span className={`h-2.5 w-2.5 rounded-full ${connDotCls}`} />
            <span className="font-display font-semibold text-sm">{connLabel}</span>
          </div>
          {live?.transport ? (
            <Badge variant="outline" className="text-[10px] font-mono uppercase">
              {live.transport === "ws" ? "WebSocket" : "REST Poll"}
              {live.latencyMs != null ? ` · ${live.latencyMs}ms` : ""}
            </Badge>
          ) : null}
          {live?.source ? (
            <Badge variant="outline" className="text-[10px] uppercase tracking-wider">
              {formatFeedLabel(live.source)}
            </Badge>
          ) : null}
          <span className="text-xs text-muted-foreground font-mono tabular-nums" data-testid="live-last-updated">
            Last tick: {lastUpdatedText}
          </span>
        </div>

        {/* Market Breadth Bar (ALL supported pairs) */}
        {breadth.total > 0 ? (
          <div className="flex items-center gap-2.5 min-w-[210px]" data-testid="market-breadth-bar" title={`Full market breadth across all ${breadth.total} active pairs`}>
            <span className="text-[11px] font-mono text-[hsl(var(--up))] whitespace-nowrap">{breadth.up} Up</span>
            <div className="flex-1 h-2 rounded-full bg-[hsl(var(--down))]/70 overflow-hidden min-w-[90px]">
              <div
                className="h-full bg-[hsl(var(--up))] transition-all duration-300"
                style={{ width: `${breadth.upPct}%` }}
              />
            </div>
            <span className="text-[11px] font-mono text-[hsl(var(--down))] whitespace-nowrap">{breadth.down} Down</span>
            <span className="text-[10px] font-mono text-muted-foreground whitespace-nowrap hidden sm:inline">({breadth.total})</span>
          </div>
        ) : null}

        <div className="flex items-center gap-2">
          {onIntervalChange ? (
            <div className="flex items-center rounded-lg border border-border bg-background/60 p-0.5 text-xs">
              {[2000, 5000, 10000].map((ms) => (
                <button
                  key={ms}
                  type="button"
                  onClick={() => onIntervalChange(ms)}
                  className={`px-2 py-1 rounded-md font-mono transition-colors ${
                    intervalMs === ms
                      ? "bg-primary text-primary-foreground font-medium"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {ms / 1000}s
                </button>
              ))}
            </div>
          ) : null}
          <Button
            variant="outline"
            size="sm"
            onClick={() => live?.setIsLive((v) => !v)}
            data-testid="toggle-live-btn"
          >
            {live?.isLive ? (
              <>
                <Pause className="h-3.5 w-3.5 mr-1.5" /> Pause
              </>
            ) : (
              <>
                <Play className="h-3.5 w-3.5 mr-1.5" /> Resume
              </>
            )}
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              live?.refreshNow?.();
              loadKlines({ silent: true });
            }}
            data-testid="live-sync-btn"
          >
            <RefreshCw className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>

      {/* Horizontal clickable live ticker strip */}
      <div className="flex gap-2 overflow-x-auto pb-1" data-testid="live-ticker-strip">
        {live?.loading && !tickers.length
          ? Array.from({ length: 6 }).map((_, i) => (
              <Skeleton key={i} className="h-14 w-36 shrink-0 rounded-xl" />
            ))
          : stripTickers.map((t) => (
              <TickerChip
                key={t.symbol}
                ticker={t}
                selected={t.symbol === activeSymbol}
                onSelect={selectCoin}
              />
            ))}
      </div>

      {/* Main Bento: Left Primary Chart (8 cols) + Right Bar Graph Analysis (4 cols) */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 md:gap-5">
        {fullscreen ? (
          <div className="fixed inset-0 bg-black/75 backdrop-blur-sm z-40" onClick={() => setFullscreen(false)} />
        ) : null}
        {/* Primary Interactive Chart Card */}
        <div
          className={
            fullscreen
              ? "fixed inset-4 z-50 rounded-2xl border border-primary/40 bg-card p-5 flex flex-col shadow-2xl overflow-y-auto"
              : "xl:col-span-8 rounded-xl border border-border bg-card p-4 md:p-5 flex flex-col justify-between"
          }
          data-testid="live-single-coin-card"
        >
          <div>
            {/* Coin header & live ticking price */}
            <div className="flex flex-wrap items-start justify-between gap-3 mb-3">
              <div>
                <div className="flex items-center gap-2">
                  {activeImg ? (
                    <img src={activeImg} alt="" className="h-6 w-6 rounded-full" />
                  ) : null}
                  <h2 className="font-display font-semibold text-lg md:text-xl">
                    {activeTicker?.name || activeSymbol}
                  </h2>
                  <Badge variant="outline" className="text-[11px] uppercase">
                    {symbolToPair(activeSymbol)}
                  </Badge>
                  <Badge
                    variant="secondary"
                    className="text-[10px] uppercase tracking-wide"
                  >
                    {isNationalSymbol(activeSymbol) ? "India INR" : "Global USDT"}
                  </Badge>
                  {klineSource ? (
                    <span className="text-[11px] text-muted-foreground">· {formatFeedLabel(klineSource)}</span>
                  ) : null}
                </div>

                <div className="mt-2 flex flex-wrap items-baseline gap-3">
                  <span
                    key={`${activeSymbol}-${activeTicker?.tickSeq || 0}`}
                    className={`font-mono tabular-nums text-2xl md:text-3xl font-semibold rounded px-1 -ml-1 ${activeTickClass}`}
                    data-testid="live-selected-price"
                  >
                    {activeTicker ? formatQuotePrice(activeTicker.price, activeSymbol) : "—"}
                  </span>
                  {activeTicker ? (
                    <span className={`font-mono tabular-nums text-sm font-medium ${clsxColor(activePct)}`}>
                      {activeChg >= 0 ? "+" : ""}
                      {formatQuotePrice(activeChg, activeSymbol)} ({formatPercent(activePct)})
                      <span className="text-muted-foreground text-xs ml-1">24h</span>
                    </span>
                  ) : null}
                  {activeTicker && activeTicker.sessionDelta !== 0 ? (
                    <span className={`text-xs font-mono tabular-nums ${clsxColor(activeTicker.sessionDelta)}`}>
                      Live Δ: {activeTicker.sessionDelta >= 0 ? "+" : ""}
                      {formatQuotePrice(activeTicker.sessionDelta, activeSymbol)}
                    </span>
                  ) : null}
                </div>
              </div>

              <div className="flex items-center gap-1.5 flex-wrap">
                {onToggleFavorite ? (
                  <Button
                    variant="outline"
                    size="icon"
                    className="h-8 w-8"
                    onClick={() => onToggleFavorite(activeSymbol)}
                    title={isFavorite ? "Remove from watchlist" : "Add to watchlist"}
                    data-testid="panel-favorite-btn"
                  >
                    <Star className={`h-3.5 w-3.5 ${isFavorite ? "fill-amber-400 text-amber-400" : "text-muted-foreground"}`} />
                  </Button>
                ) : null}
                {onOpenAlert ? (
                  <Button
                    variant="outline"
                    size="icon"
                    className="h-8 w-8"
                    onClick={() => onOpenAlert(activeSymbol, activeTicker?.price)}
                    title="Create price alert"
                    data-testid="panel-alert-btn"
                  >
                    <Bell className="h-3.5 w-3.5" />
                  </Button>
                ) : null}
                <Popover>
                  <PopoverTrigger asChild>
                    <Button variant="outline" size="icon" className="h-8 w-8" title="Chart settings">
                      <SlidersHorizontal className="h-3.5 w-3.5" />
                    </Button>
                  </PopoverTrigger>
                  <PopoverContent align="end" className="w-48 p-3 text-xs space-y-2">
                    <div className="font-semibold text-foreground">Chart Settings</div>
                    <label className="flex items-center justify-between cursor-pointer">
                      <span className="text-muted-foreground">Grid Lines</span>
                      <input type="checkbox" checked={showGrid} onChange={(e) => setShowGrid(e.target.checked)} />
                    </label>
                    <label className="flex items-center justify-between cursor-pointer">
                      <span className="text-muted-foreground">Volume Bars</span>
                      <input type="checkbox" checked={showVolume} onChange={(e) => setShowVolume(e.target.checked)} />
                    </label>
                    <label className="flex items-center justify-between cursor-pointer">
                      <span className="text-muted-foreground">RSI (14) Panel</span>
                      <input type="checkbox" checked={showRsi} onChange={(e) => setShowRsi(e.target.checked)} />
                    </label>
                    <label className="flex items-center justify-between cursor-pointer">
                      <span className="text-muted-foreground">MACD Panel</span>
                      <input type="checkbox" checked={showMacd} onChange={(e) => setShowMacd(e.target.checked)} />
                    </label>
                  </PopoverContent>
                </Popover>
                <Button
                  variant="outline"
                  size="icon"
                  className="h-8 w-8"
                  onClick={() => setFullscreen((v) => !v)}
                  title={fullscreen ? "Exit fullscreen (Esc)" : "Fullscreen chart"}
                  data-testid="chart-fullscreen-btn"
                >
                  {fullscreen ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
                </Button>
                <Link to={`/coin/${activeSymbol}`}>
                  <Button variant="outline" size="sm" data-testid="open-full-coin-btn">
                    Full View <ArrowUpRight className="h-3.5 w-3.5 ml-1" />
                  </Button>
                </Link>
              </div>
            </div>

            {/* Bid / Ask / 24h Vol + Day Range Bar */}
            {activeTicker ? (
              <div className="mb-3 space-y-2.5 rounded-lg border border-border/70 bg-background/40 p-3">
                <DayRangeBar
                  low={activeTicker.low_24h}
                  high={activeTicker.high_24h}
                  current={activeTicker.price}
                  open={activeTicker.open_price}
                  symbol={activeSymbol}
                />
                <div className="grid grid-cols-3 gap-2 pt-1 text-[11px] font-mono tabular-nums">
                  <div>
                    <span className="text-muted-foreground">Bid: </span>
                    <span className="text-[hsl(var(--up))]">{formatQuotePrice(activeTicker.bid, activeSymbol)}</span>
                  </div>
                  <div>
                    <span className="text-muted-foreground">Ask: </span>
                    <span className="text-[hsl(var(--down))]">{formatQuotePrice(activeTicker.ask, activeSymbol)}</span>
                  </div>
                  <div className="text-right">
                    <span className="text-muted-foreground">24h Vol: </span>
                    <span>{formatCompact(activeTicker.volume_24h)}</span>
                  </div>
                </div>
              </div>
            ) : null}

            {/* Chart Mode + Timeframe Switchers */}
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <div className="flex flex-wrap items-center gap-1 rounded-lg border border-border bg-background/50 p-0.5">
                {CHART_MODES.map((m) => {
                  const Icon = m.icon;
                  const active = chartType === m.id;
                  return (
                    <button
                      key={m.id}
                      type="button"
                      onClick={() => setChartType(m.id)}
                      data-testid={`chart-mode-${m.id}`}
                      className={`flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs transition-colors ${
                        active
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

              <div className="flex flex-wrap items-center gap-1 rounded-lg border border-border bg-background/50 p-0.5">
                {TIMEFRAMES.map((tf) => (
                  <button
                    key={tf}
                    type="button"
                    onClick={() => setTimeframe(tf)}
                    data-testid={`chart-tf-${tf}`}
                    className={`px-2.5 py-1 rounded-md text-xs font-mono transition-colors ${
                      timeframe === tf
                        ? "bg-primary/15 text-primary font-semibold"
                        : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {tf}
                  </button>
                ))}
              </div>
            </div>

            {/* Technical Indicator & Volume Toggles */}
            {chartType !== "change_bars" ? (
              <div className="flex flex-wrap items-center gap-1.5 mb-3">
                <span className="text-[10px] uppercase tracking-wider text-muted-foreground mr-1">Indicators</span>
                {INDICATOR_TOGGLES.map((ind) => {
                  const on = Boolean(enabledIndicators[ind.id]);
                  return (
                    <button
                      key={ind.id}
                      type="button"
                      onClick={() => setEnabledIndicators((prev) => ({ ...prev, [ind.id]: !prev[ind.id] }))}
                      className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-mono transition-colors ${
                        on
                          ? "border-primary/40 bg-primary/10 text-foreground"
                          : "border-border/70 bg-background/40 text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      <span className={`h-1.5 w-1.5 rounded-full ${ind.dot} ${on ? "opacity-100" : "opacity-35"}`} />
                      {ind.label}
                    </button>
                  );
                })}
                <button
                  type="button"
                  onClick={() => setShowRsi((v) => !v)}
                  data-testid="toggle-rsi-btn"
                  className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-mono transition-colors ${
                    showRsi
                      ? "border-primary/40 bg-primary/10 text-foreground"
                      : "border-border/70 bg-background/40 text-muted-foreground hover:text-foreground"
                  }`}
                >
                  RSI
                </button>
                <button
                  type="button"
                  onClick={() => setShowMacd((v) => !v)}
                  data-testid="toggle-macd-btn"
                  className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-mono transition-colors ${
                    showMacd
                      ? "border-primary/40 bg-primary/10 text-foreground"
                      : "border-border/70 bg-background/40 text-muted-foreground hover:text-foreground"
                  }`}
                >
                  MACD
                </button>
                <button
                  type="button"
                  onClick={() => setShowVolume((v) => !v)}
                  className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-mono transition-colors ${
                    showVolume
                      ? "border-primary/40 bg-primary/10 text-foreground"
                      : "border-border/70 bg-background/40 text-muted-foreground hover:text-foreground"
                  }`}
                >
                  Vol
                </button>
              </div>
            ) : null}
          </div>

          {/* Interactive Live Price Chart */}
          <div className="border-t border-border pt-3 flex-1 min-h-0">
            {chartError ? (
              <div className="h-[360px] flex flex-col items-center justify-center gap-2 text-sm text-muted-foreground">
                <span>{chartError}</span>
                <Button variant="outline" size="sm" onClick={() => loadKlines({ silent: false })}>
                  Retry
                </Button>
              </div>
            ) : chartBusy && !candles.length ? (
              <Skeleton className="w-full" style={{ height: fullscreen ? 540 : chartHeight }} />
            ) : (
              <>
                <PriceChart
                  candles={candles}
                  overlays={overlays}
                  height={fullscreen ? Math.max(460, window.innerHeight - 310) : chartHeight}
                  showVolume={showVolume}
                  showGrid={showGrid}
                  chartType={chartType}
                  baselinePrice={activeTicker?.open_price}
                  livePrice={activeTicker?.price}
                  fitTrigger={`${activeSymbol}:${timeframe}:${fullscreen ? "fs" : "std"}`}
                />
                {chartType !== "change_bars" ? (
                  <OscillatorPanel series={rawSeries} showRsi={showRsi} showMacd={showMacd} />
                ) : null}
              </>
            )}
          </div>
        </div>

        {/* Right 4 cols: Compact Bar Graph Analysis */}
        <div className="xl:col-span-4 space-y-4">
          {/* Bar Graph 1: Live Price Change % Across Coins */}
          <div className="rounded-xl border border-border bg-card p-4" data-testid="market-bar-analysis-card">
            <div className="flex items-center justify-between gap-2 mb-2">
              <div>
                <div className="font-display font-semibold text-sm flex items-center gap-2">
                  <BarChart2 className="h-4 w-4 text-primary" />
                  Live Price Change % Bar Graph
                </div>
                <div className="text-[11px] text-muted-foreground">
                  Click any bar to inspect that coin live
                </div>
              </div>
              <div className="flex items-center rounded-lg border border-border bg-background/60 p-0.5 text-[11px] shrink-0">
                <button
                  type="button"
                  onClick={() => setBarSort("change")}
                  className={`px-2 py-0.5 rounded whitespace-nowrap ${
                    barSort === "change" ? "bg-muted text-foreground font-medium" : "text-muted-foreground"
                  }`}
                >
                  % Change
                </button>
                <button
                  type="button"
                  onClick={() => setBarSort("volume")}
                  className={`px-2 py-0.5 rounded whitespace-nowrap ${
                    barSort === "volume" ? "bg-muted text-foreground font-medium" : "text-muted-foreground"
                  }`}
                >
                  Volume
                </button>
              </div>
            </div>
            <MarketChangeBarChart
              tickers={barTickers}
              selectedSymbol={activeSymbol}
              onSelectSymbol={selectCoin}
              sortBy={barSort}
              height={200}
            />
          </div>

          {/* Bar Graph 2: Selected Coin Bar-by-Bar Momentum & Volume */}
          <div className="rounded-xl border border-border bg-card p-4" data-testid="coin-bar-analysis-card">
            <div className="flex items-center justify-between gap-2 mb-2">
              <div>
                <div className="font-display font-semibold text-sm">
                  {activeTicker?.base?.toUpperCase() || activeSymbol} Bar Analysis ({timeframe})
                </div>
                <div className="text-[11px] text-muted-foreground">
                  Last 24 bars live momentum & volume breakdown
                </div>
              </div>
              <div className="flex items-center rounded-lg border border-border bg-background/60 p-0.5 text-[11px] shrink-0">
                <button
                  type="button"
                  onClick={() => setCandleBarMode("pct")}
                  data-testid="bar-mode-pct"
                  className={`px-2 py-0.5 rounded whitespace-nowrap ${
                    candleBarMode === "pct" ? "bg-muted text-foreground font-medium" : "text-muted-foreground"
                  }`}
                >
                  Change %
                </button>
                <button
                  type="button"
                  onClick={() => setCandleBarMode("volume")}
                  data-testid="bar-mode-volume"
                  className={`px-2 py-0.5 rounded whitespace-nowrap ${
                    candleBarMode === "volume" ? "bg-muted text-foreground font-medium" : "text-muted-foreground"
                  }`}
                >
                  Volume
                </button>
              </div>
            </div>
            {latestCandle ? (
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-1.5 mb-3 text-[10px] font-mono tabular-nums">
                <div className="rounded bg-background/50 border border-border/60 px-2.5 py-1.5 min-w-0">
                  <span className="text-muted-foreground block">Open</span>
                  <span className="text-foreground font-semibold truncate block">{formatQuotePrice(latestCandle.open, activeSymbol)}</span>
                </div>
                <div className="rounded bg-background/50 border border-border/60 px-2.5 py-1.5 min-w-0">
                  <span className="text-muted-foreground block">High</span>
                  <span className="text-[hsl(var(--up))] font-semibold truncate block">{formatQuotePrice(latestCandle.high, activeSymbol)}</span>
                </div>
                <div className="rounded bg-background/50 border border-border/60 px-2.5 py-1.5 min-w-0">
                  <span className="text-muted-foreground block">Low</span>
                  <span className="text-[hsl(var(--down))] font-semibold truncate block">{formatQuotePrice(latestCandle.low, activeSymbol)}</span>
                </div>
                <div className="rounded bg-background/50 border border-border/60 px-2.5 py-1.5 min-w-0">
                  <span className="text-muted-foreground block">Close</span>
                  <span className="text-foreground font-semibold truncate block">{formatQuotePrice(activeTicker?.price || latestCandle.close, activeSymbol)}</span>
                </div>
                <div className="rounded bg-background/50 border border-border/60 px-2.5 py-1.5 min-w-0 sm:col-span-2">
                  <span className="text-muted-foreground block">Bar Volume</span>
                  <span className="text-foreground font-semibold truncate block">{formatCompact(latestCandle.volume)}</span>
                </div>
              </div>
            ) : null}
            <CandleDeltaBarChart
              candles={candles}
              livePrice={activeTicker?.price}
              mode={candleBarMode}
              height={165}
              count={24}
              symbol={activeSymbol}
            />
          </div>
        </div>
      </div>
    </section>
  );
}
