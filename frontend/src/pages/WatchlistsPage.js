import React, { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { Link, useNavigate } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  Bell,
  Bot,
  CheckCircle2,
  Edit3,
  ExternalLink,
  PauseCircle,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
  Star,
  Trash2,
  Wifi,
  WifiOff,
  XCircle,
} from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import {
  clsxColor,
  formatCompact,
  formatPercent,
  formatQuotePrice,
  isNationalSymbol,
  symbolToPair,
} from "@/lib/format";
import { Sparkline } from "@/components/Charts";
import { CoinSelector } from "@/components/CoinSelector";
import { EmptyState, ErrorState } from "@/components/States";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import ActiveTradesSection from "@/components/watchlist/ActiveTradesSection";
import OrderHistorySection from "@/components/watchlist/OrderHistorySection";
import PerformanceAnalyticsSection from "@/components/watchlist/PerformanceAnalyticsSection";
import TransactionsSection from "@/components/watchlist/TransactionsSection";
import {
  formatMoney,
  formatShortTime,
  formatSignedMoney,
  pnlColorClass,
} from "@/components/watchlist/formatters";

const QUICK_POPULAR_SYMBOLS = [
  "BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
  "BTCINR", "ETHINR", "SOLINR", "POLINR", "ADAINR", "SHIBINR",
];

const ALERT_CONDITIONS = [
  { value: "above", label: "Price rises above" },
  { value: "below", label: "Price falls below" },
  { value: "pct_change_up", label: "24h gain ≥ (%)" },
  { value: "pct_change_down", label: "24h drop ≥ (%)" },
  { value: "volume_above", label: "24h volume ≥" },
];

