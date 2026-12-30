import React, { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import {
  Brain,
  ChevronDown,
  ChevronUp,
  AlertTriangle,
  Sparkles,
  BookOpen,
  ArrowLeftRight,
  Clock,
  RefreshCw,
} from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { formatQuotePrice, formatCompact, symbolToPair, formatFeedLabel } from "@/lib/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

function deriveMarketIntelligence(symbol, ind, ticker) {
  const price = Number(ind?.price || ticker?.price || 0);
  if (!price) return null;

  const rsi = Number(ind?.rsi_14 ?? ind?.rsi ?? NaN);
  const sma20 = Number(ind?.sma_20 ?? NaN);
  const sma50 = Number(ind?.sma_50 ?? NaN);
  const ema12 = Number(ind?.ema_12 ?? NaN);
  const ema26 = Number(ind?.ema_26 ?? NaN);
  const macdHist = Number(ind?.macd_hist ?? NaN);
  const vwap = Number(ind?.vwap ?? NaN);
  const bbUp = Number(ind?.bb_upper ?? NaN);
  const bbLow = Number(ind?.bb_lower ?? NaN);
  const atrPct = Number(ind?.atr_pct ?? NaN);
  const volRatio = Number(ind?.volume_ratio ?? NaN);

  let bull = 0;
  let bear = 0;
  const reasons = [];

  if (Number.isFinite(sma20)) {
    if (price > sma20) { bull += 1; reasons.push(`trading above SMA 20 (${formatQuotePrice(sma20, symbol)})`); }
    else { bear += 1; reasons.push(`trading below SMA 20 (${formatQuotePrice(sma20, symbol)})`); }
  }
  if (Number.isFinite(ema12) && Number.isFinite(ema26)) {
    if (ema12 > ema26) { bull += 1; reasons.push("EMA 12 > EMA 26 upward alignment"); }
    else { bear += 1; reasons.push("EMA 12 < EMA 26 downward alignment"); }
  }
  if (Number.isFinite(macdHist)) {
    if (macdHist > 0) { bull += 1; reasons.push("positive MACD histogram"); }
    else { bear += 1; reasons.push("negative MACD histogram"); }
  }
  if (Number.isFinite(vwap)) {
    if (price > vwap) { bull += 1; reasons.push(`holding above VWAP (${formatQuotePrice(vwap, symbol)})`); }
    else { bear += 1; reasons.push(`below VWAP (${formatQuotePrice(vwap, symbol)})`); }
  }

  const trend = bull > bear + 1 ? "BULLISH" : bear > bull + 1 ? "BEARISH" : "NEUTRAL";
  const momentum = Number.isFinite(rsi)
    ? (rsi >= 70 ? "Overbought" : rsi <= 30 ? "Oversold" : rsi >= 55 ? "Upward" : rsi <= 45 ? "Softening" : "Balanced")
    : "Unavailable";
  const volatility = Number.isFinite(atrPct)
    ? (atrPct >= 4.0 ? "High" : atrPct >= 2.0 ? "Moderate" : "Low")
    : "Unavailable";
  const volAnalysis = Number.isFinite(volRatio)
    ? (volRatio >= 1.5 ? `Elevated (${volRatio.toFixed(2)}× 20-bar avg)` : volRatio <= 0.65 ? `Light (${volRatio.toFixed(2)}× 20-bar avg)` : `Normal (${volRatio.toFixed(2)}× 20-bar avg)`)
    : "Unavailable";
  const risk = volatility === "High" || (Number.isFinite(rsi) && (rsi > 75 || rsi < 25))
    ? "Elevated"
    : volatility === "Moderate"
      ? "Moderate"
      : "Measured";

  const support = Number.isFinite(bbLow) && bbLow > 0 ? bbLow : Number(ind?.low_24h || ticker?.low_24h || 0);
  const resistance = Number.isFinite(bbUp) && bbUp > 0 ? bbUp : Number(ind?.high_24h || ticker?.high_24h || 0);

  return {
    trend,
    momentum,
    volatility,
    volAnalysis,
    risk,
    support,
    resistance,
    rsi: Number.isFinite(rsi) ? rsi : null,
    sma20: Number.isFinite(sma20) ? sma20 : null,
    sma50: Number.isFinite(sma50) ? sma50 : null,
    vwap: Number.isFinite(vwap) ? vwap : null,
    atrPct: Number.isFinite(atrPct) ? atrPct : null,
    explanation: reasons.length
      ? `${symbolToPair(symbol)} shows ${reasons.join(", ")}. Interpretation is derived strictly from fetched OHLCV indicators — not a guaranteed forecast.`
      : "Insufficient indicator history to summarize market structure.",
  };
}

export function MarketDetailAndAI({
  symbol,
  ticker,
  indicators,
  klineSource,
  timeframe = "1H",
  isAuthenticated = false,
}) {
  const [aiResult, setAiResult] = useState(null);
  const [aiBusy, setAiBusy] = useState(false);
  const [aiError, setAiError] = useState(null);

  // Order book & Recent trades start COLLAPSED by default as required
  const [bookOpen, setBookOpen] = useState(false);
  const [bookData, setBookData] = useState(null);
  const [bookBusy, setBookBusy] = useState(false);

  const [tradesOpen, setTradesOpen] = useState(false);
  const [tradesData, setTradesData] = useState(null);
  const [tradesBusy, setTradesBusy] = useState(false);

  useEffect(() => {
    setAiResult(null);
    setAiError(null);
    setBookData(null);
    setTradesData(null);
  }, [symbol]);

  const intel = useMemo(() => deriveMarketIntelligence(symbol, indicators, ticker), [symbol, indicators, ticker]);

  const runFullAiAnalysis = async () => {
    if (!isAuthenticated) {
      toast.info("Sign in to run full Dual-LLM AI analysis");
      return;
    }
    setAiBusy(true);
    setAiError(null);
    try {
      const { data } = await api.post("/ai/signal", {
        symbol,
        timeframe: timeframe.toLowerCase(),
        model: "gemini",
      });
      setAiResult(data?.results?.gemini || data?.results?.claude || data?.results || data);
    } catch (e) {
      setAiError(getErrorMessage(e, "Full AI analysis unavailable right now"));
    } finally {
      setAiBusy(false);
    }
  };

  const loadOrderBook = useCallback(async () => {
    setBookBusy(true);
    try {
      const { data } = await api.get("/market/depth", { params: { symbol, limit: 12 } });
      setBookData(data);
    } catch {
      setBookData({ available: false, reason: "Order book feed temporarily unreachable." });
    } finally {
      setBookBusy(false);
    }
  }, [symbol]);

  const loadTrades = useCallback(async () => {
    setTradesBusy(true);
    try {
      const { data } = await api.get("/market/trades", { params: { symbol, limit: 20 } });
      setTradesData(data);
    } catch {
      setTradesData({ available: false, reason: "Recent trades feed temporarily unreachable." });
    } finally {
      setTradesBusy(false);
    }
  }, [symbol]);

  useEffect(() => {
    if (bookOpen) loadOrderBook();
  }, [bookOpen, loadOrderBook]);

  useEffect(() => {
    if (tradesOpen) loadTrades();
  }, [tradesOpen, loadTrades]);

  const trendCls =
    intel?.trend === "BULLISH"
      ? "border-[hsl(var(--up))]/40 bg-[hsl(var(--up))]/10 text-[hsl(var(--up))]"
      : intel?.trend === "BEARISH"
        ? "border-[hsl(var(--down))]/40 bg-[hsl(var(--down))]/10 text-[hsl(var(--down))]"
        : "border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10 text-[hsl(var(--warning))]";

  const maxBidQty = Math.max(0.00001, ...(bookData?.bids || []).map((b) => Number(b[1] || 0)));
  const maxAskQty = Math.max(0.00001, ...(bookData?.asks || []).map((a) => Number(a[1] || 0)));

  return (
    <div className="space-y-4 mb-6">
      {/* AI Market Intelligence Card */}
      <div className="rounded-xl border border-border bg-card p-4 sm:p-5 space-y-4" data-testid="ai-market-intelligence-panel">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
          <div className="flex items-center gap-2.5">
            <div className="h-9 w-9 rounded-lg bg-primary/15 border border-primary/30 flex items-center justify-center">
              <Brain className="h-4.5 w-4.5 text-primary" />
            </div>
            <div>
              <div className="font-display font-semibold text-base flex items-center gap-2">
                AI Market Intelligence — {symbolToPair(symbol)}
                {intel ? (
                  <Badge variant="outline" className={`font-mono text-[10px] ${trendCls}`}>
                    {intel.trend}
                  </Badge>
                ) : null}
              </div>
              <div className="text-[11px] text-muted-foreground">
                Verified technical readout ({timeframe} · {formatFeedLabel(klineSource)}) · Clearly separated from AI interpretation
              </div>
            </div>
          </div>

          <Button
            variant="outline"
            size="sm"
            onClick={runFullAiAnalysis}
            disabled={aiBusy}
            data-testid="run-ai-intel-btn"
          >
            <Sparkles className="h-3.5 w-3.5 mr-1.5 text-primary" />
            {aiBusy ? "Analyzing…" : "Run Full AI Analysis"}
          </Button>
        </div>

        {!intel ? (
          <Skeleton className="h-24 w-full" />
        ) : (
          <div className="space-y-3">
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 text-xs">
              <IntelStat label="Momentum" value={intel.momentum} />
              <IntelStat label="RSI (14)" value={intel.rsi != null ? intel.rsi.toFixed(1) : "—"} mono />
              <IntelStat label="Volatility" value={intel.atrPct != null ? `${intel.volatility} (${intel.atrPct.toFixed(2)}%)` : intel.volatility} />
              <IntelStat label="Support (BB/24h)" value={intel.support ? formatQuotePrice(intel.support, symbol) : "—"} mono />
              <IntelStat label="Resistance (BB/24h)" value={intel.resistance ? formatQuotePrice(intel.resistance, symbol) : "—"} mono />
              <IntelStat label="Risk Profile" value={intel.risk} />
            </div>

            <div className="rounded-lg border border-border/70 bg-background/40 p-3 text-xs space-y-1.5">
              <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-muted-foreground">
                <span>Volume: <strong className="text-foreground">{intel.volAnalysis}</strong></span>
                {intel.vwap ? <span>VWAP: <strong className="text-cyan-400">{formatQuotePrice(intel.vwap, symbol)}</strong></span> : null}
                <span className="inline-flex items-center gap-1"><Clock className="h-3 w-3" /> {new Date().toLocaleTimeString()}</span>
              </div>
              <p className="text-muted-foreground leading-relaxed">{intel.explanation}</p>
            </div>

            {aiError ? (
              <div className="rounded-lg border border-[hsl(var(--down))]/30 bg-[hsl(var(--down))]/10 px-3 py-2 text-xs text-muted-foreground">
                {aiError}
              </div>
            ) : null}

            {aiResult ? (
              <div className="rounded-lg border border-primary/35 bg-primary/10 p-3.5 text-xs space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-display font-semibold text-foreground flex items-center gap-1.5">
                    <Sparkles className="h-3.5 w-3.5 text-primary" /> AI Interpretation ({aiResult.model_label || aiResult.provider || "LLM"})
                  </span>
                  {aiResult.signal || aiResult.action ? (
                    <Badge variant="outline" className="font-mono uppercase text-[10px]">
                      {aiResult.signal || aiResult.action}
                    </Badge>
                  ) : null}
                </div>
                <p className="text-muted-foreground leading-relaxed">
                  {aiResult.reasoning || aiResult.summary || aiResult.analysis || "Analysis completed — review full setup in AI Signals."}
                </p>
              </div>
            ) : null}

            <div className="flex items-start gap-2 text-[11px] text-muted-foreground">
              <AlertTriangle className="h-3.5 w-3.5 text-[hsl(var(--warning))] shrink-0 mt-0.5" />
              <span>AI-generated analysis does not guarantee trading results. Always validate entries against your own risk limits.</span>
            </div>
          </div>
        )}
      </div>

      {/* Collapsible Real Order Book & Recent Trades (Collapsed by default) */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Order Book */}
        <div className="rounded-xl border border-border bg-card overflow-hidden" data-testid="order-book-panel">
          <button
            type="button"
            onClick={() => setBookOpen((v) => !v)}
            className="w-full px-4 py-3 flex items-center justify-between gap-2 hover:bg-muted/20 transition-colors"
            data-testid="toggle-order-book-btn"
          >
            <div className="flex items-center gap-2 font-display font-semibold text-sm">
              <BookOpen className="h-4 w-4 text-primary" /> Order Book ({symbolToPair(symbol)})
              <Badge variant="outline" className="text-[10px] font-mono">
                {bookData?.source ? formatFeedLabel(bookData.source) : "On-demand"}
              </Badge>
            </div>
            {bookOpen ? <ChevronUp className="h-4 w-4 text-muted-foreground" /> : <ChevronDown className="h-4 w-4 text-muted-foreground" />}
          </button>
          {bookOpen ? (
            <div className="border-t border-border p-4 space-y-2 text-xs">
              <div className="flex justify-between items-center text-[11px] text-muted-foreground">
                <span>Real exchange depth snapshot (never simulated)</span>
                <Button variant="ghost" size="sm" className="h-6 px-2" onClick={loadOrderBook} disabled={bookBusy}>
                  <RefreshCw className={`h-3 w-3 ${bookBusy ? "animate-spin" : ""}`} />
                </Button>
              </div>
              {bookBusy && !bookData ? (
                <Skeleton className="h-40 w-full" />
              ) : !bookData?.available ? (
                <div className="py-6 text-center text-muted-foreground">
                  {bookData?.reason || "Order book unavailable for this pair."}
                </div>
              ) : (
                <div className="grid grid-cols-2 gap-3 font-mono tabular-nums text-[11px]">
                  <div>
                    <div className="flex justify-between text-[10px] uppercase text-muted-foreground pb-1 border-b border-border/50">
                      <span>Bid Price</span><span>Qty</span>
                    </div>
                    {(bookData.bids || []).slice(0, 10).map(([p, q], i) => (
                      <div key={i} className="relative flex justify-between py-0.5 px-1">
                        <div className="absolute inset-y-0 right-0 bg-[hsl(var(--up))]/12" style={{ width: `${Math.min(100, (q / maxBidQty) * 100)}%` }} />
                        <span className="relative text-[hsl(var(--up))]">{formatQuotePrice(p, symbol)}</span>
                        <span className="relative text-muted-foreground">{formatCompact(q)}</span>
                      </div>
                    ))}
                  </div>
                  <div>
                    <div className="flex justify-between text-[10px] uppercase text-muted-foreground pb-1 border-b border-border/50">
                      <span>Ask Price</span><span>Qty</span>
                    </div>
                    {(bookData.asks || []).slice(0, 10).map(([p, q], i) => (
                      <div key={i} className="relative flex justify-between py-0.5 px-1">
                        <div className="absolute inset-y-0 left-0 bg-[hsl(var(--down))]/12" style={{ width: `${Math.min(100, (q / maxAskQty) * 100)}%` }} />
                        <span className="relative text-[hsl(var(--down))]">{formatQuotePrice(p, symbol)}</span>
                        <span className="relative text-muted-foreground">{formatCompact(q)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ) : null}
        </div>

        {/* Recent Trades */}
        <div className="rounded-xl border border-border bg-card overflow-hidden" data-testid="recent-trades-panel">
          <button
            type="button"
            onClick={() => setTradesOpen((v) => !v)}
            className="w-full px-4 py-3 flex items-center justify-between gap-2 hover:bg-muted/20 transition-colors"
            data-testid="toggle-recent-trades-btn"
          >
            <div className="flex items-center gap-2 font-display font-semibold text-sm">
              <ArrowLeftRight className="h-4 w-4 text-primary" /> Recent Trades ({symbolToPair(symbol)})
              <Badge variant="outline" className="text-[10px] font-mono">
                {tradesData?.source ? formatFeedLabel(tradesData.source) : "On-demand"}
              </Badge>
            </div>
            {tradesOpen ? <ChevronUp className="h-4 w-4 text-muted-foreground" /> : <ChevronDown className="h-4 w-4 text-muted-foreground" />}
          </button>
          {tradesOpen ? (
            <div className="border-t border-border p-4 space-y-2 text-xs">
              <div className="flex justify-between items-center text-[11px] text-muted-foreground">
                <span>Verified exchange trade tape (never simulated)</span>
                <Button variant="ghost" size="sm" className="h-6 px-2" onClick={loadTrades} disabled={tradesBusy}>
                  <RefreshCw className={`h-3 w-3 ${tradesBusy ? "animate-spin" : ""}`} />
                </Button>
              </div>
              {tradesBusy && !tradesData ? (
                <Skeleton className="h-40 w-full" />
              ) : !tradesData?.available ? (
                <div className="py-6 text-center text-muted-foreground">
                  {tradesData?.reason || "Recent trades unavailable for this pair."}
                </div>
              ) : (
                <div className="max-h-56 overflow-y-auto font-mono tabular-nums text-[11px]">
                  <div className="grid grid-cols-3 text-[10px] uppercase text-muted-foreground pb-1 border-b border-border/50">
                    <span>Price</span><span className="text-right">Qty</span><span className="text-right">Time</span>
                  </div>
                  {(tradesData.trades || []).map((tr) => (
                    <div key={tr.id} className="grid grid-cols-3 py-0.5">
                      <span className={tr.side === "sell" ? "text-[hsl(var(--down))]" : "text-[hsl(var(--up))]"}>
                        {formatQuotePrice(tr.price, symbol)}
                      </span>
                      <span className="text-right text-foreground">{formatCompact(tr.qty)}</span>
                      <span className="text-right text-muted-foreground">
                        {new Date(tr.time).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false })}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}

function IntelStat({ label, value, mono }) {
  return (
    <div className="rounded-lg border border-border/60 bg-background/40 px-3 py-2">
      <div className="text-[10px] uppercase tracking-wider text-muted-foreground truncate">{label}</div>
      <div className={`text-foreground font-semibold mt-0.5 truncate ${mono ? "font-mono tabular-nums" : ""}`}>{value || "—"}</div>
    </div>
  );
}
