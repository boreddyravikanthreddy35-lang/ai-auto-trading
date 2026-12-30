import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import {
  Activity,
  ArrowRight,
  Globe,
  Layers,
  Search,
  Star,
  Bell,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";

import { api, getErrorMessage } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import {
  formatQuotePrice,
  formatPercent,
  formatCompact,
  clsxColor,
  symbolToPair,
  isNationalSymbol,
} from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import { LiveMarketPanel } from "@/components/LiveMarketPanel";
import { CoinSelector } from "@/components/CoinSelector";
import { MarketDetailAndAI } from "@/components/live/MarketDetailAndAI";
import { LiveAlertDialog } from "@/components/live/LiveAlertDialog";
import { useLiveMarket } from "@/hooks/useLiveMarket";
import { useCoinCatalog } from "@/hooks/useCoinCatalog";

const CATEGORIES = [
  { id: "all", label: "All Markets" },
  { id: "gainers", label: "Top Gainers" },
  { id: "losers", label: "Top Losers" },
  { id: "volume", label: "Highest Volume" },
  { id: "trending", label: "Trending" },
  { id: "favorites", label: "Favorites" },
];

const QUOTES = ["ALL", "USDT", "BTC", "INR"];

export default function LiveMarketPage() {
  const nav = useNavigate();
  const { user } = useAuth();
  const [liveIntervalMs, setLiveIntervalMs] = useState(2500);
  const [selectedSymbol, setSelectedSymbol] = useState("BTCUSDT");
  const [scope, setScope] = useState("all");
  const [category, setCategory] = useState("all");
  const [quoteFilter, setQuoteFilter] = useState("ALL");
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [sortBy, setSortBy] = useState("volume");
  const [sortDir, setSortDir] = useState("desc");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [fetchLimit, setFetchLimit] = useState(150);

  const [coinImages, setCoinImages] = useState({});
  const [trendingBases, setTrendingBases] = useState([]);
  const [favorites, setFavorites] = useState([]);
  const [favListId, setFavListId] = useState(null);
  const [panelMeta, setPanelMeta] = useState({ indicators: null, source: null, timeframe: "1H" });
  const [alertTarget, setAlertTarget] = useState(null);

  const catalog = useCoinCatalog();
  const live = useLiveMarket({
    scope,
    search: debouncedSearch,
    limit: fetchLimit,
    intervalMs: liveIntervalMs,
    useWebSocket: true,
  });

  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
      setPage(1);
    }, 220);
    return () => clearTimeout(t);
  }, [searchInput]);

  useEffect(() => {
    let active = true;
    api.get("/market/overview", { params: { per_page: 100 } })
      .then(({ data }) => {
        if (!active) return;
        const map = {};
        for (const c of data?.coins || []) {
          if (c.symbol && c.image) map[c.symbol.toLowerCase()] = c.image;
        }
        setCoinImages(map);
      })
      .catch(() => {});
    api.get("/market/global-stats")
      .then(({ data }) => {
        if (!active) return;
        const bases = (data?.trending || []).map((t) => String(t.symbol || "").toLowerCase()).filter(Boolean);
        setTrendingBases(bases);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  const loadFavorites = useCallback(async () => {
    if (!user) {
      setFavorites([]);
      setFavListId(null);
      return;
    }
    try {
      const { data } = await api.get("/watch/lists");
      const lists = data?.watchlists || [];
      const favList = lists.find((w) => String(w.name || "").toLowerCase() === "favorites") || lists[0] || null;
      if (favList) {
        setFavListId(favList.id);
        setFavorites(favList.symbols || []);
      } else {
        setFavListId(null);
        setFavorites([]);
      }
    } catch {
      /* silent */
    }
  }, [user]);

  useEffect(() => {
    loadFavorites();
  }, [loadFavorites]);

  const toggleFavorite = useCallback(async (sym) => {
    if (!user) {
      toast.info("Sign in to save favorites to your watchlist");
      return;
    }
    const clean = String(sym || "").toUpperCase();
    const exists = favorites.includes(clean);
    const next = exists ? favorites.filter((s) => s !== clean) : [...favorites, clean];
    setFavorites(next);
    try {
      if (favListId) {
        await api.patch(`/watch/lists/${favListId}`, { symbols: next });
      } else {
        const { data } = await api.post("/watch/lists", { name: "Favorites", symbols: next });
        setFavListId(data?.id || null);
      }
      toast.success(exists ? `Removed ${symbolToPair(clean)}` : `Added ${symbolToPair(clean)} to Favorites`);
    } catch (e) {
      setFavorites(favorites);
      toast.error(getErrorMessage(e, "Failed to update watchlist"));
    }
  }, [user, favorites, favListId]);

  const handleScopeChange = (nextScope) => {
    setScope(nextScope);
    setPage(1);
    if (nextScope === "national" && !isNationalSymbol(selectedSymbol)) {
      setSelectedSymbol("BTCINR");
      setQuoteFilter("INR");
    } else if (nextScope === "international" && isNationalSymbol(selectedSymbol)) {
      setSelectedSymbol("BTCUSDT");
      setQuoteFilter("USDT");
    } else if (nextScope === "all") {
      setQuoteFilter("ALL");
    }
  };

  const toggleSort = (col) => {
    if (sortBy === col) {
      setSortDir((d) => (d === "desc" ? "asc" : "desc"));
    } else {
      setSortBy(col);
      setSortDir("desc");
    }
    setPage(1);
  };

  const totalAll = live.metaCounts?.totalCount || catalog.totalCount || live.tickers.length;
  const totalIntl = live.metaCounts?.internationalCount || catalog.internationalCount || 0;
  const totalNatl = live.metaCounts?.nationalCount || catalog.nationalCount || 0;
  const usdtInrRate = live.metaCounts?.usdtInrRate || 0;

  const processedRows = useMemo(() => {
    let rows = [...(live.tickers || [])];

    if (quoteFilter !== "ALL") {
      rows = rows.filter((t) => String(t.quote || (isNationalSymbol(t.symbol) ? "INR" : "USDT")).toUpperCase() === quoteFilter);
    }
    if (category === "favorites") {
      const favSet = new Set(favorites);
      rows = rows.filter((t) => favSet.has(t.symbol));
    } else if (category === "trending" && trendingBases.length) {
      const tSet = new Set(trendingBases);
      rows = rows.filter((t) => tSet.has(String(t.base || "").toLowerCase()));
    } else if (category === "gainers") {
      rows.sort((a, b) => Number(b.price_change_percent || 0) - Number(a.price_change_percent || 0));
    } else if (category === "losers") {
      rows.sort((a, b) => Number(a.price_change_percent || 0) - Number(b.price_change_percent || 0));
    } else if (category === "volume") {
      rows.sort((a, b) => Number(b.volume_24h || 0) - Number(a.volume_24h || 0));
    }

    if (category !== "gainers" && category !== "losers" && category !== "volume") {
      const dir = sortDir === "asc" ? 1 : -1;
      rows.sort((a, b) => {
        if (sortBy === "name") return dir * String(a.name || "").localeCompare(String(b.name || ""));
        if (sortBy === "price") return dir * (Number(a.price || 0) - Number(b.price || 0));
        if (sortBy === "change") return dir * (Number(a.price_change_percent || 0) - Number(b.price_change_percent || 0));
        return dir * (Number(a.volume_24h || 0) - Number(b.volume_24h || 0));
      });
    }
    return rows;
  }, [live.tickers, quoteFilter, category, favorites, trendingBases, sortBy, sortDir]);

  const totalPages = Math.max(1, Math.ceil(processedRows.length / pageSize));
  const safePage = Math.min(page, totalPages);
  const pageRows = useMemo(() => {
    const start = (safePage - 1) * pageSize;
    return processedRows.slice(start, start + pageSize);
  }, [processedRows, safePage, pageSize]);

  const maxAbsPct = useMemo(() => {
    const vals = pageRows.map((t) => Math.abs(Number(t.price_change_percent || 0)));
    return Math.max(1, ...vals);
  }, [pageRows]);

  const activeTicker = live.bySymbol?.[selectedSymbol] || null;
  const favSet = useMemo(() => new Set(favorites), [favorites]);

  const handlePanelIndicators = useCallback((meta) => {
    setPanelMeta(meta);
  }, []);

  return (
    <div className="px-4 md:px-6 lg:px-8 py-6 pb-24 max-w-[1680px] mx-auto">
      <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-display font-semibold text-2xl md:text-3xl tracking-tight">
            Live Market &amp; Bar Analysis
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            Real-time SignalForge Pulse &amp; Pro candlestick terminal across {totalAll || "hundreds of"} supported exchange pairs.
          </p>
        </div>
        {usdtInrRate > 0 ? (
          <Badge variant="outline" className="font-mono text-xs px-2.5 py-1">
            Ref FX: 1 USDT ≈ ₹{usdtInrRate.toFixed(2)} (converted)
          </Badge>
        ) : null}
      </div>

      {/* Market Scope + Category + Quote Filters + Search */}
      <div className="mb-4 rounded-xl border border-border bg-card p-3 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => handleScopeChange("all")}
              data-testid="scope-all"
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                scope === "all" ? "bg-primary text-primary-foreground" : "bg-background/60 text-muted-foreground hover:text-foreground border border-border"
              }`}
            >
              <Layers className="h-3.5 w-3.5" />
              All Pairs {totalAll ? `(${totalAll})` : ""}
            </button>
            <button
              type="button"
              onClick={() => handleScopeChange("international")}
              data-testid="scope-international"
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                scope === "international" ? "bg-primary text-primary-foreground" : "bg-background/60 text-muted-foreground hover:text-foreground border border-border"
              }`}
            >
              <Globe className="h-3.5 w-3.5" />
              International USDT {totalIntl ? `(${totalIntl})` : ""}
            </button>
            <button
              type="button"
              onClick={() => handleScopeChange("national")}
              data-testid="scope-national"
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                scope === "national" ? "bg-primary text-primary-foreground" : "bg-background/60 text-muted-foreground hover:text-foreground border border-border"
              }`}
            >
              <span className="font-mono text-[10px]">IN</span>
              Direct India INR {totalNatl ? `(${totalNatl})` : ""}
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2 flex-1 sm:flex-initial justify-end">
            <div className="relative w-full sm:w-56">
              <Search className="h-3.5 w-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={searchInput}
                onChange={(e) => {
                  setSearchInput(e.target.value);
                  setFetchLimit(300);
                }}
                placeholder="Filter ticker or coin…"
                className="h-8 pl-8 text-xs"
                data-testid="live-market-search"
              />
            </div>
            <CoinSelector
              value={selectedSymbol}
              onChange={(sym) => setSelectedSymbol(sym)}
              testId="live-market-coin-selector"
              className="w-full sm:w-64"
            />
          </div>
        </div>

        {/* Category + Quote Currency Pills */}
        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-border/60 text-xs">
          <div className="flex flex-wrap items-center gap-1.5">
            {CATEGORIES.map((c) => (
              <button
                key={c.id}
                type="button"
                onClick={() => { setCategory(c.id); setPage(1); }}
                data-testid={`cat-filter-${c.id}`}
                className={`px-2.5 py-1 rounded-md border transition-colors ${
                  category === c.id
                    ? "bg-primary/15 border-primary/40 text-primary font-medium"
                    : "border-border bg-background/40 text-muted-foreground hover:text-foreground"
                }`}
              >
                {c.id === "favorites" ? `★ ${c.label} (${favorites.length})` : c.label}
              </button>
            ))}
          </div>
          <div className="flex items-center gap-1 rounded-lg border border-border bg-background/50 p-0.5 font-mono text-[11px]">
            {QUOTES.map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => { setQuoteFilter(q); setPage(1); }}
                data-testid={`quote-filter-${q}`}
                className={`px-2 py-0.5 rounded transition-colors ${
                  quoteFilter === q ? "bg-muted text-foreground font-semibold" : "text-muted-foreground"
                }`}
              >
                {q}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Full-Catalog All-Coins Market Analysis Strip */}
      {live.breadth?.total > 0 ? (
        <div className="mb-4 grid grid-cols-2 lg:grid-cols-4 gap-3 text-xs" data-testid="all-coins-summary">
          <div className="rounded-xl border border-border bg-card px-4 py-3">
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground">All Coins Analyzed</div>
            <div className="font-mono text-lg font-bold text-foreground mt-0.5 tabular-nums">
              {live.breadth.total.toLocaleString()} Pairs
            </div>
            <div className="text-[11px] text-muted-foreground mt-0.5">
              {totalIntl} Global · {totalNatl} Direct INR
            </div>
          </div>
          <div className="rounded-xl border border-border bg-card px-4 py-3">
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground">Full Market Breadth</div>
            <div className="font-mono text-lg font-bold mt-0.5 tabular-nums flex items-center gap-1.5">
              <span className="text-[hsl(var(--up))]">{live.breadth.up} Up</span>
              <span className="text-muted-foreground text-xs">/</span>
              <span className="text-[hsl(var(--down))]">{live.breadth.down} Down</span>
            </div>
            <div className="text-[11px] text-muted-foreground mt-0.5">
              {Number(live.breadth.up_pct || 0).toFixed(1)}% advancing across catalog
            </div>
          </div>
          <button
            type="button"
            onClick={() => {
              if (live.breadth?.top_gainer?.symbol) setSelectedSymbol(live.breadth.top_gainer.symbol);
            }}
            className="text-left rounded-xl border border-border bg-card hover:border-[hsl(var(--up))]/40 transition-colors px-4 py-3"
          >
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground">Top Gainer (All Coins)</div>
            <div className="font-mono text-base font-bold text-[hsl(var(--up))] mt-0.5 truncate tabular-nums">
              {live.breadth?.top_gainer ? `${symbolToPair(live.breadth.top_gainer.symbol)} ${formatPercent(live.breadth.top_gainer.pct)}` : "—"}
            </div>
            <div className="text-[11px] text-muted-foreground mt-0.5 truncate">
              {live.breadth?.top_gainer?.name || "Click to inspect"}
            </div>
          </button>
          <button
            type="button"
            onClick={() => {
              if (live.breadth?.top_loser?.symbol) setSelectedSymbol(live.breadth.top_loser.symbol);
            }}
            className="text-left rounded-xl border border-border bg-card hover:border-[hsl(var(--down))]/40 transition-colors px-4 py-3"
          >
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground">Top Loser (All Coins)</div>
            <div className="font-mono text-base font-bold text-[hsl(var(--down))] mt-0.5 truncate tabular-nums">
              {live.breadth?.top_loser ? `${symbolToPair(live.breadth.top_loser.symbol)} ${formatPercent(live.breadth.top_loser.pct)}` : "—"}
            </div>
            <div className="text-[11px] text-muted-foreground mt-0.5 truncate">
              {live.breadth?.top_loser?.name || "Click to inspect"}
            </div>
          </button>
        </div>
      ) : null}

      {/* Main Live Chart + Bar Graph Panel */}
      <LiveMarketPanel
        live={live}
        selectedSymbol={selectedSymbol}
        onSelectSymbol={setSelectedSymbol}
        coinImages={coinImages}
        intervalMs={liveIntervalMs}
        onIntervalChange={setLiveIntervalMs}
        chartHeight={400}
        isFavorite={favSet.has(selectedSymbol)}
        onToggleFavorite={toggleFavorite}
        onOpenAlert={(sym, price) => setAlertTarget({ symbol: sym, price })}
        onIndicatorsChange={handlePanelIndicators}
      />

      {/* Synchronized AI Market Intelligence + Collapsed Order Book & Recent Trades */}
      <MarketDetailAndAI
        symbol={selectedSymbol}
        ticker={activeTicker}
        indicators={panelMeta.indicators}
        klineSource={panelMeta.source}
        timeframe={panelMeta.timeframe}
        isAuthenticated={Boolean(user)}
      />

      {/* Live Price-Change Bar Board (Paginated & Sortable) */}
      <div className="rounded-xl border border-border bg-card" data-testid="live-market-board">
        <div className="px-4 py-3 border-b border-border flex flex-wrap items-center justify-between gap-2">
          <div className="font-display font-semibold flex flex-wrap items-center gap-2">
            <span>Live Ticker &amp; Price Change Bar Board</span>
            <span className="text-xs font-normal text-muted-foreground font-mono">
              ({processedRows.length} loaded · {totalAll} supported)
            </span>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <span className="text-muted-foreground hidden sm:inline">Rows:</span>
            {[25, 50, 100].map((sz) => (
              <button
                key={sz}
                type="button"
                onClick={() => { setPageSize(sz); setPage(1); }}
                className={`px-2 py-0.5 rounded font-mono border ${
                  pageSize === sz ? "border-primary/40 bg-primary/10 text-primary" : "border-border text-muted-foreground"
                }`}
              >
                {sz}
              </button>
            ))}
          </div>
        </div>

        <div className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-10"></TableHead>
                <TableHead>
                  <button type="button" onClick={() => toggleSort("name")} className="inline-flex items-center gap-1 hover:text-foreground">
                    Cryptocurrency <ArrowUpDown className="h-3 w-3" />
                  </button>
                </TableHead>
                <TableHead className="text-right">
                  <button type="button" onClick={() => toggleSort("price")} className="inline-flex items-center gap-1 hover:text-foreground">
                    Price <ArrowUpDown className="h-3 w-3" />
                  </button>
                </TableHead>
                <TableHead className="text-right">
                  <button type="button" onClick={() => toggleSort("change")} className="inline-flex items-center gap-1 hover:text-foreground">
                    24h Change <ArrowUpDown className="h-3 w-3" />
                  </button>
                </TableHead>
                <TableHead className="hidden md:table-cell w-44">Momentum</TableHead>
                <TableHead className="text-right hidden sm:table-cell">Bid / Ask</TableHead>
                <TableHead className="text-right hidden lg:table-cell">24h High / Low</TableHead>
                <TableHead className="text-right hidden lg:table-cell">
                  <button type="button" onClick={() => toggleSort("volume")} className="inline-flex items-center gap-1 hover:text-foreground">
                    24h Volume <ArrowUpDown className="h-3 w-3" />
                  </button>
                </TableHead>
                <TableHead className="hidden xl:table-cell text-center">Status</TableHead>
                <TableHead className="w-32 text-right">Action</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {!pageRows.length ? (
                <TableRow>
                  <TableCell colSpan={10} className="text-center py-10 text-sm text-muted-foreground">
                    {category === "favorites"
                      ? "No favorite coins yet. Click the ★ icon next to any pair to add it."
                      : live.error
                        ? "Live exchange feed temporarily unavailable. We never display fabricated prices."
                        : "No trading pairs matched your active filters."}
                  </TableCell>
                </TableRow>
              ) : (
                pageRows.map((t) => {
                  const pct = Number(t.price_change_percent || 0);
                  const chg = Number(t.price_change || 0);
                  const barWidth = Math.min(100, (Math.abs(pct) / maxAbsPct) * 100);
                  const flashCls = t.tickDir === "up" ? "flash-up" : t.tickDir === "down" ? "flash-down" : "";
                  const img = coinImages[t.base] || t.image;
                  const selected = t.symbol === selectedSymbol;
                  const isInr = isNationalSymbol(t.symbol);
                  const fav = favSet.has(t.symbol);

                  return (
                    <TableRow
                      key={t.symbol}
                      style={{ contentVisibility: "auto", containIntrinsicSize: "52px" }}
                      className={`cursor-pointer hover:bg-muted/30 ${selected ? "bg-primary/5" : ""}`}
                      onClick={() => {
                        setSelectedSymbol(t.symbol);
                        window.scrollTo({ top: 0, behavior: "smooth" });
                      }}
                    >
                      <TableCell onClick={(e) => { e.stopPropagation(); toggleFavorite(t.symbol); }}>
                        <Star className={`h-4 w-4 ${fav ? "fill-amber-400 text-amber-400" : "text-muted-foreground/50 hover:text-foreground"}`} />
                      </TableCell>
                      <TableCell>
                        <div className="flex items-center gap-2">
                          {img ? (
                            <img src={img} alt="" className="h-6 w-6 rounded-full" loading="lazy" />
                          ) : (
                            <div className="h-6 w-6 rounded-full bg-muted flex items-center justify-center text-[10px] font-mono uppercase">
                              {(t.base || "?").slice(0, 3)}
                            </div>
                          )}
                          <div>
                            <div className="font-medium flex items-center gap-1.5">
                              <span>{t.name}</span>
                              <Badge variant="outline" className="text-[9px] px-1 py-0 uppercase">
                                {isInr ? "Direct INR" : "Spot"}
                              </Badge>
                            </div>
                            <div className="text-xs text-muted-foreground font-mono">
                              {symbolToPair(t.symbol)}
                            </div>
                          </div>
                        </div>
                      </TableCell>
                      <TableCell className="text-right font-mono tabular-nums">
                        <span key={`${t.symbol}-${t.tickSeq}`} className={`inline-block rounded px-1 -mr-1 ${flashCls}`}>
                          {formatQuotePrice(t.price, t.symbol)}
                        </span>
                      </TableCell>
                      <TableCell className={`text-right font-mono tabular-nums ${clsxColor(pct)}`}>
                        <div>{formatPercent(pct)}</div>
                        <div className="text-[11px] opacity-80">
                          {chg >= 0 ? "+" : ""}
                          {formatQuotePrice(chg, t.symbol)}
                        </div>
                      </TableCell>
                      <TableCell className="hidden md:table-cell">
                        <div className="flex items-center gap-2">
                          <div className="h-2 flex-1 rounded-full bg-muted/60 overflow-hidden">
                            <div
                              className={`h-full rounded-full transition-all duration-300 ${
                                pct >= 0 ? "bg-[hsl(var(--up))]" : "bg-[hsl(var(--down))]"
                              }`}
                              style={{ width: `${barWidth}%` }}
                            />
                          </div>
                          <span className="text-[10px] font-mono text-muted-foreground w-11 text-right">
                            {pct >= 0 ? "+" : ""}{pct.toFixed(1)}%
                          </span>
                        </div>
                      </TableCell>
                      <TableCell className="text-right hidden sm:table-cell font-mono tabular-nums text-xs">
                        <div className="text-[hsl(var(--up))]">{formatQuotePrice(t.bid, t.symbol)}</div>
                        <div className="text-[hsl(var(--down))]">{formatQuotePrice(t.ask, t.symbol)}</div>
                      </TableCell>
                      <TableCell className="text-right hidden lg:table-cell font-mono tabular-nums text-xs text-muted-foreground">
                        {formatQuotePrice(t.low_24h, t.symbol)} – {formatQuotePrice(t.high_24h, t.symbol)}
                      </TableCell>
                      <TableCell className="text-right hidden lg:table-cell font-mono tabular-nums text-muted-foreground">
                        {formatCompact(t.volume_24h)}
                      </TableCell>
                      <TableCell className="hidden xl:table-cell text-center">
                        <Badge
                          variant="outline"
                          className={`text-[10px] font-mono ${
                            live.connectionState === "connected" && !live.isStale
                              ? "border-[hsl(var(--up))]/35 text-[hsl(var(--up))]"
                              : "border-[hsl(var(--warning))]/35 text-[hsl(var(--warning))]"
                          }`}
                        >
                          {live.connectionState === "connected" && !live.isStale ? "Live" : "Delayed"}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-right">
                        <div className="flex items-center justify-end gap-1">
                          <Button
                            variant="ghost"
                            size="icon"
                            className="h-7 w-7"
                            title="Create alert"
                            onClick={(e) => {
                              e.stopPropagation();
                              setAlertTarget({ symbol: t.symbol, price: t.price });
                            }}
                          >
                            <Bell className="h-3.5 w-3.5" />
                          </Button>
                          <Button
                            variant={selected ? "secondary" : "ghost"}
                            size="icon"
                            className="h-7 w-7"
                            title="Load chart"
                            onClick={(e) => {
                              e.stopPropagation();
                              setSelectedSymbol(t.symbol);
                              window.scrollTo({ top: 0, behavior: "smooth" });
                            }}
                          >
                            <Activity className="h-3.5 w-3.5" />
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            className="h-7 px-2"
                            onClick={(e) => {
                              e.stopPropagation();
                              nav(`/coin/${t.symbol}`);
                            }}
                          >
                            Full <ArrowRight className="h-3 w-3 ml-1" />
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  );
                })
              )}
            </TableBody>
          </Table>
        </div>

        {/* Pagination + Load Larger Universe */}
        <div className="px-4 py-3 border-t border-border flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="text-muted-foreground font-mono">
            Page {safePage} of {totalPages} · Showing {pageRows.length} of {processedRows.length}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {live.tickers.length < totalAll && fetchLimit < 1200 ? (
              <Button
                variant="outline"
                size="sm"
                onClick={() => setFetchLimit(1200)}
                data-testid="load-more-coins-btn"
              >
                Analyze All Pairs ({live.tickers.length} / {totalAll})
              </Button>
            ) : null}
            <Button variant="outline" size="sm" disabled={safePage <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>
              <ChevronLeft className="h-3.5 w-3.5 mr-1" /> Prev
            </Button>
            <Button variant="outline" size="sm" disabled={safePage >= totalPages} onClick={() => setPage((p) => Math.min(totalPages, p + 1))}>
              Next <ChevronRight className="h-3.5 w-3.5 ml-1" />
            </Button>
          </div>
        </div>
      </div>

      <LiveAlertDialog
        open={Boolean(alertTarget)}
        onClose={() => setAlertTarget(null)}
        symbol={alertTarget?.symbol || selectedSymbol}
        currentPrice={alertTarget?.price}
      />
    </div>
  );
}
