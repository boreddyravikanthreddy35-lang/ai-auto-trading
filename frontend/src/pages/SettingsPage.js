import React, { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  User as UserIcon,
  CreditCard,
  Key,
  Layers,
  ShieldCheck,
  Brain,
  Bell,
  Shield,
  BarChart3,
  Wallet,
  SlidersHorizontal,
  OctagonAlert,
  RefreshCw,
} from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { ErrorState } from "@/components/States";
import { TradingModeBadge, Spinner } from "@/components/settings/shared";

import ProfileSection from "@/components/settings/ProfileSection";
import BillingSection from "@/components/settings/BillingSection";
import ExchangeSection from "@/components/settings/ExchangeSection";
import TradingModeSection from "@/components/settings/TradingModeSection";
import RiskSection from "@/components/settings/RiskSection";
import AIConfigSection from "@/components/settings/AIConfigSection";
import NotificationsSection from "@/components/settings/NotificationsSection";
import SecuritySection from "@/components/settings/SecuritySection";
import ReportsSection from "@/components/settings/ReportsSection";
import WalletSettingsSection from "@/components/settings/WalletSettingsSection";
import AdvancedSection from "@/components/settings/AdvancedSection";
import EmergencySection from "@/components/settings/EmergencySection";

const NAV_ITEMS = [
  { id: "profile", label: "Profile & Account", icon: UserIcon },
  { id: "billing", label: "Billing & Gateways", icon: CreditCard },
  { id: "exchanges", label: "Exchange APIs", icon: Key },
  { id: "trading-mode", label: "Trading Mode", icon: Layers },
  { id: "risk", label: "Risk Management", icon: ShieldCheck },
  { id: "ai-config", label: "AI Configuration", icon: Brain },
  { id: "notifications", label: "Notifications", icon: Bell },
  { id: "security", label: "Security & Privacy", icon: Shield },
  { id: "reports", label: "Performance Reports", icon: BarChart3 },
  { id: "wallet", label: "Wallet & Balances", icon: Wallet },
  { id: "advanced", label: "Advanced Trading", icon: SlidersHorizontal },
  { id: "emergency", label: "Emergency Stop", icon: OctagonAlert, danger: true },
];

