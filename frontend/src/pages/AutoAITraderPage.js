import React, { useState, useEffect, useCallback, useRef } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import {
  Bot,
  Brain,
  Play,
  Pause,
  Square,
  RefreshCw,
  ShieldCheck,
  AlertTriangle,
  Wallet,
  ArrowDownLeft,
  ArrowUpRight,
  SlidersHorizontal,
  Sparkles,
  Activity,
  CheckCircle2,
  XCircle,
  Zap,
  Plus,
  Trash2,
  Info,
  Clock,
  Lock,
  TrendingUp,
  Server,
  Cloud,
} from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { shortDate } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Switch } from "@/components/ui/switch";
import { Progress } from "@/components/ui/progress";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
  DialogDescription,
} from "@/components/ui/dialog";
import { ErrorState } from "@/components/States";
import { CoinSelector } from "@/components/CoinSelector";
import { TradingAnalyticsTab } from "@/components/enterprise/TradingAnalyticsTab";
import { OrdersManagementTab } from "@/components/enterprise/OrdersManagementTab";
import { SystemHealthTab } from "@/components/enterprise/SystemHealthTab";
import { ExchangeConnectionsTab } from "@/components/enterprise/ExchangeConnectionsTab";
import { AutoTraderLiveAnalysis } from "@/components/enterprise/AutoTraderLiveAnalysis";

const CORE_COINS = [
  "BTCUSDT",
  "ETHUSDT",
  "BNBUSDT",
  "LTCUSDT",
  "ADAUSDT",
  "SOLUSDT",
  "XRPUSDT",
  "DOGEUSDT",
  "AVAXUSDT",
  "LINKUSDT",
  "DOTUSDT",
  "MATICUSDT",
  "BTCINR",
  "ETHINR",
  "SOLINR",
  "BNBINR",
  "ADAINR",
  "POLINR",
  "SHIBINR",
];

function fmtINR(v) {
  if (v === null || v === undefined || isNaN(v)) return "₹0.00";
  return Number(v).toLocaleString("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function fmtUSD(v, decimals = 2) {
  if (v === null || v === undefined || isNaN(v)) return "$0.00";
  return Number(v).toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

function fmtPrice(v, sym = "USDT") {
  if (!v || isNaN(v)) return "—";
  const abs = Math.abs(v);
  const dec = abs >= 100 ? 2 : abs >= 1 ? 4 : 6;
  if (String(sym || "").toUpperCase().endsWith("INR")) {
    return Number(v).toLocaleString("en-IN", {
      style: "currency",
      currency: "INR",
      minimumFractionDigits: dec,
      maximumFractionDigits: dec,
    });
  }
  return fmtUSD(v, dec);
}

function DualValue({ dual, currency = "INR", signed = false }) {
  const inr = Number(dual?.inr || 0);
  const usdt = Number(dual?.usdt || 0);
  const primaryVal = currency === "INR" ? inr : usdt;
  const sign = signed && primaryVal > 0 ? "+" : "";
  const primaryText =
    currency === "INR" ? `${sign}${fmtINR(primaryVal)}` : `${sign}${fmtUSD(primaryVal)}`;
  const secondaryText =
    currency === "INR" ? `${sign}${fmtUSD(usdt)}` : `${sign}${fmtINR(inr)}`;

  const cls = signed
    ? primaryVal > 0
      ? "text-[hsl(var(--up))]"
      : primaryVal < 0
      ? "text-[hsl(var(--down))]"
      : "text-foreground"
    : "text-foreground";

  return (
    <div>
      <div className={`font-mono font-semibold text-xl leading-tight ${cls}`}>
        {primaryText}
      </div>
      <div className="text-[11px] text-muted-foreground font-mono mt-0.5">
        {secondaryText}
      </div>
    </div>
  );
}

function StatusBadge({ status }) {
  const s = (status || "STOPPED").toUpperCase();
  if (s === "ACTIVE") {
    return (
      <Badge
        variant="outline"
        className="bg-[hsl(var(--success))]/15 text-[hsl(var(--success))] border-[hsl(var(--success))]/40 gap-1.5"
        data-testid="ai-status-badge"
      >
        <span className="h-2 w-2 rounded-full bg-[hsl(var(--success))] animate-pulse" />
        ACTIVE
      </Badge>
    );
  }
  if (s === "PAUSED") {
    return (
      <Badge
        variant="outline"
        className="bg-[hsl(var(--warning))]/15 text-[hsl(var(--warning))] border-[hsl(var(--warning))]/40 gap-1.5"
        data-testid="ai-status-badge"
      >
        <Pause className="h-3 w-3" />
        PAUSED
      </Badge>
    );
  }
  return (
    <Badge
      variant="outline"
      className="bg-muted/60 text-muted-foreground border-border gap-1.5"
      data-testid="ai-status-badge"
    >
      <Square className="h-2.5 w-2.5" />
      STOPPED
    </Badge>
  );
}

function SignalPill({ signal }) {
  const s = (signal || "HOLD").toUpperCase();
  if (s === "BUY") {
    return (
      <span className="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-semibold bg-[hsl(var(--success))]/15 text-[hsl(var(--success))] border border-[hsl(var(--success))]/30">
        BUY
      </span>
    );
  }
  if (s === "SELL") {
    return (
      <span className="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-semibold bg-[hsl(var(--danger))]/15 text-[hsl(var(--danger))] border border-[hsl(var(--danger))]/30">
        SELL
      </span>
    );
  }
  if (s === "NO_TRADE" || s === "NO TRADE") {
    return (
      <span className="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-semibold bg-amber-500/15 text-amber-400 border border-amber-500/30">
        NO TRADE
      </span>
    );
  }
  return (
    <span className="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-semibold bg-muted text-muted-foreground border border-border">
      {s}
    </span>
  );
}

const ScanCountdown = React.memo(function ScanCountdown({ active }) {
  const [countdown, setCountdown] = useState(60);
  useEffect(() => {
    if (!active) {
      setCountdown(60);
      return;
    }
    const timer = setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      setCountdown((prev) => (prev <= 1 ? 60 : prev - 1));
    }, 1000);
    return () => clearInterval(timer);
  }, [active]);
  if (!active) return null;
  return (
    <Badge variant="outline" className="font-mono text-xs gap-1">
      <Clock className="h-3 w-3 text-primary" />
      Next scan {countdown}s
    </Badge>
  );
});

