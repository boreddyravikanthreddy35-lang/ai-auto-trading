import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import {
  FlaskConical,
  Play,
  Save,
  Star,
  Trash2,
  Copy,
  Pencil,
  Download,
  FileText,
  GitCompare,
  XCircle,
  ShieldCheck,
  AlertTriangle,
  CheckCircle2,
  TrendingUp,
  History,
  Info,
} from "lucide-react";
import {
  AreaChart,
  Area,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  ReferenceLine,
  Legend,
} from "recharts";
import { api, getErrorMessage } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { formatUSD, formatINR, formatPercent, clsxColor, shortDate } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
  DialogFooter,
} from "@/components/ui/dialog";
import { ErrorState, EmptyState } from "@/components/States";
import { CoinSelector } from "@/components/CoinSelector";
import { PriceChart } from "@/components/Charts";

const FALLBACK_STRATEGIES = [
  { value: "sma_crossover", label: "SMA Crossover" },
  { value: "ema_crossover", label: "EMA Crossover" },
  { value: "rsi", label: "RSI Mean Reversion" },
  { value: "macd", label: "MACD Crossover" },
  { value: "bollinger_bands", label: "Bollinger Bands Strategy" },
  { value: "breakout", label: "Breakout (Donchian Channel)" },
  { value: "ai_signal", label: "AI Signal Ensemble" },
];

const TIMEFRAMES = ["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w"];
const COMPARE_COLORS = ["#22d3ee", "#22c55e", "#f59e0b", "#a78bfa", "#f472b6", "#fb7185"];

const FALLBACK_MARKETS = {
  crypto_global: {
    label: "Cryptocurrency (Global USDT)",
    currency: "USD",
    exchanges: [
      { id: "auto", label: "Auto (Bybit / Binance / KuCoin / Kraken)" },
      { id: "bybit", label: "Bybit Spot" },
      { id: "binance", label: "Binance Spot" },
      { id: "kucoin", label: "KuCoin Spot" },
      { id: "kraken", label: "Kraken Spot" },
    ],
    symbols: [
      { symbol: "BTCUSDT", name: "Bitcoin" },
      { symbol: "ETHUSDT", name: "Ethereum" },
      { symbol: "SOLUSDT", name: "Solana" },
      { symbol: "BNBUSDT", name: "BNB" },
    ],
  },
  crypto_india: {
    label: "Cryptocurrency (India INR)",
    currency: "INR",
    exchanges: [
      { id: "auto", label: "Auto (CoinDCX INR + Live FX fallback)" },
      { id: "coindcx", label: "CoinDCX Direct INR" },
    ],
    symbols: [
      { symbol: "BTCINR", name: "Bitcoin / INR" },
      { symbol: "ETHINR", name: "Ethereum / INR" },
      { symbol: "SOLINR", name: "Solana / INR" },
      { symbol: "POLINR", name: "Polygon / INR" },
    ],
  },
  indian_stocks: {
    label: "Indian Stocks (NSE / BSE)",
    currency: "INR",
    exchanges: [
      { id: "nse", label: "NSE India (Yahoo Finance .NS)" },
      { id: "bse", label: "BSE India (Yahoo Finance .BO)" },
    ],
    symbols: [
      { symbol: "RELIANCE.NS", name: "Reliance Industries" },
      { symbol: "TCS.NS", name: "Tata Consultancy Services" },
      { symbol: "HDFCBANK.NS", name: "HDFC Bank" },
      { symbol: "INFY.NS", name: "Infosys" },
      { symbol: "ICICIBANK.NS", name: "ICICI Bank" },
      { symbol: "SBIN.NS", name: "State Bank of India" },
      { symbol: "^NSEI", name: "NIFTY 50 Index" },
      { symbol: "^BSESN", name: "BSE SENSEX Index" },
    ],
  },
  global_equities: {
    label: "Global Stocks, ETFs & Commodities",
    currency: "USD",
    exchanges: [{ id: "yahoo", label: "US & Global Markets (Yahoo Finance)" }],
    symbols: [
      { symbol: "AAPL", name: "Apple Inc." },
      { symbol: "MSFT", name: "Microsoft Corp." },
      { symbol: "NVDA", name: "NVIDIA Corp." },
      { symbol: "TSLA", name: "Tesla Inc." },
      { symbol: "SPY", name: "SPDR S&P 500 ETF" },
      { symbol: "GC=F", name: "Gold Futures" },
    ],
  },
};

function fmtMoney(v, currency = "USD") {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
  return String(currency || "USD").toUpperCase() === "INR" ? formatINR(v) : formatUSD(v);
}

function isoDateDaysAgo(days) {
  const d = new Date(Date.now() - days * 86400 * 1000);
  return d.toISOString().slice(0, 10);
}