export default function SettingsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const validTabIds = new Set(NAV_ITEMS.map((n) => n.id));
  const initialTab = validTabIds.has(searchParams.get("tab")) ? searchParams.get("tab") : "profile";
  const [activeTab, setActiveTabState] = useState(initialTab);
  const setActiveTab = useCallback(
    (tabId) => {
      setActiveTabState(tabId);
      setSearchParams(tabId === "profile" ? {} : { tab: tabId }, { replace: true });
    },
    [setSearchParams]
  );

  useEffect(() => {
    const t = searchParams.get("tab");
    if (t && validTabIds.has(t) && t !== activeTab) {
      setActiveTabState(t);
    }
  }, [searchParams]); // eslint-disable-line react-hooks/exhaustive-deps
  const [dash, setDash] = useState(null);
  const [strategiesPerf, setStrategiesPerf] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadDashboard = useCallback(async () => {
    setError(null);
    try {
      const [dashRes, repRes] = await Promise.all([
        api.get("/settings/dashboard"),
        api.get("/settings/reports", { params: { period: "monthly" } }).catch(() => null),
      ]);
      setDash(dashRes.data);
      if (repRes?.data?.strategies) {
        setStrategiesPerf(repRes.data.strategies);
      }
    } catch (e) {
      setError(getErrorMessage(e, "Failed to load Settings Dashboard"));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadDashboard();
  }, [loadDashboard]);

  const settings = dash?.settings || {};
  const emergencyActive = Boolean(settings?.risk_management?.emergency_stop_active);
  const activeMode = settings?.trading_mode?.mode || "PAPER";

  return (
    <div className="px-4 md:px-6 lg:px-8 py-6 pb-24 max-w-[1400px] mx-auto space-y-5">
      {/* Header Bar */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="font-display font-semibold text-2xl md:text-3xl tracking-tight">
              AI Auto Trading Settings
            </h1>
            <TradingModeBadge mode={activeMode} />
            {emergencyActive ? (
              <Badge variant="outline" className="border-[hsl(var(--danger))]/60 bg-[hsl(var(--danger))]/15 text-[hsl(var(--danger))] font-mono text-[11px]">
                ● EMERGENCY STOP ACTIVE
              </Badge>
            ) : null}
          </div>
          <p className="text-sm text-muted-foreground mt-1">
            Enterprise configuration center for accounts, encrypted exchange keys, risk protection, AI strategies, and compliance reports.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" onClick={loadDashboard} disabled={loading}>
            <RefreshCw className={`h-3.5 w-3.5 mr-1.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </Button>
          <Button
            variant="destructive"
            size="sm"
            onClick={() => setActiveTab("emergency")}
            data-testid="header-emergency-btn"
          >
            <OctagonAlert className="h-3.5 w-3.5 mr-1.5" />
            Emergency Stop
          </Button>
        </div>
      </div>

      {emergencyActive ? (
        <div className="rounded-xl border border-[hsl(var(--danger))]/50 bg-[hsl(var(--danger))]/10 px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex items-center gap-2 text-[hsl(var(--danger))] font-semibold">
            <OctagonAlert className="h-4 w-4 shrink-0" />
            Emergency Kill Switch is currently active — all new automated trading orders are halted.
          </div>
          <Button size="sm" variant="outline" onClick={() => setActiveTab("emergency")}>
            Manage Emergency Lock
          </Button>
        </div>
      ) : null}

      {error ? <ErrorState message={error} onRetry={loadDashboard} /> : null}

      {/* Mobile / Tablet horizontal nav pills */}
      <div className="lg:hidden flex gap-1.5 overflow-x-auto pb-2">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = activeTab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setActiveTab(item.id)}
              className={`shrink-0 inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                active
                  ? item.danger
                    ? "border-[hsl(var(--danger))]/60 bg-[hsl(var(--danger))]/15 text-[hsl(var(--danger))]"
                    : "border-primary/50 bg-primary/15 text-primary"
                  : "border-border bg-card text-muted-foreground hover:text-foreground"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {item.label}
            </button>
          );
        })}
      </div>

      {/* Desktop 2-column sticky sidebar + content */}
      <div className="grid grid-cols-1 lg:grid-cols-[240px_1fr] gap-5 items-start">
        <aside className="hidden lg:block sticky top-20 rounded-xl border border-border bg-card p-2 space-y-0.5">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setActiveTab(item.id)}
                data-testid={`settings-nav-${item.id}`}
                className={`w-full flex items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium transition-colors text-left ${
                  active
                    ? item.danger
                      ? "bg-[hsl(var(--danger))]/15 text-[hsl(var(--danger))] border border-[hsl(var(--danger))]/35"
                      : "bg-primary/12 text-primary border border-primary/30"
                    : item.danger
                      ? "text-[hsl(var(--danger))]/80 hover:bg-[hsl(var(--danger))]/10 border border-transparent"
                      : "text-muted-foreground hover:text-foreground hover:bg-muted/40 border border-transparent"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span className="truncate">{item.label}</span>
              </button>
            );
          })}
        </aside>

        <div className="min-w-0">
          {loading && !dash ? (
            <div className="rounded-xl border border-border bg-card p-12 flex items-center justify-center gap-2.5 text-sm text-muted-foreground">
              <Spinner className="h-4 w-4 text-primary" /> Loading enterprise settings…
            </div>
          ) : (
            <>
              {activeTab === "profile" ? <ProfileSection onNavigateSection={setActiveTab} /> : null}
              {activeTab === "billing" ? <BillingSection /> : null}
              {activeTab === "exchanges" ? <ExchangeSection exchanges={dash?.exchanges} onRefresh={loadDashboard} /> : null}
              {activeTab === "trading-mode" ? <TradingModeSection tradingMode={settings.trading_mode} onSaved={loadDashboard} /> : null}
              {activeTab === "risk" ? <RiskSection risk={settings.risk_management} onSaved={loadDashboard} onOpenEmergency={() => setActiveTab("emergency")} /> : null}
              {activeTab === "ai-config" ? <AIConfigSection aiConfig={settings.ai_config} aiStatus={dash?.ai_status} strategiesPerf={strategiesPerf} onSaved={loadDashboard} /> : null}
              {activeTab === "notifications" ? <NotificationsSection notifications={settings.notifications} onSaved={loadDashboard} /> : null}
              {activeTab === "security" ? <SecuritySection security={settings.security} securitySummary={dash?.security_summary} onSaved={loadDashboard} /> : null}
              {activeTab === "reports" ? <ReportsSection onStrategiesLoaded={setStrategiesPerf} /> : null}
              {activeTab === "wallet" ? <WalletSettingsSection /> : null}
              {activeTab === "advanced" ? <AdvancedSection advanced={settings.advanced} onSaved={loadDashboard} /> : null}
              {activeTab === "emergency" ? <EmergencySection risk={settings.risk_management} aiStatus={dash?.ai_status} onRefresh={loadDashboard} /> : null}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
