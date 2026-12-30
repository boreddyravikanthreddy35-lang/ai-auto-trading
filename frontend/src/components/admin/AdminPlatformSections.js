import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { ShieldCheck, Lock, Server, MessageSquare, Search, AlertTriangle, Download, RefreshCw, Scale } from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import {
  StatCard,
  StatusPill,
  LoadingBlock,
  ErrorBlock,
  EmptyState,
  StepUpDialog,
  downloadAdminCsv,
  fmtDateTime,
} from "@/components/admin/AdminShared";

export function AdminInquiriesSection({ data, loading, error, onRefresh }) {
  const [busyId, setBusyId] = useState(null);
  if (loading && !data) return <LoadingBlock />;
  if (error) return <ErrorBlock message={error} onRetry={onRefresh} />;

  const setStatus = async (ticketId, status) => {
    setBusyId(ticketId);
    try {
      await api.post(`/admin/inquiries/${ticketId}/status`, { status });
      toast.success(`Ticket ${ticketId} marked ${status}`);
      onRefresh?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to update ticket"));
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-4" data-testid="admin-inquiries-section">
      <div className="flex items-center gap-2 font-display font-semibold text-base">
        <MessageSquare className="h-4 w-4 text-primary" /> Support Inbox ({data?.inquiries?.length || 0})
      </div>
      {!(data?.inquiries || []).length ? (
        <EmptyState message="No support inquiries submitted via /contact yet." />
      ) : (
        <div className="space-y-3">
          {data.inquiries.map((q) => (
            <div key={q.ticket_id} className="rounded-xl border border-border bg-card p-4 space-y-2 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono font-bold text-primary">{q.ticket_id}</span>
                  <span className="font-semibold text-foreground">{q.subject}</span>
                  <Badge variant="outline" className="text-[10px] uppercase">{q.category}</Badge>
                  <StatusPill status={q.status} />
                </div>
                <span className="font-mono text-muted-foreground">{fmtDateTime(q.created_at)}</span>
              </div>
              <div className="text-muted-foreground">From: <span className="text-foreground font-mono">{q.name} &lt;{q.email}&gt;</span></div>
              <p className="text-sm text-foreground/90 leading-relaxed bg-background/40 rounded-lg border border-border/60 p-3">{q.message}</p>
              <div className="flex flex-wrap gap-2 pt-1">
                {["received", "in_progress", "resolved"].map((st) => (
                  <Button
                    key={st}
                    size="sm"
                    variant={q.status === st ? "default" : "outline"}
                    className="h-7 text-[11px] capitalize"
                    disabled={busyId === q.ticket_id || q.status === st}
                    onClick={() => setStatus(q.ticket_id, st)}
                  >
                    {st.replace("_", " ")}
                  </Button>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function AdminAuditSection({ data, loading, error, onRefresh }) {
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("all");

  if (loading && !data) return <LoadingBlock />;
  if (error) return <ErrorBlock message={error} onRetry={onRefresh} />;

  const logs = (data?.logs || []).filter((l) => {
    if (filter !== "all" && l.status !== filter) return false;
    const q = search.trim().toLowerCase();
    if (q && !String(l.action).toLowerCase().includes(q) && !String(l.actor_email).toLowerCase().includes(q) && !String(l.reason).toLowerCase().includes(q)) return false;
    return true;
  });

  return (
    <div className="space-y-4" data-testid="admin-audit-section">
      <div className="grid grid-cols-2 lg:grid-cols-3 gap-3.5">
        <StatCard label="Audit Events Loaded" value={data?.logs?.length || 0} icon={ShieldCheck} />
        <StatCard label="Denied Admin Attempts" value={data?.denied_attempts_total || 0} tone={data?.denied_attempts_total > 0 ? "down" : "up"} icon={AlertTriangle} />
        <StatCard label="Recent Login Events" value={data?.recent_logins?.length || 0} icon={Lock} />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative w-64">
            <Search className="h-4 w-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" />
            <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search action, actor, reason…" className="pl-9 h-9" />
          </div>
          {["all", "success", "denied", "error"].map((f) => (
            <button
              key={f}
              type="button"
              onClick={() => setFilter(f)}
              className={`px-2.5 py-1.5 rounded-md border text-xs capitalize ${
                filter === f ? "bg-primary/15 border-primary/40 text-primary font-medium" : "border-border bg-card text-muted-foreground"
              }`}
            >
              {f}
            </button>
          ))}
        </div>
        <Button
          variant="outline"
          size="sm"
          onClick={async () => {
            try {
              await downloadAdminCsv(api, "/admin/export/audit-logs", "signalforge-audit-logs.csv");
              toast.success("Audit CSV downloaded");
            } catch (e) {
              toast.error(getErrorMessage(e, "Export failed"));
            }
          }}
        >
          <Download className="h-3.5 w-3.5 mr-1.5" /> Export CSV
        </Button>
      </div>

      {!logs.length ? (
        <EmptyState message="No administrative audit events matched your filter." />
      ) : (
        <div className="rounded-xl border border-border bg-card overflow-x-auto">
          <table className="w-full text-[11px] table-fixed">
            <thead className="border-b border-border bg-muted/20 text-[10px] uppercase text-muted-foreground">
              <tr>
                <th className="text-left px-2.5 py-2.5 w-[21%]">Action</th>
                <th className="text-left px-2 py-2.5 w-[22%]">Actor</th>
                <th className="text-left px-2 py-2.5 w-[12%]">Status</th>
                <th className="text-left px-2 py-2.5 w-[19%]">Reason</th>
                <th className="text-right px-2.5 py-2.5 w-[26%] whitespace-nowrap">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60 font-mono">
              {logs.slice(0, 100).map((l) => (
                <tr key={l.id}>
                  <td className="px-2.5 py-2 text-foreground truncate" title={l.action}>{l.action}</td>
                  <td className="px-2 py-2 text-muted-foreground truncate" title={l.actor_email}>{l.actor_email}</td>
                  <td className="px-2 py-2"><StatusPill status={l.status} /></td>
                  <td className="px-2 py-2 font-sans text-muted-foreground truncate" title={l.reason || l.target_id || ""}>{l.reason || l.target_id || "—"}</td>
                  <td className="px-2.5 py-2 text-right text-muted-foreground whitespace-nowrap">{fmtDateTime(l.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export function AdminSystemSection({ data, loading, error, onRefresh }) {
  const [sysBusy, setSysBusy] = useState("");
  const [reconcileResult, setReconcileResult] = useState(null);

  if (loading && !data) return <LoadingBlock />;
  if (error) return <ErrorBlock message={error} onRetry={onRefresh} />;

  const clearCaches = async () => {
    setSysBusy("cache");
    try {
      const { data: res } = await api.post("/admin/system/clear-cache");
      toast.success(`Cleared ${res.market_entries_cleared ?? 0} market cache & ${res.ai_cooldowns_cleared ?? 0} AI cooldown entries`);
      onRefresh?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Cache clear failed"));
    } finally {
      setSysBusy("");
    }
  };

  const runReconcile = async () => {
    setSysBusy("reconcile");
    try {
      const { data: res } = await api.post("/admin/system/reconcile");
      setReconcileResult(res.reconciliation);
      toast.success("Platform reconciliation audit completed");
    } catch (e) {
      toast.error(getErrorMessage(e, "Reconciliation failed"));
    } finally {
      setSysBusy("");
    }
  };

  return (
    <div className="space-y-5" data-testid="admin-system-section">
      <div className="flex flex-wrap items-center justify-end gap-2">
        <Button variant="outline" size="sm" onClick={clearCaches} disabled={Boolean(sysBusy)} data-testid="admin-clear-cache-btn">
          <RefreshCw className={`h-3.5 w-3.5 mr-1.5 ${sysBusy === "cache" ? "animate-spin" : ""}`} />
          Clear Caches &amp; Reset Cooldowns
        </Button>
        <Button variant="outline" size="sm" onClick={runReconcile} disabled={Boolean(sysBusy)} data-testid="admin-reconcile-btn">
          <Scale className="h-3.5 w-3.5 mr-1.5 text-primary" />
          {sysBusy === "reconcile" ? "Auditing…" : "Run Platform Reconciliation"}
        </Button>
      </div>

      {reconcileResult ? (
        <div className="rounded-xl border border-primary/35 bg-primary/5 p-4 text-xs flex flex-wrap items-center justify-between gap-2">
          <div>
            <span className="font-semibold text-foreground">Latest Reconciliation Audit:</span>{" "}
            <span className="font-mono text-primary">{reconcileResult.status || "COMPLETED"}</span> · Checked {reconcileResult.total_checks ?? 0} invariants · Passed {reconcileResult.passed_checks ?? 0} · Breaks {reconcileResult.breaks_found ?? 0}
          </div>
          <Button variant="ghost" size="sm" className="h-6 text-[11px]" onClick={() => setReconcileResult(null)}>Dismiss</Button>
        </div>
      ) : null}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
        <StatCard label="System Status" value={String(data?.status || "unknown").toUpperCase()} icon={Server} tone={data?.status === "healthy" ? "up" : "warn"} />
        <StatCard label="Uptime" value={`${Math.floor((data?.uptime_seconds || 0) / 60)}m`} sub={`${data?.uptime_seconds || 0}s total`} />
        <StatCard label="Database Mode" value={data?.database_mode === "supabase_with_fallback" ? "Supabase" : "MongoDB"} sub={`${data?.fallback_tables?.length || 0} fallback table(s)`} />
        <StatCard label="Active Alerts" value={data?.alerts?.length || 0} tone={data?.alerts?.length > 0 ? "warn" : "up"} />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded-xl border border-border bg-card p-4 space-y-2.5">
          <h3 className="font-display font-semibold text-sm">Market Data Feeds</h3>
          {(data?.market_sources || []).map((s) => (
            <div key={s.source} className="flex items-center justify-between border-b border-border/50 pb-2 text-xs font-mono">
              <span className="uppercase text-foreground">{s.source}</span>
              <div className="flex items-center gap-2">
                {s.cooldown_seconds > 0 ? <span className="text-[11px] text-muted-foreground">{s.cooldown_seconds}s</span> : null}
                <StatusPill status={s.status} />
              </div>
            </div>
          ))}
        </div>

        <div className="rounded-xl border border-border bg-card p-4 space-y-2.5">
          <h3 className="font-display font-semibold text-sm">Operational Alerts</h3>
          {!(data?.alerts || []).length ? (
            <EmptyState message="All monitored feeds and services are healthy." />
          ) : (
            <div className="space-y-2">
              {data.alerts.map((a, i) => (
                <div key={i} className="rounded-lg border border-border/70 bg-background/40 p-3 text-xs space-y-0.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-foreground">{a.component}</span>
                    <StatusPill status={a.severity} />
                  </div>
                  <div className="text-muted-foreground">{a.message}</div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export function AdminSettingsSection({ data, loading, error, onRefresh }) {
  const [draft, setDraft] = useState(null);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (data?.config) setDraft(data.config);
  }, [data]);

  if (loading && !data) return <LoadingBlock />;
  if (error) return <ErrorBlock message={error} onRetry={onRefresh} />;
  if (!draft) return null;

  const twoFa = Boolean(data?.current_admin?.two_factor_enabled);

  const saveConfig = async (stepUp) => {
    setBusy(true);
    try {
      await api.patch("/admin/settings", {
        maintenance_mode: draft.maintenance_mode,
        registrations_enabled: draft.registrations_enabled,
        ai_signals_enabled: draft.ai_signals_enabled,
        paper_trading_enabled: draft.paper_trading_enabled,
        live_trading_enabled: draft.live_trading_enabled,
        spot_trading_enabled: draft.spot_trading_enabled,
        default_free_daily_signals: Number(draft.default_free_daily_signals) || 5,
        default_ai_model: draft.default_ai_model || "gemini_flash",
        global_max_open_positions: Number(draft.global_max_open_positions) || 15,
        admin_notification_alerts: draft.admin_notification_alerts,
        banner_enabled: Boolean(draft.banner_enabled),
        banner_message: String(draft.banner_message || ""),
        banner_severity: draft.banner_severity || "info",
        ...stepUp,
      });
      toast.success("Platform configuration saved & audited");
      setDialogOpen(false);
      onRefresh?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to save configuration"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5" data-testid="admin-settings-section">
      <div className="rounded-xl border border-primary/35 bg-primary/10 p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1 text-xs">
          <div className="font-display font-semibold text-sm text-foreground flex items-center gap-2">
            <Lock className="h-4 w-4 text-primary" /> Authorized Super-Admin Allowlist
          </div>
          <div className="font-mono text-primary">
            {(data?.authorized_admins || []).join(", ")}
          </div>
          <div className="text-muted-foreground">
            Server-side RBAC restricts all <code className="font-mono text-foreground bg-background/60 px-1.5 py-0.5 rounded">/api/admin/*</code> endpoints strictly to this allowlist.
          </div>
        </div>
        <div className="flex flex-col items-start sm:items-end gap-1.5 text-xs">
          <StatusPill status={twoFa ? "active" : "warning"} />
          <span className="text-muted-foreground">{twoFa ? "Admin TOTP 2FA Enabled" : "2FA Recommended"}</span>
          {!twoFa ? (
            <Link to="/settings">
              <Button size="sm" variant="outline" className="h-7 text-[11px]">Enable 2FA in Settings</Button>
            </Link>
          ) : null}
        </div>
      </div>

      <div className="rounded-xl border border-border bg-card p-5 space-y-4">
        <h3 className="font-display font-semibold text-base">Platform Feature Flags &amp; Global Limits</h3>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-sm">
          {[
            ["maintenance_mode", "Maintenance Mode", "Display maintenance banner across the entire platform"],
            ["registrations_enabled", "Allow New Registrations", "Toggle public email signups"],
            ["ai_signals_enabled", "AI Signals Enabled", "Enable LLM & quant signal desk"],
            ["paper_trading_enabled", "Paper Trading Enabled", "Allow simulated paper sandbox accounts"],
            ["live_trading_enabled", "Live Exchange Trading", "Allow opt-in KYC-verified live execution"],
            ["spot_trading_enabled", "Manual Spot Trading", "Toggle /spot-trading order placement globally"],
            ["admin_notification_alerts", "Admin Alert Logging", "Record high-priority operational alerts"],
            ["banner_enabled", "Global Announcement Banner", "Show a site-wide notice bar above all pages"],
          ].map(([key, title, desc]) => (
            <div key={key} className="flex items-center justify-between gap-3 rounded-lg border border-border/70 bg-background/40 p-3">
              <div>
                <div className="font-medium text-foreground text-xs">{title}</div>
                <div className="text-[11px] text-muted-foreground">{desc}</div>
              </div>
              <Switch
                checked={Boolean(draft[key])}
                onCheckedChange={(v) => setDraft((prev) => ({ ...prev, [key]: Boolean(v) }))}
              />
            </div>
          ))}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-1">
          <div className="space-y-1.5">
            <Label htmlFor="free-daily-cap" className="text-xs">Free Daily Signals Limit</Label>
            <Input
              id="free-daily-cap"
              type="number"
              min={1}
              max={500}
              value={draft.default_free_daily_signals ?? 5}
              onChange={(e) => setDraft((prev) => ({ ...prev, default_free_daily_signals: e.target.value }))}
              className="font-mono h-9"
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="global-max-pos" className="text-xs">Global Max Open Positions</Label>
            <Input
              id="global-max-pos"
              type="number"
              min={1}
              max={50}
              value={draft.global_max_open_positions ?? 15}
              onChange={(e) => setDraft((prev) => ({ ...prev, global_max_open_positions: e.target.value }))}
              className="font-mono h-9"
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="default-ai-model" className="text-xs">Default AI Model</Label>
            <select
              id="default-ai-model"
              value={draft.default_ai_model || "gemini_flash"}
              onChange={(e) => setDraft((prev) => ({ ...prev, default_ai_model: e.target.value }))}
              className="flex h-9 w-full rounded-md border border-input bg-background px-3 text-xs text-foreground font-mono"
            >
              <option value="gemini_flash">gemini_flash</option>
              <option value="gemini">gemini (2.5 Pro)</option>
              <option value="claude">claude (Sonnet 4.5)</option>
              <option value="quant_ml">quant_ml (Adaptive)</option>
            </select>
          </div>
        </div>

        <div className="rounded-lg border border-border/70 bg-background/30 p-3.5 space-y-2.5">
          <div className="text-xs font-semibold text-foreground">Site-Wide Banner Message</div>
          <div className="grid grid-cols-1 sm:grid-cols-[1fr_140px] gap-2.5">
            <Input
              value={draft.banner_message || ""}
              onChange={(e) => setDraft((prev) => ({ ...prev, banner_message: e.target.value }))}
              placeholder="e.g. Scheduled maintenance tonight at 02:00 UTC."
              className="h-9 text-xs"
            />
            <select
              value={draft.banner_severity || "info"}
              onChange={(e) => setDraft((prev) => ({ ...prev, banner_severity: e.target.value }))}
              className="flex h-9 w-full rounded-md border border-input bg-background px-3 text-xs text-foreground"
            >
              <option value="info">Info</option>
              <option value="warning">Warning</option>
              <option value="critical">Critical</option>
            </select>
          </div>
        </div>

        <div className="pt-2">
          <Button onClick={() => setDialogOpen(true)} data-testid="admin-settings-save-btn">
            Save Platform Settings
          </Button>
        </div>
      </div>

      <StepUpDialog
        open={dialogOpen}
        title="Confirm Platform Configuration Update"
        description="These global settings affect all SignalForge users and are logged immutably in admin_audit_logs."
        twoFactorEnabled={twoFa}
        busy={busy}
        confirmLabel="Save Settings"
        onClose={() => setDialogOpen(false)}
        onConfirm={saveConfig}
      />
    </div>
  );
}