export default function AutoAITraderPage() {
  const { user } = useAuth();
  const userId = user?.id || "default_user";

  const [dashboard, setDashboard] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [busyAction, setBusyAction] = useState("");

  // Strategy & config draft state
  const [manualCoins, setManualCoins] = useState([
    "BTCUSDT",
    "ETHUSDT",
    "BNBUSDT",
    "LTCUSDT",
    "ADAUSDT",
  ]);
  const [customCoin, setCustomCoin] = useState("");
  const [selectionMode, setSelectionMode] = useState("MANUAL");
  const [executionMode, setExecutionMode] = useState("PAPER");
  const [exchangeVenue, setExchangeVenue] = useState("binance_testnet");
  const [displayCurrency, setDisplayCurrency] = useState("INR");
  const [useTradeIntel, setUseTradeIntel] = useState(true);
  const [useLlmSignals, setUseLlmSignals] = useState(false);
  const [aiBearishExit, setAiBearishExit] = useState(false);
  const [stopLossPct, setStopLossPct] = useState("2.5");
  const [takeProfitPct, setTakeProfitPct] = useState("5.0");
  const [trailingStopPct, setTrailingStopPct] = useState("1.5");
  const [minEntryScore, setMinEntryScore] = useState("65");
  const [maxPositionPct, setMaxPositionPct] = useState("40");
  const [maxOpenPositions, setMaxOpenPositions] = useState("4");
  const [pauseExitMonitor, setPauseExitMonitor] = useState(true);
  const [stopExitMonitor, setStopExitMonitor] = useState(false);

  // Modals & inspected details
  const [allocateOpen, setAllocateOpen] = useState(false);
  const [allocAmount, setAllocAmount] = useState("2000");
  const [allocCurrency, setAllocCurrency] = useState("INR");
  const [allocConfirmed, setAllocConfirmed] = useState(false);

  const [withdrawOpen, setWithdrawOpen] = useState(false);
  const [withdrawTarget, setWithdrawTarget] = useState("CAPITAL");
  const [withdrawAmount, setWithdrawAmount] = useState("");
  const [withdrawCurrency, setWithdrawCurrency] = useState("INR");

  const [stopDialogOpen, setStopDialogOpen] = useState(false);
  const [emergencyDialogOpen, setEmergencyDialogOpen] = useState(false);
  const [emergencyActive, setEmergencyActive] = useState(false);
  const [emergencyAttention, setEmergencyAttention] = useState([]);
  const [selectedScannerCoin, setSelectedScannerCoin] = useState(null);
  const [chartSymbol, setChartSymbol] = useState("BTCUSDT");
  const [historyFilter, setHistoryFilter] = useState("ALL");
  const [kycEligible, setKycEligible] = useState(false);
  const [kycStatus, setKycStatus] = useState("KYC_PENDING");

  useEffect(() => {
    api.get("/trading-account/summary")
      .then(({ data }) => {
        setKycEligible(Boolean(data?.account?.live_trading_eligible));
        setKycStatus(data?.account?.kyc_status || "KYC_PENDING");
      })
      .catch(() => {
        setKycEligible(false);
      });
  }, []);

  const hydratedRef = useRef(false);
  const reqEpochRef = useRef(0);
  const inFlightRef = useRef(false);
  const autoScanTriggeredRef = useRef(false);

  const syncConfigDraft = useCallback((cfg) => {
    if (!cfg) return;
    setManualCoins(cfg.manual_coins || ["BTCUSDT", "ETHUSDT", "BNBUSDT", "LTCUSDT", "ADAUSDT"]);
    setSelectionMode(cfg.selection_mode || "MANUAL");
    setExecutionMode(cfg.execution_mode || "PAPER");
    setExchangeVenue(cfg.exchange_venue || "binance_testnet");
    setDisplayCurrency(cfg.display_currency || "INR");
    setUseTradeIntel(cfg.use_trade_intelligence !== false);
    setUseLlmSignals(!!cfg.use_llm_signals);
    setAiBearishExit(!!cfg.ai_bearish_exit_enabled);
    setStopLossPct(String(cfg.stop_loss_pct ?? 2.5));
    setTakeProfitPct(String(cfg.take_profit_pct ?? 5.0));
    setTrailingStopPct(String(cfg.trailing_stop_pct ?? 1.5));
    setMinEntryScore(String(cfg.min_entry_score ?? 65));
    setMaxPositionPct(String(cfg.max_position_pct ?? 40));
    setMaxOpenPositions(String(cfg.max_open_positions ?? 4));
    setPauseExitMonitor(cfg.pause_exit_monitoring !== false);
    setStopExitMonitor(!!cfg.stop_exit_monitoring);
  }, []);

  const loadDashboard = useCallback(
    async ({ refreshScanner = false, silent = false } = {}) => {
      if (silent && inFlightRef.current) return;
      inFlightRef.current = true;
      const epoch = ++reqEpochRef.current;
      if (!silent) setError(null);
      try {
        const { data } = await api.get("/auto-trader/dashboard", {
          params: { user_id: userId, refresh_scanner: refreshScanner },
          timeout: 35000,
        });
        if (epoch < reqEpochRef.current) return;
        setDashboard(data);
        if (!hydratedRef.current && data?.config) {
          syncConfigDraft(data.config);
          hydratedRef.current = true;
        }
        if ((!data?.scanner || data.scanner.length === 0) && !autoScanTriggeredRef.current) {
          autoScanTriggeredRef.current = true;
          api
            .post("/auto-trader/refresh-scanner", { user_id: userId }, { timeout: 60000 })
            .then(() => loadDashboard({ silent: true }))
            .catch(() => {});
        }
      } catch (e) {
        if (epoch < reqEpochRef.current) return;
        if (!silent) setError(getErrorMessage(e, "Failed to load AI trading system"));
      } finally {
        inFlightRef.current = false;
        setLoading(false);
      }
    },
    [userId, syncConfigDraft]
  );

  useEffect(() => {
    loadDashboard();
  }, [loadDashboard]);

  // Poll dashboard cleanly when tab is visible; countdown is isolated inside <ScanCountdown />
  useEffect(() => {
    const iv = setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      loadDashboard({ silent: true });
    }, 20000);
    return () => clearInterval(iv);
  }, [loadDashboard]);

  const traderStatus = dashboard?.config?.status || "STOPPED";

  const savePartialConfig = async (patch, successMsg = "Settings updated", refreshScanner = false) => {
    ++reqEpochRef.current;
    setBusyAction("config");
    try {
      const { data } = await api.post("/auto-trader/config", {
        user_id: userId,
        ...patch,
      });
      if (data?.config) syncConfigDraft(data.config);
      toast.success(successMsg);
      await loadDashboard({ refreshScanner, silent: true });
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to save configuration"));
    } finally {
      setBusyAction("");
    }
  };

  const handleControl = async (action, closePositions = false) => {
    ++reqEpochRef.current;
    setBusyAction(`ctrl_${action}`);
    try {
      const { data } = await api.post("/auto-trader/control", {
        user_id: userId,
        action,
        close_positions: closePositions,
      });
      toast.success(
        action === "START"
          ? "AI Automated Trading is now ACTIVE"
          : action === "PAUSE"
          ? "AI Trading PAUSED (new entries blocked; open exits monitored)"
          : closePositions
          ? "AI Trading STOPPED and open positions closed"
          : "AI Trading STOPPED"
      );
      setStopDialogOpen(false);
      if (data?.config) syncConfigDraft(data.config);
      await loadDashboard({ silent: true });
    } catch (e) {
      toast.error(getErrorMessage(e, `Failed to ${action.toLowerCase()} trading`));
    } finally {
      setBusyAction("");
    }
  };

  const handleRunCycle = async () => {
    ++reqEpochRef.current;
    setBusyAction("cycle");
    try {
      const { data } = await api.post("/auto-trader/run-cycle", { user_id: userId }, { timeout: 60000 });
      if (data?.status === "skipped") {
        toast.info(data.reason || "Trader is paused or stopped.");
      } else {
        const s = data.summary || {};
        toast.success(
          `Cycle finished: ${s.scanned || 0} analyzed · ${s.buys || 0} BUY · ${s.sells || 0} SELL`
        );
      }
      await loadDashboard({ silent: true });
    } catch (e) {
      toast.error(getErrorMessage(e, "AI cycle failed"));
    } finally {
      setBusyAction("");
    }
  };

  const handleRefreshScanner = async () => {
    setBusyAction("scanner");
    try {
      await api.post("/auto-trader/refresh-scanner", { user_id: userId }, { timeout: 60000 });
      toast.success("Market & Trade AI Intelligence scanner refreshed");
      await loadDashboard({ silent: true });
    } catch (e) {
      toast.error(getErrorMessage(e, "Scanner refresh failed"));
    } finally {
      setBusyAction("");
    }
  };

  const handleAnalyzeSingle = async (sym) => {
    setBusyAction(`analyze_${sym}`);
    try {
      const { data } = await api.post(
        "/auto-trader/analyze-symbol",
        { user_id: userId, symbol: sym, trigger_ai_signal: true },
        { timeout: 30000 }
      );
      if (data?.analysis) {
        setSelectedScannerCoin(data.analysis);
        toast.success(`Live Trade AI Intelligence updated for ${sym}`);
      }
      await loadDashboard({ silent: true });
    } catch (e) {
      toast.error(getErrorMessage(e, `Failed to analyze ${sym}`));
    } finally {
      setBusyAction("");
    }
  };

  const handleAllocate = async (e) => {
    e?.preventDefault?.();
    const num = parseFloat(allocAmount);
    if (!num || num <= 0) {
      toast.error("Enter a valid allocation amount");
      return;
    }
    if (!allocConfirmed) {
      toast.error("Check the explicit user authorization confirmation box first");
      return;
    }
    const rate = Number(dashboard?.inr_per_usdt || 88);
    const reqUsdt = allocCurrency === "INR" ? num / rate : num;
    const availSourceUsdt =
      executionMode === "LIVE"
        ? Number(dashboard?.main_wallet_usdt?.available || 0)
        : Number(dashboard?.paper_wallet_usdt?.available ?? 1000000);
    if (reqUsdt > availSourceUsdt + 1e-6) {
      toast.error(
        executionMode === "LIVE"
          ? "Insufficient SignalForge Main Wallet funds. Deposit via Payment Gateway in Wallet first."
          : "Insufficient Paper Sandbox cash. Reduce amount or reset Paper Sandbox."
      );
      return;
    }
    setBusyAction("allocate");
    try {
      await api.post("/auto-trader/allocate", {
        user_id: userId,
        amount: num,
        currency: allocCurrency,
        mode: executionMode,
        user_confirmed: true,
      });
      toast.success(
        `Locked ${allocCurrency === "INR" ? fmtINR(num) : fmtUSD(num)} into ${executionMode} AI Trading Vault`
      );
      setAllocateOpen(false);
      setAllocConfirmed(false);
      await loadDashboard({ silent: true });
    } catch (e) {
      toast.error(getErrorMessage(e, "Capital allocation failed"));
    } finally {
      setBusyAction("");
    }
  };

  const handleWithdraw = async (e) => {
    e?.preventDefault?.();
    const num = withdrawAmount.trim() ? parseFloat(withdrawAmount) : null;
    setBusyAction("withdraw");
    try {
      const { data } = await api.post("/auto-trader/withdraw", {
        user_id: userId,
        target: withdrawTarget,
        amount: num,
        currency: withdrawCurrency,
        mode: executionMode,
      });
      toast.success(
        `Withdrew ${fmtUSD(data.total_withdrawn_usdt)} (${fmtINR(
          data.total_withdrawn_usdt * (dashboard?.inr_per_usdt || 88)
        )})`
      );
      setWithdrawOpen(false);
      setWithdrawAmount("");
      await loadDashboard({ silent: true });
    } catch (e) {
      toast.error(getErrorMessage(e, "Withdrawal failed"));
    } finally {
      setBusyAction("");
    }
  };

  const handleClosePosition = async (symbol) => {
    if (!window.confirm(`Close open ${symbol} position at current market price?`)) return;
    setBusyAction(`close_${symbol}`);
    try {
      const { data } = await api.post("/auto-trader/close-position", {
        user_id: userId,
        symbol,
        mode: executionMode,
      });
      const r = data?.result || {};
      toast.success(
        `Closed ${symbol} | Net P&L: ${fmtINR(r.realized_pnl_inr)} (${fmtUSD(
          r.realized_pnl_usdt
        )})`
      );
      await loadDashboard({ silent: true });
    } catch (e) {
      toast.error(getErrorMessage(e, `Failed to close ${symbol}`));
    } finally {
      setBusyAction("");
    }
  };

  const handleEmergencyStop = async () => {
    setBusyAction("emergency_stop");
    try {
      const { data } = await api.post("/enterprise/emergency-stop", {
        reason: "Global Emergency STOP triggered from AI Auto Trader",
        cancel_pending_orders: true,
      });
      setEmergencyActive(true);
      setEmergencyAttention(data.open_positions_requiring_attention || []);
      setEmergencyDialogOpen(false);
      toast.warning(
        `Emergency STOP active · Cancelled ${data.cancelled_pending_orders} pending order(s). ${
          (data.open_positions_requiring_attention || []).length
        } open position(s) preserved.`
      );
      await loadDashboard({ silent: true });
    } catch (e) {
      toast.error(getErrorMessage(e, "Emergency STOP failed (sign in required)"));
    } finally {
      setBusyAction("");
    }
  };

  const handleEmergencyClear = async () => {
    setBusyAction("emergency_clear");
    try {
      await api.post("/enterprise/emergency-resume");
      setEmergencyActive(false);
      setEmergencyAttention([]);
      toast.success("Emergency STOP cleared. Trading remains STOPPED until you press Start.");
      await loadDashboard({ silent: true });
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to clear Emergency STOP"));
    } finally {
      setBusyAction("");
    }
  };

  const handleResetPaper = async () => {
    if (
      !window.confirm(
        "Reset Paper AI Trading Sandbox vault, positions, and sandbox history to 0?"
      )
    )
      return;
    setBusyAction("reset_paper");
    try {
      await api.post("/auto-trader/reset-paper", { user_id: userId });
      toast.success("Paper AI Trading Sandbox reset cleanly");
      await loadDashboard({ silent: true });
    } catch (e) {
      toast.error(getErrorMessage(e, "Reset failed"));
    } finally {
      setBusyAction("");
    }
  };

  const toggleManualCoin = async (sym) => {
    const exists = manualCoins.includes(sym);
    if (exists && manualCoins.length <= 1) {
      toast.warning("Select at least 1 cryptocurrency in Manual mode");
      return;
    }
    const next = exists ? manualCoins.filter((c) => c !== sym) : [...manualCoins, sym];
    setManualCoins(next);
    await savePartialConfig(
      { manual_coins: next, selection_mode: "MANUAL" },
      `Updated manual basket (${next.length} coins)`
    );
  };

  const addManualCoinSymbol = async (rawSym) => {
    let s = String(rawSym || "").trim().toUpperCase().replace("/", "");
    if (!s) return;
    if (!s.endsWith("USDT") && !s.endsWith("INR")) s += "USDT";
    setCustomCoin("");
    if (manualCoins.includes(s)) {
      toast.info(`${s} already selected`);
      return;
    }
    const next = [...manualCoins, s];
    setManualCoins(next);
    await savePartialConfig({ manual_coins: next, selection_mode: "MANUAL" }, `Added ${s}`);
  };

  const addCustomManualCoin = () => addManualCoinSymbol(customCoin);

  if (loading) {
    return (
      <div className="p-8 text-center text-sm text-muted-foreground animate-pulse">
        Loading AI Automated Crypto Trading System…
      </div>
    );
  }
  if (error) {
    return <ErrorState message={error} onRetry={() => loadDashboard()} />;
  }

  const vault = dashboard?.vault || {};
  const config = dashboard?.config || {};
  const activePositions = dashboard?.active_positions || [];
  const completedTrades = dashboard?.completed_trades || [];
  const tradeHistory = dashboard?.trade_history || [];
  const aiDecisions = dashboard?.ai_decisions || [];
  const capitalLedger = dashboard?.capital_ledger || [];
  const scanner = dashboard?.scanner || [];
  const exConn = dashboard?.exchange_connection || {};
  const mainWallet = dashboard?.main_wallet_usdt || {};
  const paperWallet = dashboard?.paper_wallet_usdt || {};
  const inrRate = Number(dashboard?.inr_per_usdt || 88);
  const allocNum = parseFloat(allocAmount) || 0;
  const allocUsdt = allocCurrency === "INR" ? allocNum / inrRate : allocNum;
  const allocSourceUsdt =
    executionMode === "LIVE" ? Number(mainWallet.available || 0) : Number(paperWallet.available ?? 1000000);
  const allocInsufficient =
    (executionMode === "LIVE" && allocSourceUsdt <= 0) || (allocNum > 0 && allocUsdt > allocSourceUsdt + 1e-6);

  const filteredHistory = tradeHistory.filter((t) => {
    if (historyFilter === "COMPLETED") return t.type === "SELL";
    if (historyFilter === "BUYS") return t.type === "BUY";
    return true;
  });

  const winningTrades = completedTrades.filter((t) => Number(t.realized_pnl_usdt || 0) > 0).length;
  const winRate =
    completedTrades.length > 0
      ? Math.round((winningTrades / completedTrades.length) * 100)
      : 0;

  const displayedCoinsPool = Array.from(
    new Set([...CORE_COINS, ...manualCoins])
  );

  return (
    <div className="px-4 md:px-6 lg:px-8 py-6 space-y-6 pb-24 w-full max-w-full overflow-x-hidden">
      {/* Global Emergency Stop Banner */}
      {emergencyActive ? (
        <div
          className="rounded-xl border border-[hsl(var(--down))]/60 bg-[hsl(var(--down))]/15 p-3.5 flex flex-wrap items-center justify-between gap-3"
          data-testid="emergency-stop-banner"
        >
          <div className="flex items-start gap-2 text-xs">
            <AlertTriangle className="h-4 w-4 text-[hsl(var(--down))] shrink-0 mt-0.5" />
            <div>
              <div className="font-semibold text-[hsl(var(--down))]">GLOBAL EMERGENCY STOP ACTIVE</div>
              <div className="text-foreground/90 mt-0.5">
                New orders are blocked. Existing open positions are preserved and NOT assumed closed
                {emergencyAttention.length ? ` (${emergencyAttention.map((p) => p.symbol).join(", ")} require manual review).` : "."}
              </div>
            </div>
          </div>
          <Button size="sm" variant="outline" onClick={handleEmergencyClear} disabled={!!busyAction} className="h-7 text-xs border-[hsl(var(--down))]/50">
            Clear Kill Switch
          </Button>
        </div>
      ) : null}

      {/* Execution Mode Banner (Clearly distinguishes PAPER vs LIVE Exchange) */}
      <div
        className={`rounded-xl border p-3.5 flex flex-wrap items-center justify-between gap-3 min-w-0 ${
          executionMode === "LIVE"
            ? "border-[hsl(var(--warning))]/50 bg-[hsl(var(--warning))]/10"
            : "border-primary/40 bg-primary/10"
        }`}
        data-testid="execution-mode-banner"
      >
        <div className="flex items-start gap-2.5 text-xs min-w-0 flex-1">
          <ShieldCheck
            className={`h-4 w-4 shrink-0 mt-0.5 ${
              executionMode === "LIVE" ? "text-[hsl(var(--warning))]" : "text-primary"
            }`}
          />
          <div className="min-w-0">
            <div className="font-semibold text-foreground flex items-center gap-2 flex-wrap">
              {executionMode === "LIVE" ? (
                <>
                  LIVE EXCHANGE MODE ({exchangeVenue === "binance_live" ? "SignalForge Global Spot" : "SignalForge Testnet Sandbox"})
                  <Badge
                    variant="outline"
                    className={
                      exConn.ready_for_live
                        ? "text-[hsl(var(--success))] border-[hsl(var(--success))]/40"
                        : "text-[hsl(var(--danger))] border-[hsl(var(--danger))]/40"
                    }
                  >
                    {exConn.ready_for_live ? "Exchange Keys Active" : "Exchange Keys Not Ready"}
                  </Badge>
                </>
              ) : (
                <>
                  PAPER TRADING SANDBOX (Simulated Execution on Live Market Feeds)
                  <Badge variant="outline" className="text-primary border-primary/40">
                    PAPER / TESTING
                  </Badge>
                </>
              )}
            </div>
            <div className="text-muted-foreground mt-0.5">
              {executionMode === "LIVE"
                ? "Capital allocated here locks funds inside your isolated vault. Real orders execute strictly via verified exchange API responses — never simulated on failure."
                : "Test strict ₹ capital locks, AI coin selection, Trade AI Intelligence signals, and SL/TP automation safely before enabling real-money exchange execution."}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 flex-wrap shrink-0">
          <div className="inline-flex rounded-lg border border-border bg-background/70 p-0.5 text-xs">
            <button
              type="button"
              onClick={() =>
                savePartialConfig(
                  { execution_mode: "PAPER" },
                  "Switched to Paper Trading Sandbox"
                )
              }
              data-testid="mode-paper-btn"
              className={`px-2.5 py-1 rounded-md font-medium transition-colors ${
                executionMode === "PAPER"
                  ? "bg-primary text-primary-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              Paper Sandbox
            </button>
            <button
              type="button"
              onClick={() => {
                if (!kycEligible) {
                  toast.error(
                    `Live Exchange is locked (${String(kycStatus).replace(/_/g, " ")}). Complete Crypto Trading Account KYC approval first.`
                  );
                  return;
                }
                savePartialConfig(
                  { execution_mode: "LIVE" },
                  "Switched to Live Exchange Vault"
                );
              }}
              aria-disabled={!kycEligible}
              title={!kycEligible ? "Complete Crypto Trading Account KYC to unlock Live Exchange trading" : "Switch to Live Exchange Vault"}
              data-testid="mode-live-btn"
              className={`px-2.5 py-1 rounded-md font-medium transition-colors inline-flex items-center gap-1 ${
                !kycEligible
                  ? "text-muted-foreground/60 cursor-not-allowed opacity-70"
                  : executionMode === "LIVE"
                    ? "bg-[hsl(var(--warning))] text-black"
                    : "text-muted-foreground hover:text-foreground"
              }`}
            >
              {!kycEligible ? <Lock className="h-3 w-3" /> : null}
              Live Exchange
            </button>
          </div>

          {!kycEligible && (
            <Link to="/trading-account">
              <Button variant="outline" size="sm" className="h-7 text-xs border-[hsl(var(--warning))]/40 text-[hsl(var(--warning))]">
                <Lock className="h-3 w-3 mr-1" /> Complete KYC to Unlock Live
              </Button>
            </Link>
          )}

          {executionMode === "LIVE" && (
            <div className="inline-flex rounded-lg border border-border bg-background/70 p-0.5 text-xs">
              <button
                type="button"
                onClick={() =>
                  savePartialConfig({ exchange_venue: "binance_testnet" }, "Venue: SignalForge Testnet Sandbox")
                }
                className={`px-2 py-1 rounded-md ${
                  exchangeVenue === "binance_testnet"
                    ? "bg-muted text-foreground font-medium"
                    : "text-muted-foreground"
                }`}
              >
                Testnet
              </button>
              <button
                type="button"
                onClick={() =>
                  savePartialConfig({ exchange_venue: "binance_live" }, "Venue: SignalForge Global Spot")
                }
                className={`px-2 py-1 rounded-md ${
                  exchangeVenue === "binance_live"
                    ? "bg-muted text-foreground font-medium"
                    : "text-muted-foreground"
                }`}
              >
                Spot Live
              </button>
            </div>
          )}

          {!exConn.ready_for_live && executionMode === "LIVE" && (
            <Link to="/settings?tab=exchanges">
              <Button variant="outline" size="sm" className="h-7 text-xs">
                Configure API Keys
              </Button>
            </Link>
          )}
        </div>
      </div>

      {/* Main Header + Status + Controls */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5 flex-wrap">
            <div className="h-9 w-9 rounded-lg bg-primary/10 border border-primary/30 flex items-center justify-center">
              <Bot className="h-5 w-5 text-primary" />
            </div>
            <h1 className="font-display text-2xl md:text-3xl font-bold tracking-tight">
              AI Automated Crypto Trading
            </h1>
            <StatusBadge status={traderStatus} />
            <ScanCountdown active={traderStatus === "ACTIVE"} />
          </div>
          <p className="text-xs md:text-sm text-muted-foreground mt-1">
            Strict isolated capital protection · Manual or AI-selected cryptos · Powered by technicals &amp; Trade AI Intelligence signals.
          </p>
        </div>

        {/* Master Controls */}
        <div className="flex items-center gap-2 flex-wrap">
          <div className="inline-flex rounded-lg border border-border bg-card p-0.5 text-xs mr-1">
            <button
              type="button"
              onClick={() => {
                setDisplayCurrency("INR");
                savePartialConfig({ display_currency: "INR" }, "Display currency: ₹ INR");
              }}
              data-testid="currency-inr-btn"
              className={`px-2.5 py-1 rounded-md font-mono ${
                displayCurrency === "INR"
                  ? "bg-primary text-primary-foreground font-semibold"
                  : "text-muted-foreground"
              }`}
            >
              ₹ INR
            </button>
            <button
              type="button"
              onClick={() => {
                setDisplayCurrency("USD");
                savePartialConfig({ display_currency: "USD" }, "Display currency: $ USDT");
              }}
              data-testid="currency-usd-btn"
              className={`px-2.5 py-1 rounded-md font-mono ${
                displayCurrency === "USD"
                  ? "bg-primary text-primary-foreground font-semibold"
                  : "text-muted-foreground"
              }`}
            >
              $ USDT
            </button>
          </div>

          {traderStatus !== "ACTIVE" ? (
            <Button
              size="sm"
              onClick={() => handleControl("START")}
              disabled={!!busyAction}
              className="bg-[hsl(var(--success))] hover:bg-[hsl(var(--success))]/90 text-black font-semibold gap-1.5"
              data-testid="start-ai-btn"
            >
              <Play className="h-3.5 w-3.5" />
              {traderStatus === "PAUSED" ? "Resume AI Trading" : "Start AI Trading"}
            </Button>
          ) : (
            <Button
              size="sm"
              variant="outline"
              onClick={() => handleControl("PAUSE")}
              disabled={!!busyAction}
              className="border-[hsl(var(--warning))]/50 text-[hsl(var(--warning))] hover:bg-[hsl(var(--warning))]/10 gap-1.5"
              data-testid="pause-ai-btn"
            >
              <Pause className="h-3.5 w-3.5" />
              Pause AI Trading
            </Button>
          )}

          {traderStatus !== "STOPPED" && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => setStopDialogOpen(true)}
              disabled={!!busyAction}
              className="border-[hsl(var(--danger))]/50 text-[hsl(var(--danger))] hover:bg-[hsl(var(--danger))]/10 gap-1.5"
              data-testid="stop-ai-btn"
            >
              <Square className="h-3.5 w-3.5" />
              Stop AI Trading
            </Button>
          )}

          <Button
            size="sm"
            variant="outline"
            onClick={handleRunCycle}
            disabled={!!busyAction}
            className="gap-1.5"
            data-testid="run-cycle-btn"
          >
            {busyAction === "cycle" ? (
              <RefreshCw className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Zap className="h-3.5 w-3.5 text-primary" />
            )}
            Run Cycle Now
          </Button>

          <Button
            size="sm"
            variant="destructive"
            onClick={() => setEmergencyDialogOpen(true)}
            disabled={!!busyAction}
            className="gap-1.5 font-semibold"
            data-testid="emergency-stop-btn"
          >
            <AlertTriangle className="h-3.5 w-3.5" />
            Emergency STOP
          </Button>

          {executionMode === "PAPER" && (
            <Button
              size="sm"
              variant="ghost"
              onClick={handleResetPaper}
              disabled={!!busyAction}
              className="text-muted-foreground hover:text-[hsl(var(--danger))] gap-1"
              data-testid="reset-paper-btn"
            >
              <Trash2 className="h-3.5 w-3.5" />
              Reset Sandbox
            </Button>
          )}
        </div>
      </div>

      {/* 24/7 Cloud Engine Status & 6-Step Launch Readiness Strip */}
      <div
        className="rounded-xl border border-border bg-card/80 p-4 space-y-3"
        data-testid="worker-readiness-panel"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 flex-wrap">
            <span
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border ${
                dashboard?.worker_status?.online
                  ? "bg-[hsl(var(--success))]/15 text-[hsl(var(--success))] border-[hsl(var(--success))]/40"
                  : "bg-[hsl(var(--warning))]/15 text-[hsl(var(--warning))] border-[hsl(var(--warning))]/40"
              }`}
              data-testid="worker-heartbeat-badge"
            >
              {dashboard?.worker_status?.is_cloud_hosted ? (
                <Cloud className="h-3.5 w-3.5" />
              ) : (
                <Server className="h-3.5 w-3.5" />
              )}
              {dashboard?.worker_status?.online
                ? dashboard?.worker_status?.is_cloud_hosted
                  ? "24/7 Cloud Worker Online"
                  : "Backend Engine Online (Local)"
                : "Worker Heartbeat Waiting"}
            </span>
            <span className="text-xs font-mono text-muted-foreground">
              Mode: {(dashboard?.worker_status?.worker_mode || "combined").toUpperCase()} · Cycles:{" "}
              {dashboard?.worker_status?.cycles_completed ?? 0}
              {dashboard?.worker_status?.age_seconds !== null &&
              dashboard?.worker_status?.age_seconds !== undefined
                ? ` · Last beat ${dashboard.worker_status.age_seconds}s ago`
                : ""}
            </span>
          </div>
          <div className="text-[11px] text-muted-foreground">
            {dashboard?.worker_status?.safe_when_laptop_off ? (
              <span className="text-[hsl(var(--success))] font-medium">
                Cloud-hosted &amp; durable — safe to close browser &amp; turn off laptop
              </span>
            ) : (
              <span>
                {dashboard?.worker_status?.message ||
                  "Continues automatically after browser closes while backend worker is running."}
              </span>
            )}
          </div>
        </div>

        {(dashboard?.readiness?.steps || []).length > 0 && (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
            {(dashboard?.readiness?.steps || []).map((st) => (
              <div
                key={st.key}
                className={`rounded-lg border px-3 py-2 text-xs ${
                  st.done
                    ? "border-[hsl(var(--success))]/30 bg-[hsl(var(--success))]/5"
                    : "border-border bg-background/50"
                }`}
              >
                <div className="flex items-start justify-between gap-2 font-medium text-foreground leading-snug">
                  <span>
                    {st.step}. {st.label}
                  </span>
                  {st.done ? (
                    <CheckCircle2 className="h-3.5 w-3.5 text-[hsl(var(--success))] shrink-0 mt-0.5" />
                  ) : (
                    <Clock className="h-3.5 w-3.5 text-[hsl(var(--warning))] shrink-0 mt-0.5" />
                  )}
                </div>
                <div className="text-[11px] text-muted-foreground mt-1 leading-snug break-words" title={st.detail}>
                  {st.detail}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Strict Capital Vault & Performance KPI Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-6 gap-3.5 min-w-0">
        {/* 1. Total Allocated Investment */}
        <div className="rounded-xl border border-border bg-card p-4 flex flex-col justify-between" data-testid="kpi-allocated">
          <div className="flex items-center justify-between text-xs text-muted-foreground mb-2">
            <span className="flex items-center gap-1 font-medium">
              <Lock className="h-3.5 w-3.5 text-primary" />
              Allocated Budget
            </span>
            <Button
              size="sm"
              variant="outline"
              className="h-6 px-2 text-[11px]"
              onClick={() => {
                setAllocConfirmed(false);
                setAllocateOpen(true);
              }}
              data-testid="open-allocate-modal-btn"
            >
              + Allocate
            </Button>
          </div>
          <DualValue dual={vault.allocated} currency={displayCurrency} />
          <div className="text-[11px] text-muted-foreground mt-2">
            {executionMode === "LIVE"
              ? `Funded from Wallet · Avail ${displayCurrency === "INR" ? fmtINR(mainWallet.available_inr) : fmtUSD(mainWallet.available)}`
              : `Hard ceiling · Paper Cash ${displayCurrency === "INR" ? fmtINR(paperWallet.available_inr) : fmtUSD(paperWallet.available)}`}
          </div>
        </div>

        {/* 2. Currently Invested */}
        <div className="rounded-xl border border-border bg-card p-4 flex flex-col justify-between" data-testid="kpi-invested">
          <div className="flex items-center justify-between text-xs text-muted-foreground mb-2">
            <span className="font-medium">Currently Invested</span>
            <span className="font-mono text-foreground">{vault.utilization_pct ?? 0}%</span>
          </div>
          <DualValue dual={vault.invested} currency={displayCurrency} />
          <div className="mt-2 space-y-1">
            <Progress value={vault.utilization_pct || 0} className="h-1.5" />
            <div className="text-[11px] text-muted-foreground">
              {activePositions.length} active trade{activePositions.length === 1 ? "" : "s"}
            </div>
          </div>
        </div>

        {/* 3. Available Balance (Trading Free + Realized Profit Withdrawable) */}
        <div className="rounded-xl border border-border bg-card p-4 flex flex-col justify-between" data-testid="kpi-available">
          <div className="flex items-center justify-between text-xs text-muted-foreground mb-2">
            <span className="font-medium">Available Balance</span>
            <Button
              size="sm"
              variant="outline"
              className="h-6 px-2 text-[11px]"
              onClick={() => {
                setWithdrawTarget("ALL_AVAILABLE");
                setWithdrawOpen(true);
              }}
              data-testid="open-withdraw-modal-btn"
            >
              Withdraw
            </Button>
          </div>
          <DualValue dual={vault.withdrawable_total || vault.available} currency={displayCurrency} />
          <div className="text-[11px] text-muted-foreground mt-2 space-y-0.5">
            <div className="text-foreground/85 font-mono">
              Cap free:{" "}
              {displayCurrency === "INR" ? fmtINR(vault.available?.inr) : fmtUSD(vault.available?.usdt)}
              {(vault.profit_vault?.usdt || 0) > 0 ? (
                <span className="text-[hsl(var(--up))]">
                  {" "}
                  + Profit:{" "}
                  {displayCurrency === "INR" ? fmtINR(vault.profit_vault?.inr) : fmtUSD(vault.profit_vault?.usdt)}
                </span>
              ) : null}
            </div>
            {(vault.sell_returned_to_available?.usdt || 0) > 0 ? (
              <div className="font-mono">
                Sell proceeds:{" "}
                {displayCurrency === "INR"
                  ? fmtINR(vault.sell_returned_to_available?.inr)
                  : fmtUSD(vault.sell_returned_to_available?.usdt)}
              </div>
            ) : null}
            <div>
              {executionMode === "LIVE"
                ? `Main wallet untouched: ${fmtINR(mainWallet.available_inr)}`
                : "Available principal + realized profits ready to withdraw"}
            </div>
          </div>
        </div>

        {/* 4. Total Profit & Loss (Realized + Unrealized) */}
        <div className="rounded-xl border border-border bg-card p-4 flex flex-col justify-between" data-testid="kpi-total-pnl">
          <div className="flex items-center justify-between text-xs text-muted-foreground mb-2">
            <span className="font-medium">Total P&amp;L</span>
            {(vault.profit_vault?.usdt || 0) > 0 ? (
              <Button
                size="sm"
                variant="outline"
                className="h-6 px-2 text-[10px] text-[hsl(var(--up))] border-[hsl(var(--up))]/40"
                onClick={() => {
                  setWithdrawTarget("PROFIT");
                  setWithdrawOpen(true);
                }}
              >
                Withdraw Profit
              </Button>
            ) : (
              <Badge variant="outline" className="text-[10px] font-mono">
                Separated
              </Badge>
            )}
          </div>
          <DualValue dual={vault.total_pnl} currency={displayCurrency} signed />
          <div className="text-[11px] text-muted-foreground mt-2 font-mono">
            Profit Vault:{" "}
            <span className="text-[hsl(var(--up))] font-semibold">
              {displayCurrency === "INR"
                ? fmtINR(vault.profit_vault?.inr)
                : fmtUSD(vault.profit_vault?.usdt)}
            </span>
          </div>
        </div>

        {/* 5. Daily Profit & Loss */}
        <div className="rounded-xl border border-border bg-card p-4 flex flex-col justify-between" data-testid="kpi-daily-pnl">
          <div className="flex items-center justify-between text-xs text-muted-foreground mb-2">
            <span className="font-medium">Daily P&amp;L (UTC)</span>
            <Activity className="h-3.5 w-3.5 text-primary" />
          </div>
          <DualValue dual={vault.daily_pnl} currency={displayCurrency} signed />
          <div className="text-[11px] text-muted-foreground mt-2 font-mono">
            Unrealized:{" "}
            {displayCurrency === "INR"
              ? fmtINR(vault.unrealized_pnl?.inr)
              : fmtUSD(vault.unrealized_pnl?.usdt)}
          </div>
        </div>

        {/* 6. Completed Trades & Fees */}
        <div className="rounded-xl border border-border bg-card p-4 flex flex-col justify-between" data-testid="kpi-fees">
          <div className="flex items-center justify-between text-xs text-muted-foreground mb-2">
            <span className="font-medium">Fees &amp; Completed</span>
            <span className="font-mono text-xs text-foreground">{winRate}% Win</span>
          </div>
          <DualValue dual={vault.total_fees} currency={displayCurrency} />
          <div className="text-[11px] text-muted-foreground mt-2">
            {completedTrades.length} completed · {tradeHistory.length} executions
          </div>
        </div>
      </div>

      {/* Zero Allocation Callout */}
      {Number(vault.allocated?.usdt || 0) <= 0 && (
        <div className="rounded-xl border border-primary/40 bg-primary/8 p-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-start gap-2.5 text-sm">
            <Wallet className="h-5 w-5 text-primary shrink-0 mt-0.5" />
            <div>
              <div className="font-semibold text-foreground">
                Step 1: Lock a Fixed Capital Budget (e.g. ₹2,000)
              </div>
              <div className="text-xs text-muted-foreground mt-0.5">
                Allocate capital inside your isolated AI vault first. The engine will strictly trade only within that allocation and never access your remaining wallet funds.
              </div>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                setAllocCurrency("INR");
                setAllocAmount("2000");
                setAllocateOpen(true);
              }}
              data-testid="quick-allocate-2000-btn"
            >
              Allocate ₹2,000
            </Button>
          </div>
        </div>
      )}

      {/* Configuration Row: Crypto Selection (Option A & B) + Strategy & Trade Intelligence Rules */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Left: Crypto Selection */}
        <div className="lg:col-span-6 rounded-xl border border-border bg-card p-5 space-y-4">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <div>
              <h2 className="font-display font-semibold text-base flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-primary" />
                Cryptocurrency Selection
              </h2>
              <p className="text-xs text-muted-foreground">
                Pick Option A for specific coins or Option B to let AI select the best market setups.
              </p>
            </div>
            <div className="inline-flex rounded-lg border border-border bg-background/70 p-0.5 text-xs">
              <button
                type="button"
                onClick={() => {
                  setSelectionMode("MANUAL");
                  savePartialConfig({ selection_mode: "MANUAL" }, "Selection Mode: Option A (Manual)");
                }}
                data-testid="select-mode-manual"
                className={`px-3 py-1.5 rounded-md font-medium transition-colors ${
                  selectionMode === "MANUAL"
                    ? "bg-primary text-primary-foreground"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Option A: Manual
              </button>
              <button
                type="button"
                onClick={() => {
                  setSelectionMode("AUTO");
                  savePartialConfig({ selection_mode: "AUTO" }, "Selection Mode: Option B (AI Auto)");
                }}
                data-testid="select-mode-auto"
                className={`px-3 py-1.5 rounded-md font-medium transition-colors ${
                  selectionMode === "AUTO"
                    ? "bg-primary text-primary-foreground"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Option B: AI Auto-Select
              </button>
            </div>
          </div>

          {selectionMode === "MANUAL" ? (
            <div className="space-y-3" data-testid="manual-coins-panel">
              <div className="flex flex-wrap gap-2">
                {displayedCoinsPool.map((sym) => {
                  const selected = manualCoins.includes(sym);
                  const isInr = sym.endsWith("INR");
                  const ticker = sym.replace("USDT", "");
                  return (
                    <button
                      key={sym}
                      type="button"
                      onClick={() => toggleManualCoin(sym)}
                      data-testid={`coin-chip-${ticker}`}
                      className={`px-3 py-1.5 rounded-lg border text-xs font-mono font-medium transition-all flex items-center gap-1.5 ${
                        selected
                          ? "border-primary bg-primary/15 text-primary"
                          : "border-border bg-background/40 text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      {selected && <CheckCircle2 className="h-3.5 w-3.5" />}
                      {isInr ? sym : ticker}
                    </button>
                  );
                })}
              </div>
              <div className="flex flex-wrap items-center gap-2 pt-1">
                <CoinSelector
                  value=""
                  onChange={(sym) => addManualCoinSymbol(sym)}
                  placeholder="Pick any National (INR) or Global coin…"
                  testId="auto-trader-coin-selector"
                  className="w-64"
                />
                <Input
                  value={customCoin}
                  onChange={(e) => setCustomCoin(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && addCustomManualCoin()}
                  placeholder="Or type ticker e.g. SUI, POLINR…"
                  className="h-9 text-xs font-mono max-w-[200px]"
                />
                <Button size="sm" variant="outline" className="h-9 text-xs gap-1" onClick={addCustomManualCoin}>
                  <Plus className="h-3.5 w-3.5" /> Add Coin
                </Button>
              </div>
              <div className="text-[11px] text-muted-foreground">
                Active basket ({manualCoins.length}):{" "}
                <span className="font-mono text-foreground">{manualCoins.join(", ")}</span>
              </div>
            </div>
          ) : (
            <div className="rounded-lg border border-primary/30 bg-primary/5 p-3.5 space-y-2.5" data-testid="auto-coins-panel">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-foreground flex items-center gap-1.5">
                  <Brain className="h-4 w-4 text-primary" />
                  AI Autonomous Market Ranking Active
                </span>
                <Button
                  size="sm"
                  variant="outline"
                  className="h-7 text-xs gap-1"
                  onClick={handleRefreshScanner}
                  disabled={!!busyAction}
                >
                  <RefreshCw className={`h-3 w-3 ${busyAction === "scanner" ? "animate-spin" : ""}`} />
                  Re-Rank Market
                </Button>
              </div>
              <p className="text-xs text-muted-foreground">
                AI evaluates tracked National (India INR) &amp; International (Global USDT) crypto assets across trend, price action, 24h volume, volatility, technical indicators, R:R ratio, and Trade AI Intelligence signals, picking the highest-conviction pairs up to {maxOpenPositions} open positions.
              </p>
              <div className="flex flex-wrap gap-1.5">
                {(config.ai_selected_coins?.length ? config.ai_selected_coins : scanner.slice(0, 4).map((s) => s.symbol)).map((sym) => {
                  const row = scanner.find((x) => x.symbol === sym);
                  return (
                    <Badge key={sym} variant="outline" className="font-mono text-xs border-primary/40 text-primary bg-primary/10">
                      {sym.endsWith("INR") ? sym : sym.replace("USDT", "")}
                      {row ? ` (${row.opportunity_score}/100)` : ""}
                    </Badge>
                  );
                })}
              </div>
              {(() => {
                if (!scanner.length) return null;
                const buys = scanner.filter((s) => s.signal === "BUY").length;
                const holds = scanner.filter((s) => s.signal === "HOLD").length;
                const sells = scanner.filter((s) => s.signal === "SELL").length;
                const noTrades = scanner.filter((s) => s.signal === "NO_TRADE").length;
                const topRow = scanner[0];
                const slNum = parseFloat(stopLossPct) || 0;
                const tpNum = parseFloat(takeProfitPct) || 0;
                const minScore = parseInt(minEntryScore, 10) || 65;
                if (buys > 0 && slNum <= tpNum) return null;
                return (
                  <div
                    className="rounded-md border border-[hsl(var(--warning))]/35 bg-[hsl(var(--warning))]/8 px-3 py-2 text-[11px] space-y-1"
                    data-testid="ai-buy-diagnostic-banner"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 font-medium text-foreground">
                      <span>
                        {buys === 0
                          ? "Why no new BUY right now (Live Market Protection):"
                          : "Risk/Reward Notice:"}
                      </span>
                      <span className="font-mono text-[10px] text-muted-foreground">
                        {buys} BUY · {holds} HOLD · {sells} SELL · {noTrades} NO TRADE
                      </span>
                    </div>
                    {buys === 0 && topRow ? (
                      <div className="text-muted-foreground leading-snug">
                        Top setup <span className="font-mono text-foreground">{topRow.symbol}</span> ({topRow.opportunity_score}/{minScore} min):{" "}
                        {topRow.reason || "Waiting for bullish entry alignment."}
                      </div>
                    ) : null}
                    {slNum > tpNum && slNum > 0 ? (
                      <div className="text-[hsl(var(--warning))] leading-snug">
                        Stop-Loss ({slNum}%) is wider than Take-Profit ({tpNum}%). Consider setting SL lower (e.g. 2.5%) and TP higher (e.g. 5%) for healthier risk/reward.
                      </div>
                    ) : null}
                  </div>
                );
              })()}
            </div>
          )}
        </div>

        {/* Right: Risk Rules & Trade AI Intelligence Signal Engine */}
        <div className="lg:col-span-6 rounded-xl border border-border bg-card p-5 space-y-4">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <div>
              <h2 className="font-display font-semibold text-base flex items-center gap-2">
                <SlidersHorizontal className="h-4 w-4 text-primary" />
                Risk Guardrails &amp; Trade Intelligence Signals
              </h2>
              <p className="text-xs text-muted-foreground">
                Configure Stop-Loss, Take-Profit, trailing exits, and Website Trade AI Intelligence integration.
              </p>
            </div>
            <Button
              size="sm"
              onClick={() =>
                savePartialConfig(
                  {
                    use_trade_intelligence: useTradeIntel,
                    use_llm_signals: useLlmSignals,
                    ai_bearish_exit_enabled: aiBearishExit,
                    stop_loss_pct: parseFloat(stopLossPct) || 2.5,
                    take_profit_pct: parseFloat(takeProfitPct) || 5.0,
                    trailing_stop_pct: parseFloat(trailingStopPct) || 0.0,
                    min_entry_score: parseInt(minEntryScore, 10) || 65,
                    max_position_pct: Math.min(100, Math.max(5, parseFloat(maxPositionPct) || 40)),
                    max_open_positions: Math.min(15, Math.max(1, parseInt(maxOpenPositions, 10) || 4)),
                    pause_exit_monitoring: pauseExitMonitor,
                    stop_exit_monitoring: stopExitMonitor,
                  },
                  "Rules saved — synced open SL/TP & re-evaluated market",
                  true
                )
              }
              disabled={busyAction === "config"}
              data-testid="save-rules-btn"
            >
              Save Rules
            </Button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 rounded-lg border border-border/80 bg-background/40 p-3 text-xs">
            <div className="flex items-center justify-between gap-2">
              <div>
                <div className="font-medium text-foreground">Use Trade AI Intelligence</div>
                <div className="text-[11px] text-muted-foreground">5-Agent + Circuit Breaker + /ai/signal</div>
              </div>
              <Switch checked={useTradeIntel} onCheckedChange={setUseTradeIntel} data-testid="toggle-trade-intel" />
            </div>
            <div className="flex items-center justify-between gap-2">
              <div>
                <div className="font-medium text-foreground">Live AI Signal Confirmation</div>
                <div className="text-[11px] text-muted-foreground">Query SignalForge Dual-AI Engine when uncached</div>
              </div>
              <Switch checked={useLlmSignals} onCheckedChange={setUseLlmSignals} />
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
            <div>
              <Label className="text-[11px] text-muted-foreground">Stop-Loss %</Label>
              <Input value={stopLossPct} onChange={(e) => setStopLossPct(e.target.value)} type="number" step="0.5" className="h-8 mt-1 font-mono" />
            </div>
            <div>
              <Label className="text-[11px] text-muted-foreground">Take-Profit %</Label>
              <Input value={takeProfitPct} onChange={(e) => setTakeProfitPct(e.target.value)} type="number" step="0.5" className="h-8 mt-1 font-mono" />
            </div>
            <div>
              <Label className="text-[11px] text-muted-foreground">Trailing Stop % (0=off)</Label>
              <Input value={trailingStopPct} onChange={(e) => setTrailingStopPct(e.target.value)} type="number" step="0.5" className="h-8 mt-1 font-mono" />
            </div>
            <div>
              <Label className="text-[11px] text-muted-foreground">Min Entry Score (40-95)</Label>
              <Input value={minEntryScore} onChange={(e) => setMinEntryScore(e.target.value)} type="number" className="h-8 mt-1 font-mono" />
            </div>
            <div>
              <Label className="text-[11px] text-muted-foreground">Max Per-Coin % (5-100)</Label>
              <Input value={maxPositionPct} onChange={(e) => setMaxPositionPct(e.target.value)} type="number" step="0.1" min={5} max={100} className="h-8 mt-1 font-mono" />
            </div>
            <div>
              <Label className="text-[11px] text-muted-foreground">Max Open Trades (1-15)</Label>
              <Input value={maxOpenPositions} onChange={(e) => setMaxOpenPositions(e.target.value)} type="number" min={1} max={15} className="h-8 mt-1 font-mono" />
            </div>
          </div>

          {(() => {
            const pctNum = Math.max(1, parseFloat(maxPositionPct) || 10);
            const maxPosNum = Math.max(1, parseInt(maxOpenPositions, 10) || 4);
            const totalCoveragePct = Math.round(pctNum * maxPosNum);
            const budgetCapSlots = Math.floor(100 / pctNum);
            const recommendedPctForSlots = Math.max(5, Math.floor((100 / maxPosNum) * 10) / 10);
            const isOverAllocated = totalCoveragePct > 100 && maxPosNum > budgetCapSlots;
            return (
              <div className="rounded-lg border border-primary/25 bg-primary/5 px-3 py-2 text-[11px] text-muted-foreground flex flex-wrap items-center justify-between gap-2">
                <span>
                  <strong className="text-foreground">Slot &amp; Capital Capacity:</strong>{" "}
                  {activePositions.length} / {maxPosNum} active trades ·{" "}
                  ~{displayCurrency === "INR"
                    ? fmtINR((vault?.allocated?.inr || 0) * (pctNum / 100))
                    : fmtUSD((vault?.allocated?.usdt || 0) * (pctNum / 100))}{" "}
                  per coin ({pctNum}%)
                  {isOverAllocated ? (
                    <span className="text-[hsl(var(--warning))] ml-1">
                      · {pctNum}% per coin fits max {budgetCapSlots} trades in 100% budget
                    </span>
                  ) : null}
                </span>
                <div className="flex items-center gap-2">
                  {isOverAllocated && (
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      className="h-6 px-2 text-[10px] border-[hsl(var(--warning))]/50 text-[hsl(var(--warning))]"
                      onClick={() => setMaxPositionPct(String(recommendedPctForSlots))}
                      data-testid="auto-fit-slots-btn"
                    >
                      Fit {maxPosNum} Trades ({recommendedPctForSlots}%)
                    </Button>
                  )}
                  <span className={`font-mono ${isOverAllocated ? "text-[hsl(var(--warning))]" : "text-primary"}`}>
                    Total Capital Allocation: {totalCoveragePct}%
                  </span>
                </div>
              </div>
            );
          })()}

          <div className="flex flex-wrap gap-4 pt-1 text-xs">
            <label className="flex items-center gap-2 cursor-pointer" title="When OFF (recommended), open positions exit strictly via your Stop-Loss %, Take-Profit %, and Trailing Stop % rules">
              <Switch checked={aiBearishExit} onCheckedChange={setAiBearishExit} data-testid="toggle-ai-bearish-exit" />
              <span className="text-muted-foreground">Auto-sell early on AI Bearish signal (before SL)</span>
            </label>
            <label className="flex items-center gap-2 cursor-pointer">
              <Switch checked={pauseExitMonitor} onCheckedChange={setPauseExitMonitor} />
              <span className="text-muted-foreground">Keep SL/TP exits active when Paused</span>
            </label>
            <label className="flex items-center gap-2 cursor-pointer">
              <Switch checked={stopExitMonitor} onCheckedChange={setStopExitMonitor} />
              <span className="text-muted-foreground">Keep SL/TP exits active when Stopped</span>
            </label>
          </div>
        </div>
      </div>

      {/* Live Market & Bar Analysis (Candles, Line, Area, OHLC, Bar Δ %, 24-Bar Momentum) */}
      <AutoTraderLiveAnalysis
        selectedSymbol={chartSymbol}
        onSelectSymbol={setChartSymbol}
        activePositions={activePositions}
        scannerCoins={scanner}
      />

      {/* Operational Tabs */}
      <Tabs defaultValue="positions" className="w-full">
        <TabsList className="flex flex-wrap h-auto gap-1 bg-card border border-border p-1">
          <TabsTrigger value="positions" className="text-xs" data-testid="tab-positions">
            Active Trades ({activePositions.length})
          </TabsTrigger>
          <TabsTrigger value="scanner" className="text-xs" data-testid="tab-scanner">
            AI Market &amp; Trade Intelligence ({scanner.length})
          </TabsTrigger>
          <TabsTrigger value="history" className="text-xs" data-testid="tab-history">
            Buy &amp; Sell History ({tradeHistory.length})
          </TabsTrigger>
          <TabsTrigger value="decisions" className="text-xs" data-testid="tab-decisions">
            AI Decisions &amp; Explanations ({aiDecisions.length})
          </TabsTrigger>
          <TabsTrigger value="ledger" className="text-xs" data-testid="tab-ledger">
            Capital &amp; Profit Ledger ({capitalLedger.length})
          </TabsTrigger>
          <TabsTrigger value="analytics" className="text-xs" data-testid="tab-analytics">
            Analytics
          </TabsTrigger>
          <TabsTrigger value="orders" className="text-xs" data-testid="tab-orders">
            Orders
          </TabsTrigger>
          <TabsTrigger value="health" className="text-xs" data-testid="tab-health">
            System Health
          </TabsTrigger>
          <TabsTrigger value="exchanges" className="text-xs" data-testid="tab-exchanges">
            Exchanges
          </TabsTrigger>
        </TabsList>

        {/* TAB 1: Active Positions */}
        <TabsContent value="positions" className="mt-4">
          <div className="rounded-xl border border-border bg-card overflow-hidden">
            {activePositions.length === 0 ? (
              <div className="p-8 text-center text-sm text-muted-foreground">
                No active AI positions open right now. Allocate capital and start AI trading or click <strong>Run Cycle Now</strong> to scan live setups.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="border-b border-border bg-muted/30 text-muted-foreground uppercase text-[11px]">
                    <tr>
                      <th className="text-left px-4 py-3">Asset</th>
                      <th className="text-right px-4 py-3">Qty</th>
                      <th className="text-right px-4 py-3">Entry Price</th>
                      <th className="text-right px-4 py-3">Live Price</th>
                      <th className="text-right px-4 py-3">Invested</th>
                      <th className="text-right px-4 py-3">Stop-Loss / Take-Profit</th>
                      <th className="text-right px-4 py-3">Unrealized P&amp;L</th>
                      <th className="text-right px-4 py-3">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {activePositions.map((p) => {
                      const posPnl = Number(p.unrealized_pnl_usdt || 0) >= 0;
                      return (
                        <tr key={p.id || p.symbol} className="hover:bg-muted/20">
                          <td className="px-4 py-3">
                            <div className="font-mono font-semibold text-sm text-foreground">{p.symbol}</div>
                            <div className="flex items-center gap-1.5 mt-0.5">
                              <Badge variant="outline" className="text-[10px]">
                                {p.mode}
                              </Badge>
                              <span className="text-[11px] text-muted-foreground">
                                Score {p.entry_score}/100 · {p.entry_regime}
                              </span>
                            </div>
                          </td>
                          <td className="px-4 py-3 text-right font-mono">{Number(p.quantity || 0).toFixed(6)}</td>
                          <td className="px-4 py-3 text-right font-mono">{fmtPrice(p.average_entry_price, p.symbol)}</td>
                          <td className="px-4 py-3 text-right font-mono">{fmtPrice(p.current_price, p.symbol)}</td>
                          <td className="px-4 py-3 text-right font-mono">
                            <div>{displayCurrency === "INR" ? fmtINR(p.cost_basis_inr) : fmtUSD(p.cost_basis_usdt)}</div>
                            <div className="text-[10px] text-muted-foreground">
                              {displayCurrency === "INR" ? fmtUSD(p.cost_basis_usdt) : fmtINR(p.cost_basis_inr)}
                            </div>
                          </td>
                          <td className="px-4 py-3 text-right font-mono">
                            <div className="text-[hsl(var(--down))]">SL: {fmtPrice(p.stop_loss, p.symbol)}</div>
                            <div className="text-[hsl(var(--up))]">TP: {fmtPrice(p.take_profit, p.symbol)}</div>
                          </td>
                          <td className="px-4 py-3 text-right font-mono">
                            <div className={`font-semibold ${posPnl ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}`}>
                              {posPnl ? "+" : ""}
                              {displayCurrency === "INR" ? fmtINR(p.unrealized_pnl_inr) : fmtUSD(p.unrealized_pnl_usdt)}
                            </div>
                            <div className={`text-[11px] ${posPnl ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}`}>
                              ({posPnl ? "+" : ""}{p.pnl_pct}%)
                            </div>
                          </td>
                          <td className="px-4 py-3 text-right">
                            <Button
                              size="sm"
                              variant="outline"
                              className="h-7 text-xs border-[hsl(var(--danger))]/40 text-[hsl(var(--danger))] hover:bg-[hsl(var(--danger))]/10"
                              onClick={() => handleClosePosition(p.symbol)}
                              disabled={busyAction === `close_${p.symbol}`}
                            >
                              Sell / Close
                            </Button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </TabsContent>

        {/* TAB 2: AI Market Scanner & Trade Intelligence Signals */}
        <TabsContent value="scanner" className="mt-4 space-y-4">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <div className="text-xs text-muted-foreground">
              Real-time quantitative indicators merged with SignalForge Trade AI Intelligence (5 Agents, Regime Detector, Circuit Breaker &amp; Website AI Signals).
            </div>
            <div className="flex items-center gap-2">
              <Link to="/trade-intelligence">
                <Button size="sm" variant="outline" className="h-7 text-xs gap-1">
                  <Brain className="h-3.5 w-3.5 text-primary" /> Open Full Trade Intelligence
                </Button>
              </Link>
              <Button size="sm" variant="outline" className="h-7 text-xs gap-1" onClick={handleRefreshScanner} disabled={!!busyAction}>
                <RefreshCw className={`h-3 w-3 ${busyAction === "scanner" ? "animate-spin" : ""}`} />
                Refresh Market Scan
              </Button>
            </div>
          </div>

          <div className="rounded-xl border border-border bg-card overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="border-b border-border bg-muted/30 text-muted-foreground uppercase text-[11px]">
                  <tr>
                    <th className="text-left px-4 py-3">Coin</th>
                    <th className="text-right px-4 py-3">Live Price</th>
                    <th className="text-right px-4 py-3">24h %</th>
                    <th className="text-right px-4 py-3">RSI / Vol Ratio</th>
                    <th className="text-center px-4 py-3">Trade Intel Verdict</th>
                    <th className="text-right px-4 py-3">AI Score</th>
                    <th className="text-center px-4 py-3">Engine Signal</th>
                    <th className="text-left px-4 py-3">Reasoning &amp; Strategy</th>
                    <th className="text-right px-4 py-3">Inspect</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {scanner.map((row) => (
                    <tr
                      key={row.symbol}
                      className="hover:bg-muted/20 cursor-pointer"
                      onClick={() => setSelectedScannerCoin(row)}
                    >
                      <td className="px-4 py-3 font-mono font-semibold text-foreground">
                        <div className="flex items-center gap-1.5">
                          <span>{row.symbol}</span>
                          <Badge variant="outline" className="text-[9px] px-1 py-0 uppercase">
                            {row.symbol?.endsWith("INR") ? "INR" : "Global"}
                          </Badge>
                        </div>
                        <div className="text-[10px] font-normal text-muted-foreground">{row.regime}</div>
                      </td>
                      <td className="px-4 py-3 text-right font-mono">{fmtPrice(row.price, row.symbol)}</td>
                      <td className={`px-4 py-3 text-right font-mono ${Number(row.pct_change_24h) >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}`}>
                        {Number(row.pct_change_24h) >= 0 ? "+" : ""}{row.pct_change_24h ?? 0}%
                      </td>
                      <td className="px-4 py-3 text-right font-mono text-muted-foreground">
                        RSI {row.rsi ?? "—"} · {row.volume_ratio ?? "1.0"}x
                      </td>
                      <td className="px-4 py-3 text-center">
                        <Badge variant="outline" className="text-[10px]">
                          {row.ti_verdict || "WAIT"} ({row.trade_intel_score}/100)
                        </Badge>
                        {row.website_signal && (
                          <div className="text-[10px] text-primary mt-0.5">
                            Signal: {row.website_signal.action} ({row.website_signal.confidence}%)
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3 text-right font-mono font-bold text-foreground">
                        {row.opportunity_score}/100
                      </td>
                      <td className="px-4 py-3 text-center">
                        <SignalPill signal={row.signal} />
                      </td>
                      <td className="px-4 py-3 max-w-xs truncate text-muted-foreground" title={row.reason}>
                        {row.reason}
                      </td>
                      <td className="px-4 py-3 text-right" onClick={(e) => e.stopPropagation()}>
                        <Button
                          size="sm"
                          variant="ghost"
                          className="h-7 text-xs px-2 text-primary"
                          onClick={() => handleAnalyzeSingle(row.symbol)}
                          disabled={busyAction === `analyze_${row.symbol}`}
                        >
                          {busyAction === `analyze_${row.symbol}` ? "Scanning…" : "Deep Scan"}
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {selectedScannerCoin && (
            <div className="rounded-xl border border-primary/40 bg-card p-5 space-y-3">
              <div className="flex items-center justify-between flex-wrap gap-2">
                <div className="flex items-center gap-2">
                  <Brain className="h-4 w-4 text-primary" />
                  <h3 className="font-display font-semibold text-base">
                    {selectedScannerCoin.symbol} — 5-Agent Trade Intelligence Breakdown
                  </h3>
                  <SignalPill signal={selectedScannerCoin.signal} />
                </div>
                <Button size="sm" variant="ghost" onClick={() => setSelectedScannerCoin(null)}>
                  Dismiss
                </Button>
              </div>
              <p className="text-xs text-muted-foreground">{selectedScannerCoin.reason}</p>
              {selectedScannerCoin.five_agents && (
                <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
                  {Object.entries(selectedScannerCoin.five_agents).map(([k, ag]) => (
                    <div key={k} className="rounded-lg border border-border bg-background/50 p-2.5 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="capitalize font-semibold">{k}</span>
                        <span className="font-mono font-bold text-primary">{ag.score}/100</span>
                      </div>
                      <div className="text-[11px] text-muted-foreground mt-1">{ag.rationale}</div>
                    </div>
                  ))}
                </div>
              )}
              {selectedScannerCoin.refusal_reasons?.length > 0 && (
                <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 text-xs space-y-1">
                  <div className="font-semibold text-amber-400">Risk &amp; Refusal Checks:</div>
                  {selectedScannerCoin.refusal_reasons.map((rr, idx) => (
                    <div key={idx} className="text-muted-foreground">{rr}</div>
                  ))}
                </div>
              )}
            </div>
          )}
        </TabsContent>

        {/* TAB 3: Buy/Sell & Completed History */}
        <TabsContent value="history" className="mt-4 space-y-3">
          <div className="flex items-center gap-2">
            {["ALL", "COMPLETED", "BUYS"].map((f) => (
              <Button
                key={f}
                size="sm"
                variant={historyFilter === f ? "default" : "outline"}
                className="h-7 text-xs"
                onClick={() => setHistoryFilter(f)}
              >
                {f === "ALL" ? "All Executions" : f === "COMPLETED" ? "Completed Sells" : "Buy Entries"}
              </Button>
            ))}
          </div>
          <div className="rounded-xl border border-border bg-card overflow-hidden">
            {filteredHistory.length === 0 ? (
              <div className="p-8 text-center text-sm text-muted-foreground">
                No executed BUY or SELL orders in {executionMode} mode yet.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="border-b border-border bg-muted/30 text-muted-foreground uppercase text-[11px]">
                    <tr>
                      <th className="text-left px-4 py-3">Time</th>
                      <th className="text-left px-4 py-3">Coin &amp; Mode</th>
                      <th className="text-center px-4 py-3">Side</th>
                      <th className="text-right px-4 py-3">Price</th>
                      <th className="text-right px-4 py-3">Qty</th>
                      <th className="text-right px-4 py-3">Value</th>
                      <th className="text-right px-4 py-3">Fee</th>
                      <th className="text-right px-4 py-3">Realized P&amp;L</th>
                      <th className="text-left px-4 py-3">Reason / Exchange Ref</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {filteredHistory.map((t) => {
                      const hasPnl = t.realized_pnl_usdt !== null && t.realized_pnl_usdt !== undefined;
                      const posPnl = Number(t.realized_pnl_usdt || 0) >= 0;
                      return (
                        <tr key={t.id} className="hover:bg-muted/20">
                          <td className="px-4 py-3 text-muted-foreground whitespace-nowrap">
                            {shortDate(t.created_at)}
                          </td>
                          <td className="px-4 py-3">
                            <span className="font-mono font-semibold">{t.symbol}</span>{" "}
                            <Badge variant="outline" className="text-[10px] ml-1">{t.mode}</Badge>
                          </td>
                          <td className="px-4 py-3 text-center">
                            <SignalPill signal={t.type} />
                          </td>
                          <td className="px-4 py-3 text-right font-mono">{fmtPrice(t.price, t.symbol)}</td>
                          <td className="px-4 py-3 text-right font-mono">{Number(t.quantity || 0).toFixed(6)}</td>
                          <td className="px-4 py-3 text-right font-mono">
                            <div>{displayCurrency === "INR" ? fmtINR(t.amount_inr) : fmtUSD(t.amount_usdt)}</div>
                            {t.type === "SELL" && (
                              <div className="text-[10px] text-primary/90 mt-0.5">
                                →{" "}
                                {displayCurrency === "INR"
                                  ? fmtINR(t.principal_returned_inr ?? t.amount_inr)
                                  : fmtUSD(t.principal_returned_usdt ?? t.amount_usdt)}{" "}
                                to Available
                                {(t.profit_to_vault_usdt || 0) > 0 ? (
                                  <span className="text-[hsl(var(--up))]">
                                    {" "}
                                    · +
                                    {displayCurrency === "INR"
                                      ? fmtINR(t.profit_to_vault_inr)
                                      : fmtUSD(t.profit_to_vault_usdt)}{" "}
                                    Profit Vault
                                  </span>
                                ) : null}
                              </div>
                            )}
                          </td>
                          <td className="px-4 py-3 text-right font-mono text-muted-foreground">
                            {displayCurrency === "INR" ? fmtINR(t.fee_inr) : fmtUSD(t.fee_usdt, 4)}
                          </td>
                          <td className={`px-4 py-3 text-right font-mono font-semibold ${
                            !hasPnl ? "text-muted-foreground" : posPnl ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"
                          }`}>
                            {!hasPnl
                              ? "—"
                              : `${posPnl ? "+" : ""}${
                                  displayCurrency === "INR"
                                    ? fmtINR(t.realized_pnl_inr)
                                    : fmtUSD(t.realized_pnl_usdt)
                                }`}
                          </td>
                          <td className="px-4 py-3 max-w-xs truncate text-muted-foreground" title={t.reason}>
                            {t.exchange_order_id ? `Exch #${t.exchange_order_id} · ` : ""}
                            {t.reason}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </TabsContent>

        {/* TAB 4: AI Decisions & Explanations */}
        <TabsContent value="decisions" className="mt-4">
          <div className="rounded-xl border border-border bg-card overflow-hidden">
            {aiDecisions.length === 0 ? (
              <div className="p-8 text-center text-sm text-muted-foreground">
                No AI decision logs recorded yet in {executionMode} mode.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="border-b border-border bg-muted/30 text-muted-foreground uppercase text-[11px]">
                    <tr>
                      <th className="text-left px-4 py-3">Time</th>
                      <th className="text-left px-4 py-3">Coin</th>
                      <th className="text-center px-4 py-3">Decision</th>
                      <th className="text-center px-4 py-3">Risk Gate</th>
                      <th className="text-right px-4 py-3">Score</th>
                      <th className="text-left px-4 py-3">Regime</th>
                      <th className="text-left px-4 py-3">Detailed AI Explanation</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {aiDecisions.map((d) => (
                      <tr key={d.id} className="hover:bg-muted/20">
                        <td className="px-4 py-3 text-muted-foreground whitespace-nowrap">{shortDate(d.created_at)}</td>
                        <td className="px-4 py-3 font-mono font-semibold">{d.symbol}</td>
                        <td className="px-4 py-3 text-center"><SignalPill signal={d.decision} /></td>
                        <td className="px-4 py-3 text-center">
                          <Badge
                            variant="outline"
                            className={`text-[10px] ${
                              d.risk_verdict === "APPROVED"
                                ? "text-[hsl(var(--success))] border-[hsl(var(--success))]/40"
                                : "text-[hsl(var(--danger))] border-[hsl(var(--danger))]/40"
                            }`}
                          >
                            {d.risk_verdict}
                          </Badge>
                        </td>
                        <td className="px-4 py-3 text-right font-mono">{d.score}/100</td>
                        <td className="px-4 py-3 font-mono text-muted-foreground">{d.market_regime}</td>
                        <td className="px-4 py-3 text-muted-foreground max-w-md">{d.risk_rejection_reason || d.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </TabsContent>

        {/* TAB 5: Capital & Profit Vault Ledger */}
        <TabsContent value="ledger" className="mt-4">
          <div className="rounded-xl border border-border bg-card overflow-hidden">
            {capitalLedger.length === 0 ? (
              <div className="p-8 text-center text-sm text-muted-foreground">
                No capital allocations or withdrawals recorded yet.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="border-b border-border bg-muted/30 text-muted-foreground uppercase text-[11px]">
                    <tr>
                      <th className="text-left px-4 py-3">Time</th>
                      <th className="text-left px-4 py-3">Type</th>
                      <th className="text-right px-4 py-3">INR Amount</th>
                      <th className="text-right px-4 py-3">USDT Equivalent</th>
                      <th className="text-left px-4 py-3">Audit Note</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {capitalLedger.map((tx) => (
                      <tr key={tx.id} className="hover:bg-muted/20">
                        <td className="px-4 py-3 text-muted-foreground">{shortDate(tx.created_at)}</td>
                        <td className="px-4 py-3 font-mono font-semibold">{tx.type}</td>
                        <td className="px-4 py-3 text-right font-mono">{fmtINR(tx.amount_inr)}</td>
                        <td className="px-4 py-3 text-right font-mono">{fmtUSD(tx.amount_usdt)}</td>
                        <td className="px-4 py-3 text-muted-foreground">{tx.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </TabsContent>

        <TabsContent value="analytics" className="mt-4">
          <TradingAnalyticsTab defaultMode={executionMode} />
        </TabsContent>

        <TabsContent value="orders" className="mt-4">
          <OrdersManagementTab />
        </TabsContent>

        <TabsContent value="health" className="mt-4">
          <SystemHealthTab />
        </TabsContent>

        <TabsContent value="exchanges" className="mt-4">
          <ExchangeConnectionsTab />
        </TabsContent>
      </Tabs>

      {/* Global Emergency STOP Confirmation Modal */}
      <Dialog open={emergencyDialogOpen} onOpenChange={setEmergencyDialogOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-[hsl(var(--down))]">
              <AlertTriangle className="h-5 w-5" />
              Confirm Global Emergency STOP
            </DialogTitle>
            <DialogDescription className="text-xs leading-relaxed">
              Activating Emergency STOP will immediately block all new automated orders, cancel eligible pending orders, and preserve accurate records of existing open positions. Open positions are NOT automatically assumed closed.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter className="gap-2">
            <Button variant="outline" size="sm" onClick={() => setEmergencyDialogOpen(false)}>Cancel</Button>
            <Button variant="destructive" size="sm" disabled={!!busyAction} onClick={handleEmergencyStop} data-testid="confirm-emergency-stop-btn">
              Activate Emergency STOP
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Allocate Capital Modal */}
      <Dialog open={allocateOpen} onOpenChange={setAllocateOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Lock className="h-4 w-4 text-primary" />
              Allocate Trading Capital ({executionMode})
            </DialogTitle>
            <DialogDescription className="text-xs">
              {executionMode === "LIVE"
                ? "LIVE allocation locks real capital exclusively from your verified Payment-Gateway-funded SignalForge Main Wallet. Without wallet funds, no LIVE AI allocation is permitted."
                : "PAPER Sandbox locks isolated simulated cash only — never real Wallet or Payment Gateway funds."}
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleAllocate} className="space-y-4 py-2">
            <div className="rounded-lg border border-border bg-background/60 p-3 text-xs space-y-1.5 font-mono">
              <div className="flex justify-between">
                <span className="text-muted-foreground">
                  {executionMode === "LIVE" ? "Main Wallet Available (Gateway)" : "Paper Cash Available (SIMULATED)"}
                </span>
                <span className={allocSourceUsdt > 0 ? "text-[hsl(var(--up))] font-semibold" : "text-[hsl(var(--down))] font-semibold"}>
                  {fmtUSD(allocSourceUsdt)} ({fmtINR(allocSourceUsdt * inrRate)})
                </span>
              </div>
              {executionMode === "PAPER" && (
                <div className="flex justify-between text-[11px]">
                  <span className="text-muted-foreground">Real Main Wallet (LIVE untouched)</span>
                  <span>{fmtUSD(mainWallet.available || 0)}</span>
                </div>
              )}
              <div className="flex justify-between border-t border-border/50 pt-1.5">
                <span className="text-muted-foreground">Remaining After Lock</span>
                <span className={allocInsufficient ? "text-[hsl(var(--down))]" : "text-foreground"}>
                  {fmtUSD(Math.max(0, allocSourceUsdt - allocUsdt))}
                </span>
              </div>
            </div>

            {allocInsufficient ? (
              <div className="rounded-lg border border-[hsl(var(--down))]/50 bg-[hsl(var(--down))]/10 p-3 text-xs space-y-2">
                <div className="font-semibold text-[hsl(var(--down))]">
                  {executionMode === "LIVE"
                    ? "Insufficient Payment-Gateway Wallet Balance"
                    : "Insufficient Paper Sandbox Balance"}
                </div>
                <p className="text-muted-foreground leading-relaxed">
                  {executionMode === "LIVE"
                    ? "Auto AI Trading cannot allocate funds without funded balance in your SignalForge Wallet. Deposit INR/USD via Razorpay, Cashfree, or Stripe first."
                    : "Requested amount exceeds your isolated Paper Sandbox balance. Reduce the amount or reset Paper Sandbox."}
                </p>
                {executionMode === "LIVE" && (
                  <Link to="/wallet" onClick={() => setAllocateOpen(false)}>
                    <Button type="button" size="sm" variant="outline" className="h-7 text-xs border-primary/50 text-primary">
                      Deposit via Payment Gateway →
                    </Button>
                  </Link>
                )}
              </div>
            ) : null}

            <div className="flex gap-2">
              {["INR", "USDT"].map((c) => (
                <Button
                  key={c}
                  type="button"
                  size="sm"
                  variant={allocCurrency === c ? "default" : "outline"}
                  onClick={() => setAllocCurrency(c)}
                >
                  {c === "INR" ? "₹ INR" : "$ USDT"}
                </Button>
              ))}
            </div>
            <div>
              <Label className="text-xs">Amount ({allocCurrency})</Label>
              <Input
                value={allocAmount}
                onChange={(e) => setAllocAmount(e.target.value)}
                type="number"
                step="any"
                min="1"
                className="mt-1 font-mono"
                data-testid="allocate-amount-input"
              />
              <div className="flex flex-wrap gap-1.5 mt-2">
                {(allocCurrency === "INR" ? [500, 2000, 5000, 10000] : [10, 25, 50, 100]).map((preset) => (
                  <button
                    key={preset}
                    type="button"
                    onClick={() => setAllocAmount(String(preset))}
                    className="px-2 py-1 rounded border border-border bg-muted/40 text-[11px] font-mono hover:border-primary"
                  >
                    {allocCurrency === "INR" ? `₹${preset}` : `$${preset}`}
                  </button>
                ))}
              </div>
            </div>

            <label className="flex items-start gap-2 text-xs text-muted-foreground cursor-pointer">
              <input
                type="checkbox"
                checked={allocConfirmed}
                onChange={(e) => setAllocConfirmed(e.target.checked)}
                data-testid="allocate-confirm-checkbox"
                className="mt-0.5"
              />
              <span>
                {executionMode === "LIVE"
                  ? "I explicitly authorize locking this amount from my verified SignalForge Main Wallet into the LIVE AI Trading Vault."
                  : "I understand this allocates isolated simulated Paper Sandbox cash only (no real wallet funds used)."}
              </span>
            </label>

            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setAllocateOpen(false)}>
                Cancel
              </Button>
              <Button
                type="submit"
                disabled={busyAction === "allocate" || !allocConfirmed || allocInsufficient}
                data-testid="confirm-allocate-btn"
              >
                {busyAction === "allocate" ? "Locking Capital…" : "Lock Capital"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Withdraw Funds Modal */}
      <Dialog open={withdrawOpen} onOpenChange={setWithdrawOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Withdraw Available Vault Funds</DialogTitle>
            <DialogDescription className="text-xs">
              Withdraw uninvested principal or separated realized profits. Funds currently invested in active trades cannot be withdrawn until closed.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleWithdraw} className="space-y-4 py-2">
            <div className="grid grid-cols-3 gap-2 text-xs">
              {[
                { id: "CAPITAL", label: "Principal", sub: displayCurrency === "INR" ? fmtINR(vault.available?.inr) : fmtUSD(vault.available?.usdt) },
                { id: "PROFIT", label: "Profit Vault", sub: displayCurrency === "INR" ? fmtINR(vault.profit_vault?.inr) : fmtUSD(vault.profit_vault?.usdt) },
                { id: "ALL_AVAILABLE", label: "All Available", sub: displayCurrency === "INR" ? fmtINR(vault.withdrawable_total?.inr) : fmtUSD(vault.withdrawable_total?.usdt) },
              ].map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setWithdrawTarget(opt.id)}
                  className={`p-2.5 rounded-lg border text-left ${
                    withdrawTarget === opt.id
                      ? "border-primary bg-primary/10"
                      : "border-border bg-background/50"
                  }`}
                >
                  <div className="font-semibold">{opt.label}</div>
                  <div className="text-[11px] text-muted-foreground font-mono mt-0.5">{opt.sub}</div>
                </button>
              ))}
            </div>
            <div>
              <div className="flex items-center justify-between">
                <Label className="text-xs">Amount ({withdrawCurrency}) — leave blank for max</Label>
                <div className="flex gap-1">
                  {["INR", "USDT"].map((c) => (
                    <button
                      key={c}
                      type="button"
                      onClick={() => setWithdrawCurrency(c)}
                      className={`text-[11px] px-1.5 py-0.5 rounded ${withdrawCurrency === c ? "bg-primary text-primary-foreground" : "text-muted-foreground"}`}
                    >
                      {c}
                    </button>
                  ))}
                </div>
              </div>
              <Input
                value={withdrawAmount}
                onChange={(e) => setWithdrawAmount(e.target.value)}
                type="number"
                step="any"
                placeholder="Max available"
                className="mt-1 font-mono"
              />
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setWithdrawOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={busyAction === "withdraw"} data-testid="confirm-withdraw-btn">
                {busyAction === "withdraw" ? "Withdrawing…" : "Withdraw"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Stop Confirmation Dialog */}
      <Dialog open={stopDialogOpen} onOpenChange={setStopDialogOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Stop AI Automated Trading</DialogTitle>
            <DialogDescription className="text-xs">
              Stopping immediately halts new entries. Choose how to handle your {activePositions.length} active position(s):
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-2 py-2 text-xs text-muted-foreground">
            <p>• <strong>Stop &amp; Keep Positions</strong>: Halts new trades while preserving open positions according to your Stop/Exit rules.</p>
            <p>• <strong>Stop &amp; Close All</strong>: Liquidates open positions at live market price and returns proceeds to Available / Profit Vault.</p>
          </div>
          <DialogFooter className="gap-2 sm:gap-2">
            <Button variant="outline" onClick={() => setStopDialogOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="outline"
              onClick={() => handleControl("STOP", false)}
              disabled={!!busyAction}
              data-testid="confirm-stop-keep-btn"
            >
              Stop &amp; Keep Positions
            </Button>
            <Button
              variant="destructive"
              onClick={() => handleControl("STOP", true)}
              disabled={!!busyAction}
              data-testid="confirm-stop-close-btn"
            >
              Stop &amp; Close All
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
