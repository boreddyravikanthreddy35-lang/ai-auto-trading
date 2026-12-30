import React, { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import {
  TrendingUp,
  Sparkles,
  FlaskConical,
  Wallet,
  Bell,
  ArrowRight,
  Activity,
  Bot,
  BarChart2,
  Check,
  Menu,
  X,
  Clock,
  ShieldCheck,
  ChartCandlestick,
  ChartArea,
} from "lucide-react";

import { api } from "@/lib/api";
import { formatQuotePrice, formatPercent, formatCompact, clsxColor, symbolToPair, formatFeedLabel } from "@/lib/format";
import { useAuth } from "@/context/AuthContext";
import { useLiveMarket } from "@/hooks/useLiveMarket";
import { PriceChart, DayRangeBar, MarketChangeBarChart, Sparkline } from "@/components/Charts";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { AISignalDemo } from "@/components/landing/AISignalDemo";
import { DemoTradingSection } from "@/components/landing/DemoTradingSection";
import {
  WhyChooseSection,
  SecurityTrustSection,
  FaqSection,
  LandingFooter,
} from "@/components/landing/LandingSections";

const PREVIEW_SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BTCINR", "ETHINR"];
const FEED_USDT = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT"];
const FEED_INR = ["BTCINR", "ETHINR", "SOLINR", "BNBINR", "XRPINR", "ADAINR"];
const ALL_FEED_SYMBOLS = [...FEED_USDT, ...FEED_INR];

const SECTION_LINKS = [
  { id: "markets", label: "Live Markets" },
  { id: "capabilities", label: "Features" },
  { id: "workflow", label: "How It Works" },
  { id: "pricing", label: "Pricing" },
  { id: "faq", label: "FAQ" },
];

const FEATURES = [
  {
    title: "SignalForge Pulse & Pro Charts",
    icon: Activity,
    desc: "Switch seamlessly between SignalForge Pulse baseline curves, Pro candlesticks, OHLC bars, and bar-by-bar % change momentum histograms with live exchange ticks.",
  },
  {
    title: "Dual-LLM Signal Desk",
    icon: Sparkles,
    desc: "Run market structure through Claude Sonnet 4.5 and Gemini 2.5 Pro side by side — complete with confidence breakdowns, entry, stop-loss, and take-profit.",
  },
  {
    title: "Five-Agent Risk Guardrails",
    icon: Bot,
    desc: "Evaluates Trend, Liquidity, Volume, Sentiment, and Risk circuits before approving entries so elevated-risk setups are flagged or blocked.",
  },
  {
    title: "Strategy Backtesting",
    icon: FlaskConical,
    desc: "Simulate SMA crossovers, RSI mean reversion, and MACD strategies over real historical candles with equity curves, metrics, and trade logs.",
  },
  {
    title: "Verified Gateway Wallet",
    icon: Wallet,
    desc: "Double-entry ledger wallet funded via Razorpay (UPI/Cards/NetBanking), Cashfree, and Stripe Checkout — with HMAC-SHA256 webhook verification.",
  },
  {
    title: "Trading Activity & Price Alerts",
    icon: Bell,
    desc: "Monitor key Global USDT & India INR pairs, active trades, order history, realized P&L, and notifications when price targets trigger.",
  },
];

const WORKFLOW_STEPS = [
  {
    step: "01",
    title: "Create Your Account",
    desc: "Sign up with email or Google in seconds. Start immediately in Paper Trading mode with a simulated balance — no exchange keys required.",
  },
  {
    step: "02",
    title: "Analyze Markets with AI",
    desc: "Inspect live exchange prices, candlestick charts, momentum bar graphs, technical indicators, and dual-LLM trade intelligence breakdowns.",
  },
  {
    step: "03",
    title: "Backtest Strategies and Trade",
    desc: "Validate rules on historical candles first. Live exchange execution requires separate API setup (withdrawals disabled), risk limits, and explicit confirmation.",
  },
];

// Matches backend/services/plans.py exactly — zero invented discounts or benefits
const PLANS = [
  {
    id: "free",
    name: "Free",
    usd: 0,
    inr: 0,
    description: "Get started with core signals",
    limitNote: "5 AI signals/day · 0 live bots",
    items: [
      "5 AI signals / day",
      "Claude OR Gemini per signal",
      "$10,000 paper trading account",
      "Trading Activity & price alerts",
      "Basic strategy backtesting",
    ],
  },
  {
    id: "pro",
    name: "Pro",
    usd: 19,
    inr: 1672,
    popular: true,
    description: "For active traders who want AI at scale",
    limitNote: "100 AI signals/day · 3 AI bots",
    items: [
      "100 AI signals / day",
      "Both Claude & Gemini side-by-side",
      "3 AI trading bots",
      "Chat with AI Analyst (unlimited)",
      "Backtesting + saved strategy presets",
    ],
  },
  {
    id: "elite",
    name: "Elite",
    usd: 49,
    inr: 4312,
    description: "For power users — unlimited AI + testnet",
    limitNote: "Unlimited signals · Unlimited bots",
    items: [
      "Unlimited AI signals",
      "Unlimited AI trading bots",
      "Binance testnet execution",
      "Priority chat with AI Analyst",
      "All future features included",
    ],
  },
];

export default function LandingPage() {
  const { user } = useAuth();
  const live = useLiveMarket({ symbols: ALL_FEED_SYMBOLS, intervalMs: 3500 });

  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [activeSection, setActiveSection] = useState("");
  const [previewSym, setPreviewSym] = useState("BTCUSDT");
  const [heroChartType, setHeroChartType] = useState("candles");
  const [candles, setCandles] = useState([]);
  const [snapshotQuote, setSnapshotQuote] = useState("USDT");
  const [sparkMap, setSparkMap] = useState({});
  const [billingCurrency, setBillingCurrency] = useState("USD");
  const [billingCycle, setBillingCycle] = useState("monthly");

  useEffect(() => {
    let active = true;
    setCandles([]);
    api
      .get("/market/klines", {
        params: { symbol: previewSym, interval: "15m", limit: 60, live: true },
      })
      .then(({ data }) => {
        if (active) setCandles(data?.candles || []);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [previewSym]);

  // Fetch real 7d sparklines from /market/overview once (no fake trend lines)
  useEffect(() => {
    let active = true;
    api
      .get("/market/overview", { params: { per_page: 25 } })
      .then(({ data }) => {
        if (!active) return;
        const map = {};
        for (const c of data?.coins || []) {
          if (c.symbol && c.sparkline_in_7d?.price?.length) {
            map[c.symbol.toLowerCase()] = c.sparkline_in_7d.price;
          }
        }
        setSparkMap(map);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  // Scroll-spy for sticky navbar active indicator (clears at top hero)
  useEffect(() => {
    const updateActive = () => {
      if (window.scrollY < 260) {
        setActiveSection("");
        return;
      }
      let current = "";
      for (const s of SECTION_LINKS) {
        const el = document.getElementById(s.id);
        if (el && el.getBoundingClientRect().top <= 160) {
          current = s.id;
        }
      }
      setActiveSection(current);
    };
    updateActive();
    window.addEventListener("scroll", updateActive, { passive: true });
    return () => window.removeEventListener("scroll", updateActive);
  }, []);

  const tickers = useMemo(() => live.tickers || [], [live.tickers]);
  const activeTicker = live.bySymbol?.[previewSym] || null;
  const snapshotTickers = useMemo(() => {
    const want = snapshotQuote === "INR" ? FEED_INR : FEED_USDT;
    return want.map((sym) => live.bySymbol?.[sym]).filter(Boolean);
  }, [live.bySymbol, snapshotQuote]);
  const updatedTimeText = live.timestamp
    ? new Date(live.timestamp).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })
    : null;

  return (
    <div className="min-h-screen bg-background text-foreground overflow-x-hidden" data-testid="landing-page">
      {/* Sticky Navigation Bar */}
      <header className="sticky top-0 z-40 border-b border-border/70 bg-background/90 backdrop-blur-md">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
          <Link to="/" className="flex items-center gap-2.5 shrink-0" data-testid="landing-brand">
            <div className="h-9 w-9 rounded-lg bg-primary/15 border border-primary/30 flex items-center justify-center">
              <TrendingUp className="h-5 w-5 text-primary" />
            </div>
            <div className="leading-tight">
              <div className="font-display font-semibold text-lg tracking-tight">SignalForge</div>
              <div className="text-[10px] uppercase tracking-widest text-muted-foreground hidden sm:block">
                AI Crypto Analytics
              </div>
            </div>
          </Link>

          <nav className="hidden lg:flex items-center gap-1 text-sm" aria-label="Main navigation">
            {SECTION_LINKS.map((link) => {
              const active = activeSection === link.id;
              return (
                <a
                  key={link.id}
                  href={`#${link.id}`}
                  className={`px-3 py-1.5 rounded-md transition-colors ${
                    active
                      ? "text-primary bg-primary/10 font-medium"
                      : "text-muted-foreground hover:text-foreground hover:bg-muted/40"
                  }`}
                >
                  {link.label}
                </a>
              );
            })}
          </nav>

          <div className="hidden md:flex items-center gap-2 shrink-0">
            {user ? (
              <>
                <Link to="/live-market">
                  <Button variant="ghost" size="sm" data-testid="landing-live-market-btn">
                    <Activity className="h-4 w-4 mr-1.5 text-[hsl(var(--up))]" /> Live Markets
                  </Button>
                </Link>
                <Link to="/dashboard">
                  <Button size="sm" data-testid="landing-dashboard-btn">
                    Open Dashboard <ArrowRight className="h-4 w-4 ml-1" />
                  </Button>
                </Link>
              </>
            ) : (
              <>
                <Link to="/login">
                  <Button variant="ghost" size="sm" data-testid="landing-login-btn">Login</Button>
                </Link>
                <Link to="/signup">
                  <Button size="sm" data-testid="landing-signup-btn">
                    Sign Up <ArrowRight className="h-3.5 w-3.5 ml-1" />
                  </Button>
                </Link>
                <Link to="/dashboard">
                  <Button variant="outline" size="sm" data-testid="landing-dashboard-btn">
                    Dashboard
                  </Button>
                </Link>
              </>
            )}
          </div>

          {/* Mobile Hamburger Menu Button */}
          <button
            type="button"
            className="md:hidden inline-flex items-center justify-center h-9 w-9 rounded-lg border border-border bg-card text-foreground"
            onClick={() => setMobileNavOpen((v) => !v)}
            aria-label={mobileNavOpen ? "Close navigation menu" : "Open navigation menu"}
            aria-expanded={mobileNavOpen}
            data-testid="landing-mobile-menu-btn"
          >
            {mobileNavOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
          </button>
        </div>

        {/* Mobile Dropdown Navigation */}
        {mobileNavOpen ? (
          <div className="md:hidden border-t border-border bg-card px-4 py-4 space-y-3">
            <nav className="flex flex-col space-y-1 text-sm">
              {SECTION_LINKS.map((link) => (
                <a
                  key={link.id}
                  href={`#${link.id}`}
                  onClick={() => setMobileNavOpen(false)}
                  className="px-3 py-2 rounded-lg text-muted-foreground hover:text-foreground hover:bg-muted/40"
                >
                  {link.label}
                </a>
              ))}
            </nav>
            <div className="pt-2 border-t border-border flex flex-col gap-2">
              {user ? (
                <Link to="/dashboard" onClick={() => setMobileNavOpen(false)}>
                  <Button className="w-full">Open Dashboard</Button>
                </Link>
              ) : (
                <>
                  <Link to="/signup" onClick={() => setMobileNavOpen(false)}>
                    <Button className="w-full">Get Started Free</Button>
                  </Link>
                  <Link to="/login" onClick={() => setMobileNavOpen(false)}>
                    <Button variant="outline" className="w-full">Login</Button>
                  </Link>
                </>
              )}
            </div>
          </div>
        ) : null}
      </header>

      <main>
        {/* Hero Section with Live Terminal Preview */}
        <section className="relative overflow-hidden border-b border-border/50">
          <div className="absolute inset-0 hero-glow pointer-events-none" />
          <div className="relative max-w-7xl mx-auto px-4 sm:px-6 pt-12 pb-14 lg:pt-20 lg:pb-20">
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 items-center">
              {/* Hero Left */}
              <motion.div
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.4, ease: "easeOut" }}
                className="lg:col-span-6"
              >
                <Badge className="mb-5 bg-primary/10 text-primary border-primary/30 px-3 py-1" variant="outline">
                  <Sparkles className="h-3.5 w-3.5 mr-1.5" />
                  Live Exchange Data · Dual-LLM Analysis · Risk Guardrails
                </Badge>

                <h1 className="font-display font-semibold text-3xl sm:text-5xl lg:text-[3.25rem] leading-[1.08] tracking-tight">
                  Trade Smarter with AI-Powered Crypto Analytics
                </h1>

                <p className="mt-5 text-base md:text-lg text-muted-foreground leading-relaxed max-w-xl">
                  Analyze live cryptocurrency markets, discover AI-powered trading insights,
                  backtest strategies, and manage risk from one intelligent trading platform.
                </p>

                <div className="mt-8 flex flex-wrap items-center gap-3">
                  <Link to={user ? "/dashboard" : "/signup"}>
                    <Button size="lg" className="h-11 px-6" data-testid="hero-cta-primary">
                      {user ? "Open Dashboard" : "Get Started Free"} <ArrowRight className="h-4 w-4 ml-1.5" />
                    </Button>
                  </Link>
                  <a href="#markets">
                    <Button size="lg" variant="outline" className="h-11 px-6" data-testid="hero-cta-markets">
                      <BarChart2 className="h-4 w-4 mr-1.5" /> Explore Live Markets
                    </Button>
                  </a>
                </div>

                <div className="mt-8 grid grid-cols-2 sm:grid-cols-4 gap-3 pt-6 border-t border-border/60 text-xs">
                  <div>
                    <div className="font-mono font-semibold text-base text-foreground">1,000+ Pairs</div>
                    <div className="text-muted-foreground mt-0.5">Global &amp; India INR</div>
                  </div>
                  <div>
                    <div className="font-mono font-semibold text-base text-foreground">2 LLMs</div>
                    <div className="text-muted-foreground mt-0.5">Claude + Gemini</div>
                  </div>
                  <div>
                    <div className="font-mono font-semibold text-base text-foreground">5 Agents</div>
                    <div className="text-muted-foreground mt-0.5">Risk circuit checks</div>
                  </div>
                  <div>
                    <div className="font-mono font-semibold text-base text-foreground">3 Gateways</div>
                    <div className="text-muted-foreground mt-0.5">Razorpay · Cashfree · Stripe</div>
                  </div>
                </div>
              </motion.div>

              {/* Hero Right: Upgraded Live Terminal Preview */}
              <motion.div
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.45, delay: 0.06 }}
                className="lg:col-span-6"
              >
                <div className="rounded-2xl border border-border bg-card/95 shadow-2xl p-4 sm:p-5 space-y-3.5" data-testid="landing-live-terminal">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
                    <div className="flex items-center gap-2">
                      <span
                        className={`h-2.5 w-2.5 rounded-full ${
                          activeTicker ? "bg-[hsl(var(--up))] animate-pulse" : "bg-[hsl(var(--warning))]"
                        }`}
                      />
                      <span className="font-display font-semibold text-sm">
                        {activeTicker ? "Live Market Preview" : "Connecting to Feed"}
                      </span>
                      {live.source ? (
                        <Badge variant="outline" className="text-[10px] uppercase font-mono">
                          {formatFeedLabel(live.source)}
                        </Badge>
                      ) : null}
                    </div>
                    <div className="flex items-center gap-1 flex-wrap">
                      {PREVIEW_SYMBOLS.map((sym) => (
                        <button
                          key={sym}
                          type="button"
                          onClick={() => setPreviewSym(sym)}
                          className={`px-2 py-1 rounded text-[11px] font-mono transition-colors ${
                            previewSym === sym
                              ? "bg-primary text-primary-foreground font-semibold"
                              : "text-muted-foreground hover:text-foreground hover:bg-muted/50"
                          }`}
                        >
                          {sym.endsWith("INR") ? sym : sym.replace("USDT", "")}
                        </button>
                      ))}
                    </div>
                  </div>

                  {activeTicker ? (
                    <div className="space-y-3">
                      <div className="flex items-baseline justify-between flex-wrap gap-2">
                        <div>
                          <div className="text-xs text-muted-foreground font-mono">
                            {activeTicker.name} ({symbolToPair(activeTicker.symbol)})
                          </div>
                          <div className="font-mono tabular-nums text-2xl sm:text-3xl font-bold mt-0.5">
                            {formatQuotePrice(activeTicker.price, activeTicker.symbol)}
                          </div>
                        </div>
                        <div className="text-right font-mono tabular-nums">
                          <div className={`text-sm font-semibold ${clsxColor(activeTicker.price_change_percent)}`}>
                            {activeTicker.price_change >= 0 ? "+" : ""}
                            {formatQuotePrice(activeTicker.price_change, activeTicker.symbol)} ({formatPercent(activeTicker.price_change_percent)})
                          </div>
                          <div className="text-[11px] text-muted-foreground">
                            Vol: {formatCompact(activeTicker.volume_24h)}
                          </div>
                        </div>
                      </div>

                      <DayRangeBar
                        low={activeTicker.low_24h}
                        high={activeTicker.high_24h}
                        current={activeTicker.price}
                        open={activeTicker.open_price}
                        symbol={activeTicker.symbol}
                      />
                    </div>
                  ) : (
                    <div className="h-20 rounded-lg bg-muted/30 animate-pulse" />
                  )}

                  <div className="flex items-center justify-between gap-2 text-[11px]">
                    <div className="inline-flex rounded-md border border-border bg-background/50 p-0.5">
                      <button
                        type="button"
                        onClick={() => setHeroChartType("candles")}
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded ${
                          heroChartType === "candles" ? "bg-primary/15 text-primary font-medium" : "text-muted-foreground"
                        }`}
                      >
                        <ChartCandlestick className="h-3 w-3" /> Candles
                      </button>
                      <button
                        type="button"
                        onClick={() => setHeroChartType("area")}
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded ${
                          heroChartType === "area" ? "bg-primary/15 text-primary font-medium" : "text-muted-foreground"
                        }`}
                      >
                        <ChartArea className="h-3 w-3" /> Area
                      </button>
                    </div>
                    {updatedTimeText ? (
                      <span className="inline-flex items-center gap-1 text-muted-foreground font-mono">
                        <Clock className="h-3 w-3" /> Updated {updatedTimeText}
                      </span>
                    ) : null}
                  </div>

                  <div className="rounded-xl border border-border/70 bg-background/40 p-2">
                    {candles.length ? (
                      <PriceChart
                        candles={candles}
                        height={215}
                        showVolume={true}
                        chartType={heroChartType}
                        baselinePrice={activeTicker?.open_price}
                        livePrice={activeTicker?.price}
                        fitTrigger={`landing:${previewSym}:${heroChartType}`}
                      />
                    ) : (
                      <div className="h-[215px] flex items-center justify-center text-xs text-muted-foreground">
                        {live.error ? "Live candle feed temporarily unavailable" : "Connecting to live market stream…"}
                      </div>
                    )}
                  </div>

                  <div className="pt-1">
                    <div className="text-[11px] uppercase tracking-wider text-muted-foreground mb-1">
                      Live 24h % Momentum Comparison
                    </div>
                    <MarketChangeBarChart
                      tickers={tickers.filter((t) => t.quote === "USDT").slice(0, 6)}
                      selectedSymbol={previewSym}
                      onSelectSymbol={setPreviewSym}
                      height={120}
                    />
                  </div>
                </div>
              </motion.div>
            </div>
          </div>
        </section>

        {/* Live Market Snapshot */}
        <section id="markets" className="max-w-7xl mx-auto px-4 sm:px-6 py-14">
          <div className="flex flex-wrap items-end justify-between gap-4 mb-6">
            <div>
              <div className="text-xs uppercase tracking-wider text-primary font-semibold">Real-Time Pulse</div>
              <h2 className="font-display font-semibold text-2xl md:text-3xl tracking-tight mt-1">
                Live Market Snapshot
              </h2>
              {updatedTimeText ? (
                <div className="text-xs text-muted-foreground mt-1 font-mono flex items-center gap-1.5">
                  <Clock className="h-3 w-3" /> Last updated: {updatedTimeText}
                </div>
              ) : null}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div className="inline-flex rounded-lg border border-border bg-card p-0.5 text-xs">
                {["USDT", "INR"].map((q) => (
                  <button
                    key={q}
                    type="button"
                    onClick={() => setSnapshotQuote(q)}
                    className={`px-3 py-1 rounded-md font-mono font-medium transition-colors ${
                      snapshotQuote === q ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {q === "INR" ? "₹ INR" : "$ USDT"}
                  </button>
                ))}
              </div>
              <Link to={user ? "/live-market" : "/signup"}>
                <Button variant="outline" size="sm">
                  View Full Live Market <ArrowRight className="h-3.5 w-3.5 ml-1" />
                </Button>
              </Link>
            </div>
          </div>

          {live.error && !snapshotTickers.length ? (
            <div className="rounded-xl border border-border bg-card p-8 text-center text-sm text-muted-foreground">
              Live exchange feeds are temporarily unreachable. We never display simulated prices as live data.
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
              {(snapshotTickers.length ? snapshotTickers : Array.from({ length: 6 })).map((t, idx) =>
                t ? (
                  <div
                    key={t.symbol}
                    role="button"
                    tabIndex={0}
                    onClick={() => setPreviewSym(t.symbol)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        setPreviewSym(t.symbol);
                      }
                    }}
                    aria-label={`Preview ${t.name} (${symbolToPair(t.symbol)}) chart`}
                    className={`rounded-xl border bg-card p-4 hover:border-primary/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary transition-colors cursor-pointer ${
                      previewSym === t.symbol ? "border-primary/50" : "border-border"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="font-display font-semibold truncate">{t.name}</div>
                        <div className="text-xs text-muted-foreground font-mono">{symbolToPair(t.symbol)}</div>
                      </div>
                      <Badge variant="outline" className={`font-mono ${clsxColor(t.price_change_percent)}`}>
                        {formatPercent(t.price_change_percent)}
                      </Badge>
                    </div>
                    <div className="mt-3 flex items-end justify-between gap-3">
                      <div>
                        <div className="font-mono tabular-nums text-xl font-semibold">
                          {formatQuotePrice(t.price, t.symbol)}
                        </div>
                        <div className="text-[11px] text-muted-foreground font-mono mt-0.5">
                          Vol {formatCompact(t.volume_24h)}
                        </div>
                      </div>
                      {sparkMap[t.base] ? (
                        <Sparkline
                          points={sparkMap[t.base]}
                          stroke={t.price_change_percent >= 0 ? "hsl(152 62% 45%)" : "hsl(0 72% 52%)"}
                          width={76}
                          height={28}
                        />
                      ) : null}
                    </div>
                  </div>
                ) : (
                  <div key={idx} className="h-28 rounded-xl border border-border bg-card animate-pulse" />
                )
              )}
            </div>
          )}
        </section>

        {/* Why Choose SignalForge */}
        <WhyChooseSection />

        {/* AI Trading Capabilities + Live Signal Preview */}
        <section id="capabilities" className="max-w-7xl mx-auto px-4 sm:px-6 py-14 border-t border-border/60 space-y-8">
          <div className="max-w-2xl">
            <div className="text-xs uppercase tracking-wider text-primary font-semibold">AI Trading Capabilities</div>
            <h2 className="font-display font-semibold text-2xl md:text-3xl tracking-tight mt-1">
              Built for active crypto analysis, testing, and risk-guarded workflows.
            </h2>
            <p className="text-sm text-muted-foreground mt-2">
              Every module below is implemented in SignalForge today — from live charting to multi-gateway billing.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {FEATURES.map((f, i) => {
              const Icon = f.icon;
              return (
                <motion.div
                  key={f.title}
                  initial={{ opacity: 0, y: 8 }}
                  whileInView={{ opacity: 1, y: 0 }}
                  viewport={{ once: true, amount: 0.25 }}
                  transition={{ duration: 0.28, delay: i * 0.03 }}
                  className="rounded-xl border border-border bg-card p-5 hover:border-primary/35 transition-colors"
                >
                  <div className="h-10 w-10 rounded-lg bg-primary/10 border border-primary/20 flex items-center justify-center">
                    <Icon className="h-5 w-5 text-primary" />
                  </div>
                  <h3 className="mt-4 font-display font-semibold text-base">{f.title}</h3>
                  <p className="mt-1.5 text-sm text-muted-foreground leading-relaxed">{f.desc}</p>
                </motion.div>
              );
            })}
          </div>

          <AISignalDemo />
        </section>

        {/* Interactive Demo Trading */}
        <DemoTradingSection isAuthenticated={Boolean(user)} />

        {/* How It Works */}
        <section id="workflow" className="max-w-7xl mx-auto px-4 sm:px-6 py-14 border-t border-border/60">
          <div className="max-w-2xl mb-8">
            <div className="text-xs uppercase tracking-wider text-primary font-semibold">How It Works</div>
            <h2 className="font-display font-semibold text-2xl md:text-3xl tracking-tight mt-1">
              From market signal to risk-checked execution in three steps
            </h2>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {WORKFLOW_STEPS.map((w) => (
              <div key={w.step} className="rounded-xl border border-border bg-card p-6 relative">
                <div className="font-mono text-xs font-semibold text-primary">STEP {w.step}</div>
                <h3 className="mt-2 font-display font-semibold text-lg">{w.title}</h3>
                <p className="mt-2 text-sm text-muted-foreground leading-relaxed">{w.desc}</p>
              </div>
            ))}
          </div>
          <div className="mt-4 flex items-center gap-2 text-xs text-muted-foreground">
            <ShieldCheck className="h-4 w-4 text-primary shrink-0" />
            <span>
              Live exchange trading requires API keys with withdrawals disabled, backend risk validation, and explicit confirmation inside Settings.
            </span>
          </div>
        </section>

        {/* Security & Trust */}
        <SecurityTrustSection />

        {/* Pricing Section */}
        <section id="pricing" className="max-w-7xl mx-auto px-4 sm:px-6 py-14 border-t border-border/60">
          <div className="flex flex-wrap items-end justify-between gap-4 mb-8">
            <div>
              <div className="text-xs uppercase tracking-wider text-primary font-semibold">Transparent Plans</div>
              <h2 className="font-display font-semibold text-2xl md:text-3xl tracking-tight mt-1">
                Start free, scale when ready
              </h2>
              <p className="text-xs text-muted-foreground mt-1">
                Cancel anytime before renewal. Supported gateways: Razorpay (INR), Cashfree (INR), and Stripe (USD).
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div className="inline-flex rounded-lg border border-border bg-card p-0.5 text-xs">
                {["USD", "INR"].map((cur) => (
                  <button
                    key={cur}
                    type="button"
                    onClick={() => setBillingCurrency(cur)}
                    className={`px-2.5 py-1 rounded-md font-mono transition-colors ${
                      billingCurrency === cur ? "bg-primary text-primary-foreground" : "text-muted-foreground"
                    }`}
                  >
                    {cur}
                  </button>
                ))}
              </div>
              <div className="inline-flex rounded-lg border border-border bg-card p-0.5 text-xs">
                {["monthly", "yearly"].map((cyc) => (
                  <button
                    key={cyc}
                    type="button"
                    onClick={() => setBillingCycle(cyc)}
                    className={`px-2.5 py-1 rounded-md capitalize transition-colors ${
                      billingCycle === cyc ? "bg-muted text-foreground font-medium" : "text-muted-foreground"
                    }`}
                  >
                    {cyc}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {billingCycle === "yearly" ? (
            <div className="mb-4 rounded-lg border border-primary/30 bg-primary/10 px-4 py-2 text-xs text-muted-foreground">
              Annual discounted billing is not yet active — plans below show exact current monthly billing rates.
            </div>
          ) : null}

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {PLANS.map((p) => (
              <div
                key={p.id}
                className={`rounded-xl border bg-card p-6 flex flex-col ${
                  p.popular ? "border-primary/60 ring-1 ring-primary/30" : "border-border"
                }`}
              >
                <div className="flex items-center justify-between">
                  <div className="font-display font-semibold text-lg">{p.name}</div>
                  {p.popular ? <Badge className="bg-primary text-primary-foreground">Popular</Badge> : null}
                </div>
                <p className="text-xs text-muted-foreground mt-1">{p.description}</p>
                <div className="mt-4 font-display text-3xl font-bold font-mono tabular-nums">
                  {billingCurrency === "INR" ? `₹${p.inr.toLocaleString("en-IN")}` : `$${p.usd}`}
                  <span className="text-xs font-sans font-normal text-muted-foreground ml-1.5">/month</span>
                </div>
                <div className="text-[11px] font-mono text-primary mt-1">{p.limitNote}</div>
                <ul className="mt-4 space-y-2 text-sm flex-1">
                  {p.items.map((item) => (
                    <li key={item} className="flex items-center gap-2 text-muted-foreground">
                      <Check className="h-4 w-4 text-primary shrink-0" />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
                <Link to={user ? "/pricing" : "/signup"} className="mt-5">
                  <Button variant={p.popular ? "default" : "outline"} className="w-full" size="sm">
                    {user ? "Select Plan" : p.usd === 0 ? "Start Free" : `Choose ${p.name}`}
                  </Button>
                </Link>
              </div>
            ))}
          </div>
        </section>

        {/* FAQ */}
        <FaqSection />

        {/* Final Call to Action */}
        <section className="max-w-7xl mx-auto px-4 sm:px-6 pb-20">
          <div className="relative overflow-hidden rounded-2xl border border-border bg-card p-8 md:p-12">
            <div className="absolute inset-0 hero-glow pointer-events-none" />
            <div className="relative flex flex-col md:flex-row items-start md:items-center justify-between gap-6">
              <div>
                <h2 className="font-display font-semibold text-2xl md:text-3xl tracking-tight">
                  Ready to Make Smarter Trading Decisions?
                </h2>
                <p className="mt-2 text-muted-foreground max-w-xl text-sm md:text-base">
                  Explore live markets, analyze AI-powered insights, and test your strategies with SignalForge.
                </p>
              </div>
              <div className="flex flex-wrap gap-3">
                <Link to="/dashboard">
                  <Button size="lg" data-testid="cta-bottom-dashboard">
                    Open Dashboard <ArrowRight className="h-4 w-4 ml-1" />
                  </Button>
                </Link>
                <Link to="/pricing">
                  <Button size="lg" variant="outline">
                    Explore Pricing
                  </Button>
                </Link>
              </div>
            </div>
          </div>
        </section>
      </main>

      <LandingFooter />
    </div>
  );
}
