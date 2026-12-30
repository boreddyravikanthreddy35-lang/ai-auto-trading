import React, { useEffect, useMemo, useRef, useState } from "react";
import { NavLink, useLocation, Link, useNavigate } from "react-router-dom";
import {
  LayoutDashboard, Activity, Sparkles, FlaskConical, Wallet, ClipboardList, Bell, Settings as SettingsIcon,
  TrendingUp, LogOut, ChevronRight, Bot as BotIcon, CreditCard, Crown, Zap, Brain, Home,
  PanelLeftClose, PanelLeftOpen, X, Search, ShieldCheck, UserCheck, CandlestickChart
} from "lucide-react";
import { motion } from "framer-motion";
import { api } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { useSubscription } from "@/context/SubscriptionContext";
import { useCoinCatalog } from "@/hooks/useCoinCatalog";
import { formatQuotePrice } from "@/lib/format";
import { BackButton } from "@/components/BackButton";
import { NotificationCenter } from "@/components/NotificationCenter";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel,
  DropdownMenuSeparator, DropdownMenuTrigger
} from "@/components/ui/dropdown-menu";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";

const NAV_ITEMS = [
  { to: "/dashboard", label: "Dashboard", icon: LayoutDashboard, testId: "nav-dashboard-link" },
  { to: "/live-market", label: "Live Market", icon: Activity, testId: "nav-live-market-link" },
  { to: "/spot-trading", label: "Spot Trading", icon: CandlestickChart, testId: "nav-spot-trading-link" },
  { to: "/signals", label: "AI Signals", icon: Sparkles, testId: "nav-signals-link" },
  { to: "/trade-intelligence", label: "Trade AI Intelligence", icon: Brain, testId: "nav-trade-intelligence-link" },
  { to: "/auto-ai-trader", label: "AI Auto Trader", icon: BotIcon, testId: "nav-auto-ai-trader-link" },
  { to: "/wallet", label: "Wallet", icon: Wallet, testId: "nav-wallet-link" },
  { to: "/trading-account", label: "Trading Account", icon: UserCheck, testId: "nav-trading-account-link" },
  { to: "/bots", label: "AI Bots", icon: BotIcon, testId: "nav-bots-link" },
  { to: "/backtest", label: "Backtesting", icon: FlaskConical, testId: "nav-backtest-link" },
  { to: "/trading-activity", label: "Trading Activity", icon: ClipboardList, testId: "nav-trading-activity-link" },
  { to: "/alerts", label: "Alerts", icon: Bell, testId: "nav-alerts-link" },
  { to: "/pricing", label: "Pricing", icon: CreditCard, testId: "nav-pricing-link" },
  { to: "/settings", label: "Settings", icon: SettingsIcon, testId: "nav-settings-link" },
];

const ADMIN_NAV_ITEM = { to: "/admin", label: "Admin Console", icon: ShieldCheck, testId: "nav-admin-link" };

const planBadgeCfg = {
  free:  { icon: Zap, cls: "text-muted-foreground border-border bg-muted/40" },
  pro:   { icon: Crown, cls: "text-primary border-primary/40 bg-primary/10" },
  elite: { icon: Crown, cls: "text-[hsl(var(--warning))] border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/8" },
};

const LS_SIDEBAR_KEY = "signalforge_sidebar_open";

