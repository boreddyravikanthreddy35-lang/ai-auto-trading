import React, { useEffect, useMemo, useRef } from "react";
import {
  createChart,
  createSeriesMarkers,
  CandlestickSeries,
  LineSeries,
  HistogramSeries,
  BaselineSeries,
  BarSeries,
  LineStyle,
} from "lightweight-charts";
import {
  BarChart,
  LineChart,
  Line,
  ComposedChart,
  Bar,
  Cell,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  ReferenceLine,
} from "recharts";
import { formatUSD, formatQuotePrice, formatPercent, formatCompact } from "@/lib/format";

const UP_COLOR = "#2bb873";
const DOWN_COLOR = "#e24a4a";
const UP_FILL_TOP = "rgba(43, 184, 115, 0.32)";
const UP_FILL_BOT = "rgba(43, 184, 115, 0.02)";
const DOWN_FILL_TOP = "rgba(226, 74, 74, 0.02)";
const DOWN_FILL_BOT = "rgba(226, 74, 74, 0.32)";

function formatChartPrice(v) {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  const abs = Math.abs(v);
  if (abs === 0) return "0";
  if (abs < 0.0001) return v.toFixed(10);
  if (abs < 0.01) return v.toFixed(8);
  if (abs < 1) return v.toFixed(6);
  if (abs < 1000) return v.toFixed(3);
  return v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

/**
 * PriceChart — interactive lightweight-charts view supporting:
 *   - "area" (SignalForge Pulse green/red baseline area curve)
 *   - "candles" (SignalForge Pro OHLC candlesticks + volume)
 *   - "bars" (OHLC bar series + volume)
 *   - "change_bars" (bar-by-bar % change histogram)
 */
export const PriceChart = React.memo(function PriceChart({
  candles = [],
  overlays = {},
  markers = [],
  height = 420,
  showVolume = true,
  showGrid = true,
  chartType = "candles",
  baselinePrice = null,
  livePrice = null,
  fitTrigger = null,
}) {
  const containerRef = useRef(null);
  const chartRef = useRef(null);
  const seriesRef = useRef({});
  const markersPluginRef = useRef(null);
  const baseLineRef = useRef(null);
  const fittedKeyRef = useRef(null);

  const effectiveCandles = useMemo(() => {
    if (!candles?.length) return [];
    if (livePrice == null || !Number.isFinite(Number(livePrice)) || Number(livePrice) <= 0) {
      return candles;
    }
    const lp = Number(livePrice);
    const next = candles.slice();
    const last = next[next.length - 1];
    next[next.length - 1] = {
      ...last,
      close: lp,
      high: Math.max(Number(last.high), lp),
      low: Math.min(Number(last.low), lp),
    };
    return next;
  }, [candles, livePrice]);

  useEffect(() => {
    if (!containerRef.current) return;
    const chart = createChart(containerRef.current, {
      height,
      layout: {
        background: { type: "solid", color: "transparent" },
        textColor: "#9aa5b4",
        fontFamily: "'IBM Plex Sans', sans-serif",
      },
      localization: {
        locale: "en-US",
        priceFormatter: (p) => (chartType === "change_bars" ? `${p.toFixed(2)}%` : formatChartPrice(p)),
      },
      grid: {
        vertLines: { color: showGrid ? "rgba(148, 163, 184, 0.08)" : "transparent" },
        horzLines: { color: showGrid ? "rgba(148, 163, 184, 0.08)" : "transparent" },
      },
      rightPriceScale: { borderColor: "rgba(148, 163, 184, 0.16)" },
      timeScale: { borderColor: "rgba(148, 163, 184, 0.16)", timeVisible: true, secondsVisible: false },
      crosshair: { mode: 1 },
      autoSize: true,
    });
    chartRef.current = chart;
    seriesRef.current = {};
    baseLineRef.current = null;
    fittedKeyRef.current = null;

    if (chartType === "area") {
      const baseSeries = chart.addSeries(BaselineSeries, {
        baseValue: { type: "price", price: 0 },
        topLineColor: UP_COLOR,
        topFillColor1: UP_FILL_TOP,
        topFillColor2: UP_FILL_BOT,
        bottomLineColor: DOWN_COLOR,
        bottomFillColor1: DOWN_FILL_TOP,
        bottomFillColor2: DOWN_FILL_BOT,
        lineWidth: 2,
      });
      seriesRef.current.main = baseSeries;
    } else if (chartType === "line") {
      const lineSeries = chart.addSeries(LineSeries, {
        color: "#22d3ee",
        lineWidth: 2,
      });
      seriesRef.current.main = lineSeries;
    } else if (chartType === "bars") {
      const barSeries = chart.addSeries(BarSeries, {
        upColor: UP_COLOR,
        downColor: DOWN_COLOR,
        thinBars: false,
      });
      seriesRef.current.main = barSeries;
    } else if (chartType === "change_bars") {
      const histSeries = chart.addSeries(HistogramSeries, {
        priceFormat: { type: "custom", formatter: (p) => `${p.toFixed(2)}%` },
      });
      seriesRef.current.main = histSeries;
    } else {
      const candleSeries = chart.addSeries(CandlestickSeries, {
        upColor: UP_COLOR,
        downColor: DOWN_COLOR,
        wickUpColor: UP_COLOR,
        wickDownColor: DOWN_COLOR,
        borderVisible: false,
      });
      seriesRef.current.main = candleSeries;
    }

    if (showVolume && chartType !== "change_bars") {
      const volSeries = chart.addSeries(HistogramSeries, {
        priceScaleId: "vol",
        priceFormat: { type: "volume" },
        color: "rgba(56, 189, 248, 0.45)",
        priceLineVisible: false,
        lastValueVisible: false,
      });
      chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
      seriesRef.current.volume = volSeries;
    }

    if (chartType !== "change_bars") {
      seriesRef.current.sma_20 = chart.addSeries(LineSeries, {
        color: "#22d3ee",
        lineWidth: 1.5,
        priceLineVisible: false,
        lastValueVisible: false,
      });
      seriesRef.current.sma_50 = chart.addSeries(LineSeries, {
        color: "#f59e0b",
        lineWidth: 1.5,
        priceLineVisible: false,
        lastValueVisible: false,
      });
      seriesRef.current.ema_12 = chart.addSeries(LineSeries, {
        color: "#a78bfa",
        lineWidth: 1.25,
        priceLineVisible: false,
        lastValueVisible: false,
      });
      seriesRef.current.ema_26 = chart.addSeries(LineSeries, {
        color: "#f472b6",
        lineWidth: 1.25,
        priceLineVisible: false,
        lastValueVisible: false,
      });
      seriesRef.current.vwap = chart.addSeries(LineSeries, {
        color: "#38bdf8",
        lineWidth: 1.5,
        lineStyle: LineStyle.Dashed,
        priceLineVisible: false,
        lastValueVisible: false,
      });
      seriesRef.current.bb_upper = chart.addSeries(LineSeries, {
        color: "rgba(148, 163, 184, 0.55)",
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        priceLineVisible: false,
        lastValueVisible: false,
      });
      seriesRef.current.bb_mid = chart.addSeries(LineSeries, {
        color: "rgba(148, 163, 184, 0.35)",
        lineWidth: 1,
        priceLineVisible: false,
        lastValueVisible: false,
      });
      seriesRef.current.bb_lower = chart.addSeries(LineSeries, {
        color: "rgba(148, 163, 184, 0.55)",
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        priceLineVisible: false,
        lastValueVisible: false,
      });
    }

    return () => {
      if (markersPluginRef.current) {
        try { markersPluginRef.current.detach(); } catch { /* ignore */ }
        markersPluginRef.current = null;
      }
      chart.remove();
      chartRef.current = null;
      seriesRef.current = {};
      baseLineRef.current = null;
    };
  }, [chartType, height, showVolume, showGrid]);

  useEffect(() => {
    const main = seriesRef.current.main;
    if (!main || !effectiveCandles.length) return;

    if (chartType !== "change_bars") {
      const refPrice = Math.abs(Number(effectiveCandles[effectiveCandles.length - 1]?.close || 0));
      const prec = refPrice > 0 && refPrice < 0.01 ? 8 : refPrice < 1 ? 6 : refPrice < 100 ? 4 : 2;
      const minMove = Number((10 ** (-prec)).toFixed(prec));
      main.applyOptions({
        priceFormat: { type: "price", precision: prec, minMove },
      });
    }

    if (chartType === "area") {
      const baseVal =
        baselinePrice != null && Number(baselinePrice) > 0
          ? Number(baselinePrice)
          : Number(effectiveCandles[0]?.open || effectiveCandles[0]?.close || 0);

      main.applyOptions({ baseValue: { type: "price", price: baseVal } });
      if (baseLineRef.current) {
        try {
          main.removePriceLine(baseLineRef.current);
        } catch {
          /* ignore */
        }
        baseLineRef.current = null;
      }
      if (baseVal > 0) {
        baseLineRef.current = main.createPriceLine({
          price: baseVal,
          color: "rgba(148, 163, 184, 0.45)",
          lineWidth: 1,
          lineStyle: LineStyle.Dotted,
          axisLabelVisible: true,
          title: "Base",
        });
      }
      main.setData(effectiveCandles.map((c) => ({ time: c.time, value: Number(c.close) })));
    } else if (chartType === "line") {
      main.setData(effectiveCandles.map((c) => ({ time: c.time, value: Number(c.close) })));
    } else if (chartType === "change_bars") {
      main.setData(
        effectiveCandles.map((c) => {
          const op = Number(c.open) || 1;
          const pct = ((Number(c.close) - op) / op) * 100;
          return {
            time: c.time,
            value: pct,
            color: pct >= 0 ? UP_COLOR : DOWN_COLOR,
          };
        })
      );
    } else {
      main.setData(
        effectiveCandles.map((c) => ({
          time: c.time,
          open: Number(c.open),
          high: Number(c.high),
          low: Number(c.low),
          close: Number(c.close),
        }))
      );
    }

    if (seriesRef.current.volume) {
      seriesRef.current.volume.setData(
        effectiveCandles.map((c) => ({
          time: c.time,
          value: Number(c.volume || 0),
          color: Number(c.close) >= Number(c.open) ? "rgba(43, 184, 115, 0.35)" : "rgba(226, 74, 74, 0.35)",
        }))
      );
    }

    for (const k of ["sma_20", "sma_50", "ema_12", "ema_26", "vwap", "bb_upper", "bb_mid", "bb_lower"]) {
      if (seriesRef.current[k]) {
        seriesRef.current[k].setData(overlays?.[k]?.length ? overlays[k] : []);
      }
    }

    if (Array.isArray(markers) && markers.length > 0) {
      const sortedMarkers = markers
        .slice()
        .sort((a, b) => Number(a.time) - Number(b.time));
      if (!markersPluginRef.current) {
        markersPluginRef.current = createSeriesMarkers(main, sortedMarkers);
      } else {
        markersPluginRef.current.setMarkers(sortedMarkers);
      }
    } else if (markersPluginRef.current) {
      markersPluginRef.current.setMarkers([]);
    }

    const fitKey = `${chartType}:${fitTrigger ?? effectiveCandles[0]?.time ?? "default"}`;
    if (fittedKeyRef.current !== fitKey) {
      chartRef.current?.timeScale().fitContent();
      fittedKeyRef.current = fitKey;
    }
  }, [effectiveCandles, overlays, markers, chartType, baselinePrice, fitTrigger]);

  return <div ref={containerRef} data-testid="coin-price-chart" style={{ width: "100%", height }} />;
});

/**
 * Lightweight pure-SVG Sparkline (replaces 100 heavy lightweight-charts canvas instances on /dashboard).
 */
export const Sparkline = React.memo(function Sparkline({
  points = [],
  stroke = "hsl(188 92% 45%)",
  height = 36,
  width = 120,
}) {
  const path = useMemo(() => {
    if (!points || points.length < 2) return "";
    // Downsample to at most 40 vertices for crisp fast rendering
    const maxPts = 40;
    const step = points.length > maxPts ? (points.length - 1) / (maxPts - 1) : 1;
    const sampled = [];
    for (let i = 0; i < Math.min(points.length, maxPts); i++) {
      const idx = Math.min(points.length - 1, Math.round(i * step));
      const v = Number(points[idx]);
      if (Number.isFinite(v)) sampled.push(v);
    }
    if (sampled.length < 2) return "";
    let min = sampled[0];
    let max = sampled[0];
    for (let i = 1; i < sampled.length; i++) {
      if (sampled[i] < min) min = sampled[i];
      if (sampled[i] > max) max = sampled[i];
    }
    const span = max - min || 1;
    const padY = 2;
    const drawH = Math.max(1, height - padY * 2);
    const drawW = Math.max(1, width - 2);
    return sampled
      .map((v, i) => {
        const x = 1 + (i / (sampled.length - 1)) * drawW;
        const y = padY + drawH - ((v - min) / span) * drawH;
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");
  }, [points, width, height]);

  if (!path) return <span className="text-muted-foreground text-xs">n/a</span>;

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      className="overflow-visible"
      aria-hidden="true"
    >
      <polyline
        fill="none"
        stroke={stroke}
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
        points={path}
      />
    </svg>
  );
});

/**
 * DayRangeBar — SignalForge 24h Low — Current Price — 24h High range indicator.
 */
export const DayRangeBar = React.memo(function DayRangeBar({ low, high, current, open, symbol = "BTCUSDT" }) {
  const lo = Number(low);
  const hi = Number(high);
  const cur = Number(current);
  if (!Number.isFinite(lo) || !Number.isFinite(hi) || !Number.isFinite(cur) || hi <= lo) {
    return null;
  }
  const pct = Math.max(0, Math.min(100, ((cur - lo) / (hi - lo)) * 100));
  const up = open != null ? cur >= Number(open) : pct >= 50;

  return (
    <div className="space-y-1.5" data-testid="day-range-bar">
      <div className="flex items-center justify-between text-[11px] font-mono tabular-nums">
        <span className="text-muted-foreground">
          24h Low <span className="text-foreground font-medium ml-1">{formatQuotePrice(lo, symbol)}</span>
        </span>
        <span className="text-muted-foreground">
          Position <span className="text-foreground font-medium">{pct.toFixed(0)}%</span>
        </span>
        <span className="text-muted-foreground">
          24h High <span className="text-foreground font-medium ml-1">{formatQuotePrice(hi, symbol)}</span>
        </span>
      </div>
      <div className="relative h-2 rounded-full bg-muted overflow-visible">
        <div
          className={`absolute left-0 top-0 bottom-0 rounded-full transition-all duration-300 ${
            up ? "bg-[hsl(var(--up))]/60" : "bg-[hsl(var(--down))]/60"
          }`}
          style={{ width: `${pct}%` }}
        />
        <div
          className={`absolute top-1/2 -translate-y-1/2 -translate-x-1/2 h-3.5 w-3.5 rounded-full border-2 border-background shadow transition-all duration-300 ${
            up ? "bg-[hsl(var(--up))]" : "bg-[hsl(var(--down))]"
          }`}
          style={{ left: `${pct}%` }}
        />
      </div>
    </div>
  );
});

function MarketBarTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const d = payload[0]?.payload;
  if (!d) return null;
  const pct = Number(d.price_change_percent || 0);
  const chg = Number(d.price_change || 0);
  return (
    <div className="rounded-lg border border-border bg-card/95 backdrop-blur px-3 py-2 shadow-lg text-xs">
      <div className="font-display font-semibold text-foreground mb-1">
        {d.name} <span className="text-muted-foreground uppercase">({d.short})</span>
      </div>
      <div className="space-y-0.5 font-mono tabular-nums">
        <div>Price: {formatQuotePrice(d.price, d.symbol)}</div>
        <div className={pct >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}>
          24h: {chg >= 0 ? "+" : ""}{formatQuotePrice(chg, d.symbol)} ({formatPercent(pct)})
        </div>
        <div className="text-muted-foreground">Vol: {formatCompact(d.volume_24h)}</div>
      </div>
    </div>
  );
}

/**
 * MarketChangeBarChart — live Recharts bar graph comparing 24h % price change
 * across coins (SignalForge green/red momentum bars). Clicking a bar selects that coin.
 */
export const MarketChangeBarChart = React.memo(function MarketChangeBarChart({
  tickers = [],
  selectedSymbol,
  onSelectSymbol,
  sortBy = "change",
  height = 250,
}) {
  const data = useMemo(() => {
    const mapped = tickers.map((t) => ({
      ...t,
      short: `${(t.base || String(t.symbol || "").replace(/USDT$|INR$/i, "")).toUpperCase()}${
        String(t.symbol || "").endsWith("INR") ? "₹" : ""
      }`,
      pct: Number(t.price_change_percent || 0),
    }));
    if (sortBy === "volume") {
      return [...mapped].sort((a, b) => Number(b.volume_24h || 0) - Number(a.volume_24h || 0));
    }
    return [...mapped].sort((a, b) => b.pct - a.pct);
  }, [tickers, sortBy]);

  if (!data.length) {
    return <div className="h-[250px] flex items-center justify-center text-xs text-muted-foreground">Waiting for live bars…</div>;
  }

  return (
    <div style={{ width: "100%", height }} data-testid="market-change-bar-chart">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 10, right: 8, left: -14, bottom: 4 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="rgba(148, 163, 184, 0.1)" vertical={false} />
          <XAxis
            dataKey="short"
            tick={{ fill: "#9aa5b4", fontSize: 11 }}
            axisLine={{ stroke: "rgba(148, 163, 184, 0.18)" }}
            tickLine={false}
          />
          <YAxis
            tickFormatter={(v) => `${v > 0 ? "+" : ""}${v.toFixed(1)}%`}
            tick={{ fill: "#9aa5b4", fontSize: 11 }}
            axisLine={false}
            tickLine={false}
          />
          <Tooltip content={<MarketBarTooltip />} cursor={{ fill: "rgba(148, 163, 184, 0.08)" }} />
          <ReferenceLine y={0} stroke="rgba(148, 163, 184, 0.35)" />
          <Bar
            dataKey="pct"
            radius={[4, 4, 0, 0]}
            isAnimationActive={false}
            className="cursor-pointer"
            onClick={(entry) => {
              if (entry?.symbol && onSelectSymbol) onSelectSymbol(entry.symbol);
            }}
          >
            {data.map((entry) => {
              const isSelected = entry.symbol === selectedSymbol;
              const baseColor = entry.pct >= 0 ? UP_COLOR : DOWN_COLOR;
              return (
                <Cell
                  key={entry.symbol}
                  fill={baseColor}
                  fillOpacity={selectedSymbol && !isSelected ? 0.65 : 1}
                  stroke={isSelected ? "#ffffff" : "none"}
                  strokeWidth={isSelected ? 1.5 : 0}
                />
              );
            })}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
});

function CandleBarTooltip({ active, payload, mode, symbol = "BTCUSDT" }) {
  if (!active || !payload?.length) return null;
  const d = payload[0]?.payload;
  if (!d) return null;
  return (
    <div className="rounded-lg border border-border bg-card/95 backdrop-blur px-3 py-2 shadow-lg text-xs">
      <div className="font-mono text-muted-foreground mb-1">{d.label}</div>
      <div className="space-y-0.5 font-mono tabular-nums">
        <div>Open: {formatQuotePrice(d.open, symbol)} → Close: {formatQuotePrice(d.close, symbol)}</div>
        <div className={d.pct >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}>
          Bar Change: {formatPercent(d.pct)} ({d.delta >= 0 ? "+" : ""}{formatQuotePrice(d.delta, symbol)})
        </div>
        <div className="text-muted-foreground">
          {mode === "volume" ? `Volume: ${formatCompact(d.volume)}` : `Range: ${formatQuotePrice(d.low, symbol)} - ${formatQuotePrice(d.high, symbol)}`}
        </div>
      </div>
    </div>
  );
}

/**
 * CandleDeltaBarChart — bar-by-bar momentum & volume analysis for a single coin's recent intervals.
 */
export const CandleDeltaBarChart = React.memo(function CandleDeltaBarChart({ candles = [], livePrice = null, mode = "pct", height = 220, count = 24, symbol = "BTCUSDT" }) {
  const { bars, stats } = useMemo(() => {
    if (!candles?.length) return { bars: [], stats: null };
    const slice = candles.slice(-count).map((c, idx, arr) => {
      const isLast = idx === arr.length - 1;
      const close = isLast && livePrice ? Number(livePrice) : Number(c.close);
      const open = Number(c.open) || close;
      const delta = close - open;
      const pct = open > 0 ? (delta / open) * 100 : 0;
      const dt = new Date(Number(c.time) * 1000);
      const label = dt.toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit", hour12: false });
      return {
        label,
        open,
        close,
        high: isLast && livePrice ? Math.max(Number(c.high), close) : Number(c.high),
        low: isLast && livePrice ? Math.min(Number(c.low), close) : Number(c.low),
        volume: Number(c.volume || 0),
        delta,
        pct,
        metric: mode === "volume" ? Number(c.volume || 0) : pct,
      };
    });

    const greenCount = slice.filter((b) => b.pct >= 0).length;
    const redCount = slice.length - greenCount;
    const maxUp = Math.max(...slice.map((b) => b.pct));
    const maxDown = Math.min(...slice.map((b) => b.pct));
    const firstOpen = slice[0]?.open || 0;
    const lastClose = slice[slice.length - 1]?.close || 0;
    const netPct = firstOpen > 0 ? ((lastClose - firstOpen) / firstOpen) * 100 : 0;

    return {
      bars: slice,
      stats: { greenCount, redCount, maxUp, maxDown, netPct },
    };
  }, [candles, livePrice, mode, count]);

  if (!bars.length) {
    return <div className="h-[220px] flex items-center justify-center text-xs text-muted-foreground">Loading candle bars…</div>;
  }

  return (
    <div data-testid="candle-delta-bar-chart">
      {stats ? (
        <div className="grid grid-cols-4 gap-2 mb-3 text-xs">
          <div className="rounded-lg border border-border/70 bg-background/40 px-2.5 py-1.5">
            <div className="text-[10px] uppercase text-muted-foreground">Green / Red</div>
            <div className="font-mono tabular-nums font-medium mt-0.5">
              <span className="text-[hsl(var(--up))]">{stats.greenCount}</span>
              <span className="text-muted-foreground"> / </span>
              <span className="text-[hsl(var(--down))]">{stats.redCount}</span>
            </div>
          </div>
          <div className="rounded-lg border border-border/70 bg-background/40 px-2.5 py-1.5">
            <div className="text-[10px] uppercase text-muted-foreground">Peak Bar</div>
            <div className="font-mono tabular-nums font-medium text-[hsl(var(--up))] mt-0.5">{formatPercent(stats.maxUp)}</div>
          </div>
          <div className="rounded-lg border border-border/70 bg-background/40 px-2.5 py-1.5">
            <div className="text-[10px] uppercase text-muted-foreground">Dip Bar</div>
            <div className="font-mono tabular-nums font-medium text-[hsl(var(--down))] mt-0.5">{formatPercent(stats.maxDown)}</div>
          </div>
          <div className="rounded-lg border border-border/70 bg-background/40 px-2.5 py-1.5">
            <div className="text-[10px] uppercase text-muted-foreground">Net ({bars.length} bars)</div>
            <div className={`font-mono tabular-nums font-medium mt-0.5 ${stats.netPct >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}`}>
              {formatPercent(stats.netPct)}
            </div>
          </div>
        </div>
      ) : null}
      <div style={{ width: "100%", height }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={bars} margin={{ top: 6, right: 6, left: -14, bottom: 2 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(148, 163, 184, 0.1)" vertical={false} />
            <XAxis
              dataKey="label"
              interval="preserveStartEnd"
              minTickGap={24}
              tick={{ fill: "#9aa5b4", fontSize: 10 }}
              axisLine={{ stroke: "rgba(148, 163, 184, 0.18)" }}
              tickLine={false}
            />
            <YAxis
              tickFormatter={(v) => (mode === "volume" ? formatCompact(v) : `${v > 0 ? "+" : ""}${v.toFixed(2)}%`)}
              tick={{ fill: "#9aa5b4", fontSize: 10 }}
              axisLine={false}
              tickLine={false}
            />
            <Tooltip content={<CandleBarTooltip mode={mode} symbol={symbol} />} cursor={{ fill: "rgba(148, 163, 184, 0.08)" }} />
            {mode !== "volume" ? <ReferenceLine y={0} stroke="rgba(148, 163, 184, 0.35)" /> : null}
            <Bar dataKey="metric" radius={[3, 3, 0, 0]} isAnimationActive={false}>
              {bars.map((b, i) => (
                <Cell key={`${b.label}-${i}`} fill={b.pct >= 0 ? UP_COLOR : DOWN_COLOR} fillOpacity={mode === "volume" ? 0.78 : 0.95} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
});

/**
 * OscillatorPanel — synchronized RSI (14) and MACD sub-charts rendered cleanly below PriceChart.
 */
export const OscillatorPanel = React.memo(function OscillatorPanel({
  series = {},
  showRsi = false,
  showMacd = false,
}) {
  const rsiData = useMemo(() => {
    if (!showRsi || !(series?.rsi_14 || []).length) return [];
    return series.rsi_14.slice(-80).map((p) => ({
      time: new Date(p.time * 1000).toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit", hour12: false }),
      rsi: Number(p.value.toFixed(2)),
    }));
  }, [series?.rsi_14, showRsi]);

  const macdData = useMemo(() => {
    if (!showMacd || !(series?.macd || []).length) return [];
    const sigMap = new Map((series.macd_signal || []).map((p) => [p.time, p.value]));
    const histMap = new Map((series.macd_hist || []).map((p) => [p.time, p.value]));
    return series.macd.slice(-80).map((p) => ({
      time: new Date(p.time * 1000).toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit", hour12: false }),
      macd: Number(p.value.toFixed(4)),
      signal: sigMap.has(p.time) ? Number(sigMap.get(p.time).toFixed(4)) : null,
      hist: histMap.has(p.time) ? Number(histMap.get(p.time).toFixed(4)) : 0,
    }));
  }, [series?.macd, series?.macd_signal, series?.macd_hist, showMacd]);

  if (!showRsi && !showMacd) return null;

  return (
    <div className="space-y-3 pt-3 border-t border-border/60" data-testid="oscillator-panels">
      {showRsi ? (
        <div className="rounded-lg border border-border/60 bg-background/30 p-2.5">
          <div className="flex items-center justify-between text-[11px] font-mono mb-1">
            <span className="text-muted-foreground uppercase">RSI (14)</span>
            <span className="text-cyan-400">{rsiData.length ? rsiData[rsiData.length - 1].rsi.toFixed(1) : "—"}</span>
          </div>
          {rsiData.length ? (
            <div className="h-24 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={rsiData} margin={{ top: 4, right: 6, left: -24, bottom: 0 }}>
                  <XAxis dataKey="time" hide />
                  <YAxis domain={[0, 100]} ticks={[30, 50, 70]} tick={{ fill: "#64748b", fontSize: 9 }} axisLine={false} tickLine={false} />
                  <ReferenceLine y={70} stroke="rgba(226,74,74,0.45)" strokeDasharray="3 3" />
                  <ReferenceLine y={30} stroke="rgba(43,184,115,0.45)" strokeDasharray="3 3" />
                  <Tooltip contentStyle={{ background: "#0d131a", border: "1px solid #1e293b", fontSize: 11, borderRadius: 6 }} />
                  <Line type="monotone" dataKey="rsi" stroke="#22d3ee" dot={false} strokeWidth={1.6} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="h-16 flex items-center justify-center text-[11px] text-muted-foreground">Insufficient candles for RSI (14)</div>
          )}
        </div>
      ) : null}

      {showMacd ? (
        <div className="rounded-lg border border-border/60 bg-background/30 p-2.5">
          <div className="flex items-center justify-between text-[11px] font-mono mb-1">
            <span className="text-muted-foreground uppercase">MACD (12, 26, 9)</span>
            <span className="text-foreground">{macdData.length ? macdData[macdData.length - 1].macd : "—"}</span>
          </div>
          {macdData.length ? (
            <div className="h-24 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={macdData} margin={{ top: 4, right: 6, left: -16, bottom: 0 }}>
                  <XAxis dataKey="time" hide />
                  <YAxis tick={{ fill: "#64748b", fontSize: 9 }} axisLine={false} tickLine={false} />
                  <ReferenceLine y={0} stroke="rgba(148,163,184,0.3)" />
                  <Tooltip contentStyle={{ background: "#0d131a", border: "1px solid #1e293b", fontSize: 11, borderRadius: 6 }} />
                  <Bar dataKey="hist" isAnimationActive={false}>
                    {macdData.map((d, idx) => (
                      <Cell key={idx} fill={d.hist >= 0 ? UP_COLOR : DOWN_COLOR} fillOpacity={0.65} />
                    ))}
                  </Bar>
                  <Line type="monotone" dataKey="macd" stroke="#22d3ee" dot={false} strokeWidth={1.3} isAnimationActive={false} />
                  <Line type="monotone" dataKey="signal" stroke="#f59e0b" dot={false} strokeWidth={1.2} isAnimationActive={false} />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="h-16 flex items-center justify-center text-[11px] text-muted-foreground">Insufficient candles for MACD</div>
          )}
        </div>
      ) : null}
    </div>
  );
});
