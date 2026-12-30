import React, { useEffect, useState } from "react";
import { Sparkles, AlertTriangle, Clock, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import { formatQuotePrice, symbolToPair, formatFeedLabel } from "@/lib/format";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";

const DEMO_PAIRS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BTCINR"];

function deriveAnalysis(sym, ind) {
  const price = Number(ind?.price || 0);
  const rsi = Number(ind?.rsi_14 ?? ind?.rsi ?? 50);
  const sma20 = Number(ind?.sma_20 || price);
  const ema12 = Number(ind?.ema_12 || price);
  const ema26 = Number(ind?.ema_26 || price);
  const macdHist = Number(ind?.macd_hist || 0);
  const atrPct = Number(ind?.atr_pct || 1.8);

  let score = 50;
  if (price > sma20) score += 12;
  else score -= 12;
  if (ema12 > ema26) score += 12;
  else score -= 10;
  if (macdHist > 0) score += 10;
  else score -= 10;
  if (rsi > 72) score -= 22;
  else if (rsi < 30) score += 10;
  else if (rsi >= 45 && rsi <= 65) score += 8;

  score = Math.max(15, Math.min(92, Math.round(score)));
  const classification = rsi > 72 ? "CAUTION / WAIT" : score >= 66 ? "BULLISH BIAS" : score <= 38 ? "BEARISH BIAS" : "NEUTRAL / WAIT";
  const risk = atrPct > 4 || rsi > 72 || rsi < 28 ? "Elevated" : atrPct > 2.2 ? "Moderate" : "Measured";
  const slPct = Math.max(1.5, Math.min(6, atrPct * 1.35));
  const tpPct = slPct * 2.0;

  return {
    symbol: sym,
    price,
    rsi,
    sma20,
    emaTrend: ema12 >= ema26 ? "EMA12 > EMA26 (Bullish)" : "EMA12 < EMA26 (Bearish)",
    macdState: macdHist >= 0 ? "Positive histogram" : "Negative histogram",
    score,
    classification,
    risk,
    stopLoss: price * (1 - slPct / 100),
    takeProfit: price * (1 + tpPct / 100),
    explanation: `Price (${formatQuotePrice(price, sym)}) is ${price >= sma20 ? "above" : "below"} SMA20 (${formatQuotePrice(sma20, sym)}) with RSI at ${rsi.toFixed(1)} and ${macdHist >= 0 ? "positive" : "negative"} MACD momentum. Analytical reading only — verify with full risk checks before trading.`,
  };
}

export function AISignalDemo() {
  const [sym, setSym] = useState("BTCUSDT");
  const [analysis, setAnalysis] = useState(null);
  const [source, setSource] = useState("");
  const [updatedAt, setUpdatedAt] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(false);
    api
      .get("/market/klines", {
        params: { symbol: sym, interval: "1h", limit: 60, with_indicators: true },
      })
      .then(({ data }) => {
        if (!active) return;
        if (!data?.indicators?.price) {
          setError(true);
          return;
        }
        setAnalysis(deriveAnalysis(sym, data.indicators));
        setSource(data.source || "live");
        setUpdatedAt(new Date());
      })
      .catch(() => {
        if (active) setError(true);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [sym]);

  const badgeClass =
    analysis?.classification === "BULLISH BIAS"
      ? "text-[hsl(var(--up))] border-[hsl(var(--up))]/40 bg-[hsl(var(--up))]/10"
      : analysis?.classification === "BEARISH BIAS"
        ? "text-[hsl(var(--down))] border-[hsl(var(--down))]/40 bg-[hsl(var(--down))]/10"
        : "text-[hsl(var(--warning))] border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10";

  return (
    <div className="rounded-2xl border border-border bg-card p-5 sm:p-6 space-y-4" data-testid="landing-ai-signal-demo">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3.5">
        <div className="flex items-center gap-2">
          <div className="h-8 w-8 rounded-lg bg-primary/15 border border-primary/30 flex items-center justify-center">
            <Sparkles className="h-4 w-4 text-primary" />
          </div>
          <div>
            <div className="font-display font-semibold text-sm">Live Technical Signal Preview</div>
            <div className="text-[11px] text-muted-foreground">
              {source ? `Derived from ${formatFeedLabel(source)} 1h candles` : "Real-time indicator readout"} · Not financial advice
            </div>
          </div>
        </div>
        <div className="flex flex-wrap gap-1">
          {DEMO_PAIRS.map((p) => (
            <button
              key={p}
              type="button"
              onClick={() => setSym(p)}
              className={`px-2.5 py-1 rounded-md text-[11px] font-mono transition-colors ${
                sym === p
                  ? "bg-primary text-primary-foreground font-semibold"
                  : "bg-background/50 border border-border/70 text-muted-foreground hover:text-foreground"
              }`}
            >
              {p.endsWith("INR") ? p : p.replace("USDT", "")}
            </button>
          ))}
        </div>
      </div>

      {loading ? (
        <div className="space-y-3 py-2">
          <Skeleton className="h-7 w-48" />
          <Skeleton className="h-20 w-full" />
        </div>
      ) : error || !analysis ? (
        <div className="rounded-lg border border-border/70 bg-background/40 p-5 text-xs text-muted-foreground text-center">
          Live indicator feed is temporarily unavailable. Open the AI Signals Desk after signing in to run full LLM analysis.
        </div>
      ) : (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="text-xs text-muted-foreground font-mono">Trading Pair</div>
              <div className="text-lg font-display font-semibold flex items-center gap-2">
                {symbolToPair(analysis.symbol)}
                <Badge variant="outline" className={`font-mono text-[11px] ${badgeClass}`}>
                  {analysis.classification}
                </Badge>
              </div>
            </div>
            <div className="text-right">
              <div className="text-xs text-muted-foreground">Analytical Score (Not a Guarantee)</div>
              <div className="font-mono text-2xl font-bold text-primary tabular-nums">{analysis.score}/100</div>
            </div>
          </div>

          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
            <MetricBox label="RSI (14)" value={analysis.rsi.toFixed(1)} />
            <MetricBox label="EMA Cross" value={analysis.emaTrend.split("(")[0].trim()} />
            <MetricBox label="MACD" value={analysis.macdState} />
            <MetricBox label="Volatility Risk" value={analysis.risk} />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 rounded-lg border border-border/70 bg-background/40 p-3 text-xs font-mono">
            <div>
              <span className="text-muted-foreground block text-[10px] uppercase">Reference Price</span>
              <span className="text-foreground font-semibold">{formatQuotePrice(analysis.price, analysis.symbol)}</span>
            </div>
            <div>
              <span className="text-muted-foreground block text-[10px] uppercase">Illustrative SL (ATR)</span>
              <span className="text-[hsl(var(--down))] font-semibold">{formatQuotePrice(analysis.stopLoss, analysis.symbol)}</span>
            </div>
            <div>
              <span className="text-muted-foreground block text-[10px] uppercase">Illustrative TP (2R)</span>
              <span className="text-[hsl(var(--up))] font-semibold">{formatQuotePrice(analysis.takeProfit, analysis.symbol)}</span>
            </div>
          </div>

          <p className="text-xs text-muted-foreground leading-relaxed">{analysis.explanation}</p>

          <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-border/60 text-[11px] text-muted-foreground">
            <span className="inline-flex items-center gap-1.5">
              <ShieldCheck className="h-3.5 w-3.5 text-primary" />
              Analytical confidence score ≠ guaranteed profit probability.
            </span>
            {updatedAt ? (
              <span className="inline-flex items-center gap-1 font-mono">
                <Clock className="h-3 w-3" /> {updatedAt.toLocaleTimeString()}
              </span>
            ) : null}
          </div>
        </div>
      )}

      <div className="flex items-start gap-2 rounded-lg border border-[hsl(var(--warning))]/30 bg-[hsl(var(--warning))]/10 px-3 py-2 text-[11px] text-muted-foreground">
        <AlertTriangle className="h-3.5 w-3.5 text-[hsl(var(--warning))] shrink-0 mt-0.5" />
        <span>
          This preview displays live indicator calculations for illustration. Full dual-LLM signals (Claude + Gemini) and 5-agent circuit breaker evaluations run inside the SignalForge workspace.
        </span>
      </div>
    </div>
  );
}

function MetricBox({ label, value }) {
  return (
    <div className="rounded-lg border border-border/60 bg-background/35 px-3 py-2">
      <div className="text-[10px] uppercase tracking-wider text-muted-foreground">{label}</div>
      <div className="font-mono font-semibold text-foreground mt-0.5 truncate">{value}</div>
    </div>
  );
}
