import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Sparkles,
  TrendingUp,
  TrendingDown,
  ArrowRight,
  RefreshCw,
  Activity,
  Globe,
  Layers,
  Search,
  Star,
  Flame,
  Gauge,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import { toast } from "sonner";

import { api, getErrorMessage } from "@/lib/api";
import { formatUSD, formatQuotePrice, formatCompact, formatPercent, clsxColor, isNationalSymbol } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import { Sparkline } from "@/components/Charts";
import { LiveMarketPanel } from "@/components/LiveMarketPanel";
import { DashboardMarketStats } from "@/components/DashboardMarketStats";
import { CoinSelector } from "@/components/CoinSelector";
import { useLiveMarket } from "@/hooks/useLiveMarket";
import { useCoinCatalog } from "@/hooks/useCoinCatalog";
import { ErrorState } from "@/components/States";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { SignalCard, SignalCardSkeleton } from "@/components/SignalCard";
import { UpgradeBanner } from "@/components/UpgradeBanner";
import { useSubscription } from "@/context/SubscriptionContext";

const CATEGORY_MAP = {
  all: null,
  top20: (c) => (c.market_cap_rank || 999) <= 20,
  layer1: (c) => ["btc", "eth", "sol", "ada", "avax", "dot", "sui", "apt", "ton", "trx", "near", "atom", "icp"].includes((c.symbol || "").toLowerCase()),
  defi: (c) => ["uni", "aave", "mkr", "link", "crv", "ldo", "ena", "morpho", "sky", "pendle", "snx", "comp"].includes((c.symbol || "").toLowerCase()),
  layer2: (c) => ["pol", "matic", "arb", "op", "imx", "strk", "mnt", "zk"].includes((c.symbol || "").toLowerCase()),
  meme: (c) => ["doge", "shib", "pepe", "wif", "bonk", "floki", "trump", "pengu"].includes((c.symbol || "").toLowerCase()),
  ai: (c) => ["tao", "fet", "render", "rndr", "near", "grt", "inj", "wld", "akt"].includes((c.symbol || "").toLowerCase()),
  stables: (c) => ["usdt", "usdc", "dai", "fdusd", "usde", "tusd", "pyusd"].includes((c.symbol || "").toLowerCase()),
};

const CATEGORY_LABELS = [
  ["all", "All"],
  ["top20", "Top 20"],
  ["layer1", "Layer 1"],
  ["defi", "DeFi"],
  ["layer2", "Layer 2"],
  ["meme", "Meme"],
  ["ai", "AI"],
  ["stables", "Stablecoins"],
];

const PAGE_SIZE = 15;