export default function WatchlistsPage() {
  const nav = useNavigate();

  // ── Existing Watchlists state (preserved at top) ─────────────────────────
  const [lists, setLists] = useState(null);
  const [marketStatus, setMarketStatus] = useState(null);
  const [userAlerts, setUserAlerts] = useState([]);
  const [error, setError] = useState(null);
  const [watchSearch, setWatchSearch] = useState("");
  const [watchFilter, setWatchFilter] = useState("ALL"); // ALL | GLOBAL | INR | GAINERS | LOSERS
  const [refreshingLists, setRefreshingLists] = useState(false);

  // Create Watchlist Dialog
  const [open, setOpen] = useState(false);
  const [newName, setNewName] = useState("");
  const [newSyms, setNewSyms] = useState(["BTCUSDT", "ETHUSDT"]);

  // Rename Watchlist Dialog
  const [renameTarget, setRenameTarget] = useState(null);
  const [renameValue, setRenameValue] = useState("");

  // Price Alert Dialog
  const [alertSymbol, setAlertSymbol] = useState(null);
  const [alertCondition, setAlertCondition] = useState("above");
  const [alertThreshold, setAlertThreshold] = useState("");
  const [savingAlert, setSavingAlert] = useState(false);

  // ── Trading Dashboard state (below Watchlists) ───────────────────────────
  const [mode, setMode] = useState("PAPER"); // PAPER | LIVE | TESTNET (strictly isolated)
  const [currency, setCurrency] = useState("USD"); // USD | INR
  const [exchangeFilter, setExchangeFilter] = useState("all");
  const [accountFilter, setAccountFilter] = useState("all");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");

  const [overview, setOverview] = useState(null);
  const [overviewLoading, setOverviewLoading] = useState(true);
  const [overviewError, setOverviewError] = useState(null);

  const [activeOriginTab, setActiveOriginTab] = useState("ALL");
  const [activeTrades, setActiveTrades] = useState([]);
  const [activeStale, setActiveStale] = useState(false);
  const [activeLoading, setActiveLoading] = useState(true);
  const [activeError, setActiveError] = useState(null);

  const [txFilters, setTxFilters] = useState({
    origin: "ALL",
    outcome: "ALL",
    status: "ALL",
    symbol: "",
    search: "",
    sort_by: "created_at",
    sort_dir: "desc",
    page: 1,
    page_size: 20,
  });
  const [txData, setTxData] = useState(null);
  const [txLoading, setTxLoading] = useState(true);
  const [txError, setTxError] = useState(null);

  const [orderStatusFilter, setOrderStatusFilter] = useState("ALL");
  const [ordersData, setOrdersData] = useState(null);
  const [ordersLoading, setOrdersLoading] = useState(true);
  const [ordersError, setOrdersError] = useState(null);

  const [analyticsData, setAnalyticsData] = useState(null);
  const [analyticsLoading, setAnalyticsLoading] = useState(true);

  const [safetyData, setSafetyData] = useState(null);

  // Safety Action Dialogs
  const [reconciling, setReconciling] = useState(false);
  const [pauseModalOpen, setPauseModalOpen] = useState(false);
  const [pauseConfirmed, setPauseConfirmed] = useState(false);
  const [pausingAI, setPausingAI] = useState(false);
  const [cancelAllModalOpen, setCancelAllModalOpen] = useState(false);
  const [cancelAllConfirmed, setCancelAllConfirmed] = useState(false);
  const [cancellingAll, setCancellingAll] = useState(false);

  // ── Watchlists loaders & mutations ───────────────────────────────────────
  const loadWatchlists = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setRefreshingLists(true);
    setError(null);
    try {
      const [wlRes, alRes] = await Promise.allSettled([
        api.get("/watch/lists"),
        api.get("/watch/alerts"),
      ]);
      if (wlRes.status === "fulfilled") {
        setLists(wlRes.value.data?.watchlists || []);
        setMarketStatus(wlRes.value.data?.market_status || null);
      } else {
        setError(getErrorMessage(wlRes.reason, "Failed to load watchlists"));
      }
      if (alRes.status === "fulfilled") {
        setUserAlerts(alRes.value.data?.alerts || []);
      }
    } finally {
      if (!silent) setRefreshingLists(false);
    }
  }, []);

  useEffect(() => { loadWatchlists(); }, [loadWatchlists]);

  const createList = async () => {
    if (!newName.trim()) return toast.error("Name required");
    try {
      await api.post("/watch/lists", { name: newName.trim(), symbols: newSyms });
      toast.success("Watchlist created");
      setOpen(false);
      setNewName("");
      setNewSyms(["BTCUSDT", "ETHUSDT"]);
      loadWatchlists();
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to create"));
    }
  };

  const submitRename = async () => {
    if (!renameTarget || !renameValue.trim()) return toast.error("Name required");
    try {
      await api.patch(`/watch/lists/${renameTarget.id}`, { name: renameValue.trim() });
      toast.success("Watchlist renamed");
      setRenameTarget(null);
      loadWatchlists();
    } catch (e) {
      toast.error(getErrorMessage(e, "Rename failed"));
    }
  };

  const deleteList = async (id) => {
    if (!window.confirm("Delete this watchlist?")) return;
    try {
      await api.delete(`/watch/lists/${id}`);
      toast.success("Deleted");
      loadWatchlists();
    } catch (e) {
      toast.error(getErrorMessage(e, "Delete failed"));
    }
  };

  const addSymbolToList = async (wl, sym) => {
    const clean = String(sym || "").trim().toUpperCase();
    if (!clean) return;
    if ((wl.symbols || []).includes(clean)) {
      toast.info(`${symbolToPair(clean)} is already in ${wl.name}`);
      return;
    }
    try {
      await api.patch(`/watch/lists/${wl.id}`, { symbols: [...(wl.symbols || []), clean] });
      toast.success(`Added ${symbolToPair(clean)} to ${wl.name}`);
      loadWatchlists({ silent: true });
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to add symbol"));
    }
  };

  const removeSymbol = async (list, sym) => {
    try {
      const symbols = (list.symbols || []).filter((s) => s !== sym);
      await api.patch(`/watch/lists/${list.id}`, { symbols });
      loadWatchlists({ silent: true });
    } catch (e) {
      toast.error(getErrorMessage(e, "Update failed"));
    }
  };

  const openAlertDialog = (sym, currentPrice) => {
    setAlertSymbol(sym);
    setAlertCondition("above");
    setAlertThreshold(currentPrice ? String(Number(currentPrice).toFixed(currentPrice >= 1 ? 2 : 6)) : "");
  };

  const createPriceAlert = async () => {
    if (!alertSymbol) return;
    const thr = Number(alertThreshold);
    if (!Number.isFinite(thr) || thr <= 0) {
      toast.error("Enter a valid positive threshold.");
      return;
    }
    setSavingAlert(true);
    try {
      await api.post("/watch/alerts", {
        symbol: alertSymbol,
        condition: alertCondition,
        threshold: thr,
        enabled: true,
      });
      toast.success(`Price alert set for ${symbolToPair(alertSymbol)}`);
      setAlertThreshold("");
      loadWatchlists({ silent: true });
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to create alert"));
    } finally {
      setSavingAlert(false);
    }
  };

  const deleteAlert = async (alertId) => {
    try {
      await api.delete(`/watch/alerts/${alertId}`);
      toast.success("Alert deleted");
      loadWatchlists({ silent: true });
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to delete alert"));
    }
  };

  const toggleSym = (sym) => {
    setNewSyms((cur) => (cur.includes(sym) ? cur.filter((s) => s !== sym) : [...cur, sym]));
  };

  // ── Trading Dashboard loaders ────────────────────────────────────────────
  const loadOverviewAndSafety = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setOverviewLoading(true);
    setOverviewError(null);
    const commonParams = {
      mode,
      currency,
      exchange: exchangeFilter !== "all" ? exchangeFilter : undefined,
      account: accountFilter !== "all" ? accountFilter : undefined,
      date_from: dateFrom || undefined,
      date_to: dateTo || undefined,
    };
    const [ovRes, anRes, sfRes] = await Promise.allSettled([
      api.get("/trading-dashboard/overview", { params: commonParams }),
      api.get("/trading-dashboard/analytics", { params: commonParams }),
      api.get("/trading-dashboard/safety-alerts", { params: { mode, limit: 12 } }),
    ]);
    if (ovRes.status === "fulfilled") {
      setOverview(ovRes.value.data);
    } else {
      setOverviewError(getErrorMessage(ovRes.reason, "Failed to load trading overview"));
    }
    if (anRes.status === "fulfilled") {
      setAnalyticsData(anRes.value.data);
    }
    if (sfRes.status === "fulfilled") {
      setSafetyData(sfRes.value.data);
    }
    if (!silent) {
      setOverviewLoading(false);
      setAnalyticsLoading(false);
    }
  }, [mode, currency, exchangeFilter, accountFilter, dateFrom, dateTo]);

  const loadActiveTrades = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setActiveLoading(true);
    setActiveError(null);
    try {
      const { data } = await api.get("/trading-dashboard/active-trades", {
        params: {
          mode,
          origin: activeOriginTab,
          currency,
          exchange: exchangeFilter !== "all" ? exchangeFilter : undefined,
          account: accountFilter !== "all" ? accountFilter : undefined,
        },
      });
      setActiveTrades(data?.items || []);
      setActiveStale(Boolean(data?.data_stale));
    } catch (e) {
      setActiveError(getErrorMessage(e, "Failed to load active positions"));
    } finally {
      if (!silent) setActiveLoading(false);
    }
  }, [mode, activeOriginTab, currency, exchangeFilter, accountFilter]);

  const loadTransactions = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setTxLoading(true);
    setTxError(null);
    try {
      const { data } = await api.get("/trading-dashboard/transactions", {
        params: {
          mode,
          currency,
          date_from: dateFrom || undefined,
          date_to: dateTo || undefined,
          exchange: exchangeFilter !== "all" ? exchangeFilter : undefined,
          account: accountFilter !== "all" ? accountFilter : undefined,
          origin: txFilters.origin,
          outcome: txFilters.outcome,
          status: txFilters.status !== "ALL" ? txFilters.status : undefined,
          symbol: txFilters.symbol || undefined,
          search: txFilters.search || undefined,
          sort_by: txFilters.sort_by,
          sort_dir: txFilters.sort_dir,
          page: txFilters.page,
          page_size: txFilters.page_size,
        },
      });
      setTxData(data);
    } catch (e) {
      setTxError(getErrorMessage(e, "Failed to load transactions"));
    } finally {
      if (!silent) setTxLoading(false);
    }
  }, [mode, currency, dateFrom, dateTo, exchangeFilter, accountFilter, txFilters]);

  const loadOrders = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setOrdersLoading(true);
    setOrdersError(null);
    try {
      const { data } = await api.get("/trading-dashboard/orders", {
        params: {
          mode,
          currency,
          status: orderStatusFilter,
          exchange: exchangeFilter !== "all" ? exchangeFilter : undefined,
          date_from: dateFrom || undefined,
          date_to: dateTo || undefined,
        },
      });
      setOrdersData(data);
    } catch (e) {
      setOrdersError(getErrorMessage(e, "Failed to load order history"));
    } finally {
      if (!silent) setOrdersLoading(false);
    }
  }, [mode, currency, orderStatusFilter, exchangeFilter, dateFrom, dateTo]);

  const refreshAllDashboard = useCallback(async ({ silent = false } = {}) => {
    await Promise.all([
      loadOverviewAndSafety({ silent }),
      loadActiveTrades({ silent }),
      loadTransactions({ silent }),
      loadOrders({ silent }),
    ]);
  }, [loadOverviewAndSafety, loadActiveTrades, loadTransactions, loadOrders]);

  useEffect(() => { loadOverviewAndSafety(); }, [loadOverviewAndSafety]);
  useEffect(() => { loadActiveTrades(); }, [loadActiveTrades]);
  useEffect(() => { loadTransactions(); }, [loadTransactions]);
  useEffect(() => { loadOrders(); }, [loadOrders]);

  // Periodic background refresh when tab visible
  useEffect(() => {
    const id = setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      loadWatchlists({ silent: true });
      refreshAllDashboard({ silent: true });
    }, 30000);
    return () => clearInterval(id);
  }, [loadWatchlists, refreshAllDashboard]);

  // Safety Actions
  const handleReconcile = async () => {
    setReconciling(true);
    try {
      const { data } = await api.post("/trading-dashboard/reconcile", { mode });
      if (data?.status === "ok") {
        toast.success(`Reconciled ${mode}: checked ${data?.spot_sync?.checked ?? 0} order(s), filled ${data?.spot_sync?.filled ?? 0}.`);
      } else {
        toast.warning(data?.spot_error || data?.ai_vault_error || "Partial reconciliation — check exchange status.");
      }
      refreshAllDashboard({ silent: true });
    } catch (e) {
      toast.error(getErrorMessage(e, "Reconciliation failed"));
    } finally {
      setReconciling(false);
    }
  };

  const handlePauseAI = async () => {
    if (mode === "LIVE" && !pauseConfirmed) return;
    setPausingAI(true);
    try {
      const { data } = await api.post("/trading-dashboard/ai/pause", {
        mode,
        user_confirmed: mode === "LIVE" ? pauseConfirmed : true,
      });
      toast.success(data?.note || "AI Auto Trader paused");
      setPauseModalOpen(false);
      loadOverviewAndSafety({ silent: true });
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to pause AI trading"));
    } finally {
      setPausingAI(false);
    }
  };

  const handleCancelAllOpen = async () => {
    if (mode === "LIVE" && !cancelAllConfirmed) return;
    setCancellingAll(true);
    try {
      const { data } = await api.post("/trading-dashboard/orders/cancel-open", {
        mode,
        user_confirmed: mode === "LIVE" ? cancelAllConfirmed : true,
      });
      toast.success(data?.note || `Cancelled ${data?.cancelled_count ?? 0} open order(s)`);
      setCancelAllModalOpen(false);
      refreshAllDashboard({ silent: true });
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to cancel open orders"));
    } finally {
      setCancellingAll(false);
    }
  };

  const alertsForSelectedSymbol = useMemo(() => {
    if (!alertSymbol) return [];
    return userAlerts.filter((a) => String(a.symbol || "").toUpperCase() === alertSymbol);
  }, [userAlerts, alertSymbol]);

  return (
    <div className="px-4 md:px-6 lg:px-8 py-6 pb-24 space-y-8">
      {/* ══════════════════════════════════════════════════════════════════
          SECTION 1: EXISTING WATCHLISTS (preserved at top + upgraded)
         ══════════════════════════════════════════════════════════════════ */}
      <div>
        <div className="flex flex-wrap items-center justify-between gap-3 mb-5">
          <div>
            <h1 className="font-display font-semibold text-2xl md:text-3xl tracking-tight">Trading Activity</h1>
            <p className="text-sm text-muted-foreground mt-1">Track live coin prices, active positions, executed transactions, orders, and performance analytics.</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {marketStatus && (
              <Badge
                variant="outline"
                className={`text-[11px] gap-1.5 px-2.5 py-1 ${
                  marketStatus.status === "CONNECTED"
                    ? "border-emerald-500/40 text-emerald-400"
                    : marketStatus.status === "DEGRADED"
                    ? "border-amber-500/40 text-amber-300"
                    : "border-rose-500/40 text-rose-400"
                }`}
                data-testid="watchlist-market-status"
              >
                {marketStatus.connected ? <Wifi className="h-3 w-3" /> : <WifiOff className="h-3 w-3" />}
                <span>{marketStatus.status}</span>
                {marketStatus.last_updated && (
                  <span className="text-muted-foreground font-mono text-[10px] hidden sm:inline">
                    · {formatShortTime(marketStatus.last_updated)}
                  </span>
                )}
              </Badge>
            )}
            <Button
              variant="outline"
              size="sm"
              className="h-9"
              onClick={() => loadWatchlists()}
              disabled={refreshingLists}
              data-testid="watchlist-refresh-btn"
            >
              <RefreshCw className={`h-3.5 w-3.5 mr-1.5 ${refreshingLists ? "animate-spin" : ""}`} /> Refresh
            </Button>
            <Dialog open={open} onOpenChange={setOpen}>
              <DialogTrigger asChild>
                <Button data-testid="watchlist-create-button"><Plus className="h-4 w-4 mr-2" /> New watchlist</Button>
              </DialogTrigger>
              <DialogContent>
                <DialogHeader><DialogTitle>Create a watchlist</DialogTitle></DialogHeader>
                <div className="space-y-4">
                  <div>
                    <Label>Name</Label>
                    <Input value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="My favorites" className="mt-1" data-testid="new-watchlist-name" />
                  </div>
                  <div>
                    <Label>Add Any National (INR) or Global (USDT) Coin</Label>
                    <CoinSelector
                      value=""
                      onChange={(sym) => {
                        if (sym && !newSyms.includes(sym)) {
                          setNewSyms((cur) => [...cur, sym]);
                        }
                      }}
                      placeholder="Search 1,000+ coins to add…"
                      testId="watchlist-coin-selector"
                      className="mt-1 w-full"
                    />
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {Array.from(new Set([...QUICK_POPULAR_SYMBOLS, ...newSyms])).map((s) => {
                        const on = newSyms.includes(s);
                        return (
                          <button
                            type="button"
                            key={s}
                            onClick={() => toggleSym(s)}
                            className={`px-2.5 py-1 rounded-full text-xs border ${
                              on
                                ? "bg-primary/15 text-primary border-primary/40"
                                : "border-border text-muted-foreground"
                            }`}
                          >
                            {s}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>
                <DialogFooter><Button onClick={createList} data-testid="new-watchlist-submit">Create</Button></DialogFooter>
              </DialogContent>
            </Dialog>
          </div>
        </div>

        {/* Search & Filter Controls (shown when watchlists exist) */}
        {lists && lists.length > 0 && (
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 mb-4">
            <div className="relative max-w-xs w-full">
              <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 top-2.5" />
              <Input
                value={watchSearch}
                onChange={(e) => setWatchSearch(e.target.value)}
                placeholder="Filter watchlist symbols…"
                className="h-8 pl-8 text-xs"
                data-testid="watchlist-search-input"
              />
            </div>
            <div className="flex flex-wrap gap-1.5">
              {[
                { key: "ALL", label: "All" },
                { key: "GLOBAL", label: "Global USDT" },
                { key: "INR", label: "IN INR" },
                { key: "GAINERS", label: "Gainers" },
                { key: "LOSERS", label: "Losers" },
              ].map((f) => (
                <button
                  key={f.key}
                  type="button"
                  onClick={() => setWatchFilter(f.key)}
                  className={`px-2.5 py-1 rounded-md text-xs border ${
                    watchFilter === f.key
                      ? "bg-primary/15 text-primary border-primary/40"
                      : "border-border text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {f.label}
                </button>
              ))}
            </div>
          </div>
        )}

        {error ? <ErrorState message={error} onRetry={loadWatchlists} /> : null}

        {lists === null ? (
          <div className="text-sm text-muted-foreground">Loading…</div>
        ) : lists.length === 0 ? (
          <EmptyState title="No watchlists yet" description="Create your first watchlist to track live prices for your favorite coins." />
        ) : (
          <div className="grid grid-cols-1 2xl:grid-cols-2 gap-4" data-testid="watchlists-grid">
            {lists.map((wl) => (
              <WatchlistCard
                key={wl.id}
                wl={wl}
                search={watchSearch}
                filter={watchFilter}
                onRename={() => { setRenameTarget(wl); setRenameValue(wl.name || ""); }}
                onDelete={() => deleteList(wl.id)}
                onAddSymbol={(s) => addSymbolToList(wl, s)}
                onRemove={(s) => removeSymbol(wl, s)}
                onAlert={(s, px) => openAlertDialog(s, px)}
                onTrade={(s, side) => nav(`/spot-trading?symbol=${encodeURIComponent(s)}&side=${side}`)}
              />
            ))}
          </div>
        )}
      </div>

      {/* ══════════════════════════════════════════════════════════════════
          SECTION 2: TRADING & WATCHLIST DASHBOARD (added below watchlists)
         ══════════════════════════════════════════════════════════════════ */}
      <div className="border-t border-border/80 pt-7 space-y-6" data-testid="trading-dashboard-container">
        {/* Global Control, Mode Separation & Safety Bar */}
        <div className="rounded-xl border border-border bg-card p-4 space-y-4">
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="font-display font-semibold text-xl tracking-tight">Trading &amp; Portfolio Dashboard</h2>
                <Badge
                  variant="outline"
                  className={`text-[10px] font-semibold uppercase ${
                    mode === "LIVE"
                      ? "border-rose-500/50 bg-rose-500/10 text-rose-300"
                      : mode === "TESTNET"
                      ? "border-amber-500/50 bg-amber-500/10 text-amber-300"
                      : "border-cyan-500/50 bg-cyan-500/10 text-cyan-300"
                  }`}
                  data-testid="trading-mode-badge"
                >
                  {mode === "PAPER" ? "Paper Trading (Simulated)" : mode === "TESTNET" ? "Exchange Testnet" : "Live Real-Money"}
                </Badge>
                {overview?.ai_trader_status && (
                  <Badge variant="outline" className="text-[10px] font-mono">
                    AI Engine: {overview.ai_trader_status}
                  </Badge>
                )}
              </div>
              <p className="text-xs text-muted-foreground mt-1">
                Live Trading, Paper Trading, and Backtesting are strictly isolated. Period:{" "}
                <span className="text-foreground">{overview?.calculation_period || "All time (UTC)"}</span> · Currency:{" "}
                <span className="text-foreground font-mono">{currency}</span>
                {overview?.last_updated && ` · Updated ${formatShortTime(overview.last_updated)}`}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button variant="outline" size="sm" className="h-8 text-xs" onClick={() => refreshAllDashboard()} data-testid="td-refresh-btn">
                <RefreshCw className="h-3.5 w-3.5 mr-1.5" /> Refresh
              </Button>
              <Button
                variant="outline"
                size="sm"
                className="h-8 text-xs"
                onClick={handleReconcile}
                disabled={reconciling}
                data-testid="td-reconcile-btn"
              >
                <CheckCircle2 className={`h-3.5 w-3.5 mr-1.5 ${reconciling ? "animate-spin" : ""}`} />
                {reconciling ? "Reconciling…" : "Reconcile"}
              </Button>
              <Button
                variant="outline"
                size="sm"
                className="h-8 text-xs border-amber-500/40 text-amber-300 hover:bg-amber-500/10"
                onClick={() => { setPauseConfirmed(mode !== "LIVE"); setPauseModalOpen(true); }}
                data-testid="td-pause-ai-btn"
              >
                <PauseCircle className="h-3.5 w-3.5 mr-1.5" /> Pause AI Trading
              </Button>
              <Button
                variant="outline"
                size="sm"
                className="h-8 text-xs border-rose-500/40 text-rose-400 hover:bg-rose-500/10"
                onClick={() => { setCancelAllConfirmed(mode !== "LIVE"); setCancelAllModalOpen(true); }}
                data-testid="td-cancel-open-btn"
              >
                <XCircle className="h-3.5 w-3.5 mr-1.5" /> Cancel Open Orders ({overview?.open_orders_count ?? 0})
              </Button>
            </div>
          </div>

          {/* Filter Bar */}
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 pt-2 border-t border-border/60">
            <div>
              <Label className="text-[10px] uppercase tracking-wider text-muted-foreground">Trading Mode</Label>
              <Select value={mode} onValueChange={(v) => { setMode(v); setExchangeFilter("all"); setAccountFilter("all"); setTxFilters((f) => ({ ...f, page: 1 })); }}>
                <SelectTrigger className="h-8 text-xs mt-1" data-testid="td-mode-select"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="PAPER">Paper Trading</SelectItem>
                  <SelectItem value="LIVE">Live Trading</SelectItem>
                  <SelectItem value="TESTNET">Testnet</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div>
              <Label className="text-[10px] uppercase tracking-wider text-muted-foreground">Currency</Label>
              <Select value={currency} onValueChange={setCurrency}>
                <SelectTrigger className="h-8 text-xs mt-1" data-testid="td-currency-select"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="USD">USD ($)</SelectItem>
                  <SelectItem value="INR">INR (₹)</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div>
              <Label className="text-[10px] uppercase tracking-wider text-muted-foreground">Exchange</Label>
              <Select value={exchangeFilter} onValueChange={setExchangeFilter}>
                <SelectTrigger className="h-8 text-xs mt-1"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All Exchanges</SelectItem>
                  {(overview?.available_exchanges || []).map((ex) => (
                    <SelectItem key={ex} value={ex}>{ex.replace("_", " ")}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div>
              <Label className="text-[10px] uppercase tracking-wider text-muted-foreground">Account</Label>
              <Select value={accountFilter} onValueChange={setAccountFilter}>
                <SelectTrigger className="h-8 text-xs mt-1"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All Accounts</SelectItem>
                  {(overview?.available_accounts || []).map((ac) => (
                    <SelectItem key={ac} value={ac}>{ac}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div>
              <Label className="text-[10px] uppercase tracking-wider text-muted-foreground">From Date</Label>
              <Input type="date" value={dateFrom} onChange={(e) => { setDateFrom(e.target.value); setTxFilters((f) => ({ ...f, page: 1 })); }} className="h-8 text-xs mt-1" />
            </div>
            <div>
              <Label className="text-[10px] uppercase tracking-wider text-muted-foreground">To Date</Label>
              <Input type="date" value={dateTo} onChange={(e) => { setDateTo(e.target.value); setTxFilters((f) => ({ ...f, page: 1 })); }} className="h-8 text-xs mt-1" />
            </div>
          </div>

          {/* Backtesting Isolation Callout */}
          {overview?.backtesting_summary && (
            <div className="rounded-lg border border-border/60 bg-muted/20 px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex items-center gap-2 text-muted-foreground">
                <Activity className="h-3.5 w-3.5 text-cyan-400 shrink-0" />
                <span>
                  <strong className="text-foreground">Backtesting (Isolated):</strong>{" "}
                  {overview.backtesting_summary.runs_count} saved simulation run(s)
                  {overview.backtesting_summary.latest_symbol && ` · Latest: ${overview.backtesting_summary.latest_symbol} (${overview.backtesting_summary.latest_strategy})`}
                  {" — "}excluded from Paper/Live balances &amp; P&amp;L.
                </span>
              </div>
              <Link to="/backtest" className="text-cyan-400 hover:underline inline-flex items-center gap-1 font-medium">
                Open Backtesting <ArrowUpRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          )}
        </div>

        {/* 8 KPI Overview Cards */}
        {overviewError ? (
          <ErrorState message={overviewError} onRetry={() => loadOverviewAndSafety()} />
        ) : (
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3" data-testid="trading-overview-kpis">
            <KpiCard
              label="Total Active Positions"
              value={overviewLoading ? "—" : String(overview?.total_active_positions ?? 0)}
              sub={overviewLoading ? "Loading…" : `${mode} mode`}
            />
            <KpiCard
              label="Active AI Trades"
              value={overviewLoading ? "—" : String(overview?.active_ai_trades ?? 0)}
              sub={overviewLoading ? "Loading…" : "Auto Trader & Bots"}
              valueClass="text-cyan-300"
            />
            <KpiCard
              label="Active Manual Trades"
              value={overviewLoading ? "—" : String(overview?.active_manual_trades ?? 0)}
              sub={overviewLoading ? "Loading…" : "Manual Spot Desk"}
            />
            <KpiCard
              label="Unrealized P&L (Open)"
              value={overviewLoading ? "—" : formatSignedMoney(overview?.unrealized_pnl ?? 0, currency)}
              sub={overviewLoading ? "Loading…" : overview?.data_stale ? "Includes stale fallback" : "Live mark-to-market"}
              valueClass={overviewLoading ? "" : pnlColorClass(overview?.unrealized_pnl)}
            />
            <KpiCard
              label="Realized P&L (Closed)"
              value={overviewLoading ? "—" : formatSignedMoney(overview?.realized_pnl ?? 0, currency)}
              sub={overviewLoading ? "Loading…" : `${overview?.closed_trades_count ?? 0} closed · ${overview?.calculation_period || "All time"}`}
              valueClass={overviewLoading ? "" : pnlColorClass(overview?.realized_pnl)}
            />
            <KpiCard
              label="Available Buying Power"
              value={
                overviewLoading
                  ? "—"
                  : overview?.available_buying_power != null
                  ? formatMoney(overview.available_buying_power, currency)
                  : "Not Connected"
              }
              sub={overviewLoading ? "Loading…" : overview?.buying_power_note || `${mode} balance`}
            />
            <KpiCard
              label="Total Trading Fees"
              value={overviewLoading ? "—" : formatMoney(overview?.total_trading_fees ?? 0, currency, 4)}
              sub={overviewLoading ? "Loading…" : `${overview?.calculation_period || "All time"}`}
            />
            <KpiCard
              label="Win Rate (Closed)"
              value={
                overviewLoading
                  ? "—"
                  : overview?.win_rate_pct != null
                  ? `${overview.win_rate_pct}%`
                  : "—"
              }
              sub={overviewLoading ? "Loading…" : `${overview?.winning_trades ?? 0}W / ${overview?.losing_trades ?? 0}L closed`}
              valueClass={
                overviewLoading
                  ? ""
                  : overview?.win_rate_pct != null
                  ? overview.win_rate_pct >= 50
                    ? "text-emerald-400"
                    : "text-rose-400"
                  : ""
              }
            />
          </div>
        )}

        {/* Active Trades */}
        <ActiveTradesSection
          items={activeTrades}
          loading={activeLoading}
          error={activeError}
          originTab={activeOriginTab}
          onOriginTabChange={setActiveOriginTab}
          mode={mode}
          currency={currency}
          dataStale={activeStale}
          onRefresh={() => refreshAllDashboard({ silent: false })}
        />

        {/* Past Transactions */}
        <TransactionsSection
          data={txData}
          loading={txLoading}
          error={txError}
          mode={mode}
          currency={currency}
          filters={txFilters}
          onFiltersChange={setTxFilters}
          onRefresh={() => loadTransactions()}
        />

        {/* Order History */}
        <OrderHistorySection
          data={ordersData}
          loading={ordersLoading}
          error={ordersError}
          statusFilter={orderStatusFilter}
          onStatusFilterChange={setOrderStatusFilter}
          mode={mode}
          currency={currency}
          onRefresh={() => { loadOrders(); loadOverviewAndSafety({ silent: true }); }}
        />

        {/* Performance Analytics */}
        <PerformanceAnalyticsSection
          data={analyticsData}
          loading={analyticsLoading}
          mode={mode}
          currency={currency}
        />

        {/* Alerts & Safety Panel */}
        <section className="rounded-xl border border-border bg-card overflow-hidden" data-testid="safety-alerts-section">
          <div className="px-4 py-3.5 border-b border-border flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-display font-semibold text-base flex items-center gap-2">
                <ShieldAlert className="h-4 w-4 text-cyan-400" />
                Alerts, Safety &amp; Exchange Connectivity
              </h2>
              <p className="text-xs text-muted-foreground mt-0.5">
                Trade open/close events, SL/TP triggers, rejected orders, and verified exchange connection status (no secrets exposed).
              </p>
            </div>
            {(safetyData?.open_reconciliation_breaks ?? 0) > 0 && (
              <Badge variant="outline" className="border-amber-500/40 text-amber-300 text-xs gap-1">
                <AlertTriangle className="h-3.5 w-3.5" />
                {safetyData.open_reconciliation_breaks} open ledger break(s)
              </Badge>
            )}
          </div>

          <div className="p-4 grid grid-cols-1 lg:grid-cols-3 gap-4">
            <div className="space-y-2">
              <div className="text-[11px] uppercase tracking-wider text-muted-foreground font-medium">Exchange Connectors</div>
              {Object.values(safetyData?.exchange_status || overview?.exchange_status || {}).map((ex) => (
                <div key={ex.exchange} className="rounded-lg border border-border/70 bg-background/40 px-3 py-2 flex items-center justify-between gap-2 text-xs">
                  <div>
                    <div className="font-medium">{ex.label}</div>
                    <div className="text-[10px] text-muted-foreground">
                      Withdrawals: {ex.withdrawals_enabled ? "Enabled (Risk!)" : "Disabled"}
                    </div>
                  </div>
                  <Badge
                    variant="outline"
                    className={`text-[10px] ${
                      ex.connection_state === "CONNECTED"
                        ? "border-emerald-500/40 text-emerald-400"
                        : ex.connection_state === "DISABLED"
                        ? "border-amber-500/40 text-amber-300"
                        : "border-border text-muted-foreground"
                    }`}
                  >
                    {ex.connection_state.replace("_", " ")}
                  </Badge>
                </div>
              ))}
              <Link to="/settings" className="text-xs text-cyan-400 hover:underline inline-flex items-center gap-1 pt-1">
                Manage Exchange API Keys <ExternalLink className="h-3 w-3" />
              </Link>
            </div>

            <div className="lg:col-span-2 space-y-2">
              <div className="flex items-center justify-between">
                <div className="text-[11px] uppercase tracking-wider text-muted-foreground font-medium">Recent Trade &amp; Risk Alerts</div>
                <Link to="/alerts" className="text-[11px] text-cyan-400 hover:underline">Manage All Price Alerts</Link>
              </div>
              {!(safetyData?.alerts || []).length ? (
                <div className="rounded-lg border border-border/60 bg-background/30 p-4 text-xs text-muted-foreground">
                  No recent trade execution, SL/TP, or rejection alerts yet.
                </div>
              ) : (
                <div className="divide-y divide-border/50 rounded-lg border border-border/70 bg-background/30 max-h-[260px] overflow-y-auto">
                  {safetyData.alerts.map((al) => (
                    <div key={al.id} className="px-3 py-2.5 flex items-start justify-between gap-3 text-xs">
                      <div className="min-w-0">
                        <div className="font-medium flex items-center gap-1.5">
                          <span className="truncate">{al.title}</span>
                          {al.symbol && <Badge variant="outline" className="text-[9px] px-1 py-0">{symbolToPair(al.symbol)}</Badge>}
                        </div>
                        <p className="text-[11px] text-muted-foreground mt-0.5 line-clamp-2">{al.message}</p>
                      </div>
                      <span className="text-[10px] font-mono text-muted-foreground whitespace-nowrap shrink-0">
                        {formatShortTime(al.created_at)}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </section>
      </div>

      {/* ── Rename Watchlist Dialog ──────────────────────────────────────── */}
      <Dialog open={Boolean(renameTarget)} onOpenChange={(o) => !o && setRenameTarget(null)}>
        <DialogContent>
          <DialogHeader><DialogTitle>Rename Watchlist</DialogTitle></DialogHeader>
          <div>
            <Label>New Name</Label>
            <Input value={renameValue} onChange={(e) => setRenameValue(e.target.value)} className="mt-1" data-testid="rename-watchlist-input" />
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setRenameTarget(null)}>Cancel</Button>
            <Button onClick={submitRename} data-testid="rename-watchlist-save">Save Name</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* ── Price Alert Dialog ───────────────────────────────────────────── */}
      <Dialog open={Boolean(alertSymbol)} onOpenChange={(o) => !o && setAlertSymbol(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Bell className="h-4 w-4 text-primary" /> Price Alerts — {alertSymbol && symbolToPair(alertSymbol)}
            </DialogTitle>
            <DialogDescription>Create or manage real backend alerts for this symbol.</DialogDescription>
          </DialogHeader>
          <div className="space-y-4 text-xs">
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <Label>Condition</Label>
                <Select value={alertCondition} onValueChange={setAlertCondition}>
                  <SelectTrigger className="mt-1 h-8 text-xs"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {ALERT_CONDITIONS.map((c) => (
                      <SelectItem key={c.value} value={c.value}>{c.label}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div>
                <Label>Threshold</Label>
                <Input
                  type="number"
                  step="any"
                  value={alertThreshold}
                  onChange={(e) => setAlertThreshold(e.target.value)}
                  className="mt-1 h-8 text-xs font-mono"
                  data-testid="wl-alert-threshold"
                />
              </div>
            </div>
            <Button className="w-full h-8 text-xs" onClick={createPriceAlert} disabled={savingAlert} data-testid="wl-alert-create-btn">
              {savingAlert ? "Creating…" : "Add Price Alert"}
            </Button>

            {alertsForSelectedSymbol.length > 0 && (
              <div className="space-y-1.5 pt-2 border-t border-border/60">
                <div className="text-[11px] font-medium text-muted-foreground">Existing alerts for {symbolToPair(alertSymbol)}</div>
                {alertsForSelectedSymbol.map((a) => (
                  <div key={a.id} className="flex items-center justify-between rounded-md border border-border/60 px-2.5 py-1.5 font-mono text-[11px]">
                    <span>
                      {a.condition} {a.threshold}{" "}
                      <Badge variant="outline" className="text-[9px] ml-1 px-1 py-0">
                        {a.triggered ? "TRIGGERED" : a.enabled === false ? "PAUSED" : "ACTIVE"}
                      </Badge>
                    </span>
                    <button type="button" onClick={() => deleteAlert(a.id)} className="text-muted-foreground hover:text-rose-400" aria-label="Delete alert">
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </DialogContent>
      </Dialog>

      {/* ── Pause AI Trading Confirmation Dialog ─────────────────────────── */}
      <Dialog open={pauseModalOpen} onOpenChange={setPauseModalOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-amber-300">
              <PauseCircle className="h-5 w-5" /> Pause AI Trading
            </DialogTitle>
            <DialogDescription>
              Stops AI Auto Trader from opening new trades. Existing open positions remain governed by your SL/TP rules.
            </DialogDescription>
          </DialogHeader>
          {mode === "LIVE" && (
            <label className="flex items-start gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs cursor-pointer">
              <input type="checkbox" checked={pauseConfirmed} onChange={(e) => setPauseConfirmed(e.target.checked)} className="mt-0.5" />
              <span>I confirm pausing AI Auto Trading for LIVE execution mode.</span>
            </label>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setPauseModalOpen(false)}>Cancel</Button>
            <Button onClick={handlePauseAI} disabled={pausingAI || (mode === "LIVE" && !pauseConfirmed)}>
              {pausingAI ? "Pausing…" : "Pause AI Trading"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* ── Cancel Open Orders Confirmation Dialog ───────────────────────── */}
      <Dialog open={cancelAllModalOpen} onOpenChange={setCancelAllModalOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-rose-400">
              <XCircle className="h-5 w-5" /> Cancel All Open Orders ({mode})
            </DialogTitle>
            <DialogDescription>
              Cancels eligible resting open spot orders in <strong>{mode}</strong> mode and releases reserved funds.
            </DialogDescription>
          </DialogHeader>
          {mode === "LIVE" && (
            <label className="flex items-start gap-2 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs cursor-pointer">
              <input type="checkbox" checked={cancelAllConfirmed} onChange={(e) => setCancelAllConfirmed(e.target.checked)} className="mt-0.5" />
              <span>I confirm cancelling eligible open real-money LIVE orders.</span>
            </label>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setCancelAllModalOpen(false)}>Keep Orders</Button>
            <Button variant="destructive" onClick={handleCancelAllOpen} disabled={cancellingAll || (mode === "LIVE" && !cancelAllConfirmed)}>
              {cancellingAll ? "Cancelling…" : "Cancel Open Orders"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function WatchlistCard({ wl, search, filter, onRename, onDelete, onAddSymbol, onRemove, onAlert, onTrade }) {
  const nav = useNavigate();
  const [adding, setAdding] = useState(false);

  const visibleSymbols = useMemo(() => {
    const q = String(search || "").trim().toUpperCase();
    return (wl.symbols || []).filter((s) => {
      if (q && !s.includes(q) && !symbolToPair(s).toUpperCase().includes(q)) return false;
      const p = wl.live?.[s];
      if (filter === "GLOBAL" && isNationalSymbol(s)) return false;
      if (filter === "INR" && !isNationalSymbol(s)) return false;
      if (filter === "GAINERS" && !(p && Number(p.change_pct) > 0)) return false;
      if (filter === "LOSERS" && !(p && Number(p.change_pct) < 0)) return false;
      return true;
    });
  }, [wl, search, filter]);

  return (
    <div className="rounded-xl border border-border bg-card overflow-hidden" data-testid={`watchlist-${wl.id}`}>
      <div className="px-4 py-3 border-b border-border flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <Star className="h-4 w-4 text-primary shrink-0" />
          <div className="font-display font-semibold truncate">{wl.name}</div>
          <Badge variant="outline" className="text-xs font-mono">{wl.symbols?.length || 0}</Badge>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          <Button variant="ghost" size="sm" className="h-7 text-xs px-2" onClick={() => setAdding((v) => !v)} data-testid="watchlist-add-symbol-toggle">
            <Plus className="h-3.5 w-3.5 mr-1" /> Add
          </Button>
          <Button variant="ghost" size="icon" className="h-7 w-7" onClick={onRename} title="Rename watchlist" data-testid="watchlist-rename">
            <Edit3 className="h-3.5 w-3.5 text-muted-foreground" />
          </Button>
          <Button variant="ghost" size="icon" className="h-7 w-7" onClick={onDelete} title="Delete watchlist" data-testid="watchlist-delete">
            <Trash2 className="h-3.5 w-3.5 text-muted-foreground hover:text-rose-400" />
          </Button>
        </div>
      </div>

      {adding && (
        <div className="px-4 py-2.5 border-b border-border/60 bg-muted/20">
          <CoinSelector
            value=""
            onChange={(sym) => {
              onAddSymbol(sym);
              setAdding(false);
            }}
            placeholder="Search 1,000+ coins to add to this list…"
            className="w-full"
          />
        </div>
      )}

      {!wl.symbols?.length ? (
        <div className="p-5 text-sm text-muted-foreground">No symbols yet. Click <strong>Add</strong> above to track coins.</div>
      ) : visibleSymbols.length === 0 ? (
        <div className="p-4 text-xs text-muted-foreground">No symbols match the current search/filter.</div>
      ) : (
        <div className="divide-y divide-border/60">
          {visibleSymbols.map((s) => {
            const p = wl.live?.[s];
            const hasPrice = p && p.price != null;
            const sparkStroke = p && Number(p.change_pct) < 0 ? "#e24a4a" : "#2bb873";
            return (
              <div key={s} className="px-4 py-2.5 flex flex-wrap items-center gap-x-3 gap-y-2 hover:bg-muted/25 transition-colors">
                <button type="button" onClick={() => nav(`/coin/${s}`)} className="min-w-[130px] flex-1 text-left">
                  <div className="font-medium text-sm flex items-center gap-1.5">
                    <span>{symbolToPair(s)}</span>
                    <Badge variant="outline" className="text-[9px] px-1 py-0 uppercase">
                      {isNationalSymbol(s) ? "IN INR" : "Global"}
                    </Badge>
                    {p?.alert_count > 0 && (
                      <Badge className="bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 text-[9px] px-1 py-0 gap-0.5">
                        <Bell className="h-2.5 w-2.5" /> {p.alert_count}
                      </Badge>
                    )}
                  </div>
                  <div className="text-[10px] text-muted-foreground font-mono mt-0.5">
                    Vol: {p?.volume ? formatCompact(p.volume) : "—"}
                    {p?.stale && <span className="text-amber-400 ml-1.5">STALE</span>}
                  </div>
                </button>

                <div className="hidden sm:flex items-center justify-center w-[92px] shrink-0">
                  {Array.isArray(p?.sparkline) && p.sparkline.length >= 2 ? (
                    <Sparkline points={p.sparkline} stroke={sparkStroke} width={86} height={28} />
                  ) : (
                    <span className="text-[10px] text-muted-foreground">—</span>
                  )}
                </div>

                <div className="text-right min-w-[92px] font-mono tabular-nums">
                  <div className="text-sm font-medium">{hasPrice ? formatQuotePrice(p.price, s) : "—"}</div>
                  <div className={`text-[11px] ${clsxColor(p?.change_pct)}`}>{hasPrice ? formatPercent(p.change_pct) : "—"}</div>
                </div>

                <div className="flex items-center gap-1 shrink-0 ml-auto">
                  <Button
                    variant="outline"
                    size="sm"
                    className="h-6 text-[10px] px-2 border-emerald-500/40 text-emerald-400 hover:bg-emerald-500/10"
                    onClick={() => onTrade(s, "BUY")}
                    data-testid={`wl-buy-${s}`}
                  >
                    Buy
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    className="h-6 text-[10px] px-2 border-rose-500/40 text-rose-400 hover:bg-rose-500/10"
                    onClick={() => onTrade(s, "SELL")}
                    data-testid={`wl-sell-${s}`}
                  >
                    Sell
                  </Button>
                  <Button variant="ghost" size="icon" className="h-6 w-6" title="View Market" onClick={() => nav(`/coin/${s}`)}>
                    <ArrowUpRight className="h-3.5 w-3.5 text-cyan-400" />
                  </Button>
                  <Button variant="ghost" size="icon" className="h-6 w-6" title="Price Alerts" onClick={() => onAlert(s, p?.price)}>
                    <Bell className="h-3.5 w-3.5 text-muted-foreground hover:text-cyan-400" />
                  </Button>
                  <Button variant="ghost" size="icon" className="h-6 w-6" title={`Remove ${s}`} onClick={() => onRemove(s)}>
                    <Trash2 className="h-3.5 w-3.5 text-muted-foreground hover:text-rose-400" />
                  </Button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

function KpiCard({ label, value, sub, valueClass = "" }) {
  return (
    <div className="rounded-xl border border-border bg-card px-3.5 py-3">
      <div className="text-[10px] uppercase tracking-wider text-muted-foreground font-medium">{label}</div>
      <div className={`font-mono tabular-nums font-semibold text-lg mt-1 truncate ${valueClass}`}>{value}</div>
      {sub && <div className="text-[10px] text-muted-foreground mt-0.5 line-clamp-1" title={sub}>{sub}</div>}
    </div>
  );
}