export function AppShell({ children }) {
  const { user, signOut } = useAuth();
  const { subscription } = useSubscription();
  const location = useLocation();
  const planId = subscription?.plan_id || "free";
  const planCfg = planBadgeCfg[planId] || planBadgeCfg.free;
  const PlanIcon = planCfg.icon;
  const navItems = user?.is_admin ? [...NAV_ITEMS, ADMIN_NAV_ITEM] : NAV_ITEMS;

  const [sidebarOpen, setSidebarOpen] = useState(() => {
    try {
      const saved = localStorage.getItem(LS_SIDEBAR_KEY);
      return saved === null ? true : saved !== "false";
    } catch {
      return true;
    }
  });
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [platformStatus, setPlatformStatus] = useState(null);

  useEffect(() => {
    let alive = true;
    api.get("/platform/status", { timeout: 10000 })
      .then(({ data }) => { if (alive) setPlatformStatus(data); })
      .catch(() => {});
    return () => { alive = false; };
  }, []);

  const toggleDesktopSidebar = () => {
    setSidebarOpen((prev) => {
      const next = !prev;
      try { localStorage.setItem(LS_SIDEBAR_KEY, String(next)); } catch {}
      return next;
    });
  };

  useEffect(() => {
    setMobileMenuOpen(false);
  }, [location.pathname]);

  const renderSidebarContent = (onCloseClick, closeTestId) => (
    <>
      <div className="px-4 py-4 border-b border-border flex items-center justify-between gap-2">
        <NavLink to="/dashboard" className="flex items-center gap-2 min-w-0" data-testid="brand-link">
          <div className="h-9 w-9 shrink-0 rounded-lg bg-primary/10 border border-primary/20 flex items-center justify-center">
            <TrendingUp className="h-5 w-5 text-primary" strokeWidth={2.2} />
          </div>
          <div className="leading-tight truncate">
            <div className="font-display text-lg font-semibold tracking-tight">SignalForge</div>
            <div className="text-[11px] text-muted-foreground uppercase tracking-wider">AI Crypto Desk</div>
          </div>
        </NavLink>
        <Button
          variant="ghost"
          size="icon"
          onClick={onCloseClick}
          title="Close navigation sidebar"
          aria-label="Close navigation sidebar"
          data-testid={closeTestId}
          className="h-8 w-8 text-muted-foreground hover:text-foreground shrink-0"
        >
          {closeTestId === "mobile-sidebar-close-btn" ? (
            <X className="h-4 w-4" />
          ) : (
            <PanelLeftClose className="h-4 w-4" />
          )}
        </Button>
      </div>

      <nav className="flex-1 px-3 py-4 space-y-1 overflow-y-auto">
        {navItems.map((item) => {
          const active = location.pathname.startsWith(item.to);
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              data-testid={item.testId}
              className={`group relative flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm transition-colors ${
                active ? "bg-muted/60 text-foreground" : "text-muted-foreground hover:text-foreground hover:bg-muted/40"
              }`}
            >
              {active && (
                <motion.span layoutId="nav-indicator" className="absolute left-0 top-2 bottom-2 w-[3px] rounded-full bg-primary" />
              )}
              <Icon className="h-[18px] w-[18px] shrink-0" strokeWidth={1.8} />
              <span className="flex-1 truncate">{item.label}</span>
              {active && <ChevronRight className="h-4 w-4 text-muted-foreground/60 shrink-0" />}
            </NavLink>
          );
        })}
      </nav>

      <div className="px-3 py-3 border-t border-border">
        <div className="rounded-lg bg-muted/30 border border-border/50 p-3 text-xs text-muted-foreground">
          <div className="font-semibold text-foreground mb-1 font-display">AI Crypto Trading Engine</div>
          <div>Isolated capital vault, Trade AI Intelligence signals, and automated SL/TP protection.</div>
        </div>
      </div>
    </>
  );

  return (
    <div className="min-h-screen bg-background text-foreground flex w-full">
      {/* Desktop collapsible left rail */}
      <aside
        className={`hidden md:flex flex-col border-border bg-card/40 backdrop-blur-sm sticky top-0 h-screen shrink-0 overflow-hidden z-30 transition-all duration-200 ease-in-out ${
          sidebarOpen ? "md:w-64 lg:w-72 border-r opacity-100" : "w-0 border-r-0 opacity-0 pointer-events-none"
        }`}
        aria-hidden={!sidebarOpen}
        data-testid="app-sidebar"
      >
        <div className="w-64 lg:w-72 flex flex-col h-full overflow-y-auto">
          {renderSidebarContent(toggleDesktopSidebar, "sidebar-close-btn")}
        </div>
      </aside>

      {/* Mobile slide-over drawer */}
      {mobileMenuOpen ? (
        <div className="md:hidden fixed inset-0 z-50 flex" data-testid="mobile-sidebar-overlay">
          <div
            className="fixed inset-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setMobileMenuOpen(false)}
          />
          <aside
            className="relative w-72 max-w-[82vw] h-full bg-background border-r border-border flex flex-col z-10 shadow-2xl"
            data-testid="mobile-sidebar-drawer"
          >
            {renderSidebarContent(() => setMobileMenuOpen(false), "mobile-sidebar-close-btn")}
          </aside>
        </div>
      ) : null}

      {/* Main column */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top bar */}
        <header className="sticky top-0 z-40 h-14 border-b border-border bg-background/85 backdrop-blur-md flex items-center gap-1.5 sm:gap-2 px-2.5 sm:px-4 md:px-6 overflow-visible" data-testid="app-topbar">
          <div className="flex items-center gap-1 sm:gap-1.5 shrink-0">
            {/* Desktop open/close toggle */}
            <Button
              variant="ghost"
              size="sm"
              onClick={toggleDesktopSidebar}
              title={sidebarOpen ? "Close sidebar" : "Open sidebar"}
              aria-label={sidebarOpen ? "Close sidebar" : "Open sidebar"}
              data-testid="sidebar-toggle-btn"
              className="hidden md:inline-flex gap-1.5 text-muted-foreground hover:text-foreground px-2"
            >
              {sidebarOpen ? <PanelLeftClose className="h-4 w-4" /> : <PanelLeftOpen className="h-4 w-4 text-primary" />}
              <span className="hidden 2xl:inline text-xs font-medium">{sidebarOpen ? "Hide Menu" : "Menu"}</span>
            </Button>
            {/* Mobile open/close drawer toggle */}
            <Button
              variant="ghost"
              size="icon"
              onClick={() => setMobileMenuOpen((v) => !v)}
              title="Open navigation menu"
              aria-label="Open navigation menu"
              data-testid="mobile-sidebar-open-btn"
              className="md:hidden h-8 w-8 text-muted-foreground hover:text-foreground shrink-0"
            >
              <PanelLeftOpen className="h-4 w-4" />
            </Button>
            <div className="hidden sm:block">
              <BackButton fallbackTo="/dashboard" testId="topbar-back-btn" />
            </div>
            <Link to="/" className="hidden sm:block">
              <Button variant="ghost" size="icon" className="h-8 w-8 text-muted-foreground hover:text-foreground" title="Home" data-testid="topbar-home-btn">
                <Home className="h-4 w-4" />
              </Button>
            </Link>
          </div>
          <div className="md:hidden flex items-center gap-1.5 min-w-0 shrink">
            <div className="h-7 w-7 shrink-0 rounded-lg bg-primary/10 border border-primary/20 flex items-center justify-center">
              <TrendingUp className="h-4 w-4 text-primary" />
            </div>
            <span className="font-display font-semibold text-sm truncate">SignalForge</span>
          </div>

          {/* Compact Desktop Quick Nav Links */}
          <nav className="hidden xl:flex items-center gap-0.5 ml-1 shrink-0" aria-label="Primary quick navigation">
            {[
              { to: "/dashboard", label: "Markets" },
              { to: "/spot-trading", label: "Spot" },
              { to: "/auto-ai-trader", label: "AI Trader" },
              { to: "/wallet", label: "Portfolio" },
              { to: "/trading-activity", label: "Activity" },
              { to: "/signals", label: "Signals" },
            ].map((item) => {
              const active = location.pathname.startsWith(item.to);
              return (
                <Link
                  key={item.to}
                  to={item.to}
                  className={`px-2 py-1.5 rounded-md text-xs font-medium transition-colors whitespace-nowrap ${
                    active
                      ? "bg-primary/12 text-primary"
                      : "text-muted-foreground hover:text-foreground hover:bg-muted/40"
                  }`}
                >
                  {item.label}
                </Link>
              );
            })}
          </nav>

          <div className="flex-1 min-w-0" />

          {/* Header Global Coin Search */}
          <div className="hidden md:block w-36 lg:w-44 2xl:w-56 shrink-0 mr-1">
            <HeaderCoinSearch />
          </div>

          <div className="flex items-center gap-1 sm:gap-2 shrink-0">
            <div className="hidden 2xl:flex items-center gap-2 text-xs text-muted-foreground mr-1">
              <span className="h-2 w-2 rounded-full bg-[hsl(var(--success))] animate-pulse" />
              Live
            </div>
            <Link to="/pricing" data-testid="plan-badge" className="hidden sm:inline-flex">
              <Badge variant="outline" className={`gap-1 font-medium hover:opacity-90 ${planCfg.cls}`}>
                {PlanIcon ? <PlanIcon className="h-3 w-3" /> : null}
                {(subscription?.plan?.name) || "Free"}
              </Badge>
            </Link>
            <NotificationCenter />
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="ghost" className="h-9 px-1.5 sm:px-2 gap-2" data-testid="user-menu-trigger">
                  <Avatar className="h-7 w-7">
                    {user?.picture ? <AvatarImage src={user.picture} alt={user.name} /> : null}
                    <AvatarFallback className="bg-primary/10 text-primary text-xs font-semibold">
                      {(user?.name || user?.email || "U").slice(0, 1).toUpperCase()}
                    </AvatarFallback>
                  </Avatar>
                  <span className="hidden 2xl:inline text-sm max-w-[120px] truncate">{user?.name || user?.email}</span>
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-56">
                <DropdownMenuLabel className="font-normal">
                  <div className="flex flex-col">
                    <span className="text-sm font-medium">{user?.name || "Trader"}</span>
                    <span className="text-xs text-muted-foreground">{user?.email}</span>
                  </div>
                </DropdownMenuLabel>
                <DropdownMenuSeparator />
                <DropdownMenuItem onClick={() => (window.location.href = "/pricing")} data-testid="user-menu-pricing">
                  <CreditCard className="h-4 w-4 mr-2" /> Pricing & plans
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => (window.location.href = "/settings")} data-testid="user-menu-settings">
                  <SettingsIcon className="h-4 w-4 mr-2" /> Settings
                </DropdownMenuItem>
                {user?.is_admin ? (
                  <DropdownMenuItem onClick={() => (window.location.href = "/admin")} data-testid="user-menu-admin" className="text-primary">
                    <ShieldCheck className="h-4 w-4 mr-2" /> Admin Console
                  </DropdownMenuItem>
                ) : null}
                <DropdownMenuItem onClick={signOut} data-testid="user-menu-logout" className="text-[hsl(var(--danger))]">
                  <LogOut className="h-4 w-4 mr-2" /> Log out
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </header>

        {/* Mobile nav bar */}
        <div className="md:hidden border-b border-border overflow-x-auto" data-testid="mobile-nav">
          <div className="flex gap-1 px-3 py-2 min-w-max">
            {navItems.map((item) => {
              const active = location.pathname.startsWith(item.to);
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs whitespace-nowrap ${
                    active ? "bg-muted text-foreground" : "text-muted-foreground"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {item.label}
                </NavLink>
              );
            })}
          </div>
        </div>

        {(platformStatus?.maintenance_mode || (platformStatus?.banner_enabled && platformStatus?.banner_message)) ? (
          <div
            className={`px-4 py-2 text-xs border-b flex items-center justify-center gap-2 text-center ${
              platformStatus?.maintenance_mode || platformStatus?.banner_severity === "critical"
                ? "bg-[hsl(var(--danger))]/15 border-[hsl(var(--danger))]/40 text-[hsl(var(--danger))]"
                : platformStatus?.banner_severity === "warning"
                ? "bg-[hsl(var(--warning))]/15 border-[hsl(var(--warning))]/40 text-[hsl(var(--warning))]"
                : "bg-primary/12 border-primary/35 text-primary"
            }`}
            data-testid="platform-banner"
          >
            <span className="font-semibold">
              {platformStatus?.maintenance_mode ? "Maintenance Mode:" : "Notice:"}
            </span>
            <span className="text-foreground/90">
              {platformStatus?.banner_message || (platformStatus?.maintenance_mode ? "Platform maintenance is currently active. Some actions may be temporarily paused." : "")}
            </span>
          </div>
        ) : null}

        <main className="flex-1 min-w-0 pb-20">{children}</main>
      </div>
    </div>
  );
}