export default function DashboardPage() {
  const nav = useNavigate();
  const [coins, setCoins] = useState(null);
  const [globalStats, setGlobalStats] = useState(null);
  const [globalLoading, setGlobalLoading] = useState(true);
  const [error, setError] = useState(null);
  const [liveIntervalMs, setLiveIntervalMs] = useState(3500);
  const [liveScope, setLiveScope] = useState("all");
  const [selectedSymbol, setSelectedSymbol] = useState("BTCUSDT");
  const catalog = useCoinCatalog();
  const live = useLiveMarket({ scope: liveScope, limit: 60, intervalMs: liveIntervalMs, useWebSocket: true });

  // Market table controls
  const [tableSearch, setTableSearch] = useState("");
  const [category, setCategory] = useState("all");
  const [sortBy, setSortBy] = useState("market_cap_rank");
  const [sortDir, setSortDir] = useState("asc");
  const [page, setPage] = useState(1);

  // Watchlist state (backed by real /api/watch/lists)
  const [watchlists, setWatchlists] = useState([]);
  const [defaultWlId, setDefaultWlId] = useState(null);
  const [watchlistSet, setWatchlistSet] = useState(new Set());

  const { subscription, refresh: refreshSub } = useSubscription();
  const signalsPerDay = subscription?.plan?.limits?.signals_per_day ?? 5;
  const signalsUsed = subscription?.usage?.signals_today ?? 0;
  const overQuota = signalsPerDay !== -1 && signalsUsed >= signalsPerDay;

  const [quickSymbol, setQuickSymbol] = useState("BTCUSDT");
  const [quickModel, setQuickModel] = useState("claude");
  const [quickResult, setQuickResult] = useState(null);
  const [signalBusy, setSignalBusy] = useState(false);

  const load = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setError(null);
    try {
      const { data } = await api.get("/market/overview", { params: { per_page: 100 } });
      setCoins(data.coins || []);
      setError(null);
    } catch (e) {
      if (!silent) setError(getErrorMessage(e, "Failed to load market data"));
    }
  }, []);

  const loadGlobal = useCallback(async () => {
    try {
      const { data } = await api.get("/market/global-stats");
      setGlobalStats(data);
    } catch {
      /* keep previous or honest empty state */
    } finally {
      setGlobalLoading(false);
    }
  }, []);

  const loadWatchlists = useCallback(async () => {
    try {
      const { data } = await api.get("/watch/lists");
      const lists = data.watchlists || [];
      setWatchlists(lists);
      if (lists.length) {
        setDefaultWlId(lists[0].id);
        const syms = new Set();
        for (const w of lists) {
          for (const s of w.symbols || []) syms.add(String(s).toUpperCase());
        }
        setWatchlistSet(syms);
      } else {
        setDefaultWlId(null);
        setWatchlistSet(new Set());
      }
    } catch {
      /* silent */
    }
  }, []);

  useEffect(() => {
    load({ silent: false });
    loadGlobal();
    loadWatchlists();
    const id = setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      load({ silent: true });
    }, 45000);
    const gid = setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      loadGlobal();
    }, 180000);
    return () => {
      clearInterval(id);
      clearInterval(gid);
    };
  }, [load, loadGlobal, loadWatchlists]);

  const toggleWatchlist = async (e, symbolPair) => {
    e.stopPropagation();
    const sym = String(symbolPair || "").toUpperCase();
    try {
      if (!defaultWlId) {
        const { data } = await api.post("/watch/lists", { name: "Favorites", symbols: [sym] });
        setDefaultWlId(data.id);
        setWatchlistSet(new Set([sym]));
        setWatchlists([data]);
        toast.success(`Added ${sym} to Favorites`);
        return;
      }
      const target = watchlists.find((w) => w.id === defaultWlId) || watchlists[0];
      const existing = target?.symbols || [];
      const has = existing.includes(sym);
      const next = has ? existing.filter((s) => s !== sym) : [...existing, sym];
      await api.patch(`/watch/lists/${target.id}`, { symbols: next });
      toast.success(has ? `Removed ${sym} from watchlist` : `Added ${sym} to watchlist`);
      loadWatchlists();
    } catch (err) {
      toast.error(getErrorMessage(err, "Could not update watchlist"));
    }
  };

  const coinImages = useMemo(() => {
    const map = {};
    for (const c of coins || []) {
      if (c.symbol && c.image) map[c.symbol.toLowerCase()] = c.image;
    }
    return map;
  }, [coins]);

  const mergedCoins = useMemo(() => {
    if (!coins) return null;
    const bySym = live.bySymbol || {};
    return coins.map((c) => {
      const sp = pairFor(c.symbol);
      const t = bySym[sp];
      if (!t) return c;
      return {
        ...c,
        current_price: t.price,
        price_change_percentage_24h: t.price_change_percent,
        total_volume: t.volume_24h || c.total_volume,
        _tickDir: t.tickDir,
        _tickSeq: t.tickSeq,
        _isLive: true,
      };
    });
  }, [coins, live.bySymbol]);

  const { gainers, losers } = useMemo(() => {
    if (!mergedCoins) return { gainers: [], losers: [] };
    const withPct = mergedCoins.filter((c) => c.price_change_percentage_24h != null);
    const sorted = [...withPct].sort((a, b) => b.price_change_percentage_24h - a.price_change_percentage_24h);
    return { gainers: sorted.slice(0, 5), losers: sorted.slice(-5).reverse() };
  }, [mergedCoins]);

  // BTC sparkline used for total market cap proxy curve only when CoinGecko 7d global series unavailable
  const btcSpark = useMemo(() => {
    const btc = (coins || []).find((c) => (c.symbol || "").toLowerCase() === "btc");
    return btc?.sparkline_in_7d?.price || [];
  }, [coins]);

  const ethSpark = useMemo(() => {
    const eth = (coins || []).find((c) => (c.symbol || "").toLowerCase() === "eth");
    return eth?.sparkline_in_7d?.price || [];
  }, [coins]);

  // Filter & Sort Market Table
  const filteredSortedCoins = useMemo(() => {
    if (!mergedCoins) return [];
    const q = tableSearch.trim().toLowerCase();
    const catFn = CATEGORY_MAP[category];
    const rows = mergedCoins.filter((c) => {
      if (catFn && !catFn(c)) return false;
      if (q) {
        return (
          (c.name || "").toLowerCase().includes(q) ||
          (c.symbol || "").toLowerCase().includes(q)
        );
      }
      return true;
    });
    const mult = sortDir === "asc" ? 1 : -1;
    rows.sort((a, b) => {
      const av = a[sortBy];
      const bv = b[sortBy];
      if (av == null && bv == null) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      return (Number(av) - Number(bv)) * mult;
    });
    return rows;
  }, [mergedCoins, tableSearch, category, sortBy, sortDir]);

  useEffect(() => {
    setPage(1);
  }, [tableSearch, category, sortBy, sortDir]);

  const totalPages = Math.max(1, Math.ceil(filteredSortedCoins.length / PAGE_SIZE));
  const pagedCoins = useMemo(
    () => filteredSortedCoins.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE),
    [filteredSortedCoins, page]
  );

  const toggleSort = (col) => {
    if (sortBy === col) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortBy(col);
      setSortDir(col === "market_cap_rank" ? "asc" : "desc");
    }
  };

  const watchlistSummary = useMemo(() => {
    const out = [];
    for (const sym of Array.from(watchlistSet).slice(0, 5)) {
      const liveT = live.bySymbol?.[sym];
      const base = sym.replace("USDT", "").replace("INR", "").toLowerCase();
      const coin = (mergedCoins || []).find((c) => (c.symbol || "").toLowerCase() === base);
      out.push({
        symbol: sym,
        name: coin?.name || liveT?.name || base.toUpperCase(),
        image: coin?.image,
        price: liveT?.price ?? coin?.current_price,
        pct: liveT?.price_change_percent ?? coin?.price_change_percentage_24h,
      });
    }
    return out;
  }, [watchlistSet, live.bySymbol, mergedCoins]);

  const marketBreadth = useMemo(() => {
    const list = mergedCoins || [];
    const up = list.filter((c) => Number(c.price_change_percentage_24h || 0) >= 0).length;
    const down = list.length - up;
    return { up, down, upPct: list.length ? (up / list.length) * 100 : 50 };
  }, [mergedCoins]);

  const generateQuickSignal = async () => {
    if (signalBusy) return;
    setSignalBusy(true);
    setQuickResult(null);
    try {
      const { data } = await api.post("/ai/signal", {
        symbol: quickSymbol,
        timeframe: "1h",
        model: quickModel,
      });
      setQuickResult(data);
      toast.success("AI signal generated");
      refreshSub();
    } catch (e) {
      const status = e?.response?.status;
      const detail = e?.response?.data?.detail;
      if (status === 402) {
        toast.error(detail || "Daily signal limit reached — upgrade to unlock more");
      } else {
        toast.error(detail || "Signal failed");
      }
    } finally {
      setSignalBusy(false);
    }
  };

  return (
    <div className="px-4 md:px-6 lg:px-8 py-5 pb-24 max-w-[1600px] mx-auto">
      {/* Compact Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <div>
          <h1 className="font-display font-semibold text-2xl md:text-3xl tracking-tight">
            Market Terminal
          </h1>
          <p className="text-xs md:text-sm text-muted-foreground mt-0.5">
            Real-time global market intelligence, interactive charting, and multi-asset screening.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex items-center gap-1 rounded-lg border border-border bg-card p-1">
            <button
              type="button"
              onClick={() => setLiveScope("all")}
              className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                liveScope === "all" ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <Layers className="h-3 w-3" /> All ({live.metaCounts?.totalCount || catalog.totalCount || "—"})
            </button>
            <button
              type="button"
              onClick={() => {
                setLiveScope("international");
                if (isNationalSymbol(selectedSymbol)) setSelectedSymbol("BTCUSDT");
              }}
              className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                liveScope === "international" ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <Globe className="h-3 w-3" /> Global ({live.metaCounts?.internationalCount || catalog.internationalCount || "—"})
            </button>
            <button
              type="button"
              onClick={() => {
                setLiveScope("national");
                if (!isNationalSymbol(selectedSymbol)) setSelectedSymbol("BTCINR");
              }}
              className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                liveScope === "national" ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"
              }`}
            >
              INR ({live.metaCounts?.nationalCount || catalog.nationalCount || "—"})
            </button>
          </div>
          <CoinSelector
            value={selectedSymbol}
            onChange={setSelectedSymbol}
            testId="dashboard-live-coin-selector"
            className="w-48 sm:w-56"
          />
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              load({ silent: false });
              loadGlobal();
              live.refreshNow();
            }}
            data-testid="refresh-markets-btn"
          >
            <RefreshCw className="h-3.5 w-3.5 mr-1.5" /> Refresh
          </Button>
        </div>
      </div>

      {/* 6 Equally Sized Market Overview KPI Cards */}
      <DashboardMarketStats
        stats={globalStats}
        loading={globalLoading}
        totalMcapSparkline={btcSpark}
        totalVolSparkline={ethSpark}
      />

      {/* Primary Focus Live Chart + Bar Graph Analysis */}
      <LiveMarketPanel
        live={live}
        selectedSymbol={selectedSymbol}
        onSelectSymbol={setSelectedSymbol}
        coinImages={coinImages}
        intervalMs={liveIntervalMs}
        onIntervalChange={setLiveIntervalMs}
        chartHeight={420}
      />

      {/* Balanced 2-Column Workspace: Paginated 10-Col Market Table + Compact Right Sidebar */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
        {/* Left: Upgraded 10-Column Market Table */}
        <section className="xl:col-span-8 min-w-0">
          <div className="rounded-xl border border-border bg-card overflow-hidden" data-testid="market-table-panel">
            {/* Table Toolbar: Title + Search + Categories */}
            <div className="p-4 border-b border-border space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="font-display font-semibold text-base">Cryptocurrency Markets</h2>
                  <div className="text-[11px] text-muted-foreground">
                    Showing {pagedCoins.length} of {filteredSortedCoins.length} assets · Live ticks {liveIntervalMs / 1000}s
                  </div>
                </div>
                <div className="relative w-full sm:w-64">
                  <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 top-1/2 -translate-y-1/2" />
                  <Input
                    value={tableSearch}
                    onChange={(e) => setTableSearch(e.target.value)}
                    placeholder="Filter coin or symbol…"
                    className="h-8 pl-8 text-xs"
                    data-testid="market-table-search"
                  />
                </div>
              </div>

              {/* Category Filter Pills */}
              <div className="flex flex-wrap gap-1.5">
                {CATEGORY_LABELS.map(([id, label]) => (
                  <button
                    key={id}
                    type="button"
                    onClick={() => setCategory(id)}
                    className={`rounded-md border px-2.5 py-1 text-[11px] font-medium transition-colors ${
                      category === id
                        ? "border-primary/50 bg-primary/15 text-primary"
                        : "border-border/70 bg-background/40 text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            {error ? (
              <div className="p-4"><ErrorState message={error} onRetry={() => load({ silent: false })} /></div>
            ) : !mergedCoins ? (
              <div className="p-2">
                {Array.from({ length: 10 }).map((_, i) => (
                  <div key={i} className="px-4 py-3 flex items-center gap-3 border-b border-border/40">
                    <Skeleton className="h-6 w-6 rounded-full" />
                    <Skeleton className="h-4 w-28" />
                    <div className="flex-1" />
                    <Skeleton className="h-4 w-20" />
                    <Skeleton className="h-4 w-16" />
                  </div>
                ))}
              </div>
            ) : !pagedCoins.length ? (
              <div className="p-10 text-center text-sm text-muted-foreground">
                No cryptocurrencies match your search or category filter.
              </div>
            ) : (
              <>
                <div className="overflow-x-auto">
                  <Table data-testid="market-table">
                    <TableHeader>
                      <TableRow className="text-[11px] uppercase tracking-wider">
                        <SortableHead label="#" col="market_cap_rank" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} className="w-12" />
                        <TableHead>Cryptocurrency</TableHead>
                        <TableHead className="hidden sm:table-cell">Symbol</TableHead>
                        <SortableHead label="Price" col="current_price" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} align="right" />
                        <SortableHead label="24H %" col="price_change_percentage_24h" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} align="right" className="hidden sm:table-cell" />
                        <SortableHead label="7D %" col="price_change_percentage_7d_in_currency" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} align="right" className="hidden md:table-cell" />
                        <SortableHead label="Market Cap" col="market_cap" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} align="right" className="hidden lg:table-cell" />
                        <SortableHead label="24H Vol" col="total_volume" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} align="right" className="hidden xl:table-cell" />
                        <TableHead className="text-right hidden md:table-cell">7D Chart</TableHead>
                        <TableHead className="text-right w-28">Action</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {pagedCoins.map((c) => {
                        const symbolPair = pairFor(c.symbol);
                        const chg24 = c.price_change_percentage_24h;
                        const chg7d = c.price_change_percentage_7d_in_currency;
                        const flashCls =
                          c._tickDir === "up" ? "flash-up" : c._tickDir === "down" ? "flash-down" : "";
                        const isLivePair = Boolean(live.bySymbol?.[symbolPair]);
                        const starred = watchlistSet.has(symbolPair);
                        return (
                          <TableRow
                            key={c.id || c.symbol}
                            data-testid="market-table-row"
                            className={`hover:bg-muted/35 cursor-pointer transition-colors ${
                              selectedSymbol === symbolPair ? "bg-primary/5" : ""
                            }`}
                            onClick={() => nav(`/coin/${symbolPair}`)}
                          >
                            <TableCell className="text-muted-foreground font-mono text-xs tabular-nums">
                              {c.market_cap_rank || "—"}
                            </TableCell>
                            <TableCell>
                              <div className="flex items-center gap-2.5 min-w-[140px]">
                                {c.image ? (
                                  <img src={c.image} alt="" className="h-6 w-6 rounded-full shrink-0" />
                                ) : (
                                  <div className="h-6 w-6 rounded-full bg-muted shrink-0" />
                                )}
                                <div className="min-w-0">
                                  <div className="font-medium text-sm flex items-center gap-1.5 truncate">
                                    <span className="truncate">{c.name}</span>
                                    {isLivePair ? (
                                      <span className="h-1.5 w-1.5 rounded-full bg-[hsl(var(--up))] shrink-0" title="Live feed" />
                                    ) : null}
                                  </div>
                                  <div className="sm:hidden text-[11px] font-mono text-muted-foreground uppercase">
                                    {c.symbol}
                                  </div>
                                </div>
                              </div>
                            </TableCell>
                            <TableCell className="hidden sm:table-cell">
                              <Badge variant="outline" className="text-[10px] font-mono uppercase">
                                {c.symbol}
                              </Badge>
                            </TableCell>
                            <TableCell className="text-right font-mono tabular-nums text-sm font-medium" data-testid={`market-price-${c.symbol}`}>
                              <span className={`inline-block rounded px-1 -mr-1 ${flashCls}`}>
                                {formatUSD(c.current_price)}
                              </span>
                            </TableCell>
                            <TableCell className={`text-right hidden sm:table-cell font-mono tabular-nums text-xs font-medium ${clsxColor(chg24)}`}>
                              {formatPercent(chg24)}
                            </TableCell>
                            <TableCell className={`text-right hidden md:table-cell font-mono tabular-nums text-xs ${clsxColor(chg7d)}`}>
                              {formatPercent(chg7d)}
                            </TableCell>
                            <TableCell className="text-right hidden lg:table-cell font-mono tabular-nums text-xs text-muted-foreground">
                              {c.market_cap ? `$${formatCompact(c.market_cap)}` : "—"}
                            </TableCell>
                            <TableCell className="text-right hidden xl:table-cell font-mono tabular-nums text-xs text-muted-foreground">
                              {c.total_volume ? `$${formatCompact(c.total_volume)}` : "—"}
                            </TableCell>
                            <TableCell className="hidden md:table-cell text-right">
                              {c.sparkline_in_7d?.price?.length ? (
                                <div className="inline-block">
                                  <Sparkline
                                    points={c.sparkline_in_7d.price}
                                    stroke={(chg7d ?? chg24 ?? 0) >= 0 ? "hsl(152 62% 45%)" : "hsl(0 72% 52%)"}
                                    width={96}
                                    height={28}
                                  />
                                </div>
                              ) : (
                                <span className="text-muted-foreground text-xs">—</span>
                              )}
                            </TableCell>
                            <TableCell className="text-right">
                              <div className="flex items-center justify-end gap-1">
                                <Button
                                  variant="ghost"
                                  size="icon"
                                  className="h-7 w-7"
                                  title={starred ? "Remove from watchlist" : "Add to watchlist"}
                                  onClick={(e) => toggleWatchlist(e, symbolPair)}
                                >
                                  <Star
                                    className={`h-3.5 w-3.5 ${
                                      starred ? "fill-amber-400 text-amber-400" : "text-muted-foreground"
                                    }`}
                                  />
                                </Button>
                                {isLivePair ? (
                                  <Button
                                    variant={selectedSymbol === symbolPair ? "secondary" : "ghost"}
                                    size="icon"
                                    className="h-7 w-7"
                                    title="Load in live chart"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      setSelectedSymbol(symbolPair);
                                      window.scrollTo({ top: 0, behavior: "smooth" });
                                    }}
                                  >
                                    <Activity className="h-3.5 w-3.5" />
                                  </Button>
                                ) : null}
                                <Button variant="ghost" size="icon" className="h-7 w-7" title="Open coin desk">
                                  <ArrowRight className="h-3.5 w-3.5" />
                                </Button>
                              </div>
                            </TableCell>
                          </TableRow>
                        );
                      })}
                    </TableBody>
                  </Table>
                </div>

                {/* Pagination Bar */}
                <div className="px-4 py-3 border-t border-border flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                  <span>
                    Page <strong className="text-foreground font-mono">{page}</strong> of{" "}
                    <strong className="text-foreground font-mono">{totalPages}</strong> · {filteredSortedCoins.length} coins
                  </span>
                  <div className="flex items-center gap-1.5">
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={page <= 1}
                      onClick={() => setPage((p) => Math.max(1, p - 1))}
                      data-testid="table-prev-page"
                    >
                      <ChevronLeft className="h-3.5 w-3.5 mr-1" /> Prev
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={page >= totalPages}
                      onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                      data-testid="table-next-page"
                    >
                      Next <ChevronRight className="h-3.5 w-3.5 ml-1" />
                    </Button>
                  </div>
                </div>
              </>
            )}
          </div>
        </section>

        {/* Right: Balanced Compact Sidebar Cards */}
        <aside className="xl:col-span-4 space-y-4">
          {/* 1. Market Sentiment */}
          <div className="rounded-xl border border-border bg-card p-4 space-y-3" data-testid="sidebar-sentiment-card">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 font-display font-semibold text-sm">
                <Gauge className="h-4 w-4 text-primary" /> Market Sentiment
              </div>
              {globalStats?.fear_greed?.classification ? (
                <Badge variant="outline" className="text-[10px] border-primary/40 text-primary">
                  {globalStats.fear_greed.classification}
                </Badge>
              ) : null}
            </div>
            <div className="space-y-1.5">
              <div className="flex items-center justify-between text-xs font-mono">
                <span className="text-[hsl(var(--up))]">{marketBreadth.up} Advancing</span>
                <span className="text-[hsl(var(--down))]">{marketBreadth.down} Declining</span>
              </div>
              <div className="h-2 rounded-full bg-[hsl(var(--down))]/65 overflow-hidden">
                <div
                  className="h-full bg-[hsl(var(--up))] transition-all duration-300"
                  style={{ width: `${marketBreadth.upPct}%` }}
                />
              </div>
            </div>
            {globalStats?.fear_greed?.value != null ? (
              <div className="text-[11px] text-muted-foreground flex justify-between font-mono pt-1 border-t border-border/50">
                <span>Fear &amp; Greed Index</span>
                <span className="text-foreground font-semibold">
                  {globalStats.fear_greed.value}/100 ({globalStats.fear_greed.delta_24h >= 0 ? "+" : ""}{globalStats.fear_greed.delta_24h} 24h)
                </span>
              </div>
            ) : null}
          </div>

          {/* 2. Top Gainers & 3. Top Losers */}
          <MoversPanel title="Top Gainers (24h)" data={gainers} icon={TrendingUp} testId="top-gainers" positive />
          <MoversPanel title="Top Losers (24h)" data={losers} icon={TrendingDown} testId="top-losers" />

          {/* 4. Trending Cryptocurrencies */}
          <div className="rounded-xl border border-border bg-card" data-testid="sidebar-trending-card">
            <div className="px-4 py-3 border-b border-border flex items-center justify-between">
              <div className="flex items-center gap-2 font-display font-semibold text-sm">
                <Flame className="h-4 w-4 text-amber-400" /> Trending
              </div>
              <span className="text-[10px] text-muted-foreground uppercase tracking-wider">SignalForge Index</span>
            </div>
            {!globalStats?.trending?.length ? (
              <div className="p-4 text-xs text-muted-foreground">Trending feed loading…</div>
            ) : (
              <div className="divide-y divide-border/50">
                {globalStats.trending.slice(0, 5).map((t) => (
                  <button
                    key={t.id || t.symbol}
                    type="button"
                    onClick={() => nav(`/coin/${t.symbol}USDT`)}
                    className="w-full flex items-center gap-2.5 px-4 py-2 hover:bg-muted/35 text-left transition-colors"
                  >
                    {t.thumb ? (
                      <img src={t.thumb} alt="" className="h-5 w-5 rounded-full shrink-0" />
                    ) : (
                      <div className="h-5 w-5 rounded-full bg-muted shrink-0" />
                    )}
                    <div className="flex-1 min-w-0">
                      <div className="text-xs font-medium truncate">{t.name}</div>
                      <div className="text-[10px] font-mono text-muted-foreground">
                        {t.symbol}{t.market_cap_rank ? ` · #${t.market_cap_rank}` : ""}
                      </div>
                    </div>
                    <div className={`text-xs font-mono tabular-nums ${clsxColor(t.price_change_percentage_24h)}`}>
                      {t.price_change_percentage_24h != null ? formatPercent(t.price_change_percentage_24h) : "—"}
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* 5. Watchlist Summary */}
          <div className="rounded-xl border border-border bg-card" data-testid="sidebar-watchlist-card">
            <div className="px-4 py-3 border-b border-border flex items-center justify-between">
              <div className="flex items-center gap-2 font-display font-semibold text-sm">
                <Star className="h-4 w-4 text-amber-400" /> Watchlist Summary
              </div>
              <Link to="/trading-activity" className="text-[11px] text-primary hover:underline">Manage</Link>
            </div>
            {!watchlistSummary.length ? (
              <div className="p-4 text-xs text-muted-foreground">
                Click the star icon on any market row to pin favorites here.
              </div>
            ) : (
              <div className="divide-y divide-border/50">
                {watchlistSummary.map((w) => (
                  <button
                    key={w.symbol}
                    type="button"
                    onClick={() => nav(`/coin/${w.symbol}`)}
                    className="w-full flex items-center gap-2.5 px-4 py-2 hover:bg-muted/35 text-left transition-colors"
                  >
                    {w.image ? (
                      <img src={w.image} alt="" className="h-5 w-5 rounded-full shrink-0" />
                    ) : (
                      <div className="h-5 w-5 rounded-full bg-muted shrink-0" />
                    )}
                    <div className="flex-1 min-w-0">
                      <div className="text-xs font-medium truncate">{w.name}</div>
                      <div className="text-[10px] font-mono text-muted-foreground">{w.symbol}</div>
                    </div>
                    <div className="text-right font-mono tabular-nums">
                      <div className="text-xs text-foreground">{w.price ? formatQuotePrice(w.price, w.symbol) : "—"}</div>
                      <div className={`text-[10px] ${clsxColor(w.pct)}`}>{w.pct != null ? formatPercent(w.pct) : "—"}</div>
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* 6. Preserved Quick AI Signal Generator */}
          {overQuota ? (
            <UpgradeBanner
              title="Daily signal limit reached"
              body={`You've used ${signalsUsed}/${signalsPerDay} signals today. Upgrade to keep going.`}
              requiredPlan="Pro"
              testId="signal-quota-banner"
            />
          ) : null}
          <div className="rounded-xl border border-border bg-card p-4" data-testid="quick-signal-card">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-primary" />
                <div className="font-display font-semibold text-sm">Quick AI Signal</div>
              </div>
              <div className="text-[11px] text-muted-foreground" data-testid="dashboard-signal-quota">
                {signalsPerDay === -1 ? "Unlimited" : `${signalsUsed}/${signalsPerDay} today`}
              </div>
            </div>
            <div className="mt-3 grid grid-cols-2 gap-2">
              <div>
                <div className="text-[11px] text-muted-foreground mb-1">Symbol</div>
                <CoinSelector
                  value={quickSymbol}
                  onChange={setQuickSymbol}
                  testId="quick-signal-symbol"
                  className="w-full"
                />
              </div>
              <div>
                <div className="text-[11px] text-muted-foreground mb-1">Model</div>
                <Select value={quickModel} onValueChange={setQuickModel}>
                  <SelectTrigger data-testid="quick-signal-model" className="h-9 text-xs"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="claude">Claude Sonnet 4.5</SelectItem>
                    <SelectItem value="gemini">Gemini 2.5 Pro</SelectItem>
                    <SelectItem value="both">Both</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
            <Button className="w-full mt-3" size="sm" onClick={generateQuickSignal} disabled={signalBusy} data-testid="signal-generate-button">
              {signalBusy ? (
                <>
                  <span className="h-3.5 w-3.5 border-2 border-primary-foreground border-t-transparent rounded-full animate-spin mr-2" />
                  Analyzing markets…
                </>
              ) : (
                <>
                  <Sparkles className="h-3.5 w-3.5 mr-2" /> Generate Signal
                </>
              )}
            </Button>

            {signalBusy ? (
              <div className="mt-3 space-y-2">
                <SignalCardSkeleton />
                {quickModel === "both" ? <SignalCardSkeleton /> : null}
              </div>
            ) : quickResult?.results?.length ? (
              <div className="mt-3 space-y-2">
                {quickResult.results.map((r, i) => (
                  <SignalCard key={i} result={r} symbol={quickResult.symbol} timeframe={quickResult.timeframe} signalId={quickResult.id} />
                ))}
              </div>
            ) : null}
          </div>
        </aside>
      </div>
    </div>
  );
}

function SortableHead({ label, col, sortBy, sortDir, onSort, align = "left", className = "" }) {
  const active = sortBy === col;
  return (
    <TableHead className={`${align === "right" ? "text-right" : ""} ${className}`}>
      <button
        type="button"
        onClick={() => onSort(col)}
        className={`inline-flex items-center gap-1 hover:text-foreground transition-colors ${
          active ? "text-primary font-semibold" : ""
        }`}
      >
        <span>{label}</span>
        <ArrowUpDown className={`h-3 w-3 ${active ? "opacity-100" : "opacity-40"}`} />
        {active ? <span className="sr-only">{sortDir}</span> : null}
      </button>
    </TableHead>
  );
}

const MoversPanel = React.memo(function MoversPanel({ title, data, icon: Icon, testId, positive = false }) {
  const nav = useNavigate();
  return (
    <div className="rounded-xl border border-border bg-card" data-testid={testId}>
      <div className="px-4 py-3 border-b border-border flex items-center gap-2">
        <Icon className={`h-4 w-4 ${positive ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}`} />
        <div className="font-display font-semibold text-sm">{title}</div>
      </div>
      {!data?.length ? (
        <div className="p-3 text-xs text-muted-foreground">No data yet.</div>
      ) : (
        <div className="divide-y divide-border/50">
          {data.map((c) => (
            <button
              key={c.id}
              type="button"
              onClick={() => nav(`/coin/${pairFor(c.symbol)}`)}
              className="w-full flex items-center gap-2.5 px-4 py-2 hover:bg-muted/35 text-left transition-colors"
            >
              {c.image ? (
                <img src={c.image} alt="" className="h-5 w-5 rounded-full shrink-0" />
              ) : (
                <div className="h-5 w-5 rounded-full bg-muted shrink-0" />
              )}
              <div className="flex-1 min-w-0">
                <div className="text-xs font-medium truncate">{c.name}</div>
                <div className="text-[10px] font-mono text-muted-foreground uppercase">{c.symbol}</div>
              </div>
              <div className="text-right font-mono tabular-nums">
                <div className="text-xs text-foreground">{formatUSD(c.current_price)}</div>
                <div className={`text-[10px] ${clsxColor(c.price_change_percentage_24h)}`}>
                  {formatPercent(c.price_change_percentage_24h)}
                </div>
              </div>
            </button>
          ))}
        </div>
      )}
    </div>
  );
});

function pairFor(sym) {
  return `${(sym || "").toUpperCase()}USDT`;
}