export default function BacktestPage() {
  const { user } = useAuth();
  const [metadata, setMetadata] = useState(null);

  // Configuration state
  const [marketType, setMarketType] = useState("crypto_global");
  const [exchange, setExchange] = useState("auto");
  const [symbol, setSymbol] = useState("BTCUSDT");
  const [customTicker, setCustomTicker] = useState("");
  const [interval, setInterval] = useState("1h");
  const [rangeMode, setRangeMode] = useState("candles"); // candles | dates
  const [limit, setLimit] = useState(500);
  const [startDate, setStartDate] = useState(() => isoDateDaysAgo(30));
  const [endDate, setEndDate] = useState(() => isoDateDaysAgo(0));

  const [currency, setCurrency] = useState("USD");
  const [initialCash, setInitialCash] = useState(10000);
  const [strategy, setStrategy] = useState("sma_crossover");

  // Strategy parameters
  const [fast, setFast] = useState(20);
  const [slow, setSlow] = useState(50);
  const [rsiPeriod, setRsiPeriod] = useState(14);
  const [oversold, setOversold] = useState(30);
  const [overbought, setOverbought] = useState(70);
  const [macdFast, setMacdFast] = useState(12);
  const [macdSlow, setMacdSlow] = useState(26);
  const [macdSignal, setMacdSignal] = useState(9);
  const [bbPeriod, setBbPeriod] = useState(20);
  const [bbStd, setBbStd] = useState(2.0);
  const [bbMode, setBbMode] = useState("mean_reversion");
  const [breakoutLookback, setBreakoutLookback] = useState(20);
  const [exitLookback, setExitLookback] = useState(10);
  const [aiMinScore, setAiMinScore] = useState(65);
  const [aiExitScore, setAiExitScore] = useState(42);

  // Execution cost & risk settings
  const [feePct, setFeePct] = useState(0.1);
  const [slippagePct, setSlippagePct] = useState(0.05);
  const [positionSizePct, setPositionSizePct] = useState(100);
  const [stopLossPct, setStopLossPct] = useState(0);
  const [takeProfitPct, setTakeProfitPct] = useState(0);
  const [riskPerTradePct, setRiskPerTradePct] = useState(0);
  const [maxOpenPositions, setMaxOpenPositions] = useState(1);

  // Run state & cancellation
  const [busy, setBusy] = useState(false);
  const [progressNote, setProgressNote] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const abortRef = useRef(null);
  const activeRunIdRef = useRef(null);

  // Presets & History & Comparison
  const [presets, setPresets] = useState([]);
  const [saveOpen, setSaveOpen] = useState(false);
  const [presetName, setPresetName] = useState("");
  const [editingPresetId, setEditingPresetId] = useState(null);
  const [history, setHistory] = useState([]);
  const [compareIds, setCompareIds] = useState([]);
  const [comparison, setComparison] = useState(null);
  const [tradeFilter, setTradeFilter] = useState("");
  const [activeTab, setActiveTab] = useState("equity");

  const marketsMap = metadata?.markets || FALLBACK_MARKETS;
  const activeMarket = marketsMap[marketType] || marketsMap.crypto_global;

  const strategyOptions = useMemo(() => {
    const serverStrats = metadata?.strategies;
    if (!serverStrats) return FALLBACK_STRATEGIES;
    return Object.entries(serverStrats).map(([value, info]) => ({
      value,
      label: info.name || value,
      category: info.category,
      description: info.description,
    }));
  }, [metadata]);

  const loadMetadata = useCallback(async () => {
    try {
      const { data } = await api.get("/backtest/metadata");
      setMetadata(data);
    } catch {
      /* fallback defaults remain active */
    }
  }, []);

  const loadPresets = useCallback(async () => {
    if (!user) {
      setPresets([]);
      return;
    }
    try {
      const { data } = await api.get("/presets");
      setPresets(data.presets || []);
    } catch {
      /* silent */
    }
  }, [user]);

  const loadHistory = useCallback(async () => {
    if (!user) {
      setHistory([]);
      return;
    }
    try {
      const { data } = await api.get("/backtest/history");
      setHistory(data.backtests || []);
    } catch {
      /* silent */
    }
  }, [user]);

  useEffect(() => {
    loadMetadata();
  }, [loadMetadata]);

  useEffect(() => {
    loadPresets();
    loadHistory();
  }, [loadPresets, loadHistory]);

  const handleMarketTypeChange = (nextType) => {
    setMarketType(nextType);
    const m = marketsMap[nextType] || FALLBACK_MARKETS[nextType];
    if (!m) return;
    setExchange(m.exchanges?.[0]?.id || "auto");
    setSymbol(m.symbols?.[0]?.symbol || "BTCUSDT");
    setCustomTicker("");
    const nextCurr = m.currency || "USD";
    setCurrency(nextCurr);
    if (nextCurr === "INR" && Number(initialCash) === 10000) {
      setInitialCash(100000);
    } else if (nextCurr === "USD" && Number(initialCash) === 100000) {
      setInitialCash(10000);
    }
    if (nextType === "indian_stocks" || nextType === "global_equities") {
      setInterval("1d");
      setStartDate(isoDateDaysAgo(365));
    } else if (interval === "1d" && rangeMode === "candles") {
      setInterval("1h");
    }
  };

  const handleStrategyChange = (nextStrat) => {
    setStrategy(nextStrat);
    if (nextStrat === "ema_crossover") {
      setFast(9);
      setSlow(21);
    } else if (nextStrat === "sma_crossover") {
      setFast(20);
      setSlow(50);
    }
  };

  const buildPayload = (includeRunId = true) => {
    const resolvedSymbol =
      (marketType === "indian_stocks" || marketType === "global_equities") && customTicker.trim()
        ? customTicker.trim().toUpperCase()
        : symbol;

    const payload = {
      market_type: marketType,
      exchange,
      symbol: resolvedSymbol,
      interval,
      strategy,
      initial_cash: Number(initialCash),
      currency,
      fee_pct: Number(feePct),
      fee_rate: Number(feePct) / 100,
      slippage_pct: Number(slippagePct),
      position_size_pct: Number(positionSizePct),
      stop_loss_pct: Number(stopLossPct),
      take_profit_pct: Number(takeProfitPct),
      risk_per_trade_pct: Number(riskPerTradePct),
      max_open_positions: Number(maxOpenPositions),
      limit: Number(limit),
    };
    if (includeRunId && activeRunIdRef.current) {
      payload.run_id = activeRunIdRef.current;
    }
    if (rangeMode === "dates") {
      payload.start_date = startDate;
      payload.end_date = endDate;
    }
    if (strategy === "sma_crossover" || strategy === "ema_crossover") {
      payload.fast = Number(fast);
      payload.slow = Number(slow);
    } else if (strategy === "rsi") {
      payload.rsi_period = Number(rsiPeriod);
      payload.oversold = Number(oversold);
      payload.overbought = Number(overbought);
    } else if (strategy === "macd") {
      payload.macd_fast = Number(macdFast);
      payload.macd_slow = Number(macdSlow);
      payload.macd_signal = Number(macdSignal);
    } else if (strategy === "bollinger_bands") {
      payload.bb_period = Number(bbPeriod);
      payload.bb_std = Number(bbStd);
      payload.bb_mode = bbMode;
    } else if (strategy === "breakout") {
      payload.breakout_lookback = Number(breakoutLookback);
      payload.exit_lookback = Number(exitLookback);
    } else if (strategy === "ai_signal") {
      payload.ai_min_score = Number(aiMinScore);
      payload.ai_exit_score = Number(aiExitScore);
    }
    return payload;
  };

  const validateInputs = () => {
    const p = buildPayload(false);
    if (!p.symbol) return "Select or enter a valid symbol.";
    if (!p.initial_cash || p.initial_cash <= 0) return "Initial virtual capital must be positive.";
    if (p.fee_pct < 0 || p.fee_pct > 5) return "Trading fee % must be between 0% and 5%.";
    if (p.slippage_pct < 0 || p.slippage_pct > 5) return "Slippage % must be between 0% and 5%.";
    if (p.position_size_pct < 1 || p.position_size_pct > 100) return "Position size % must be 1–100%.";
    if ((strategy === "sma_crossover" || strategy === "ema_crossover") && Number(fast) >= Number(slow)) {
      return "Fast period must be smaller than Slow period.";
    }
    if (strategy === "rsi" && Number(oversold) >= Number(overbought)) {
      return "RSI Oversold must be lower than Overbought.";
    }
    if (strategy === "macd" && Number(macdFast) >= Number(macdSlow)) {
      return "MACD Fast period must be smaller than Slow period.";
    }
    if (rangeMode === "dates") {
      if (!startDate || !endDate) return "Select both Start Date and End Date.";
      if (startDate >= endDate) return "Start Date must be earlier than End Date.";
    } else if (Number(limit) < 60 || Number(limit) > 3000) {
      return "Candle count must be between 60 and 3000.";
    }
    return null;
  };

  const run = async () => {
    if (busy) return;
    const validationError = validateInputs();
    if (validationError) {
      setError(validationError);
      toast.error(validationError);
      return;
    }

    const runId = (window.crypto?.randomUUID ? window.crypto.randomUUID() : `bt-${Date.now()}`);
    activeRunIdRef.current = runId;
    const controller = new AbortController();
    abortRef.current = controller;

    setBusy(true);
    setError(null);
    setProgressNote("Fetching validated historical OHLCV candles and simulating chronologically...");

    try {
      const body = buildPayload(true);
      const { data } = await api.post("/backtest/run", body, { signal: controller.signal });
      setResult(data);
      setActiveTab("equity");
      toast.success("Virtual backtest complete");
      loadHistory();
    } catch (e) {
      if (controller.signal.aborted || e?.name === "CanceledError" || e?.code === "ERR_CANCELED") {
        setError("Backtest cancelled by user.");
        toast.info("Backtest cancelled");
      } else {
        const msg = getErrorMessage(e, "Backtest failed");
        setError(msg);
        toast.error(msg);
      }
    } finally {
      setBusy(false);
      setProgressNote("");
      abortRef.current = null;
      activeRunIdRef.current = null;
    }
  };

  const cancelRun = async () => {
    const rid = activeRunIdRef.current;
    if (rid) {
      api.post(`/backtest/cancel/${rid}`).catch(() => {});
    }
    if (abortRef.current) {
      abortRef.current.abort();
    }
  };

  const applyPreset = (p) => {
    if (p.market_type) setMarketType(p.market_type);
    if (p.exchange) setExchange(p.exchange);
    if (p.symbol) setSymbol(p.symbol);
    if (p.currency) setCurrency(p.currency);
    if (p.strategy) setStrategy(p.strategy);
    if (p.interval) setInterval(p.interval);
    if (p.limit) setLimit(p.limit);
    if (p.start_date && p.end_date) {
      setRangeMode("dates");
      setStartDate(p.start_date);
      setEndDate(p.end_date);
    }
    if (p.initial_cash) setInitialCash(p.initial_cash);
    if (p.fee_rate != null) setFeePct(Number((Number(p.fee_rate) * 100).toFixed(3)));
    if (p.slippage_pct != null) setSlippagePct(p.slippage_pct);
    if (p.position_size_pct != null) setPositionSizePct(p.position_size_pct);
    if (p.stop_loss_pct != null) setStopLossPct(p.stop_loss_pct);
    if (p.take_profit_pct != null) setTakeProfitPct(p.take_profit_pct);
    if (p.risk_per_trade_pct != null) setRiskPerTradePct(p.risk_per_trade_pct);
    if (p.max_open_positions != null) setMaxOpenPositions(p.max_open_positions);
    if (p.fast) setFast(p.fast);
    if (p.slow) setSlow(p.slow);
    if (p.rsi_period) setRsiPeriod(p.rsi_period);
    if (p.oversold) setOversold(p.oversold);
    if (p.overbought) setOverbought(p.overbought);
    if (p.macd_fast) setMacdFast(p.macd_fast);
    if (p.macd_slow) setMacdSlow(p.macd_slow);
    if (p.macd_signal) setMacdSignal(p.macd_signal);
    if (p.bb_period) setBbPeriod(p.bb_period);
    if (p.bb_std) setBbStd(p.bb_std);
    if (p.bb_mode) setBbMode(p.bb_mode);
    if (p.breakout_lookback) setBreakoutLookback(p.breakout_lookback);
    if (p.exit_lookback) setExitLookback(p.exit_lookback);
    if (p.ai_min_score) setAiMinScore(p.ai_min_score);
    if (p.ai_exit_score) setAiExitScore(p.ai_exit_score);
    toast.success(`Loaded preset: ${p.name}`);
  };

  const openSaveDialog = (preset = null) => {
    if (!user) {
      toast.error("Please sign in to save and manage strategy presets.");
      return;
    }
    if (preset) {
      setEditingPresetId(preset.id);
      setPresetName(preset.name || "");
      applyPreset(preset);
    } else {
      setEditingPresetId(null);
      setPresetName("");
    }
    setSaveOpen(true);
  };

  const savePreset = async () => {
    if (!presetName.trim()) return toast.error("Preset name required");
    const body = { ...buildPayload(false), name: presetName.trim() };
    try {
      if (editingPresetId) {
        await api.patch(`/presets/${editingPresetId}`, body);
        toast.success("Preset updated");
      } else {
        await api.post("/presets", body);
        toast.success("Preset saved");
      }
      setSaveOpen(false);
      setPresetName("");
      setEditingPresetId(null);
      loadPresets();
    } catch (e) {
      toast.error(getErrorMessage(e, "Save failed"));
    }
  };

  const duplicatePreset = async (id) => {
    try {
      await api.post(`/presets/${id}/duplicate`);
      toast.success("Preset duplicated");
      loadPresets();
    } catch (e) {
      toast.error(getErrorMessage(e, "Duplicate failed"));
    }
  };

  const deletePreset = async (id) => {
    if (!window.confirm("Delete this preset?")) return;
    try {
      await api.delete(`/presets/${id}`);
      loadPresets();
    } catch (e) {
      toast.error(getErrorMessage(e, "Delete failed"));
    }
  };

  const loadRunById = async (runId) => {
    try {
      const { data } = await api.get(`/backtest/runs/${runId}`);
      setResult(data);
      setActiveTab("equity");
      toast.success(`Loaded saved run (${data.symbol} ${data.interval})`);
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to load saved backtest"));
    }
  };

  const deleteRunById = async (runId) => {
    if (!window.confirm("Delete this saved backtest run?")) return;
    try {
      await api.delete(`/backtest/runs/${runId}`);
      setCompareIds((prev) => prev.filter((x) => x !== runId));
      loadHistory();
      toast.success("Deleted saved backtest");
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to delete backtest"));
    }
  };

  const toggleCompare = (runId) => {
    setCompareIds((prev) => {
      if (prev.includes(runId)) return prev.filter((x) => x !== runId);
      if (prev.length >= 6) {
        toast.warning("Compare up to 6 runs at once");
        return prev;
      }
      return [...prev, runId];
    });
  };

  const runComparison = async () => {
    if (compareIds.length < 2) return toast.warning("Select at least 2 saved runs to compare");
    try {
      const { data } = await api.post("/backtest/compare", { run_ids: compareIds });
      setComparison(data.runs || []);
    } catch (e) {
      toast.error(getErrorMessage(e, "Comparison failed"));
    }
  };

  const exportReport = async (format) => {
    if (!result?.id) return;
    if (result.saved !== false && user) {
      try {
        const res = await api.get(`/backtest/runs/${result.id}/export?format=${format}`, {
          responseType: "blob",
        });
        const url = window.URL.createObjectURL(new Blob([res.data]));
        const a = document.createElement("a");
        a.href = url;
        a.download = `signalforge_backtest_${result.symbol}_${result.id.slice(0, 8)}.${format}`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
        return;
      } catch (e) {
        toast.error(getErrorMessage(e, "Export failed"));
        return;
      }
    }
    // Clean client-side CSV fallback for guest (unsaved) runs
    if (format === "csv") {
      const rows = (result?.result?.trade_history || []).map((t) =>
        [t.trade_id, t.symbol, t.direction, t.entry_timestamp, t.exit_timestamp, t.entry_price, t.exit_price, t.qty, t.fees, t.pnl, t.exit_reason].join(",")
      );
      const csvText = ["Trade ID,Symbol,Direction,Entry Time,Exit Time,Entry Price,Exit Price,Qty,Fees,PnL,Exit Reason", ...rows].join("\n");
      const url = window.URL.createObjectURL(new Blob([csvText], { type: "text/csv;charset=utf-8;" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `signalforge_backtest_${result.symbol}.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
    } else {
      toast.info("Sign in to export server-generated PDF reports for saved runs.");
    }
  };

  const r = result?.result;
  const metrics = r?.metrics;
  const resCurrency = metrics?.currency || result?.result?.config?.currency || currency;
  const equity = r?.equity_curve || [];
  const candles = r?.candles || [];
  const markers = r?.markers || [];
  const overlays = r?.overlays || {};
  const dataInfo = r?.data_info || {};
  const quality = dataInfo?.data_quality || {};
  const tradeHistory = useMemo(() => {
    const raw = r?.trade_history || r?.trades || [];
    const q = tradeFilter.trim().toLowerCase();
    if (!q) return raw;
    return raw.filter(
      (t) =>
        String(t.trade_id || "").toLowerCase().includes(q) ||
        String(t.symbol || "").toLowerCase().includes(q) ||
        String(t.exit_reason || t.reason || "").toLowerCase().includes(q)
    );
  }, [r, tradeFilter]);

  const compareChartData = useMemo(() => {
    if (!comparison?.length) return [];
    const maxLen = Math.max(...comparison.map((run) => (run.normalized_curve || []).length));
    const rows = [];
    for (let i = 0; i < maxLen; i += 1) {
      const pt = { idx: i + 1 };
      comparison.forEach((run) => {
        const c = run.normalized_curve?.[i];
        if (c) pt[run.id] = c.return_pct;
      });
      rows.push(pt);
    }
    return rows;
  }, [comparison]);

  return (
    <div className="px-4 md:px-6 lg:px-8 py-6 pb-24 space-y-5">
      {/* Header + Virtual Simulation Notice */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2.5 flex-wrap">
            <h1 className="font-display font-semibold text-2xl md:text-3xl tracking-tight">
              Strategy Backtesting
            </h1>
            <Badge variant="outline" className="border-primary/40 text-primary bg-primary/10 gap-1 text-xs">
              <ShieldCheck className="h-3.5 w-3.5" />
              Virtual Funds Only · Never Live Orders
            </Badge>
          </div>
          <p className="text-sm text-muted-foreground mt-1">
            Chronological zero-lookahead historical trading simulator across Crypto, NSE/BSE Indian Stocks &amp; Global Equities.
          </p>
        </div>
        {result && (
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" onClick={() => exportReport("csv")} data-testid="export-csv-btn">
              <Download className="h-3.5 w-3.5 mr-1.5" /> Export CSV
            </Button>
            <Button variant="outline" size="sm" onClick={() => exportReport("pdf")} data-testid="export-pdf-btn">
              <FileText className="h-3.5 w-3.5 mr-1.5" /> Export PDF
            </Button>
          </div>
        )}
      </div>

      {/* Simulation Disclaimer Banner */}
      <div className="rounded-xl border border-amber-500/30 bg-amber-500/5 px-4 py-2.5 text-xs text-muted-foreground flex items-center gap-2">
        <AlertTriangle className="h-4 w-4 text-amber-400 shrink-0" />
        <span>
          <strong className="text-foreground">Simulation Disclaimer:</strong> Backtests use historical OHLCV market data and virtual capital only. No live orders are placed and no exchange keys are exposed. Historical performance does not guarantee future results.
        </span>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 md:gap-6">
        {/* Left Configuration + Presets */}
        <section className="lg:col-span-4 space-y-4">
          <div className="rounded-xl border border-border bg-card p-4 space-y-3" data-testid="backtest-config-card">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <FlaskConical className="h-4 w-4 text-primary" />
                <div className="font-display font-semibold">Backtest Configuration</div>
              </div>
              <span className="text-[11px] font-mono text-primary">{resCurrency}</span>
            </div>

            <div className="grid grid-cols-2 gap-3">
              {/* Market Type */}
              <div className="col-span-2">
                <Label className="text-xs">Market Type</Label>
                <Select value={marketType} onValueChange={handleMarketTypeChange}>
                  <SelectTrigger data-testid="backtest-market-select" className="mt-1">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {Object.entries(marketsMap).map(([k, info]) => (
                      <SelectItem key={k} value={k}>
                        {info.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              {/* Exchange */}
              <div className="col-span-2">
                <Label className="text-xs">Exchange / Data Provider</Label>
                <Select value={exchange} onValueChange={setExchange}>
                  <SelectTrigger data-testid="backtest-exchange-select" className="mt-1">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {(activeMarket?.exchanges || []).map((ex) => (
                      <SelectItem key={ex.id} value={ex.id}>
                        {ex.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              {/* Symbol Selection */}
              <div className="col-span-2 sm:col-span-1">
                <Label className="text-xs">Symbol</Label>
                {marketType.startsWith("crypto") ? (
                  <CoinSelector
                    value={symbol}
                    onChange={setSymbol}
                    testId="backtest-symbol-select"
                    className="mt-1 w-full"
                  />
                ) : (
                  <Select
                    value={symbol}
                    onValueChange={(v) => {
                      setSymbol(v);
                      setCustomTicker("");
                    }}
                  >
                    <SelectTrigger data-testid="backtest-symbol-select" className="mt-1">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {(activeMarket?.symbols || []).map((s) => (
                        <SelectItem key={s.symbol} value={s.symbol}>
                          {s.symbol} · {s.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              </div>

              {/* Timeframe */}
              <div className="col-span-2 sm:col-span-1">
                <Label className="text-xs">Timeframe</Label>
                <Select value={interval} onValueChange={setInterval}>
                  <SelectTrigger data-testid="backtest-interval-select" className="mt-1">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {TIMEFRAMES.map((t) => (
                      <SelectItem key={t} value={t}>
                        {t}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              {!marketType.startsWith("crypto") && (
                <div className="col-span-2">
                  <Label className="text-xs">Custom Ticker (Optional NSE/BSE/US)</Label>
                  <Input
                    value={customTicker}
                    onChange={(e) => setCustomTicker(e.target.value)}
                    placeholder={marketType === "indian_stocks" ? "e.g. TATAMOTORS.NS or WIPRO.NS" : "e.g. AMZN or QQQ"}
                    className="mt-1 font-mono text-xs"
                  />
                </div>
              )}

              {/* Date Range vs Candle Count */}
              <div className="col-span-2">
                <div className="flex items-center justify-between mb-1">
                  <Label className="text-xs">Historical Window</Label>
                  <div className="inline-flex rounded border border-border p-0.5 text-[11px]">
                    <button
                      type="button"
                      onClick={() => setRangeMode("dates")}
                      className={`px-2 py-0.5 rounded ${rangeMode === "dates" ? "bg-primary text-primary-foreground font-medium" : "text-muted-foreground"}`}
                    >
                      Date Range
                    </button>
                    <button
                      type="button"
                      onClick={() => setRangeMode("candles")}
                      className={`px-2 py-0.5 rounded ${rangeMode === "candles" ? "bg-primary text-primary-foreground font-medium" : "text-muted-foreground"}`}
                    >
                      Candles
                    </button>
                  </div>
                </div>
                {rangeMode === "dates" ? (
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <span className="text-[10px] text-muted-foreground">Start Date</span>
                      <Input
                        type="date"
                        value={startDate}
                        onChange={(e) => setStartDate(e.target.value)}
                        className="mt-0.5 h-8 text-xs font-mono"
                        data-testid="backtest-start-date"
                      />
                    </div>
                    <div>
                      <span className="text-[10px] text-muted-foreground">End Date</span>
                      <Input
                        type="date"
                        value={endDate}
                        onChange={(e) => setEndDate(e.target.value)}
                        className="mt-0.5 h-8 text-xs font-mono"
                        data-testid="backtest-end-date"
                      />
                    </div>
                  </div>
                ) : (
                  <Input
                    type="number"
                    min="60"
                    max="3000"
                    value={limit}
                    onChange={(e) => setLimit(e.target.value)}
                    className="mt-1 h-8 font-mono text-xs"
                  />
                )}
              </div>

              {/* Capital & Currency */}
              <div>
                <Label className="text-xs">Initial Capital ({currency === "INR" ? "₹" : "$"})</Label>
                <Input
                  type="number"
                  min="100"
                  step="100"
                  value={initialCash}
                  onChange={(e) => setInitialCash(e.target.value)}
                  className="mt-1 h-8 font-mono text-xs"
                />
              </div>
              <div>
                <Label className="text-xs">Currency</Label>
                <Select value={currency} onValueChange={setCurrency}>
                  <SelectTrigger className="mt-1 h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="USD">USD ($)</SelectItem>
                    <SelectItem value="INR">INR (₹)</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              {/* Strategy */}
              <div className="col-span-2">
                <Label className="text-xs">Trading Strategy</Label>
                <Select value={strategy} onValueChange={handleStrategyChange}>
                  <SelectTrigger data-testid="backtest-strategy-select" className="mt-1">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {strategyOptions.map((s) => (
                      <SelectItem key={s.value} value={s.value}>
                        {s.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              {/* Conditional Strategy-Specific Parameters */}
              {(strategy === "sma_crossover" || strategy === "ema_crossover") && (
                <>
                  <div>
                    <Label className="text-xs">{strategy === "ema_crossover" ? "Fast EMA" : "Fast SMA"}</Label>
                    <Input type="number" min="2" max="300" value={fast} onChange={(e) => setFast(e.target.value)} className="mt-1 h-8 font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="text-xs">{strategy === "ema_crossover" ? "Slow EMA" : "Slow SMA"}</Label>
                    <Input type="number" min="4" max="600" value={slow} onChange={(e) => setSlow(e.target.value)} className="mt-1 h-8 font-mono text-xs" />
                  </div>
                </>
              )}

              {strategy === "rsi" && (
                <>
                  <div>
                    <Label className="text-xs">RSI Period</Label>
                    <Input type="number" min="2" max="100" value={rsiPeriod} onChange={(e) => setRsiPeriod(e.target.value)} className="mt-1 h-8 font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="text-xs">Oversold</Label>
                    <Input type="number" min="5" max="49" value={oversold} onChange={(e) => setOversold(e.target.value)} className="mt-1 h-8 font-mono text-xs" />
                  </div>
                  <div className="col-span-2">
                    <Label className="text-xs">Overbought</Label>
                    <Input type="number" min="51" max="95" value={overbought} onChange={(e) => setOverbought(e.target.value)} className="mt-1 h-8 font-mono text-xs" />
                  </div>
                </>
              )}

              {strategy === "macd" && (
                <>
                  <div>
                    <Label className="text-xs">MACD Fast</Label>
                    <Input type="number" min="2" max="100" value={macdFast} onChange={(e) => setMacdFast(e.target.value)} className="mt-1 h-8 font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="text-xs">MACD Slow</Label>
                    <Input type="number" min="4" max="250" value={macdSlow} onChange={(e) => setMacdSlow(e.target.value)} className="mt-1 h-8 font-mono text-xs" />
                  </div>
                  <div className="col-span-2">
                    <Label className="text-xs">Signal Line</Label>
                    <Input type="number" min="2" max="100" value={macdSignal} onChange={(e) => setMacdSignal(e.target.value)} className="mt-1 h-8 font-mono text-xs" />
                  </div>
                </>
              )}

              {strategy === "bollinger_bands" && (
                <>
                  <div>
                    <Label className="text-xs">BB Period</Label>
                    <Input type="number" min="5" max="200" value={bbPeriod} onChange={(e) => setBbPeriod(e.target.value)} className="mt-1 h-8 font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="text-xs">Std Dev</Label>
                    <Input type="number" min="0.5" max="5" step="0.1" value={bbStd} onChange={(e) => setBbStd(e.target.value)} className="mt-1 h-8 font-mono text-xs" />
                  </div>
                  <div className="col-span-2">
                    <Label className="text-xs">Signal Mode</Label>
                    <Select value={bbMode} onValueChange={setBbMode}>
                      <SelectTrigger className="mt-1 h-8 text-xs">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="mean_reversion">Mean Reversion (Bounce Lower → Upper)</SelectItem>
                        <SelectItem value="breakout">Volatility Breakout (Close &gt; Upper)</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                </>
              )}

              {strategy === "breakout" && (
                <>
                  <div>
                    <Label className="text-xs">Breakout Lookback</Label>
                    <Input type="number" min="5" max="250" value={breakoutLookback} onChange={(e) => setBreakoutLookback(e.target.value)} className="mt-1 h-8 font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="text-xs">Exit Low Lookback</Label>
                    <Input type="number" min="3" max="200" value={exitLookback} onChange={(e) => setExitLookback(e.target.value)} className="mt-1 h-8 font-mono text-xs" />
                  </div>
                </>
              )}

              {strategy === "ai_signal" && (
                <>
                  <div>
                    <Label className="text-xs">Min AI Entry Score</Label>
                    <Input type="number" min="45" max="90" value={aiMinScore} onChange={(e) => setAiMinScore(e.target.value)} className="mt-1 h-8 font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="text-xs">Bearish Exit Score</Label>
                    <Input type="number" min="20" max="55" value={aiExitScore} onChange={(e) => setAiExitScore(e.target.value)} className="mt-1 h-8 font-mono text-xs" />
                  </div>
                  <div className="col-span-2 text-[11px] text-primary/90 bg-primary/5 border border-primary/20 rounded-md px-2.5 py-1.5">
                    Verified Model: Causal 5-Agent Quant Ensemble (deterministic bar-by-bar replay without look-ahead).
                  </div>
                </>
              )}

              {/* Execution & Risk Management Controls */}
              <div className="col-span-2 border-t border-border/70 pt-2 mt-1">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground mb-2">
                  Execution Costs &amp; Risk Limits
                </div>
                <div className="grid grid-cols-2 gap-2.5">
                  <div>
                    <Label className="text-[11px]">Trading Fee %</Label>
                    <Input type="number" min="0" max="5" step="0.01" value={feePct} onChange={(e) => setFeePct(e.target.value)} className="mt-0.5 h-8 font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="text-[11px]">Slippage %</Label>
                    <Input type="number" min="0" max="5" step="0.01" value={slippagePct} onChange={(e) => setSlippagePct(e.target.value)} className="mt-0.5 h-8 font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="text-[11px]">Position Size %</Label>
                    <Input type="number" min="1" max="100" step="1" value={positionSizePct} onChange={(e) => setPositionSizePct(e.target.value)} className="mt-0.5 h-8 font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="text-[11px]">Risk / Trade % (0=off)</Label>
                    <Input type="number" min="0" max="25" step="0.5" value={riskPerTradePct} onChange={(e) => setRiskPerTradePct(e.target.value)} className="mt-0.5 h-8 font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="text-[11px]">Stop-Loss % (0=off)</Label>
                    <Input type="number" min="0" max="50" step="0.5" value={stopLossPct} onChange={(e) => setStopLossPct(e.target.value)} className="mt-0.5 h-8 font-mono text-xs" />
                  </div>
                  <div>
                    <Label className="text-[11px]">Take-Profit % (0=off)</Label>
                    <Input type="number" min="0" max="500" step="0.5" value={takeProfitPct} onChange={(e) => setTakeProfitPct(e.target.value)} className="mt-0.5 h-8 font-mono text-xs" />
                  </div>
                  <div className="col-span-2">
                    <Label className="text-[11px]">Max Open Positions (1–15)</Label>
                    <Input type="number" min="1" max="15" value={maxOpenPositions} onChange={(e) => setMaxOpenPositions(e.target.value)} className="mt-0.5 h-8 font-mono text-xs" />
                  </div>
                </div>
              </div>
            </div>

            <div className="flex gap-2 pt-1">
              <Button className="flex-1" onClick={run} disabled={busy} data-testid="backtest-run-button">
                {busy ? (
                  <>
                    <span className="h-4 w-4 border-2 border-primary-foreground border-t-transparent rounded-full animate-spin mr-2" />
                    Simulating…
                  </>
                ) : (
                  <>
                    <Play className="h-4 w-4 mr-2" /> Run Backtest
                  </>
                )}
              </Button>
              {busy && (
                <Button variant="destructive" onClick={cancelRun} data-testid="backtest-cancel-button">
                  <XCircle className="h-4 w-4 mr-1.5" /> Cancel
                </Button>
              )}
            </div>
            {busy && progressNote && (
              <div className="text-[11px] text-primary font-mono animate-pulse">{progressNote}</div>
            )}
          </div>

          {/* Strategy Presets (Save / Load / Edit / Duplicate / Delete) */}
          <div className="rounded-xl border border-border bg-card p-4" data-testid="strategy-presets-panel">
            <div className="flex items-center justify-between mb-2">
              <div className="flex items-center gap-2">
                <Star className="h-4 w-4 text-primary" />
                <div className="font-display font-semibold">Strategy Presets</div>
              </div>
              <Dialog open={saveOpen} onOpenChange={setSaveOpen}>
                <DialogTrigger asChild>
                  <Button variant="outline" size="sm" onClick={() => openSaveDialog(null)} data-testid="preset-save-btn">
                    <Save className="h-3.5 w-3.5 mr-1.5" /> Save current
                  </Button>
                </DialogTrigger>
                <DialogContent>
                  <DialogHeader>
                    <DialogTitle>{editingPresetId ? "Edit Strategy Preset" : "Save Strategy Preset"}</DialogTitle>
                  </DialogHeader>
                  <div>
                    <Label>Preset Name</Label>
                    <Input
                      value={presetName}
                      onChange={(e) => setPresetName(e.target.value)}
                      placeholder="e.g. Nifty Breakout 1D"
                      className="mt-1"
                      data-testid="preset-name-input"
                    />
                  </div>
                  <div className="text-xs text-muted-foreground">
                    Saves current market ({marketType}), symbol ({symbol}), timeframe ({interval}), strategy ({strategy}), fees/slippage, and risk parameters.
                  </div>
                  <DialogFooter>
                    <Button onClick={savePreset} data-testid="preset-save-submit">
                      {editingPresetId ? "Update Preset" : "Save Preset"}
                    </Button>
                  </DialogFooter>
                </DialogContent>
              </Dialog>
            </div>
            {!user ? (
              <div className="text-xs text-muted-foreground py-2">
                Sign in to save, edit, duplicate, and sync strategy presets across sessions.
              </div>
            ) : presets.length === 0 ? (
              <div className="text-xs text-muted-foreground py-2">
                No saved presets yet. Configure a backtest above and click &quot;Save current&quot;.
              </div>
            ) : (
              <div className="space-y-1.5 max-h-[260px] overflow-y-auto" data-testid="preset-list">
                {presets.map((p) => (
                  <div key={p.id} className="flex items-center gap-1.5 rounded-md px-2 py-1.5 hover:bg-muted/40 border border-transparent hover:border-border/70">
                    <button onClick={() => applyPreset(p)} className="flex-1 text-left min-w-0" data-testid={`preset-apply-${p.id}`}>
                      <div className="text-sm font-medium truncate">{p.name}</div>
                      <div className="text-[11px] text-muted-foreground uppercase truncate">
                        {p.strategy} · {p.symbol || "BTCUSDT"} · {p.interval} · {fmtMoney(p.initial_cash, p.currency)}
                      </div>
                    </button>
                    <Button variant="ghost" size="icon" className="h-7 w-7" title="Edit / overwrite preset" onClick={() => openSaveDialog(p)} data-testid={`preset-edit-${p.id}`}>
                      <Pencil className="h-3.5 w-3.5 text-muted-foreground" />
                    </Button>
                    <Button variant="ghost" size="icon" className="h-7 w-7" title="Duplicate preset" onClick={() => duplicatePreset(p.id)} data-testid={`preset-dup-${p.id}`}>
                      <Copy className="h-3.5 w-3.5 text-muted-foreground" />
                    </Button>
                    <Button variant="ghost" size="icon" className="h-7 w-7" title="Delete preset" onClick={() => deletePreset(p.id)} data-testid={`preset-delete-${p.id}`}>
                      <Trash2 className="h-3.5 w-3.5 text-muted-foreground" />
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>

        {/* Right Performance, Charts & History */}
        <section className="lg:col-span-8 space-y-4" data-testid="backtest-results-panel">
          {error ? (
            <ErrorState message={error} />
          ) : !result ? (
            <EmptyState
              title="Run a virtual backtest"
              description="Choose a market (Crypto, Indian Stocks, or Global Equities), timeframe, and strategy on the left, then click Run Backtest to simulate historical performance."
            />
          ) : (
            <>
              {/* Data Source & Integrity Audit Strip */}
              <div className="rounded-xl border border-border bg-card p-4 space-y-3">
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <div>
                    <div className="font-display font-semibold text-base">
                      {r.strategy} — {result.symbol} ({result.interval})
                    </div>
                    <div className="text-xs text-muted-foreground mt-0.5 flex flex-wrap gap-x-3 gap-y-1">
                      <span>Source: <strong className="text-foreground">{dataInfo.exchange_label || result.kline_source}</strong></span>
                      <span>Candles: <strong className="text-foreground font-mono">{quality.candle_count || candles.length}</strong></span>
                      {quality.actual_start && quality.actual_end && (
                        <span>
                          Range: <strong className="text-foreground font-mono">{String(quality.actual_start).slice(0, 10)} → {String(quality.actual_end).slice(0, 10)}</strong>
                        </span>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <Badge
                      variant="outline"
                      className={
                        quality.is_complete
                          ? "border-[hsl(var(--up))]/40 text-[hsl(var(--up))]"
                          : "border-amber-500/40 text-amber-400"
                      }
                    >
                      {quality.is_complete ? <CheckCircle2 className="h-3 w-3 mr-1" /> : <Info className="h-3 w-3 mr-1" />}
                      {quality.missing_gaps > 0 ? `${quality.missing_gaps} gap(s)` : "Data Verified"}
                    </Badge>
                    <Badge variant="outline" className={clsxColor(metrics.total_return_pct)}>
                      {formatPercent(metrics.total_return_pct)} return
                    </Badge>
                  </div>
                </div>

                {/* Performance KPI Grid */}
                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-2.5" data-testid="backtest-metrics">
                  <Metric label="Initial Capital" value={fmtMoney(metrics.initial_cash, resCurrency)} />
                  <Metric label="Final Balance" value={fmtMoney(metrics.ending_equity, resCurrency)} tone={metrics.ending_equity >= metrics.initial_cash ? "up" : "down"} />
                  <Metric label="Net Profit / Loss" value={fmtMoney(metrics.net_profit_loss ?? metrics.total_pnl, resCurrency)} tone={(metrics.net_profit_loss ?? metrics.total_pnl) >= 0 ? "up" : "down"} />
                  <Metric label="Total Return %" value={formatPercent(metrics.total_return_pct ?? metrics.return_pct)} tone={(metrics.total_return_pct ?? metrics.return_pct) >= 0 ? "up" : "down"} />
                  <Metric label="Win Rate" value={`${metrics.win_rate_pct}%`} sub={`${metrics.winning_trades ?? 0}W / ${metrics.losing_trades ?? 0}L (${metrics.num_trades} closed)`} tone={metrics.win_rate_pct >= 50 ? "up" : "down"} />
                  <Metric label="Max Drawdown" value={`-${metrics.max_drawdown_pct}%`} tone="down" />
                  <Metric label="Profit Factor" value={metrics.profit_factor_display || (metrics.profit_factor != null ? String(metrics.profit_factor) : "0.00")} tone={metrics.profit_factor >= 1.2 ? "up" : undefined} />
                  <Metric label="Sharpe Ratio" value={metrics.sharpe_ratio ?? "0.000"} sub="Annualized bar returns (rf=0%)" tone={metrics.sharpe_ratio >= 1 ? "up" : undefined} />
                  <Metric label="Avg Win" value={fmtMoney(metrics.avg_win, resCurrency)} tone="up" />
                  <Metric label="Avg Loss" value={fmtMoney(metrics.avg_loss, resCurrency)} tone="down" />
                  <Metric label="Avg Trade P&L" value={fmtMoney(metrics.avg_trade_pnl ?? 0, resCurrency)} tone={(metrics.avg_trade_pnl ?? 0) >= 0 ? "up" : "down"} />
                  <Metric label="Fees & Slippage" value={fmtMoney((metrics.total_fees || 0) + (metrics.total_slippage_cost || 0), resCurrency)} sub={`Fees ${fmtMoney(metrics.total_fees, resCurrency)}`} />
                </div>

                {metrics.sharpe_assumptions && (
                  <div className="text-[11px] text-muted-foreground border-t border-border/60 pt-2 flex flex-wrap justify-between gap-2">
                    <span>{metrics.execution_assumptions}</span>
                    <span className="font-mono">{metrics.sharpe_assumptions}</span>
                  </div>
                )}
              </div>

              {/* Charts & History Tabs */}
              <Tabs value={activeTab} onValueChange={setActiveTab} className="w-full">
                <TabsList className="flex flex-wrap h-auto gap-1 bg-card border border-border p-1">
                  <TabsTrigger value="equity" className="text-xs" data-testid="tab-bt-equity">
                    <TrendingUp className="h-3.5 w-3.5 mr-1.5" /> Equity &amp; Drawdown
                  </TabsTrigger>
                  <TabsTrigger value="candles" className="text-xs" data-testid="tab-bt-candles">
                    Candlesticks &amp; Markers ({markers.length})
                  </TabsTrigger>
                  <TabsTrigger value="trades" className="text-xs" data-testid="tab-bt-trades">
                    Trade History ({tradeHistory.length})
                  </TabsTrigger>
                  <TabsTrigger value="history" className="text-xs" data-testid="tab-bt-history">
                    <History className="h-3.5 w-3.5 mr-1.5" /> History &amp; Compare ({history.length})
                  </TabsTrigger>
                </TabsList>

                {/* Equity & Drawdown Tab */}
                <TabsContent value="equity" className="mt-4 space-y-4">
                  <div className="rounded-xl border border-border bg-card p-4">
                    <div className="font-display font-semibold mb-2">Virtual Portfolio Equity Curve</div>
                    <div className="h-[280px]" data-testid="backtest-equity-chart">
                      <ResponsiveContainer width="100%" height="100%">
                        <AreaChart data={equity}>
                          <defs>
                            <linearGradient id="eqfill" x1="0" y1="0" x2="0" y2="1">
                              <stop offset="0%" stopColor="hsl(188 92% 45%)" stopOpacity={0.35} />
                              <stop offset="100%" stopColor="hsl(188 92% 45%)" stopOpacity={0.02} />
                            </linearGradient>
                          </defs>
                          <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.08)" />
                          <XAxis dataKey="time" hide />
                          <YAxis
                            stroke="hsl(215 14% 70%)"
                            fontSize={11}
                            tickFormatter={(v) => `${resCurrency === "INR" ? "₹" : "$"}${Math.round(v).toLocaleString()}`}
                          />
                          <Tooltip
                            contentStyle={{ backgroundColor: "hsl(220 18% 8%)", border: "1px solid hsl(220 14% 18%)", borderRadius: 8, fontSize: 12 }}
                            formatter={(v) => [fmtMoney(v, resCurrency), "Equity"]}
                            labelFormatter={(t) => new Date(t * 1000).toLocaleString()}
                          />
                          <ReferenceLine y={metrics.initial_cash} stroke="hsl(215 14% 40%)" strokeDasharray="4 3" />
                          <Area type="monotone" dataKey="equity" stroke="hsl(188 92% 45%)" strokeWidth={2} fill="url(#eqfill)" />
                        </AreaChart>
                      </ResponsiveContainer>
                    </div>
                  </div>

                  <div className="rounded-xl border border-border bg-card p-4">
                    <div className="font-display font-semibold mb-2">Underwater Drawdown %</div>
                    <div className="h-[190px]" data-testid="backtest-drawdown-chart">
                      <ResponsiveContainer width="100%" height="100%">
                        <AreaChart data={equity}>
                          <defs>
                            <linearGradient id="ddfill" x1="0" y1="0" x2="0" y2="1">
                              <stop offset="0%" stopColor="#ef4444" stopOpacity={0.05} />
                              <stop offset="100%" stopColor="#ef4444" stopOpacity={0.35} />
                            </linearGradient>
                          </defs>
                          <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.08)" />
                          <XAxis dataKey="time" hide />
                          <YAxis stroke="hsl(215 14% 70%)" fontSize={11} tickFormatter={(v) => `${v}%`} />
                          <Tooltip
                            contentStyle={{ backgroundColor: "hsl(220 18% 8%)", border: "1px solid hsl(220 14% 18%)", borderRadius: 8, fontSize: 12 }}
                            formatter={(v) => [`${v}%`, "Drawdown"]}
                            labelFormatter={(t) => new Date(t * 1000).toLocaleString()}
                          />
                          <ReferenceLine y={0} stroke="hsl(215 14% 40%)" />
                          <Area type="monotone" dataKey="drawdown_pct" stroke="#ef4444" strokeWidth={1.75} fill="url(#ddfill)" />
                        </AreaChart>
                      </ResponsiveContainer>
                    </div>
                  </div>
                </TabsContent>

                {/* Candlestick + Markers Tab */}
                <TabsContent value="candles" className="mt-4">
                  <div className="rounded-xl border border-border bg-card p-4" data-testid="backtest-candlestick-panel">
                    <div className="flex items-center justify-between flex-wrap gap-2 mb-3">
                      <div className="font-display font-semibold">
                        Historical Candlesticks &amp; Trade Execution Markers
                      </div>
                      <div className="flex items-center gap-3 text-[11px] text-muted-foreground">
                        <span className="flex items-center gap-1"><span className="inline-block h-2 w-2 rounded-full bg-[#22c55e]" /> BUY Entry</span>
                        <span className="flex items-center gap-1"><span className="inline-block h-2 w-2 rounded-full bg-[#22d3ee]" /> Profit Exit</span>
                        <span className="flex items-center gap-1"><span className="inline-block h-2 w-2 rounded-full bg-[#ef4444]" /> Loss / Stop Exit</span>
                      </div>
                    </div>
                    {candles.length === 0 ? (
                      <div className="text-sm text-muted-foreground py-8 text-center">No candlestick series returned for this run.</div>
                    ) : (
                      <PriceChart
                        candles={candles}
                        overlays={overlays}
                        markers={markers}
                        chartType="candles"
                        height={420}
                        showVolume
                        fitTrigger={`${result.id}:${candles.length}`}
                      />
                    )}
                  </div>
                </TabsContent>

                {/* Trade History Table Tab */}
                <TabsContent value="trades" className="mt-4">
                  <div className="rounded-xl border border-border bg-card">
                    <div className="px-4 py-3 border-b border-border flex flex-wrap items-center justify-between gap-2">
                      <div className="font-display font-semibold">Chronological Trade History ({tradeHistory.length})</div>
                      <Input
                        value={tradeFilter}
                        onChange={(e) => setTradeFilter(e.target.value)}
                        placeholder="Filter by ID, symbol, or exit reason…"
                        className="h-8 w-56 text-xs"
                      />
                    </div>
                    {!tradeHistory.length ? (
                      <div className="p-6 text-sm text-muted-foreground text-center">
                        No completed or open round-trip trades matched this strategy configuration on the selected range.
                      </div>
                    ) : (
                      <div className="overflow-x-auto max-h-[460px]">
                        <Table data-testid="backtest-trades-table">
                          <TableHeader>
                            <TableRow>
                              <TableHead>ID</TableHead>
                              <TableHead>Symbol</TableHead>
                              <TableHead>Entry</TableHead>
                              <TableHead>Exit</TableHead>
                              <TableHead>Dir</TableHead>
                              <TableHead className="text-right">Entry Px</TableHead>
                              <TableHead className="text-right">Exit Px</TableHead>
                              <TableHead className="text-right">Qty</TableHead>
                              <TableHead className="text-right">Fees</TableHead>
                              <TableHead className="text-right">Net P&amp;L</TableHead>
                              <TableHead>Reason</TableHead>
                            </TableRow>
                          </TableHeader>
                          <TableBody>
                            {tradeHistory.slice().reverse().map((t, i) => (
                              <TableRow key={t.trade_id || i}>
                                <TableCell className="font-mono text-xs">{t.trade_id || `T-${i + 1}`}</TableCell>
                                <TableCell className="font-mono text-xs">{t.symbol || result.symbol}</TableCell>
                                <TableCell className="text-xs text-muted-foreground whitespace-nowrap">{shortDate(t.entry_timestamp || (t.time ? new Date(t.time * 1000).toISOString() : null))}</TableCell>
                                <TableCell className="text-xs text-muted-foreground whitespace-nowrap">{shortDate(t.exit_timestamp)}</TableCell>
                                <TableCell>
                                  <Badge variant="outline" className="text-[10px] text-[hsl(var(--up))] border-[hsl(var(--up))]/40">
                                    {t.direction || t.side || "LONG"}
                                  </Badge>
                                </TableCell>
                                <TableCell className="text-right font-mono text-xs">{fmtMoney(t.entry_price ?? t.price, resCurrency)}</TableCell>
                                <TableCell className="text-right font-mono text-xs">{t.exit_price != null ? fmtMoney(t.exit_price, resCurrency) : "—"}</TableCell>
                                <TableCell className="text-right font-mono text-xs">{t.qty}</TableCell>
                                <TableCell className="text-right font-mono text-xs text-muted-foreground">{fmtMoney(t.fees ?? t.fee, resCurrency)}</TableCell>
                                <TableCell className={`text-right font-mono text-xs ${clsxColor(t.pnl)}`}>
                                  {t.pnl != null ? fmtMoney(t.pnl, resCurrency) : "—"}
                                </TableCell>
                                <TableCell className="text-xs text-muted-foreground">{t.exit_reason || t.reason || "—"}</TableCell>
                              </TableRow>
                            ))}
                          </TableBody>
                        </Table>
                      </div>
                    )}
                  </div>
                </TabsContent>

                {/* Saved History & Comparison Tab */}
                <TabsContent value="history" className="mt-4 space-y-4">
                  <div className="rounded-xl border border-border bg-card p-4 space-y-3" data-testid="backtest-history-panel">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <div className="font-display font-semibold">Saved Backtest History</div>
                        <div className="text-xs text-muted-foreground">Select 2 to 6 saved runs to compare return, drawdown, Profit Factor &amp; Sharpe side by side.</div>
                      </div>
                      <Button size="sm" variant="outline" onClick={runComparison} disabled={compareIds.length < 2} data-testid="compare-runs-btn">
                        <GitCompare className="h-3.5 w-3.5 mr-1.5" /> Compare Selected ({compareIds.length})
                      </Button>
                    </div>

                    {!user ? (
                      <div className="text-sm text-muted-foreground py-4">Sign in to view your saved backtests and compare runs.</div>
                    ) : history.length === 0 ? (
                      <div className="text-sm text-muted-foreground py-4">No saved runs yet. Every authenticated backtest saves automatically.</div>
                    ) : (
                      <div className="overflow-x-auto">
                        <Table>
                          <TableHeader>
                            <TableRow>
                              <TableHead className="w-8">Cmp</TableHead>
                              <TableHead>Symbol</TableHead>
                              <TableHead>Strategy</TableHead>
                              <TableHead>TF</TableHead>
                              <TableHead className="text-right">Return</TableHead>
                              <TableHead className="text-right">Win Rate</TableHead>
                              <TableHead className="text-right">Max DD</TableHead>
                              <TableHead className="text-right">Sharpe</TableHead>
                              <TableHead>Actions</TableHead>
                            </TableRow>
                          </TableHeader>
                          <TableBody>
                            {history.map((h) => {
                              const hm = h.metrics || {};
                              const checked = compareIds.includes(h.id);
                              return (
                                <TableRow key={h.id}>
                                  <TableCell>
                                    <input
                                      type="checkbox"
                                      checked={checked}
                                      onChange={() => toggleCompare(h.id)}
                                      className="h-4 w-4 accent-cyan-400"
                                      aria-label={`Compare ${h.symbol} ${h.strategy}`}
                                    />
                                  </TableCell>
                                  <TableCell className="font-mono text-xs">{h.symbol}</TableCell>
                                  <TableCell className="text-xs">{h.strategy_label || h.strategy}</TableCell>
                                  <TableCell className="font-mono text-xs">{h.interval}</TableCell>
                                  <TableCell className={`text-right font-mono text-xs ${clsxColor(hm.total_return_pct ?? hm.return_pct)}`}>
                                    {formatPercent(hm.total_return_pct ?? hm.return_pct)}
                                  </TableCell>
                                  <TableCell className="text-right font-mono text-xs">{hm.win_rate_pct ?? 0}%</TableCell>
                                  <TableCell className="text-right font-mono text-xs text-[hsl(var(--down))]">-{hm.max_drawdown_pct ?? 0}%</TableCell>
                                  <TableCell className="text-right font-mono text-xs">{hm.sharpe_ratio ?? 0}</TableCell>
                                  <TableCell>
                                    <div className="flex items-center gap-1">
                                      <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" onClick={() => loadRunById(h.id)}>Load</Button>
                                      <Button size="icon" variant="ghost" className="h-7 w-7" onClick={() => deleteRunById(h.id)}>
                                        <Trash2 className="h-3.5 w-3.5 text-muted-foreground" />
                                      </Button>
                                    </div>
                                  </TableCell>
                                </TableRow>
                              );
                            })}
                          </TableBody>
                        </Table>
                      </div>
                    )}
                  </div>

                  {comparison && comparison.length >= 2 && (
                    <div className="rounded-xl border border-primary/30 bg-card p-4 space-y-3" data-testid="backtest-comparison-panel">
                      <div className="font-display font-semibold">Normalized Return Comparison (%)</div>
                      <div className="h-[240px]">
                        <ResponsiveContainer width="100%" height="100%">
                          <LineChart data={compareChartData}>
                            <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.08)" />
                            <XAxis dataKey="idx" hide />
                            <YAxis stroke="hsl(215 14% 70%)" fontSize={11} tickFormatter={(v) => `${v}%`} />
                            <Tooltip
                              contentStyle={{ backgroundColor: "hsl(220 18% 8%)", border: "1px solid hsl(220 14% 18%)", borderRadius: 8, fontSize: 12 }}
                              formatter={(v, name) => [`${v}%`, name]}
                            />
                            <Legend />
                            <ReferenceLine y={0} stroke="hsl(215 14% 40%)" />
                            {comparison.map((run, idx) => (
                              <Line
                                key={run.id}
                                type="monotone"
                                dataKey={run.id}
                                name={`${run.symbol} (${run.strategy})`}
                                stroke={COMPARE_COLORS[idx % COMPARE_COLORS.length]}
                                strokeWidth={2}
                                dot={false}
                              />
                            ))}
                          </LineChart>
                        </ResponsiveContainer>
                      </div>
                    </div>
                  )}
                </TabsContent>
              </Tabs>
            </>
          )}

          {/* Allow History access even before running first backtest if signed in */}
          {!result && user && history.length > 0 && (
            <div className="rounded-xl border border-border bg-card p-4 space-y-2">
              <div className="flex items-center justify-between">
                <div className="font-display font-semibold text-sm">Recent Saved Backtests ({history.length})</div>
                {compareIds.length >= 2 && (
                  <Button size="sm" variant="outline" onClick={() => { runComparison(); setActiveTab("history"); }}>
                    <GitCompare className="h-3.5 w-3.5 mr-1.5" /> Compare ({compareIds.length})
                  </Button>
                )}
              </div>
              <div className="space-y-1.5">
                {history.slice(0, 5).map((h) => {
                  const hm = h.metrics || {};
                  return (
                    <div key={h.id} className="flex items-center justify-between text-xs rounded-lg border border-border/70 px-3 py-2">
                      <span>
                        <strong className="font-mono">{h.symbol}</strong> · {h.strategy_label || h.strategy} · {h.interval}
                      </span>
                      <div className="flex items-center gap-3">
                        <span className={`font-mono ${clsxColor(hm.total_return_pct ?? hm.return_pct)}`}>
                          {formatPercent(hm.total_return_pct ?? hm.return_pct)}
                        </span>
                        <Button size="sm" variant="outline" className="h-7 text-xs" onClick={() => loadRunById(h.id)}>
                          Open
                        </Button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

function Metric({ label, value, sub, tone }) {
  const cls = tone === "up" ? "text-[hsl(var(--up))]" : tone === "down" ? "text-[hsl(var(--down))]" : "text-foreground";
  return (
    <div className="rounded-lg border border-border/70 bg-background/40 px-3 py-2.5">
      <div className="text-[10px] uppercase tracking-wider text-muted-foreground">{label}</div>
      <div className={`mt-0.5 font-mono tabular-nums text-sm md:text-base font-medium ${cls}`}>{value}</div>
      {sub ? <div className="text-[10px] text-muted-foreground mt-0.5 truncate" title={sub}>{sub}</div> : null}
    </div>
  );
}
