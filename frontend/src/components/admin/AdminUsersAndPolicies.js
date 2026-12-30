import React, { useState } from "react";
import { toast } from "sonner";
import { Search, Download, Eye, Ban, CheckCircle2, FileCheck2, Pencil, LogOut, Trash2 } from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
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

export function AdminUsersSection({ data, loading, error, onRefresh, twoFactorEnabled }) {
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("all");
  const [detail, setDetail] = useState(null);
  const [detailBusy, setDetailBusy] = useState(false);
  const [statusTarget, setStatusTarget] = useState(null);
  const [editTarget, setEditTarget] = useState(null);
  const [editName, setEditName] = useState("");
  const [editLiveOverride, setEditLiveOverride] = useState("default");
  const [editPaperCash, setEditPaperCash] = useState("");
  const [logoutTarget, setLogoutTarget] = useState(null);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [exporting, setExporting] = useState(false);
  const [mutBusy, setMutBusy] = useState(false);

  if (loading && !data) return <LoadingBlock />;
  if (error) return <ErrorBlock message={error} onRetry={onRefresh} />;

  const users = (data?.users || []).filter((u) => {
    const q = search.trim().toLowerCase();
    if (q && !u.email.toLowerCase().includes(q) && !String(u.name).toLowerCase().includes(q)) return false;
    if (filter === "active" && u.is_suspended) return false;
    if (filter === "suspended" && !u.is_suspended) return false;
    if (filter === "pro" && u.plan_id !== "pro") return false;
    if (filter === "elite" && u.plan_id !== "elite") return false;
    if (filter === "policy_accepted" && !u.policies_accepted) return false;
    if (filter === "policy_pending" && u.policies_accepted) return false;
    return true;
  });

  const openDetail = async (uid) => {
    setDetailBusy(true);
    try {
      const res = await api.get(`/admin/users/${uid}`);
      setDetail(res.data);
    } catch (e) {
      toast.error(getErrorMessage(e, "Could not load user details"));
    } finally {
      setDetailBusy(false);
    }
  };

  const confirmStatus = async (stepUp) => {
    if (!statusTarget) return;
    setMutBusy(true);
    try {
      await api.post(`/admin/users/${statusTarget.id}/status`, {
        suspend: !statusTarget.is_suspended,
        ...stepUp,
      });
      toast.success(!statusTarget.is_suspended ? "User suspended & sessions revoked" : "User reactivated");
      setStatusTarget(null);
      onRefresh?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Status update failed"));
    } finally {
      setMutBusy(false);
    }
  };

  const openEdit = (u) => {
    setEditTarget(u);
    setEditName(u.name || "");
    setEditLiveOverride("default");
    setEditPaperCash("");
  };

  const confirmEdit = async (stepUp) => {
    if (!editTarget) return;
    setMutBusy(true);
    try {
      const payload = {
        name: editName.trim() || undefined,
        live_trading_override: editLiveOverride || undefined,
        ...stepUp,
      };
      if (editPaperCash !== "" && !Number.isNaN(Number(editPaperCash))) {
        payload.paper_cash_set = Number(editPaperCash);
      }
      await api.patch(`/admin/users/${editTarget.id}`, payload);
      toast.success("User updated by Owner");
      setEditTarget(null);
      onRefresh?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to update user"));
    } finally {
      setMutBusy(false);
    }
  };

  const confirmLogout = async (stepUp) => {
    if (!logoutTarget) return;
    setMutBusy(true);
    try {
      await api.post(`/admin/users/${logoutTarget.id}/revoke-sessions`, stepUp);
      toast.success(`Force-logged out ${logoutTarget.email}`);
      setLogoutTarget(null);
      onRefresh?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to revoke sessions"));
    } finally {
      setMutBusy(false);
    }
  };

  const confirmDelete = async (stepUp) => {
    if (!deleteTarget) return;
    setMutBusy(true);
    try {
      await api.delete(`/admin/users/${deleteTarget.id}`, { params: stepUp });
      toast.success(`Deleted user ${deleteTarget.email}`);
      setDeleteTarget(null);
      onRefresh?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to delete user"));
    } finally {
      setMutBusy(false);
    }
  };

  const exportUsersCsv = async () => {
    setExporting(true);
    try {
      await downloadAdminCsv(api, "/admin/export/users", "signalforge-users.csv");
      toast.success("Users CSV downloaded");
    } catch (e) {
      toast.error(getErrorMessage(e, "Export failed"));
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="space-y-4" data-testid="admin-users-section">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="relative w-full sm:w-64">
          <Search className="h-4 w-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by email or name…"
            className="pl-9 h-9"
          />
        </div>
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          {["all", "active", "suspended", "pro", "elite", "policy_accepted", "policy_pending"].map((f) => (
            <button
              key={f}
              type="button"
              onClick={() => setFilter(f)}
              className={`px-2 py-1 rounded-md border capitalize transition-colors ${
                filter === f
                  ? "bg-primary/15 border-primary/40 text-primary font-medium"
                  : "border-border bg-card text-muted-foreground hover:text-foreground"
              }`}
            >
              {f.replace(/_/g, " ")}
            </button>
          ))}
          <Button variant="outline" size="sm" className="h-7 px-2.5 ml-1" onClick={exportUsersCsv} disabled={exporting} data-testid="admin-users-export-btn">
            <Download className="h-3.5 w-3.5 mr-1" /> {exporting ? "…" : "CSV"}
          </Button>
        </div>
      </div>

      {!users.length ? (
        <EmptyState message="No users matched your search/filter." />
      ) : (
        <div className="rounded-xl border border-border bg-card overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="border-b border-border bg-muted/20 text-muted-foreground uppercase text-[10px] tracking-wider">
              <tr>
                <th className="text-left px-2.5 py-2.5">User</th>
                <th className="text-left px-2 py-2.5">Plan</th>
                <th className="text-left px-2 py-2.5">Policies</th>
                <th className="text-left px-2 py-2.5">Status</th>
                <th className="text-right px-2 py-2.5">Sess</th>
                <th className="text-right px-2.5 py-2.5 whitespace-nowrap">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {users.map((u) => (
                <tr key={u.id} className="hover:bg-muted/20">
                  <td className="px-2.5 py-2 max-w-[180px]">
                    <div className="font-medium text-foreground flex items-center gap-1 flex-wrap">
                      <span className="truncate max-w-[115px]" title={u.name}>{u.name}</span>
                      {u.is_admin ? <Badge className="text-[9px] px-1 py-0 bg-primary/20 text-primary border-primary/30" variant="outline">Owner</Badge> : null}
                    </div>
                    <div className="text-[10px] font-mono text-muted-foreground truncate" title={u.email}>{u.email}</div>
                  </td>
                  <td className="px-2 py-2"><StatusPill status={u.plan_id} /></td>
                  <td className="px-2 py-2"><StatusPill status={u.policies_accepted ? "accepted" : "pending"} /></td>
                  <td className="px-2 py-2"><StatusPill status={u.is_suspended ? "suspended" : "active"} /></td>
                  <td className="px-2 py-2 text-right font-mono">{u.active_sessions}</td>
                  <td className="px-2.5 py-2 text-right whitespace-nowrap">
                    <div className="inline-flex items-center gap-0.5">
                      <Button variant="ghost" size="sm" className="h-7 w-7 p-0" title="View details" onClick={() => openDetail(u.id)}>
                        <Eye className="h-3.5 w-3.5" />
                      </Button>
                      <Button variant="ghost" size="sm" className="h-7 w-7 p-0" title="Edit user / Paper cash / Live override" onClick={() => openEdit(u)}>
                        <Pencil className="h-3.5 w-3.5 text-primary" />
                      </Button>
                      {!u.is_admin ? (
                        <>
                          <Button variant="ghost" size="sm" className="h-7 w-7 p-0" title="Force logout all sessions" onClick={() => setLogoutTarget(u)}>
                            <LogOut className="h-3.5 w-3.5 text-muted-foreground" />
                          </Button>
                          <Button
                            variant="outline"
                            size="sm"
                            className="h-7 w-7 p-0"
                            title={u.is_suspended ? "Reactivate" : "Suspend"}
                            onClick={() => setStatusTarget(u)}
                          >
                            {u.is_suspended ? (
                              <CheckCircle2 className="h-3.5 w-3.5 text-[hsl(var(--up))]" />
                            ) : (
                              <Ban className="h-3.5 w-3.5 text-[hsl(var(--down))]" />
                            )}
                          </Button>
                          <Button variant="ghost" size="sm" className="h-7 w-7 p-0" title="Delete account" onClick={() => setDeleteTarget(u)}>
                            <Trash2 className="h-3.5 w-3.5 text-[hsl(var(--down))]" />
                          </Button>
                        </>
                      ) : null}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* User Detail Modal */}
      <Dialog open={Boolean(detail) || detailBusy} onOpenChange={(o) => !o && setDetail(null)}>
        <DialogContent className="max-w-2xl max-h-[85vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>{detail?.user?.name || "Loading user…"}</DialogTitle>
          </DialogHeader>
          {detailBusy && !detail ? (
            <LoadingBlock />
          ) : detail ? (
            <div className="space-y-4 text-xs">
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
                <Info label="Email" value={detail.user.email} mono />
                <Info label="Role" value={detail.user.role} />
                <Info label="Provider" value={detail.user.provider} />
                <Info label="2FA Enabled" value={detail.user.two_factor_enabled ? "Yes" : "No"} />
                <Info label="Plan" value={detail.subscription?.plan_id || "free"} />
                <Info label="AI Trader" value={detail.ai_trader_status || "None"} />
              </div>
              <div className="rounded-lg border border-border bg-background/40 p-3 space-y-1.5">
                <div className="font-semibold text-foreground">Policy Acceptance History ({detail.policy_history.length})</div>
                {detail.policy_history.length ? (
                  detail.policy_history.map((p) => (
                    <div key={p.id} className="flex flex-wrap justify-between gap-2 text-[11px] font-mono text-muted-foreground">
                      <span>v{p.policy_version} · {p.source}</span>
                      <span>{fmtDateTime(p.accepted_at)} · {p.ip}</span>
                    </div>
                  ))
                ) : (
                  <div className="text-muted-foreground">No acceptance recorded yet.</div>
                )}
              </div>
              <div className="rounded-lg border border-border bg-background/40 p-3 space-y-1.5">
                <div className="font-semibold text-foreground">Admin Audit Events ({detail.audit_history.length})</div>
                {detail.audit_history.length ? (
                  detail.audit_history.slice(0, 6).map((a) => (
                    <div key={a.id} className="flex flex-wrap justify-between gap-2 text-[11px] text-muted-foreground">
                      <span className="font-mono text-foreground">{a.action}</span>
                      <span>{a.reason || "—"} ({fmtDateTime(a.created_at)})</span>
                    </div>
                  ))
                ) : (
                  <div className="text-muted-foreground">No admin actions logged on this account.</div>
                )}
              </div>
            </div>
          ) : null}
        </DialogContent>
      </Dialog>

      <StepUpDialog
        open={Boolean(statusTarget)}
        title={statusTarget?.is_suspended ? "Reactivate User Account" : "Suspend User Account"}
        description={
          statusTarget?.is_suspended
            ? `Restore access for ${statusTarget?.email}.`
            : `Suspending ${statusTarget?.email} immediately revokes all active JWT sessions and blocks login.`
        }
        twoFactorEnabled={twoFactorEnabled}
        busy={mutBusy}
        confirmLabel={statusTarget?.is_suspended ? "Reactivate" : "Suspend User"}
        onClose={() => setStatusTarget(null)}
        onConfirm={confirmStatus}
      />

      <StepUpDialog
        open={Boolean(editTarget)}
        title="Owner Edit User Controls"
        description={`Update profile/controls for ${editTarget?.email}. Paper cash affects ONLY the simulated sandbox, never real ledgers.`}
        twoFactorEnabled={twoFactorEnabled}
        busy={mutBusy}
        confirmLabel="Save Changes"
        onClose={() => setEditTarget(null)}
        onConfirm={confirmEdit}
      >
        <div className="space-y-2.5 text-xs">
          <div>
            <Label>Display Name</Label>
            <Input value={editName} onChange={(e) => setEditName(e.target.value)} className="mt-1 h-8" />
          </div>
          <div>
            <Label>Live Trading Override</Label>
            <select
              value={editLiveOverride}
              onChange={(e) => setEditLiveOverride(e.target.value)}
              className="mt-1 flex h-8 w-full rounded-md border border-input bg-background px-2.5 text-xs text-foreground"
            >
              <option value="default">Default (KYC Gate Enforced)</option>
              <option value="allow">Owner Allow</option>
              <option value="deny">Owner Deny (Lock Live Trading)</option>
            </select>
          </div>
          <div>
            <Label>Set Simulated Paper Cash (USDT — optional)</Label>
            <Input
              type="number"
              min={0}
              max={10000000}
              step="any"
              value={editPaperCash}
              onChange={(e) => setEditPaperCash(e.target.value)}
              placeholder="Leave blank to keep current"
              className="mt-1 h-8 font-mono"
            />
          </div>
        </div>
      </StepUpDialog>

      <StepUpDialog
        open={Boolean(logoutTarget)}
        title="Force Logout User"
        description={`Immediately revokes all active JWT sessions for ${logoutTarget?.email}.`}
        twoFactorEnabled={twoFactorEnabled}
        busy={mutBusy}
        confirmLabel="Revoke All Sessions"
        onClose={() => setLogoutTarget(null)}
        onConfirm={confirmLogout}
      />

      <StepUpDialog
        open={Boolean(deleteTarget)}
        title="Permanently Delete User Account"
        description={`Deletes ${deleteTarget?.email} and dependent records. Irreversible and logged in admin_audit_logs.`}
        twoFactorEnabled={twoFactorEnabled}
        busy={mutBusy}
        confirmLabel="Delete Account"
        onClose={() => setDeleteTarget(null)}
        onConfirm={confirmDelete}
      />
    </div>
  );
}

export function AdminPoliciesSection({ data, loading, error, onRefresh }) {
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("all");
  const [exporting, setExporting] = useState(false);

  if (loading && !data) return <LoadingBlock />;
  if (error) return <ErrorBlock message={error} onRetry={onRefresh} />;

  const sum = data?.summary || {};
  const rows = (data?.records || []).filter((r) => {
    const q = search.trim().toLowerCase();
    if (q && !r.email.toLowerCase().includes(q) && !String(r.name).toLowerCase().includes(q)) return false;
    if (filter !== "all" && r.status !== filter) return false;
    return true;
  });

  const exportCsv = async () => {
    setExporting(true);
    try {
      const res = await api.get("/admin/policies/export-csv", { responseType: "blob" });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = `signalforge-policy-acceptances-${data?.policy_version || "latest"}.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      toast.success("Policy acceptance CSV downloaded");
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to export CSV"));
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="space-y-4" data-testid="admin-policies-section">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
        <StatCard label="Policy Version" value={`v${data?.policy_version || "—"}`} sub="Required for all users" icon={FileCheck2} />
        <StatCard label="Users Accepted" value={sum.accepted ?? 0} sub={`${sum.audit_records_total ?? 0} audit record(s)`} tone="up" />
        <StatCard label="Pending Acceptance" value={sum.pending ?? 0} sub="Blocked at login gate" tone={sum.pending > 0 ? "warn" : "up"} />
        <StatCard label="Compliance Rate" value={`${sum.compliance_pct ?? 0}%`} sub={`of ${sum.total_users ?? 0} registered user(s)`} />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative w-64">
            <Search className="h-4 w-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" />
            <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search user email/name…" className="pl-9 h-9" />
          </div>
          {["all", "accepted", "pending"].map((f) => (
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
        <Button variant="outline" size="sm" onClick={exportCsv} disabled={exporting} data-testid="admin-policies-export-btn">
          <Download className="h-3.5 w-3.5 mr-1.5" /> {exporting ? "Exporting…" : "Export CSV"}
        </Button>
      </div>

      {!rows.length ? (
        <EmptyState message="No policy acceptance records matched your filter." />
      ) : (
        <div className="rounded-xl border border-border bg-card overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="border-b border-border bg-muted/20 text-muted-foreground uppercase text-[10px] tracking-wider">
              <tr>
                <th className="text-left px-4 py-3">User</th>
                <th className="text-left px-3 py-3">Status</th>
                <th className="text-left px-3 py-3">Version</th>
                <th className="text-left px-3 py-3">Consents</th>
                <th className="text-left px-3 py-3">Source</th>
                <th className="text-left px-3 py-3">IP Address</th>
                <th className="text-right px-4 py-3">Accepted At</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {rows.map((r) => (
                <tr key={r.user_id} className="hover:bg-muted/20">
                  <td className="px-4 py-3">
                    <div className="font-medium text-foreground">{r.name}</div>
                    <div className="text-[11px] font-mono text-muted-foreground">{r.email}</div>
                  </td>
                  <td className="px-3 py-3"><StatusPill status={r.status} /></td>
                  <td className="px-3 py-3 font-mono">{r.policy_version ? `v${r.policy_version}` : "—"}</td>
                  <td className="px-3 py-3">
                    <div className="flex flex-wrap gap-1 font-mono text-[10px]">
                      <Badge variant="outline" className={r.terms_accepted ? "text-[hsl(var(--up))] border-[hsl(var(--up))]/30" : "text-muted-foreground"}>Terms</Badge>
                      <Badge variant="outline" className={r.privacy_accepted ? "text-[hsl(var(--up))] border-[hsl(var(--up))]/30" : "text-muted-foreground"}>Privacy</Badge>
                      <Badge variant="outline" className={r.security_accepted ? "text-[hsl(var(--up))] border-[hsl(var(--up))]/30" : "text-muted-foreground"}>Security</Badge>
                      <Badge variant="outline" className={r.risk_acknowledged ? "text-[hsl(var(--up))] border-[hsl(var(--up))]/30" : "text-muted-foreground"}>Risk</Badge>
                    </div>
                  </td>
                  <td className="px-3 py-3 font-mono text-muted-foreground">{r.source || "—"}</td>
                  <td className="px-3 py-3 font-mono text-muted-foreground">{r.ip || "—"}</td>
                  <td className="px-4 py-3 text-right font-mono text-muted-foreground whitespace-nowrap">{fmtDateTime(r.accepted_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function Info({ label, value, mono }) {
  return (
    <div className="rounded-lg border border-border/70 bg-background/40 p-2.5">
      <div className="text-[10px] uppercase text-muted-foreground">{label}</div>
      <div className={`text-foreground font-medium truncate mt-0.5 ${mono ? "font-mono text-[11px]" : ""}`}>{value || "—"}</div>
    </div>
  );
}
