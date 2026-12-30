import React, { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import {
  LayoutDashboard,
  Users,
  UserCheck,
  FileCheck2,
  Sparkles,
  Bot,
  CreditCard,
  Crown,
  MessageSquare,
  ShieldCheck,
  Server,
  Settings,
  RefreshCw,
  Megaphone,
  PauseCircle,
} from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { StepUpDialog } from "@/components/admin/AdminShared";
import { AdminOverviewSection } from "@/components/admin/AdminOverviewSection";
import { AdminUsersSection, AdminPoliciesSection } from "@/components/admin/AdminUsersAndPolicies";
import { AdminKycPanel } from "@/components/account/AdminKycPanel";
import {
  AdminSignalsSection,
  AdminBotsSection,
  AdminPaymentsSection,
  AdminSubscriptionsSection,
} from "@/components/admin/AdminOpsSections";
import {
  AdminInquiriesSection,
  AdminAuditSection,
  AdminSystemSection,
  AdminSettingsSection,
} from "@/components/admin/AdminPlatformSections";

const TABS = [
  { id: "overview", label: "Overview", icon: LayoutDashboard, endpoint: "/admin/overview" },
  { id: "users", label: "Users", icon: Users, endpoint: "/admin/users" },
  { id: "kyc", label: "KYC Review", icon: UserCheck, selfManaged: true },
  { id: "policies", label: "Policies & Consent", icon: FileCheck2, endpoint: "/admin/policies" },
  { id: "signals", label: "AI Signals", icon: Sparkles, endpoint: "/admin/signals" },
  { id: "bots", label: "Trading Bots", icon: Bot, endpoint: "/admin/bots" },
  { id: "payments", label: "Payments", icon: CreditCard, endpoint: "/admin/payments" },
  { id: "subscriptions", label: "Subscriptions", icon: Crown, endpoint: "/admin/subscriptions" },
  { id: "inquiries", label: "Support Inbox", icon: MessageSquare, endpoint: "/admin/inquiries" },
  { id: "audit", label: "Security & Audit", icon: ShieldCheck, endpoint: "/admin/audit-logs" },
  { id: "system", label: "System Health", icon: Server, endpoint: "/admin/system" },
  { id: "settings", label: "Admin Settings", icon: Settings, endpoint: "/admin/settings" },
];

export default function AdminDashboardPage() {
  const { user } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const [tab, setTabState] = useState(() => {
    const initial = searchParams.get("tab");
    return TABS.some((t) => t.id === initial) ? initial : "overview";
  });
  const [cache, setCache] = useState({});
  const [loadingMap, setLoadingMap] = useState({});
  const [errorMap, setErrorMap] = useState({});
  const [pauseAllOpen, setPauseAllOpen] = useState(false);
  const [pauseAllBusy, setPauseAllBusy] = useState(false);
  const [broadcastOpen, setBroadcastOpen] = useState(false);
  const [bcTitle, setBcTitle] = useState("");
  const [bcMessage, setBcMessage] = useState("");
  const [bcSeverity, setBcSeverity] = useState("INFO");
  const [bcBusy, setBcBusy] = useState(false);

  const setTab = useCallback((nextId) => {
    setTabState(nextId);
    setSearchParams((prev) => {
      const n = new URLSearchParams(prev);
      if (nextId === "overview") n.delete("tab");
      else n.set("tab", nextId);
      return n;
    }, { replace: true });
  }, [setSearchParams]);

  const loadTab = useCallback(async (tabId) => {
    const meta = TABS.find((t) => t.id === tabId);
    if (!meta || meta.selfManaged) return;
    setLoadingMap((p) => ({ ...p, [tabId]: true }));
    setErrorMap((p) => ({ ...p, [tabId]: null }));
    try {
      const { data } = await api.get(meta.endpoint);
      setCache((p) => ({ ...p, [tabId]: data }));
    } catch (e) {
      setErrorMap((p) => ({ ...p, [tabId]: getErrorMessage(e, "Failed to load admin endpoint") }));
    } finally {
      setLoadingMap((p) => ({ ...p, [tabId]: false }));
    }
  }, []);

  useEffect(() => {
    document.title = "Admin Console — SignalForge";
  }, []);

  useEffect(() => {
    loadTab(tab);
  }, [tab, loadTab]);

  const twoFactorEnabled = Boolean(user?.two_factor_enabled);

  const handlePauseAll = async (stepUp) => {
    setPauseAllBusy(true);
    try {
      const { data } = await api.post("/admin/bots/pause-all", stepUp);
      toast.success(`Paused ${data.paused_ai_traders ?? 0} AI trader(s) and ${data.paused_scheduled_bots ?? 0} scheduled bot(s)`);
      setPauseAllOpen(false);
      loadTab("overview");
      loadTab("bots");
    } catch (e) {
      toast.error(getErrorMessage(e, "Global pause failed"));
    } finally {
      setPauseAllBusy(false);
    }
  };

  const handleBroadcast = async (e) => {
    e.preventDefault();
    if (bcTitle.trim().length < 3 || bcMessage.trim().length < 3) {
      toast.error("Enter both a title and message (min 3 characters).");
      return;
    }
    setBcBusy(true);
    try {
      const { data } = await api.post("/admin/broadcast", {
        title: bcTitle.trim(),
        message: bcMessage.trim(),
        target: "all",
        severity: bcSeverity,
      });
      toast.success(`Broadcast delivered to ${data.sent_count ?? 0} user(s)`);
      setBcTitle("");
      setBcMessage("");
      setBroadcastOpen(false);
    } catch (err) {
      toast.error(getErrorMessage(err, "Broadcast failed"));
    } finally {
      setBcBusy(false);
    }
  };

  const commonProps = {
    data: cache[tab],
    loading: Boolean(loadingMap[tab]),
    error: errorMap[tab],
    onRefresh: () => loadTab(tab),
    onRetry: () => loadTab(tab),
    twoFactorEnabled,
  };

  return (
    <div className="px-4 md:px-6 lg:px-8 py-6 max-w-[1600px] mx-auto space-y-6" data-testid="admin-dashboard-page">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border pb-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="outline" className="border-primary/40 bg-primary/10 text-primary font-mono text-[10px] uppercase">
              <ShieldCheck className="h-3 w-3 mr-1" /> Owner · Super Admin
            </Badge>
            <span className="text-xs font-mono text-muted-foreground">{user?.email}</span>
          </div>
          <h1 className="font-display font-semibold text-2xl md:text-3xl tracking-tight">
            SignalForge Admin Console
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => setBroadcastOpen(true)} data-testid="admin-broadcast-btn">
            <Megaphone className="h-3.5 w-3.5 mr-1.5 text-primary" /> Broadcast
          </Button>
          <Button variant="outline" size="sm" onClick={() => setPauseAllOpen(true)} className="border-[hsl(var(--warning))]/50 text-[hsl(var(--warning))]" data-testid="admin-pause-all-btn">
            <PauseCircle className="h-3.5 w-3.5 mr-1.5" /> Pause All Bots
          </Button>
          <Button variant="outline" size="sm" onClick={() => loadTab(tab)} disabled={loadingMap[tab] || tab === "kyc"} data-testid="admin-refresh-btn" className={tab === "kyc" ? "hidden" : ""}>
            <RefreshCw className={`h-3.5 w-3.5 mr-1.5 ${loadingMap[tab] ? "animate-spin" : ""}`} />
            Refresh
          </Button>
        </div>
      </div>

      {/* Responsive Layout */}
      <div className="grid grid-cols-1 lg:grid-cols-[205px_minmax(0,1fr)] gap-5 items-start">
        {/* Horizontal scroll tabs on mobile/tablet, vertical sidebar on desktop */}
        <nav
          aria-label="Admin Console sections"
          className="flex lg:flex-col gap-1 overflow-x-auto lg:overflow-visible pb-2 lg:pb-0 lg:sticky lg:top-20"
        >
          {TABS.map((t) => {
            const Icon = t.icon;
            const active = tab === t.id;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => setTab(t.id)}
                data-testid={`admin-tab-${t.id}`}
                className={`flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs sm:text-[13px] whitespace-nowrap transition-colors border text-left ${
                  active
                    ? "bg-primary/12 text-primary border-primary/35 font-medium"
                    : "border-transparent text-muted-foreground hover:text-foreground hover:bg-card"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{t.label}</span>
              </button>
            );
          })}
        </nav>

        {/* Active Panel */}
        <div className="min-w-0">
          {tab === "overview" && <AdminOverviewSection {...commonProps} onJump={setTab} />}
          {tab === "users" && <AdminUsersSection {...commonProps} />}
          {tab === "kyc" && <AdminKycPanel twoFactorEnabled={twoFactorEnabled} />}
          {tab === "policies" && <AdminPoliciesSection {...commonProps} />}
          {tab === "signals" && <AdminSignalsSection {...commonProps} />}
          {tab === "bots" && <AdminBotsSection {...commonProps} />}
          {tab === "payments" && <AdminPaymentsSection {...commonProps} />}
          {tab === "subscriptions" && <AdminSubscriptionsSection {...commonProps} />}
          {tab === "inquiries" && <AdminInquiriesSection {...commonProps} />}
          {tab === "audit" && <AdminAuditSection {...commonProps} />}
          {tab === "system" && <AdminSystemSection {...commonProps} />}
          {tab === "settings" && <AdminSettingsSection {...commonProps} />}
        </div>
      </div>

      <StepUpDialog
        open={pauseAllOpen}
        title="Global Kill Switch — Pause ALL Bots"
        description="Immediately pauses every ACTIVE AI Auto Trader and active scheduled bot across the platform. Open positions are preserved."
        twoFactorEnabled={twoFactorEnabled}
        busy={pauseAllBusy}
        confirmLabel="Pause All Bots"
        onClose={() => setPauseAllOpen(false)}
        onConfirm={handlePauseAll}
      />

      <Dialog open={broadcastOpen} onOpenChange={setBroadcastOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Megaphone className="h-4 w-4 text-primary" /> Broadcast System Notification
            </DialogTitle>
            <DialogDescription>
              Sends an instant real-time notification to all registered SignalForge users.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleBroadcast} className="space-y-3 text-xs">
            <div className="space-y-1">
              <Label>Title</Label>
              <Input value={bcTitle} onChange={(e) => setBcTitle(e.target.value)} placeholder="Scheduled maintenance notice" />
            </div>
            <div className="space-y-1">
              <Label>Severity</Label>
              <select
                value={bcSeverity}
                onChange={(e) => setBcSeverity(e.target.value)}
                className="flex h-9 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground"
              >
                <option value="INFO">INFO</option>
                <option value="WARNING">WARNING</option>
                <option value="CRITICAL">CRITICAL</option>
              </select>
            </div>
            <div className="space-y-1">
              <Label>Message</Label>
              <Textarea rows={3} value={bcMessage} onChange={(e) => setBcMessage(e.target.value)} placeholder="Write announcement details…" />
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setBroadcastOpen(false)}>Cancel</Button>
              <Button type="submit" disabled={bcBusy}>{bcBusy ? "Sending…" : "Send Broadcast"}</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
