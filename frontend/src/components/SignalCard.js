import React, { useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  TrendingUp, TrendingDown, Minus, Copy, Sparkles,
  ChevronDown, ChevronUp, AlertCircle, CheckCircle2,
  Activity, BarChart2, Zap, Brain, ShieldAlert, Clock,
  Target, Ban, Cpu,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { formatQuotePrice } from "@/lib/format";
import { toast } from "sonner";
import { ChatDrawer } from "@/components/ChatDrawer";

const actionColors = {
  BUY:  { bg: "bg-[hsl(var(--success))]/12", border: "border-[hsl(var(--success))]/40", text: "text-[hsl(var(--success))]", icon: TrendingUp },
  SELL: { bg: "bg-[hsl(var(--danger))]/12",  border: "border-[hsl(var(--danger))]/40",  text: "text-[hsl(var(--danger))]",  icon: TrendingDown },
  HOLD: { bg: "bg-muted/60",                  border: "border-border",                   text: "text-muted-foreground",       icon: Minus },
};

const riskColors = {
  low:    "bg-[hsl(var(--success))]/12 text-[hsl(var(--success))] border-[hsl(var(--success))]/30",
  medium: "bg-[hsl(var(--warning))]/12 text-[hsl(var(--warning))] border-[hsl(var(--warning))]/30",
  high:   "bg-[hsl(var(--danger))]/12 text-[hsl(var(--danger))] border-[hsl(var(--danger))]/30",
};

const modeBadge = {
  LIVE_LLM: { label: "LIVE LLM", cls: "text-[hsl(var(--up))] border-[hsl(var(--up))]/40 bg-[hsl(var(--up))]/10" },
  CALIBRATED_QUANT_ML: { label: "CALIBRATED ML", cls: "text-primary border-primary/40 bg-primary/10" },
  QUANT_FALLBACK: { label: "QUANT FALLBACK", cls: "text-[hsl(var(--warning))] border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10" },
};

function confidenceLabel(c) {
  const p = Math.round((c || 0) * 100);
  if (p >= 90) return { p, label: "Very Strong", color: "text-[hsl(var(--success))]" };
  if (p >= 75) return { p, label: "Strong", color: "text-[hsl(var(--success))]" };
  if (p >= 60) return { p, label: "Moderate", color: "text-[hsl(var(--success))]" };
  if (p >= 40) return { p, label: "Neutral", color: "text-[hsl(var(--warning))]" };
  return { p, label: "Weak", color: "text-[hsl(var(--danger))]" };
}

function copy(value, name) {
  try {
    navigator.clipboard.writeText(String(value));
    toast.success(`${name} copied`);
  } catch { /* no-op */ }
}

// ── Native-currency, flat-key Indicator Parser ───────────────────────────────
function parseIndicators(indicators = {}, symbol = "") {
  const items = [];
  const price = Number(indicators.price ?? indicators.close ?? indicators.current_price ?? 0);
  const px = (v) => formatQuotePrice(Number(v), symbol);

  const rsi = indicators.rsi ?? indicators.rsi_14 ?? indicators.RSI;
  if (rsi != null) {
    const num = Number(typeof rsi === "object" ? rsi.value ?? 50 : rsi);
    if (!Number.isNaN(num)) {
      let status, why, color;
      if (num < 30)       { status = "Oversold";   color = "up";      why = `RSI ${num.toFixed(1)} — deeply oversold zone; rebound probability rises if support holds.`; }
      else if (num < 45)  { status = "Weak";       color = "neutral"; why = `RSI ${num.toFixed(1)} — soft momentum; look for confirmation above 45–50 before chasing.`; }
      else if (num < 55)  { status = "Neutral";    color = "neutral"; why = `RSI ${num.toFixed(1)} — balanced momentum with no extreme pressure.`; }
      else if (num < 70)  { status = "Bullish";    color = "up";      why = `RSI ${num.toFixed(1)} — constructive bullish momentum without being overbought.`; }
      else                { status = "Overbought"; color = "down";    why = `RSI ${num.toFixed(1)} — overbought (>70); elevated pullback / profit-taking risk.`; }
      items.push({ label: "RSI (14)", value: num.toFixed(1), status, why, color });
    }
  }

  const macdHist = indicators.macd_hist ?? (typeof indicators.macd === "object" ? indicators.macd?.histogram ?? indicators.macd?.hist : null);
  if (macdHist != null && !Number.isNaN(Number(macdHist))) {
    const h = Number(macdHist);
    const bull = h > 0;
    items.push({
      label: "MACD Histogram",
      value: `${h >= 0 ? "+" : ""}${h.toPrecision(4)}`,
      status: h === 0 ? "Flat" : bull ? "Bullish" : "Bearish",
      color: h === 0 ? "neutral" : bull ? "up" : "down",
      why: bull ? "MACD line holds above signal line — upward momentum expanding." : "MACD line sits below signal line — bearish momentum pressure.",
    });
  }

  const sma20 = Number(indicators.sma20 ?? indicators.sma_20 ?? 0);
  const sma50 = Number(indicators.sma50 ?? indicators.sma_50 ?? 0);
  if (sma20 > 0 && price > 0) {
    const above = price > sma20;
    items.push({
      label: "SMA 20",
      value: px(sma20),
      status: above ? "Above" : "Below",
      color: above ? "up" : "down",
      why: `Price (${px(price)}) is ${above ? "above" : "below"} SMA20 (${px(sma20)}) — ${above ? "short-term buyers in control." : "short-term trend remains weak."}`,
    });
  }
  if (sma50 > 0 && price > 0) {
    const above = price > sma50;
    items.push({
      label: "SMA 50",
      value: px(sma50),
      status: above ? "Above" : "Below",
      color: above ? "up" : "down",
      why: `Price (${px(price)}) is ${above ? "above" : "below"} SMA50 (${px(sma50)}) — ${above ? "broader structure supports upside." : "overhead supply caps rallies."}`,
    });
  }

  const ema12 = Number(indicators.ema12 ?? indicators.ema_12 ?? 0);
  const ema26 = Number(indicators.ema26 ?? indicators.ema_26 ?? 0);
  if (ema12 > 0 && ema26 > 0) {
    const bull = ema12 > ema26;
    items.push({
      label: "EMA 12 / 26",
      value: `${bull ? ">" : "<"}`,
      status: bull ? "Bullish Cross" : "Bearish Cross",
      color: bull ? "up" : "down",
      why: `EMA12 (${px(ema12)}) vs EMA26 (${px(ema26)}) confirms ${bull ? "upward" : "downward"} trend slope.`,
    });
  }

  const adx = Number(indicators.adx_14 ?? indicators.adx ?? 0);
  const pdi = Number(indicators.plus_di ?? 0);
  const mdi = Number(indicators.minus_di ?? 0);
  if (adx > 0) {
    const strong = adx >= 22;
    const bull = pdi >= mdi;
    items.push({
      label: "ADX (14)",
      value: adx.toFixed(1),
      status: strong ? (bull ? "Strong Up" : "Strong Down") : "Ranging",
      color: strong ? (bull ? "up" : "down") : "neutral",
      why: `ADX ${adx.toFixed(1)} (+DI ${pdi.toFixed(1)} / -DI ${mdi.toFixed(1)}) — ${strong ? "directional trend strength active." : "weak trend; choppy range likely."}`,
    });
  }

  const bbU = Number(indicators.bb_upper ?? 0);
  const bbL = Number(indicators.bb_lower ?? 0);
  if (bbU > bbL && price > 0) {
    const pctB = ((price - bbL) / (bbU - bbL)) * 100;
    const status = pctB < 18 ? "Lower Band" : pctB > 85 ? "Upper Band" : "Mid-Band";
    items.push({
      label: "Bollinger %B",
      value: `${pctB.toFixed(0)}%`,
      status,
      color: pctB < 18 ? "up" : pctB > 85 ? "down" : "neutral",
      why: `Range ${px(bbL)} – ${px(bbU)}. ${pctB > 85 ? "Stretched near resistance band." : pctB < 18 ? "Near lower support band." : "Balanced inside volatility channel."}`,
    });
  }

  const vr = Number(indicators.volume_ratio ?? 0);
  if (vr > 0) {
    items.push({
      label: "Volume Ratio",
      value: `${vr.toFixed(2)}x`,
      status: vr >= 1.3 ? "Expansion" : vr < 0.8 ? "Thin" : "Normal",
      color: vr >= 1.3 ? "up" : vr < 0.8 ? "neutral" : "neutral",
      why: vr >= 1.3 ? "Above-average volume confirms conviction behind the move." : vr < 0.8 ? "Low volume increases fake-breakout risk." : "Normal market participation vs 20-bar average.",
    });
  }

  const vwap = Number(indicators.vwap ?? 0);
  if (vwap > 0 && price > 0) {
    const above = price > vwap;
    items.push({
      label: "VWAP",
      value: px(vwap),
      status: above ? "Above" : "Below",
      color: above ? "up" : "down",
      why: `Price is ${above ? "above" : "below"} window VWAP (${px(vwap)}).`,
    });
  }

  return items;
}

// ── 3-Way Reasons Card (BUY vs HOLD vs SELL) ─────────────────────────────────
function ReasonsComparisonCard({ signal }) {
  const buy = signal?.reasons_to_buy || [];
  const hold = signal?.reasons_to_hold || [];
  const sell = signal?.reasons_to_sell || [];
  if (!buy.length && !hold.length && !sell.length) return null;

  return (
    <div className="mt-4 space-y-2">
      <div className="text-[10px] uppercase tracking-widest text-muted-foreground font-semibold">
        Complete Reasons: Why BUY vs HOLD vs SELL
      </div>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5 text-xs">
        <ReasonColumn title="Reasons to BUY" tone="up" items={buy} icon={TrendingUp} />
        <ReasonColumn title="Reasons to HOLD / Wait" tone="warn" items={hold} icon={Minus} />
        <ReasonColumn title="Reasons to SELL / Caution" tone="down" items={sell} icon={TrendingDown} />
      </div>
    </div>
  );
}

function ReasonColumn({ title, tone, items, icon: Icon }) {
  const cls =
    tone === "up"
      ? "border-[hsl(var(--success))]/35 bg-[hsl(var(--success))]/5"
      : tone === "down"
        ? "border-[hsl(var(--danger))]/35 bg-[hsl(var(--danger))]/5"
        : "border-[hsl(var(--warning))]/35 bg-[hsl(var(--warning))]/5";
  const headCls =
    tone === "up"
      ? "text-[hsl(var(--success))]"
      : tone === "down"
        ? "text-[hsl(var(--danger))]"
        : "text-[hsl(var(--warning))]";
  return (
    <div className={`rounded-lg border p-3 space-y-2 ${cls}`}>
      <div className={`text-[11px] font-semibold uppercase tracking-wider flex items-center gap-1.5 ${headCls}`}>
        <Icon className="h-3.5 w-3.5 shrink-0" /> {title}
      </div>
      <ul className="space-y-1.5 text-[11px] text-muted-foreground leading-relaxed">
        {items.length ? items.map((pt, i) => <li key={i}>• {pt}</li>) : <li>—</li>}
      </ul>
    </div>
  );
}

// ── Trade Plan & Invalidation Triggers ───────────────────────────────────────
function TradePlanCard({ signal }) {
  const tp = signal?.trade_plan;
  const inv = signal?.invalidation_triggers || [];
  if (!tp && !inv.length) return null;

  return (
    <div className="mt-4 grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
      {tp ? (
        <div className="rounded-lg border border-primary/30 bg-primary/5 p-3 space-y-1.5">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-primary flex items-center gap-1.5">
            <Target className="h-3.5 w-3.5" /> Execution Trade Plan
          </div>
          <div className="text-[11px] space-y-1 text-muted-foreground">
            {tp.entry_zone ? <div><strong className="text-foreground">Entry Zone:</strong> <span className="font-mono">{tp.entry_zone}</span></div> : null}
            {tp.stop_loss_rule ? <div><strong className="text-foreground">Stop-Loss:</strong> <span className="font-mono">{tp.stop_loss_rule}</span></div> : null}
            {tp.tp1 ? <div><strong className="text-foreground">Target 1 (TP1):</strong> <span className="font-mono">{tp.tp1}</span></div> : null}
            {tp.tp2 ? <div><strong className="text-foreground">Target 2 (TP2):</strong> <span className="font-mono">{tp.tp2}</span></div> : null}
            {tp.risk_sizing ? <div><strong className="text-foreground">Position Sizing:</strong> {tp.risk_sizing}</div> : null}
          </div>
        </div>
      ) : null}

      {inv.length ? (
        <div className="rounded-lg border border-[hsl(var(--danger))]/30 bg-[hsl(var(--danger))]/5 p-3 space-y-1.5">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-[hsl(var(--danger))] flex items-center gap-1.5">
            <Ban className="h-3.5 w-3.5" /> Invalidation Triggers
          </div>
          <ul className="space-y-1 text-[11px] text-muted-foreground leading-relaxed">
            {inv.map((t, i) => <li key={i}>• {t}</li>)}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

// ── Walk-Forward ML Calibration Panel ────────────────────────────────────────
function MlCalibrationCard({ ml }) {
  if (!ml || ml.status !== "CALIBRATED") return null;
  const pUp = Math.round((ml.prob_up || 0.5) * 100);
  const pDn = 100 - pUp;

  return (
    <div className="mt-4 rounded-xl border border-primary/30 bg-background/50 p-3.5 space-y-2.5 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 font-semibold text-[11px] uppercase tracking-wider text-primary">
          <Cpu className="h-3.5 w-3.5" /> Walk-Forward ML Calibration ({ml.train_samples}/{ml.oos_samples} Split)
        </div>
        <Badge variant="outline" className="font-mono text-[10px]">
          OOS Acc: {ml.oos_accuracy}% · Brier: {ml.brier_score}
        </Badge>
      </div>
      <div className="grid grid-cols-3 gap-2 font-mono text-[11px]">
        <div className="rounded border border-border/60 bg-card p-2">
          <div className="text-[10px] font-sans text-muted-foreground">ML Action</div>
          <div className="font-bold mt-0.5">{ml.ml_action}</div>
        </div>
        <div className="rounded border border-border/60 bg-card p-2">
          <div className="text-[10px] font-sans text-muted-foreground">P(Up {ml.horizon_bars} bars)</div>
          <div className="font-bold text-[hsl(var(--success))] mt-0.5">{pUp}%</div>
        </div>
        <div className="rounded border border-border/60 bg-card p-2">
          <div className="text-[10px] font-sans text-muted-foreground">P(Down {ml.horizon_bars} bars)</div>
          <div className="font-bold text-[hsl(var(--danger))] mt-0.5">{pDn}%</div>
        </div>
      </div>
      {ml.top_drivers?.length ? (
        <div className="flex flex-wrap gap-1.5 pt-1">
          {ml.top_drivers.map((d) => (
            <Badge key={d.feature} variant="outline" className="font-mono text-[10px]">
              {d.label}: {d.contribution >= 0 ? "+" : ""}{d.contribution} ({d.bias})
            </Badge>
          ))}
        </div>
      ) : null}
      <div className="text-[10px] text-muted-foreground leading-relaxed">{ml.note}</div>
    </div>
  );
}

// ── Full Explanation Drawer ──────────────────────────────────────────────────
function WhySection({ signal, indicators, symbol, action }) {
  const items = parseIndicators(indicators, symbol);
  const [open, setOpen] = useState(true);

  return (
    <div className="mt-4 rounded-xl border border-border/70 bg-background/40 overflow-hidden">
      <button
        onClick={() => setOpen((o) => !o)}
        className="w-full flex items-center justify-between px-4 py-3 hover:bg-muted/20 transition-colors"
      >
        <div className="flex items-center gap-2">
          <Sparkles className="h-3.5 w-3.5 text-primary" />
          <span className="text-xs font-semibold uppercase tracking-wider text-foreground">
            Full Analysis &amp; Technical Breakdown — Why {action}?
          </span>
        </div>
        {open ? <ChevronUp className="h-4 w-4 text-muted-foreground" /> : <ChevronDown className="h-4 w-4 text-muted-foreground" />}
      </button>

      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            key="why"
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.22 }}
            className="overflow-hidden"
          >
            <div className="px-4 pb-4 space-y-4">
              <p className="text-sm text-foreground/90 leading-relaxed border-l-2 border-primary/50 pl-3">
                {signal.detailed_explanation || signal.reasoning}
              </p>

              {items.length > 0 && (
                <div>
                  <div className="text-[10px] uppercase tracking-widest text-muted-foreground mb-2">
                    Live Indicator Breakdown ({symbol})
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                    {items.map((item, i) => <IndicatorRow key={i} {...item} />)}
                  </div>
                </div>
              )}

              {signal.key_factors?.length > 0 && (
                <div>
                  <div className="text-[10px] uppercase tracking-widest text-muted-foreground mb-2">
                    Key Factors Driving This Call
                  </div>
                  <ul className="space-y-1.5">
                    {signal.key_factors.map((f, i) => (
                      <li key={i} className="flex items-start gap-2 text-xs text-muted-foreground">
                        <CheckCircle2 className="h-3.5 w-3.5 mt-0.5 flex-shrink-0 text-primary/70" />
                        {f}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="rounded-lg border border-border/60 bg-muted/20 px-3 py-2.5 flex items-start gap-2">
                <ShieldAlert className={`h-4 w-4 mt-0.5 flex-shrink-0 ${signal.risk_level === "high" ? "text-[hsl(var(--danger))]" : signal.risk_level === "low" ? "text-[hsl(var(--success))]" : "text-[hsl(var(--warning))]"}`} />
                <div>
                  <div className="text-xs font-semibold capitalize mb-0.5">{signal.risk_level || "Medium"} Risk Profile</div>
                  <div className="text-xs text-muted-foreground">
                    {signal.risk_level === "high"
                      ? "High volatility expected. Keep position sizing conservative (max 0.5–1% account risk)."
                      : signal.risk_level === "low"
                        ? "Lower volatility profile. Standard sizing inside your risk plan applies."
                        : "Moderate risk. Respect the stop-loss level and avoid chasing sharp candles."}
                  </div>
                </div>
              </div>

              {signal.time_horizon && (
                <div className="flex items-center gap-2 text-xs text-muted-foreground">
                  <Clock className="h-3.5 w-3.5 flex-shrink-0" />
                  <span>
                    <span className="font-medium text-foreground capitalize">{signal.time_horizon}</span> time horizon —{" "}
                    {signal.time_horizon === "short"
                      ? "typically plays out within hours to 1–2 days"
                      : signal.time_horizon === "medium"
                        ? "typically plays out over several days to 1–2 weeks"
                        : "suited for multi-week to monthly positioning"}
                  </span>
                </div>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

function IndicatorRow({ label, value, status, why, color }) {
  const dotClass =
    color === "up" ? "bg-[hsl(var(--success))]" : color === "down" ? "bg-[hsl(var(--danger))]" : "bg-muted-foreground";
  const valClass =
    color === "up" ? "text-[hsl(var(--success))]" : color === "down" ? "text-[hsl(var(--danger))]" : "text-foreground";
  return (
    <div className="flex items-start gap-2.5 rounded-lg border border-border/50 bg-card/50 p-2.5">
      <div className={`mt-1.5 h-2 w-2 rounded-full flex-shrink-0 ${dotClass}`} />
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-xs font-semibold text-foreground">{label}</span>
          <span className={`text-xs font-mono ${valClass}`}>{value}</span>
          <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-muted text-muted-foreground">{status}</span>
        </div>
        <p className="text-[11px] text-muted-foreground mt-0.5 leading-relaxed">{why}</p>
      </div>
    </div>
  );
}

function ConfidenceBreakdownWidget({ signal }) {
  const [open, setOpen] = useState(false);
  const cb = signal.confidence_breakdown || {};
  const c = signal.confidence || 0.65;

  const dimensions = [
    { key: "technical_analysis", label: "Technical Analysis", weight: 25, val: cb.technical_analysis ?? c },
    { key: "market_structure", label: "Market Structure", weight: 20, val: cb.market_structure ?? c },
    { key: "volume", label: "Volume", weight: 15, val: cb.volume ?? c },
    { key: "smart_money", label: "On-chain / Smart Money", weight: 15, val: cb.smart_money ?? c },
    { key: "news_sentiment", label: "News Sentiment", weight: 10, val: cb.news_sentiment ?? c },
    { key: "ai_ml_prediction", label: "AI/ML Prediction", weight: 15, val: cb.ai_ml_prediction ?? c },
  ];

  return (
    <div className="mt-3 rounded-lg border border-border/70 bg-muted/20 p-3">
      <button
        onClick={() => setOpen((o) => !o)}
        className="w-full flex items-center justify-between text-xs text-foreground hover:text-primary transition-colors font-medium"
      >
        <div className="flex items-center gap-1.5">
          <Activity className="h-3.5 w-3.5 text-primary" />
          <span>Confidence Score Breakdown (100% Weighted)</span>
        </div>
        {open ? <ChevronUp className="h-3.5 w-3.5 text-muted-foreground" /> : <ChevronDown className="h-3.5 w-3.5 text-muted-foreground" />}
      </button>

      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.2 }}
            className="overflow-hidden"
          >
            <div className="mt-2.5 pt-2 border-t border-border/50 space-y-2.5">
              <p className="text-[11px] text-muted-foreground leading-relaxed">
                Analytical model strength — NOT a guaranteed probability of profit:
              </p>
              {dimensions.map((d) => {
                const pct = Math.round((d.val || 0) * 100);
                const contrib = ((pct * d.weight) / 100).toFixed(1);
                return (
                  <div key={d.key} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="text-foreground/90 font-medium">
                        {d.label} <span className="text-muted-foreground font-normal">({d.weight}%)</span>
                      </span>
                      <span className="font-mono text-[11px] tabular-nums">
                        <span className="text-foreground font-semibold">{pct}%</span>
                        <span className="text-muted-foreground ml-1.5">(+{contrib} pts)</span>
                      </span>
                    </div>
                    <Progress value={pct} className="h-1.5 bg-muted" />
                  </div>
                );
              })}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

function TradeIntelligenceWidget({ result, signal, symbol }) {
  const [open, setOpen] = useState(true);
  const intel = result?.trade_intelligence;
  const rawAgents = intel?.five_agents || intel?.agents || {};

  const agents = {
    trend: {
      title: "Trend Agent",
      question: rawAgents?.trend?.question || `Is ${symbol} trending UP or DOWN?`,
      score: rawAgents?.trend?.score ?? 50,
      status: rawAgents?.trend?.state || rawAgents?.trend?.status || "—",
      details: rawAgents?.trend?.rationale || rawAgents?.trend?.details || "",
    },
    liquidity: {
      title: "Liquidity Agent",
      question: rawAgents?.liquidity?.question || "Is order depth safe for entry?",
      score: rawAgents?.liquidity?.score ?? 50,
      status: rawAgents?.liquidity?.state || rawAgents?.liquidity?.status || "—",
      details: rawAgents?.liquidity?.rationale || rawAgents?.liquidity?.details || "",
    },
    volume: {
      title: "Volume Agent",
      question: rawAgents?.volume?.question || "Are traders confirming this move?",
      score: rawAgents?.volume?.score ?? 50,
      status: rawAgents?.volume?.state || rawAgents?.volume?.status || "—",
      details: rawAgents?.volume?.rationale || rawAgents?.volume?.details || "",
    },
    sentiment: {
      title: "Sentiment Agent",
      question: rawAgents?.sentiment?.question || "What is the current market tone?",
      score: rawAgents?.sentiment?.score ?? 50,
      status: rawAgents?.sentiment?.state || rawAgents?.sentiment?.status || "—",
      details: rawAgents?.sentiment?.rationale || rawAgents?.sentiment?.details || "",
    },
    risk: {
      title: "Risk Agent",
      question: rawAgents?.risk?.question || "Is reward worth the risk?",
      score: rawAgents?.risk?.score ?? 50,
      status: rawAgents?.risk?.state || "—",
      details: rawAgents?.risk?.rationale || (rawAgents?.risk?.rr_ratio ? `R:R 1:${rawAgents.risk.rr_ratio}` : ""),
    },
  };

  const decision = intel?.decision_engine || {
    trade_score: 50,
    verdict: signal.action === "HOLD" ? "WAIT" : "NO TRADE",
    reason: "Trade Intelligence preview pending.",
    circuit_breaker_tripped: false,
  };
  const regime = intel?.regime_detector?.regime;
  const strategy = intel?.strategy_selector?.strategy;
  const riskCheck = intel?.risk_execution_check || {};
  const guardrailChecks = riskCheck.checks || {};

  const isTrade = decision.verdict === "TRADE";
  const isNoTrade = decision.verdict === "NO TRADE";
  const verdictBg = isTrade
    ? "bg-[hsl(var(--success))]/15 border-[hsl(var(--success))]/40 text-[hsl(var(--success))]"
    : isNoTrade
      ? "bg-[hsl(var(--danger))]/15 border-[hsl(var(--danger))]/40 text-[hsl(var(--danger))]"
      : "bg-[hsl(var(--warning))]/15 border-[hsl(var(--warning))]/40 text-[hsl(var(--warning))]";

  return (
    <div className="mt-4 rounded-xl border border-border/80 bg-background/60 overflow-hidden shadow-sm">
      <button
        onClick={() => setOpen((o) => !o)}
        className="w-full flex items-center justify-between px-4 py-3 bg-muted/20 hover:bg-muted/30 transition-colors"
      >
        <div className="flex items-center gap-2 flex-wrap">
          <Brain className="h-4 w-4 text-primary" />
          <span className="text-xs font-semibold uppercase tracking-wider text-foreground">
            AI Trade Intelligence (5 Agents)
          </span>
          {regime ? <Badge variant="outline" className="text-[10px] font-mono">{regime}</Badge> : null}
          {strategy ? <span className="text-[10px] text-muted-foreground hidden sm:inline">· {strategy}</span> : null}
        </div>
        <div className="flex items-center gap-2">
          <Badge variant="outline" className={`text-[10px] font-semibold border ${verdictBg}`}>
            {decision.verdict} ({decision.trade_score}/100)
          </Badge>
          {open ? <ChevronUp className="h-4 w-4 text-muted-foreground" /> : <ChevronDown className="h-4 w-4 text-muted-foreground" />}
        </div>
      </button>

      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.22 }}
            className="overflow-hidden"
          >
            <div className="px-4 pb-4 pt-2 space-y-4">
              <div className={`p-3 rounded-lg border text-xs ${verdictBg} leading-relaxed flex items-start gap-2.5`}>
                <Zap className="h-4 w-4 mt-0.5 flex-shrink-0" />
                <div>
                  <div className="font-semibold uppercase tracking-wider text-[11px] mb-0.5 flex items-center gap-2 flex-wrap">
                    <span>Decision Engine Verdict: {decision.verdict}</span>
                    <span className="font-mono text-[11px]">({decision.trade_score}/100)</span>
                    {decision.six_tier_decision ? (
                      <Badge variant="outline" className="text-[9px] font-mono">{decision.six_tier_decision}</Badge>
                    ) : null}
                  </div>
                  <div>{decision.reason}</div>
                </div>
              </div>

              {decision.circuit_breaker_tripped && (
                <div className="p-3 rounded-lg border border-[hsl(var(--danger))]/50 bg-[hsl(var(--danger))]/10 text-xs text-[hsl(var(--danger))] flex items-start gap-2.5">
                  <ShieldAlert className="h-4 w-4 mt-0.5 flex-shrink-0" />
                  <div>
                    <div className="font-bold uppercase tracking-wider text-[11px] mb-0.5">
                      Risk Circuit Breaker Active — Trade Intercepted
                    </div>
                    <div className="text-[11px] leading-relaxed">{decision.circuit_breaker_reason}</div>
                  </div>
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
                <AgentCard title={agents.trend.title} icon={TrendingUp} {...agents.trend} />
                <AgentCard title={agents.liquidity.title} icon={Activity} {...agents.liquidity} />
                <AgentCard title={agents.volume.title} icon={BarChart2} {...agents.volume} />
                <AgentCard title={agents.sentiment.title} icon={Brain} {...agents.sentiment} />
                <AgentCard title={agents.risk.title} icon={ShieldAlert} {...agents.risk} />
              </div>

              <div className="rounded-lg border border-border/60 bg-muted/30 p-3">
                <div className="flex items-center justify-between text-xs mb-2">
                  <span className="font-semibold uppercase tracking-wider text-muted-foreground text-[10px]">
                    Pre-Execution Risk Guardrails
                  </span>
                  <Badge variant="outline" className={`text-[10px] ${riskCheck.status === "APPROVED" || isTrade ? "text-[hsl(var(--success))]" : "text-[hsl(var(--danger))]"}`}>
                    {riskCheck.status || (isTrade ? "APPROVED" : "BLOCKED")}
                  </Badge>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs">
                  <GuardrailCheck label="Max Position Size" ok={guardrailChecks.max_position_size_ok ?? guardrailChecks.max_position_size ?? true} />
                  <GuardrailCheck label="Stop Loss Set" ok={guardrailChecks.stop_loss_available ?? Boolean(signal.stop_loss)} />
                  <GuardrailCheck label="Take Profit Set" ok={guardrailChecks.take_profit_available ?? Boolean(signal.take_profit)} />
                  <GuardrailCheck label="Daily Loss Limit" ok={guardrailChecks.daily_loss_limit_ok ?? guardrailChecks.daily_loss_limit ?? true} />
                  <GuardrailCheck label="Volatility OK" ok={guardrailChecks.market_volatility_ok ?? guardrailChecks.market_volatility_acceptable ?? signal.risk_level !== "high"} />
                  <GuardrailCheck label="Balance Ready" ok={guardrailChecks.enough_balance_ok ?? guardrailChecks.enough_balance ?? true} />
                </div>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

function AgentCard({ title, icon: Icon, score, status, details, question }) {
  const scoreColor =
    score < 45 ? "text-[hsl(var(--danger))]" : score < 65 ? "text-[hsl(var(--warning))]" : "text-[hsl(var(--success))]";
  return (
    <div className="rounded-lg border border-border/60 bg-background/50 p-2.5 space-y-1">
      <div className="flex items-center justify-between text-xs">
        <div className="flex items-center gap-1.5 font-medium text-foreground">
          <Icon className="h-3.5 w-3.5 text-primary" />
          <span>{title}</span>
        </div>
        <span className={`font-mono font-bold ${scoreColor}`}>{score}/100</span>
      </div>
      {question && <p className="text-[9px] text-muted-foreground/75 italic">{question}</p>}
      <div className="flex items-center justify-between text-[11px] pt-0.5">
        <span className="text-muted-foreground font-semibold">{status}</span>
        <Progress value={score} className="w-16 h-1.5 bg-muted" />
      </div>
      {details && <p className="text-[10px] text-muted-foreground/85 leading-snug pt-0.5">{details}</p>}
    </div>
  );
}

function GuardrailCheck({ label, ok }) {
  return (
    <div className="flex items-center gap-1.5 text-[11px]">
      {ok ? (
        <CheckCircle2 className="h-3.5 w-3.5 text-[hsl(var(--success))] flex-shrink-0" />
      ) : (
        <AlertCircle className="h-3.5 w-3.5 text-[hsl(var(--danger))] flex-shrink-0" />
      )}
      <span className={ok ? "text-foreground/90" : "text-muted-foreground"}>{label}</span>
    </div>
  );
}

// ── Main SignalCard ──────────────────────────────────────────────────────────
export function SignalCard({ result, symbol, timeframe, signalId, indicators, className = "" }) {
  if (result?.error) {
    return (
      <div data-testid="signal-card-error" className={`rounded-xl border border-[hsl(var(--danger))]/40 bg-card p-5 ${className}`}>
        <div className="flex items-start gap-2">
          <Sparkles className="h-4 w-4 text-[hsl(var(--danger))]" />
          <div className="font-semibold">{result.model_display} — error</div>
        </div>
        <div className="mt-2 text-sm text-muted-foreground">{result.error}</div>
      </div>
    );
  }

  const s = result?.signal;
  if (!s) return null;

  const cfg = actionColors[s.action] || actionColors.HOLD;
  const ActionIcon = cfg.icon;
  const conf = confidenceLabel(s.confidence);
  const mb = modeBadge[result.model_mode] || null;
  const indicatorData = indicators || result?.indicators || {};

  return (
    <motion.div
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.22, ease: "easeOut" }}
      data-testid="signal-card"
      className={`rounded-xl border border-border bg-card shadow-[0_1px_0_hsl(var(--border)/0.6),0_18px_50px_hsl(220_18%_2%_/_0.35)] p-5 ${className}`}
    >
      {/* Header */}
      <div className="flex items-start justify-between gap-3 flex-wrap">
        <div>
          <div className="flex items-center gap-2 flex-wrap">
            <div className="font-display font-semibold text-base">{symbol}</div>
            <span className="text-xs text-muted-foreground uppercase">{timeframe}</span>
            {mb ? <Badge variant="outline" className={`text-[9px] font-mono ${mb.cls}`}>{mb.label}</Badge> : null}
          </div>
          <div className="mt-1 text-xs text-muted-foreground">
            Model: <span className="text-foreground font-medium">{result.model_display}</span>
          </div>
        </div>
        <Badge variant="outline" className={`border ${riskColors[s.risk_level] || riskColors.medium}`} data-testid="signal-risk-pill">
          {(s.risk_level || "medium").toUpperCase()} RISK
        </Badge>
      </div>

      {/* Action + Confidence */}
      <div className="mt-5 space-y-2">
        <div className="flex items-center gap-4">
          <div
            data-testid="signal-action-badge"
            className={`inline-flex items-center gap-2 rounded-full px-5 py-2.5 text-sm font-semibold uppercase tracking-wide border ${cfg.bg} ${cfg.border} ${cfg.text}`}
          >
            <ActionIcon className="h-4 w-4" />
            {s.action}
          </div>
          <div className="flex-1">
            <div className="flex items-center justify-between text-xs">
              <span className="text-muted-foreground font-medium">Signal Confidence Score</span>
              <span className="font-mono tabular-nums font-semibold" data-testid="signal-confidence-meter">
                <span>{conf.p}%</span>
                <span className={`ml-1 font-sans ${conf.color}`}>({conf.label})</span>
              </span>
            </div>
            <Progress value={conf.p} className="mt-1.5 h-2" />
          </div>
        </div>
        <ConfidenceBreakdownWidget signal={s} />
      </div>

      {/* Price Levels (Native Quote Currency: ₹ for INR, $ for USDT) */}
      <div className="mt-5 grid grid-cols-1 sm:grid-cols-3 gap-3">
        <Level label="Entry"       value={s.entry_price} symbol={symbol} onCopy={() => copy(s.entry_price, "Entry")}       testId="signal-entry-value" />
        <Level label="Stop Loss"   value={s.stop_loss}   symbol={symbol} onCopy={() => copy(s.stop_loss, "Stop Loss")}     testId="signal-stop-loss-value" />
        <Level label="Take Profit" value={s.take_profit} symbol={symbol} onCopy={() => copy(s.take_profit, "Take Profit")} testId="signal-take-profit-value" />
      </div>

      {/* Complete 3-Way Reasons: BUY vs HOLD vs SELL */}
      <ReasonsComparisonCard signal={s} />

      {/* Execution Plan + Invalidation Triggers */}
      <TradePlanCard signal={s} />

      {/* Walk-Forward ML Calibration */}
      <MlCalibrationCard ml={result?.ml_calibration} />

      {/* AI Trade Intelligence Engine (5 Agents) */}
      <TradeIntelligenceWidget result={result} signal={s} symbol={symbol} />

      {/* Full Technical Breakdown */}
      <WhySection signal={s} indicators={indicatorData} symbol={symbol} action={s.action} />

      {/* Indicator summary (compact) */}
      {s.indicator_summary ? (
        <div className="mt-3 text-xs text-muted-foreground">
          <span className="uppercase tracking-wider mr-1">Summary:</span>
          <span className="text-foreground/90 font-mono text-[11px]">{s.indicator_summary}</span>
        </div>
      ) : null}

      {/* Footer */}
      <div className="mt-4 flex items-center justify-between text-xs text-muted-foreground gap-3 flex-wrap">
        <span className="uppercase tracking-wider">
          Horizon: <span className="text-foreground">{s.time_horizon}</span>
        </span>
        {signalId ? (
          <ChatDrawer signalId={signalId} triggerLabel="Ask AI follow-up" triggerVariant="outline" />
        ) : null}
      </div>
    </motion.div>
  );
}

function Level({ label, value, symbol, onCopy, testId }) {
  return (
    <div className="rounded-lg border border-border bg-background/40 px-3 py-2.5">
      <div className="flex items-center justify-between">
        <span className="text-[11px] uppercase tracking-wider text-muted-foreground">{label}</span>
        {value ? (
          <button onClick={onCopy} className="text-muted-foreground/70 hover:text-foreground" aria-label={`Copy ${label}`}>
            <Copy className="h-3 w-3" />
          </button>
        ) : null}
      </div>
      <div data-testid={testId} className="mt-1 font-mono tabular-nums text-base font-semibold">
        {value ? formatQuotePrice(value, symbol) : "—"}
      </div>
    </div>
  );
}

export function SignalCardSkeleton() {
  return (
    <div className="rounded-xl border border-border bg-card p-5 space-y-4 animate-pulse">
      <div className="flex items-center gap-3">
        <div className="h-10 w-24 bg-muted rounded-full" />
        <div className="h-3 flex-1 bg-muted rounded" />
      </div>
      <div className="grid grid-cols-3 gap-3">
        <div className="h-14 bg-muted rounded" />
        <div className="h-14 bg-muted rounded" />
        <div className="h-14 bg-muted rounded" />
      </div>
      <div className="h-24 bg-muted rounded-xl" />
      <div className="h-3 bg-muted rounded w-2/3" />
      <div className="h-3 bg-muted rounded" />
    </div>
  );
}