function HeaderCoinSearch() {
  const nav = useNavigate();
  const catalog = useCoinCatalog();
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const boxRef = useRef(null);

  useEffect(() => {
    const onDoc = (e) => {
      if (boxRef.current && !boxRef.current.contains(e.target)) setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, []);

  const matches = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = catalog.coins || [];
    if (!q) return list.slice(0, 6);
    return list
      .filter(
        (c) =>
          (c.symbol || "").toLowerCase().includes(q) ||
          (c.name || "").toLowerCase().includes(q) ||
          (c.base || "").toLowerCase().includes(q)
      )
      .slice(0, 8);
  }, [catalog.coins, query]);

  const selectSym = (sym) => {
    setOpen(false);
    setQuery("");
    nav(`/coin/${sym}`);
  };

  return (
    <div ref={boxRef} className="relative">
      <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
      <Input
        value={query}
        onFocus={() => setOpen(true)}
        onChange={(e) => {
          setQuery(e.target.value);
          setOpen(true);
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter" && matches[0]) selectSym(matches[0].symbol);
          if (e.key === "Escape") setOpen(false);
        }}
        placeholder="Search coins..."
        className="h-8 pl-8 pr-3 text-xs bg-card/70 border-border/80 focus-visible:ring-primary/40"
        data-testid="header-coin-search"
      />
      {open && matches.length > 0 ? (
        <div className="absolute right-0 left-0 mt-1.5 rounded-xl border border-border bg-card shadow-2xl overflow-hidden z-50">
          {matches.map((c) => (
            <button
              key={c.symbol}
              type="button"
              onClick={() => selectSym(c.symbol)}
              className="w-full px-3 py-2 flex items-center justify-between gap-2 text-left text-xs hover:bg-muted/50 transition-colors"
            >
              <div className="flex items-center gap-2 min-w-0">
                {c.image ? (
                  <img src={c.image} alt="" className="h-4 w-4 rounded-full shrink-0" />
                ) : (
                  <span className="h-4 w-4 rounded-full bg-muted shrink-0" />
                )}
                <span className="font-medium text-foreground truncate">{c.name || c.base_upper}</span>
                <span className="text-[10px] font-mono text-muted-foreground uppercase">{c.symbol}</span>
              </div>
              {c.price ? (
                <span className="font-mono tabular-nums text-foreground shrink-0">
                  {formatQuotePrice(c.price, c.symbol)}
                </span>
              ) : null}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
