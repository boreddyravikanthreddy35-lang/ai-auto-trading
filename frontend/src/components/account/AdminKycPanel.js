import React, { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  Eye,
  FileText,
  KeyRound,
  Lock,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  X,
  XCircle,
} from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";

function Flag({ ok, label }) {
  return (
    <span
      className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[9px] font-mono border ${
        ok
          ? "text-[hsl(var(--up))] border-[hsl(var(--up))]/35 bg-[hsl(var(--up))]/10"
          : "text-muted-foreground border-border bg-muted/30"
      }`}
    >
      {ok ? <CheckCircle2 className="h-2.5 w-2.5" /> : <XCircle className="h-2.5 w-2.5" />}
      {label}
    </span>
  );
}

const STATUS_BADGE = {
  KYC_APPROVED: "text-[hsl(var(--up))] border-[hsl(var(--up))]/40 bg-[hsl(var(--up))]/10",
  ACCOUNT_ACTIVE: "text-[hsl(var(--up))] border-[hsl(var(--up))]/40 bg-[hsl(var(--up))]/10",
  VERIFICATION_IN_PROGRESS: "text-primary border-primary/40 bg-primary/10",
  ADDITIONAL_INFO_REQUIRED: "text-[hsl(var(--warning))] border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10",
  KYC_PENDING: "text-[hsl(var(--warning))] border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10",
  KYC_REJECTED: "text-[hsl(var(--down))] border-[hsl(var(--down))]/40 bg-[hsl(var(--down))]/10",
  ACCOUNT_SUSPENDED: "text-[hsl(var(--down))] border-[hsl(var(--down))]/40 bg-[hsl(var(--down))]/10",
};

function fmtTs(val) {
  if (!val) return "—";
  return String(val).slice(0, 19).replace("T", " ");
}

export function AdminKycPanel({ twoFactorEnabled = false }) {
  const [data, setData] = useState(null);
  const [providers, setProviders] = useState(null);
  const [audits, setAudits] = useState(null);
  const [subTab, setSubTab] = useState("queue");
  const [loading, setLoading] = useState(false);
  const [reasonNote, setReasonNote] = useState("");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");

  // Gated Document & Activity Inspection state
  const [gateTarget, setGateTarget] = useState(null);
  const [gateReason, setGateReason] = useState("");
  const [gateAck, setGateAck] = useState(false);
  const [gateConfirm, setGateConfirm] = useState("");
  const [gateTotp, setGateTotp] = useState("");
  const [gateBusy, setGateBusy] = useState(false);
  const [inspected, setInspected] = useState(null);
  const [drawerTab, setDrawerTab] = useState("documents");
  const [drawerReason, setDrawerReason] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [qRes, pRes, aRes] = await Promise.allSettled([
        api.get("/trading-account/admin/kyc-queue"),
        api.get("/trading-account/admin/providers"),
        api.get("/trading-account/admin/audit-logs"),
      ]);
      if (qRes.status === "fulfilled" && qRes.value?.data) {
        setData(qRes.value.data);
      } else if (qRes.status === "rejected") {
        toast.error(getErrorMessage(qRes.reason, "Failed to load KYC queue"));
      }
      if (pRes.status === "fulfilled" && pRes.value?.data) {
        setProviders(pRes.value.data);
      }
      if (aRes.status === "fulfilled" && aRes.value?.data) {
        setAudits(aRes.value.data);
      }
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to load admin KYC console"));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  // Auto-lock inspected document view after TTL expires
  useEffect(() => {
    if (!inspected?.access_grant?.ttl_seconds) return undefined;
    const ms = Number(inspected.access_grant.ttl_seconds) * 1000;
    const timer = setTimeout(() => {
      setInspected(null);
      toast.info("Document inspection session auto-locked for security.");
    }, ms);
    return () => clearTimeout(timer);
  }, [inspected]);

  const openGate = (acct) => {
    setGateTarget(acct);
    setGateReason("");
    setGateAck(false);
    setGateConfirm("");
    setGateTotp("");
    setDrawerTab("documents");
  };

  const closeAllInspection = () => {
    setGateTarget(null);
    setInspected(null);
    setDrawerReason("");
  };

  const submitInspect = async (e) => {
    e.preventDefault();
    if (!gateTarget) return;
    if (gateReason.trim().length < 10) {
      toast.error("Enter a compliance review reason (at least 10 characters).");
      return;
    }
    if (!gateAck) {
      toast.error("Acknowledge confidentiality and audit logging first.");
      return;
    }
    if (gateConfirm.trim().toUpperCase() !== "CONFIRM") {
      toast.error('Type "CONFIRM" to authorize audited document access.');
      return;
    }
    if (twoFactorEnabled && !gateTotp.trim()) {
      toast.error("Enter your 6-digit authenticator code (2FA required).");
      return;
    }
    setGateBusy(true);
    try {
      const { data: res } = await api.post(
        `/trading-account/admin/${gateTarget.user_id}/documents/inspect`,
        {
          reason: gateReason.trim(),
          acknowledge_confidentiality: true,
          confirm_text: gateConfirm.trim(),
          totp_code: gateTotp.trim(),
        }
      );
      setInspected(res);
      setGateTarget(null);
      toast.success("Audited compliance inspection unlocked (15m session).");
      load();
    } catch (err) {
      toast.error(getErrorMessage(err, "Document access denied by security policy."));
    } finally {
      setGateBusy(false);
    }
  };

  const review = async (userId, decision, explicitReason = "") => {
    const finalReason =
      String(explicitReason || reasonNote).trim() ||
      (decision === "REQUEST_ADDITIONAL_INFO"
        ? "Additional authorized provider verification required."
        : decision === "REJECT"
          ? "Verification did not satisfy compliance checks."
          : decision === "SUSPEND"
            ? "Account suspended pending compliance investigation."
            : "");
    try {
      const { data: res } = await api.post(`/trading-account/admin/${userId}/review`, {
        decision,
        reason: finalReason,
      });
      toast.success(`Compliance action logged: ${decision}`);
      setReasonNote("");
      setDrawerReason("");
      if (inspected?.account?.user_id === userId && res?.account) {
        setInspected((prev) =>
          prev
            ? {
                ...prev,
                account: { ...prev.account, ...res.account },
              }
            : prev
        );
      }
      load();
    } catch (e) {
      toast.error(getErrorMessage(e, "Review action blocked by verification gate"));
    }
  };

  const c = data?.counts || {};
  const accounts = useMemo(() => {
    const list = data?.accounts || [];
    const q = search.trim().toLowerCase();
    return list.filter((a) => {
      if (statusFilter !== "ALL" && a.kyc_status !== statusFilter) return false;
      if (!q) return true;
      return (
        String(a.trading_account_id || "").toLowerCase().includes(q) ||
        String(a.account_holder_name || "").toLowerCase().includes(q) ||
        String(a.pan_masked || "").toLowerCase().includes(q) ||
        String(a.email || "").toLowerCase().includes(q)
      );
    });
  }, [data?.accounts, search, statusFilter]);

  const readiness = providers?.readiness || {};

  return (
    <div className="space-y-4" data-testid="admin-kyc-console">
      {/* Header & sub-navigation */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="font-display font-semibold flex items-center gap-2 text-base">
          <ShieldCheck className="h-4 w-4 text-primary" /> Administrator KYC &amp; Compliance Console
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-border bg-background p-0.5 text-xs">
            {[
              { id: "queue", label: "Review Queue" },
              { id: "providers", label: "Providers" },
              { id: "audit", label: "Audit & Consent Logs" },
            ].map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => setSubTab(t.id)}
                data-testid={`admin-kyc-subtab-${t.id}`}
                className={`px-2.5 py-1 rounded ${
                  subTab === t.id ? "bg-primary text-primary-foreground font-medium" : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>
          <Button size="sm" variant="outline" onClick={load} disabled={loading}>
            <RefreshCw className={`h-3.5 w-3.5 mr-1.5 ${loading ? "animate-spin" : ""}`} /> Refresh
          </Button>
        </div>
      </div>

      {/* Compliance Notice */}
      <div className="rounded-xl border border-primary/25 bg-primary/5 p-3 text-xs text-muted-foreground">
        <strong className="text-foreground">Privacy &amp; Compliance Guard:</strong> Viewing user document metadata or activity requires an explicit review reason, confidentiality acknowledgment, <span className="font-mono text-foreground">CONFIRM</span> step-up{twoFactorEnabled ? ", and live 2FA code" : ""}. Raw 12-digit Aadhaar numbers, DigiLocker passwords, Aadhaar OTPs, and unencrypted PDFs are never stored.
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-2 md:grid-cols-6 gap-3 text-xs">
        <Stat label="Registered Users" value={c.total_registered_users ?? 0} />
        <Stat label="Verified Accounts" value={c.verified_accounts ?? 0} cls="text-[hsl(var(--up))]" />
        <Stat label="Pending KYC" value={c.pending_kyc ?? 0} cls="text-[hsl(var(--warning))]" />
        <Stat label="Doc References" value={c.document_references ?? 0} cls="text-primary" />
        <Stat label="Consent Records" value={c.consent_records ?? 0} cls="text-primary" />
        <Stat label="Suspended" value={c.suspended_accounts ?? 0} cls="text-[hsl(var(--down))]" />
      </div>

      {subTab === "queue" ? (
        <div className="space-y-3">
          {/* Controls bar */}
          <div className="rounded-lg border border-border bg-card p-3 flex flex-wrap items-center gap-2 text-xs">
            <div className="relative flex-1 min-w-[200px] max-w-xs">
              <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 top-2.5" />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search ID, holder, masked PAN…"
                className="h-8 pl-8 text-xs"
              />
            </div>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="h-8 rounded-md border border-border bg-background px-2 text-xs"
              aria-label="Filter by KYC status"
            >
              <option value="ALL">All Statuses</option>
              <option value="KYC_PENDING">KYC Pending</option>
              <option value="VERIFICATION_IN_PROGRESS">Verification In Progress</option>
              <option value="ADDITIONAL_INFO_REQUIRED">Additional Info Required</option>
              <option value="KYC_APPROVED">KYC Approved</option>
              <option value="ACCOUNT_ACTIVE">Account Active</option>
              <option value="KYC_REJECTED">Rejected</option>
              <option value="ACCOUNT_SUSPENDED">Suspended</option>
            </select>
            <Input
              value={reasonNote}
              onChange={(e) => setReasonNote(e.target.value)}
              placeholder="Optional review reason / note for next action…"
              className="h-8 text-xs max-w-xs ml-auto"
            />
          </div>

          <div className="rounded-lg border border-border bg-background/60 px-3 py-2 flex items-center gap-2 text-[11px] text-muted-foreground">
            <Lock className="h-3.5 w-3.5 text-primary shrink-0" />
            <span>
              <strong className="text-foreground">Hard Bypass Protection:</strong> Approve / Activate actions stay strictly blocked on both UI and backend until Email, Mobile OTP, Production DigiLocker, PAN, and Liveness checks pass.
            </span>
          </div>

          {/* Queue Table */}
          <div className="rounded-xl border border-border bg-card overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="border-b border-border bg-background/40 text-muted-foreground text-left">
                <tr>
                  <th className="py-2.5 px-3">Account ID</th>
                  <th className="py-2.5 px-3">Holder (Masked)</th>
                  <th className="py-2.5 px-3">Provider Checks</th>
                  <th className="py-2.5 px-3">Docs &amp; Activity</th>
                  <th className="py-2.5 px-3">Status</th>
                  <th className="py-2.5 px-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {accounts.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="py-8 text-center text-muted-foreground">
                      No matching trading accounts found.
                    </td>
                  </tr>
                ) : (
                  accounts.map((a) => {
                    const missing = a.missing_requirements || [];
                    const canApprove = missing.length === 0;
                    return (
                      <tr key={a.user_id} className="border-b border-border/50 align-top hover:bg-muted/15">
                        <td className="py-2.5 px-3 font-mono text-primary whitespace-nowrap">{a.trading_account_id}</td>
                        <td className="py-2.5 px-3">
                          <div className="font-medium text-foreground">{a.account_holder_name}</div>
                          <div className="text-[10px] text-muted-foreground font-mono">
                            PAN: {a.pan_masked || "—"} · Mobile: {a.mobile_masked || "—"}
                          </div>
                        </td>
                        <td className="py-2.5 px-3 space-y-1">
                          <div className="flex flex-wrap gap-1 max-w-[260px]">
                            <Flag ok={a.email_verified} label="Email" />
                            <Flag ok={a.mobile_verified} label="Mobile" />
                            <Flag ok={a.digilocker_verified} label="DigiLocker" />
                            <Flag ok={a.pan_verified} label="PAN" />
                            <Flag ok={a.liveness_verified} label="Liveness" />
                          </div>
                          {missing.length > 0 ? (
                            <div className="text-[10px] text-[hsl(var(--warning))] flex items-center gap-1">
                              <AlertCircle className="h-3 w-3 shrink-0" /> {missing.length} check(s) incomplete
                            </div>
                          ) : null}
                        </td>
                        <td className="py-2.5 px-3 whitespace-nowrap">
                          <div className="text-[10px] font-mono text-muted-foreground mb-1">
                            {a.documents_count ?? 0} doc(s) · {a.activity_count ?? 0} event(s)
                          </div>
                          <Button
                            size="sm"
                            variant="outline"
                            className="h-7 text-[11px] border-primary/40 text-primary hover:bg-primary/10"
                            onClick={() => openGate(a)}
                            data-testid={`inspect-docs-btn-${a.trading_account_id}`}
                          >
                            <Eye className="h-3 w-3 mr-1" /> View Docs &amp; Activity
                          </Button>
                        </td>
                        <td className="py-2.5 px-3">
                          <Badge variant="outline" className={`text-[10px] font-mono ${STATUS_BADGE[a.kyc_status] || ""}`}>
                            {a.kyc_status}
                          </Badge>
                        </td>
                        <td className="py-2.5 px-3 text-right whitespace-nowrap space-x-1">
                          <Button
                            size="sm"
                            variant="outline"
                            className="h-7 text-[11px]"
                            disabled={!canApprove}
                            title={canApprove ? "Sign off compliance review" : `Blocked: ${missing.join("; ")}`}
                            onClick={() => review(a.user_id, "APPROVE")}
                          >
                            Approve
                          </Button>
                          <Button size="sm" variant="outline" className="h-7 text-[11px]" onClick={() => review(a.user_id, "REQUEST_ADDITIONAL_INFO")}>
                            Req Info
                          </Button>
                          <Button size="sm" variant="outline" className="h-7 text-[11px]" onClick={() => review(a.user_id, "REJECT")}>
                            Reject
                          </Button>
                          <Button size="sm" variant="destructive" className="h-7 text-[11px]" onClick={() => review(a.user_id, "SUSPEND")}>
                            Suspend
                          </Button>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      {subTab === "providers" ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
          <div className="rounded-xl border border-border bg-card p-4 space-y-2">
            <div className="font-semibold flex items-center justify-between">
              <span>DigiLocker OAuth 2.0 / PKCE</span>
              <Badge variant="outline" className={readiness.digilocker?.configured ? "text-[hsl(var(--up))]" : "text-[hsl(var(--warning))]"}>
                {readiness.digilocker?.configured ? `Configured (${readiness.digilocker.environment})` : "Provider Required"}
              </Badge>
            </div>
            <div className="font-mono text-[11px] text-muted-foreground break-all">
              Endpoint: {readiness.digilocker?.authorize_endpoint || "—"}
            </div>
            {readiness.digilocker?.missing_env?.length ? (
              <div className="text-[11px] text-[hsl(var(--warning))]">
                Missing backend env: {readiness.digilocker.missing_env.join(", ")}
              </div>
            ) : null}
          </div>

          <div className="rounded-xl border border-border bg-card p-4 space-y-2">
            <div className="font-semibold flex items-center justify-between">
              <span>Authorized KYC / PAN / Liveness Provider</span>
              <Badge variant="outline" className={readiness.kyc_provider?.configured ? "text-[hsl(var(--up))]" : "text-[hsl(var(--warning))]"}>
                {readiness.kyc_provider?.configured ? readiness.kyc_provider.provider_name : "Provider Required"}
              </Badge>
            </div>
            {readiness.kyc_provider?.missing_env?.length ? (
              <div className="text-[11px] text-[hsl(var(--warning))]">
                Missing backend env: {readiness.kyc_provider.missing_env.join(", ")}
              </div>
            ) : null}
          </div>

          <div className="rounded-xl border border-border bg-card p-4 space-y-2">
            <div className="font-semibold flex items-center justify-between">
              <span>SMS OTP Provider</span>
              <Badge variant="outline" className={readiness.sms_otp?.configured ? "text-[hsl(var(--up))]" : "text-[hsl(var(--warning))]"}>
                {readiness.sms_otp?.configured ? readiness.sms_otp.provider : "Provider Required"}
              </Badge>
            </div>
            <div className="text-[11px] text-muted-foreground">Secrets remain strictly server-side in backend environment variables.</div>
          </div>

          <div className="rounded-xl border border-border bg-card p-4 space-y-2">
            <div className="font-semibold flex items-center justify-between">
              <span>Field Encryption Key (ENCRYPTION_KEY)</span>
              <Badge variant="outline" className={readiness.encryption_key_configured ? "text-[hsl(var(--up))]" : "text-[hsl(var(--warning))]"}>
                {readiness.encryption_key_configured ? "Configured" : "Derived Fallback Active"}
              </Badge>
            </div>
            <div className="text-[11px] text-muted-foreground">Set dedicated Fernet ENCRYPTION_KEY in production before storing live customer data.</div>
          </div>
        </div>
      ) : null}

      {subTab === "audit" ? (
        <div className="space-y-4">
          <div className="rounded-xl border border-border bg-card overflow-x-auto">
            <div className="px-4 py-2.5 border-b border-border text-xs font-semibold flex items-center gap-2">
              <FileText className="h-3.5 w-3.5 text-primary" /> Tamper-Evident KYC Audit Log (Hash-Chained)
            </div>
            <table className="w-full text-xs">
              <thead className="border-b border-border bg-background/40 text-muted-foreground text-left">
                <tr>
                  <th className="py-2 px-3">Timestamp</th>
                  <th className="py-2 px-3">Event</th>
                  <th className="py-2 px-3">Actor</th>
                  <th className="py-2 px-3">Env</th>
                  <th className="py-2 px-3">Hash</th>
                </tr>
              </thead>
              <tbody>
                {(audits?.audit_logs || []).length === 0 ? (
                  <tr><td colSpan={5} className="py-6 text-center text-muted-foreground">No audit entries yet.</td></tr>
                ) : (
                  (audits.audit_logs || []).slice(0, 40).map((l) => (
                    <tr key={l.id} className="border-b border-border/40 font-mono text-[11px]">
                      <td className="py-2 px-3 text-muted-foreground whitespace-nowrap">{fmtTs(l.created_at)}</td>
                      <td className="py-2 px-3 font-semibold">{l.event_type}</td>
                      <td className="py-2 px-3">{l.actor_email || l.actor_id || "SYSTEM"}</td>
                      <td className="py-2 px-3">{l.environment}</td>
                      <td className="py-2 px-3 text-muted-foreground">{String(l.entry_hash || "").slice(0, 12)}…</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          <div className="rounded-xl border border-border bg-card overflow-x-auto">
            <div className="px-4 py-2.5 border-b border-border text-xs font-semibold">Explicit Consent Records</div>
            <table className="w-full text-xs">
              <thead className="border-b border-border bg-background/40 text-muted-foreground text-left">
                <tr>
                  <th className="py-2 px-3">Time</th>
                  <th className="py-2 px-3">User</th>
                  <th className="py-2 px-3">Provider</th>
                  <th className="py-2 px-3">Scope</th>
                  <th className="py-2 px-3">Policy</th>
                </tr>
              </thead>
              <tbody>
                {(audits?.consents || []).length === 0 ? (
                  <tr><td colSpan={5} className="py-5 text-center text-muted-foreground">No consent records captured yet.</td></tr>
                ) : (
                  (audits.consents || []).slice(0, 30).map((cr) => (
                    <tr key={cr.id} className="border-b border-border/40 font-mono text-[11px]">
                      <td className="py-2 px-3 text-muted-foreground">{fmtTs(cr.consented_at)}</td>
                      <td className="py-2 px-3">{String(cr.user_id || "").slice(0, 10)}…</td>
                      <td className="py-2 px-3">{cr.provider}</td>
                      <td className="py-2 px-3 font-sans">{cr.scope}</td>
                      <td className="py-2 px-3">{cr.policy_version}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      {/* Modal 1: Access Requirements Gate before viewing documents & activity */}
      {gateTarget ? (
        <div
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
          data-testid="doc-access-gate-modal"
        >
          <form
            onSubmit={submitInspect}
            className="w-full max-w-lg rounded-xl border border-primary/40 bg-card p-5 space-y-4 shadow-2xl"
          >
            <div className="flex items-start justify-between gap-2">
              <div className="space-y-1">
                <div className="font-display font-semibold text-base flex items-center gap-2">
                  <Lock className="h-4 w-4 text-primary" /> Requirements to View Documents &amp; Activity
                </div>
                <div className="text-xs text-muted-foreground font-mono">
                  {gateTarget.trading_account_id} · {gateTarget.account_holder_name}
                </div>
              </div>
              <button type="button" onClick={closeAllInspection} className="text-muted-foreground hover:text-foreground" aria-label="Close">
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="rounded-lg border border-[hsl(var(--warning))]/35 bg-[hsl(var(--warning))]/10 p-3 text-[11px] text-muted-foreground space-y-1">
              <div className="font-semibold text-[hsl(var(--warning))] flex items-center gap-1.5">
                <ShieldAlert className="h-3.5 w-3.5" /> Mandatory Audited Access Controls
              </div>
              <ul className="list-disc pl-4 space-y-0.5">
                <li>Provide a specific compliance review reason (min 10 characters).</li>
                <li>Acknowledge confidentiality — access is hash-chained in KYC &amp; Admin audit logs.</li>
                <li>Complete step-up verification by typing <span className="font-mono text-foreground">CONFIRM</span>{twoFactorEnabled ? " and entering your live 2FA code" : ""}.</li>
                <li>Only masked metadata references are shown — raw Aadhaar &amp; PDFs are never stored.</li>
              </ul>
            </div>

            <div className="space-y-3 text-xs">
              <div>
                <label className="block text-[11px] text-muted-foreground mb-1">
                  1. Compliance Review Reason *
                </label>
                <Input
                  value={gateReason}
                  onChange={(e) => setGateReason(e.target.value)}
                  placeholder="e.g. Manual KYC compliance review for account onboarding"
                  className="h-9 text-xs"
                  data-testid="doc-gate-reason-input"
                  required
                />
                <div className="text-[10px] text-muted-foreground mt-0.5">
                  {gateReason.trim().length}/10 min characters
                </div>
              </div>

              <label className="flex items-start gap-2 rounded-lg border border-border bg-background/50 p-2.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={gateAck}
                  onChange={(e) => setGateAck(e.target.checked)}
                  className="mt-0.5"
                  data-testid="doc-gate-ack-checkbox"
                />
                <span className="text-[11px] text-muted-foreground">
                  2. I confirm this access is strictly for authorized KYC compliance review, and I accept that my identity, timestamp, IP, and reason will be permanently recorded in the audit log.
                </span>
              </label>

              <div>
                <label className="block text-[11px] text-muted-foreground mb-1">
                  3. Type <span className="font-mono text-foreground font-semibold">CONFIRM</span> to unlock (15-min session) *
                </label>
                <Input
                  value={gateConfirm}
                  onChange={(e) => setGateConfirm(e.target.value)}
                  placeholder="CONFIRM"
                  className="h-9 text-xs font-mono"
                  data-testid="doc-gate-confirm-input"
                  required
                />
              </div>

              {twoFactorEnabled ? (
                <div>
                  <label className="block text-[11px] text-muted-foreground mb-1">
                    4. 6-Digit Authenticator Code (2FA Enabled) *
                  </label>
                  <Input
                    value={gateTotp}
                    onChange={(e) => setGateTotp(e.target.value)}
                    placeholder="123456"
                    maxLength={8}
                    className="h-9 text-xs font-mono"
                    data-testid="doc-gate-totp-input"
                    required
                  />
                </div>
              ) : null}
            </div>

            <div className="flex items-center justify-end gap-2 pt-2 border-t border-border">
              <Button type="button" size="sm" variant="outline" onClick={closeAllInspection}>
                Cancel
              </Button>
              <Button
                type="submit"
                size="sm"
                disabled={gateBusy || gateReason.trim().length < 10 || !gateAck || gateConfirm.trim().toUpperCase() !== "CONFIRM"}
                data-testid="doc-gate-submit-btn"
              >
                {gateBusy ? (
                  <>
                    <RefreshCw className="h-3.5 w-3.5 mr-1.5 animate-spin" /> Verifying…
                  </>
                ) : (
                  <>
                    <Eye className="h-3.5 w-3.5 mr-1.5" /> Unlock Documents &amp; Activity
                  </>
                )}
              </Button>
            </div>
          </form>
        </div>
      ) : null}

      {/* Modal 2: Inspected User Documents & Activity Viewer */}
      {inspected ? (
        <div
          className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-3 md:p-6"
          data-testid="doc-inspector-modal"
        >
          <div className="w-full max-w-5xl max-h-[90vh] flex flex-col rounded-xl border border-primary/40 bg-card shadow-2xl overflow-hidden">
            {/* Header */}
            <div className="p-4 border-b border-border flex flex-wrap items-center justify-between gap-2 bg-background/60">
              <div className="space-y-0.5">
                <div className="font-display font-semibold text-base flex items-center gap-2 flex-wrap">
                  <ShieldCheck className="h-4 w-4 text-primary" />
                  <span>{inspected.account?.account_holder_name}</span>
                  <span className="font-mono text-xs text-primary">{inspected.account?.trading_account_id}</span>
                  <Badge variant="outline" className={`text-[10px] font-mono ${STATUS_BADGE[inspected.account?.kyc_status] || ""}`}>
                    {inspected.account?.kyc_status}
                  </Badge>
                </div>
                <div className="text-[11px] text-muted-foreground">
                  Audited access granted to <span className="font-mono text-foreground">{inspected.access_grant?.granted_to}</span> · Reason: <span className="text-foreground">{inspected.access_grant?.reason}</span> · Auto-locks in 15 min
                </div>
              </div>
              <Button size="sm" variant="outline" onClick={closeAllInspection}>
                <Lock className="h-3.5 w-3.5 mr-1.5" /> Lock &amp; Close
              </Button>
            </div>

            {/* Body (scrollable) */}
            <div className="flex-1 overflow-y-auto p-4 space-y-4 text-xs">
              <div className="rounded-lg border border-primary/25 bg-primary/5 p-2.5 text-[11px] text-muted-foreground">
                {inspected.document_storage_notice}
              </div>

              {/* Masked Profile Summary */}
              <div className="grid grid-cols-2 md:grid-cols-4 gap-2.5">
                <InfoTile label="Email" value={inspected.user_meta?.email || "—"} />
                <InfoTile label="Masked PAN" value={inspected.account?.pan_masked || "Not submitted"} mono />
                <InfoTile label="Masked Mobile" value={inspected.account?.mobile_masked || "Not provided"} mono />
                <InfoTile label="DOB (Masked)" value={inspected.account?.date_of_birth_masked || "—"} mono />
                <InfoTile
                  label="Address (Masked)"
                  value={
                    inspected.account?.residential_address_masked
                      ? `${inspected.account.residential_address_masked.city}, ${inspected.account.residential_address_masked.state} ${inspected.account.residential_address_masked.pincode}`
                      : "—"
                  }
                />
                <InfoTile label="DigiLocker Env" value={inspected.account?.digilocker_environment || "sandbox"} mono />
                <InfoTile label="Account Opened" value={fmtTs(inspected.user_meta?.created_at)} mono />
                <InfoTile label="Trading Counts" value={`${inspected.activity?.summary_counts?.deposits ?? 0} dep · ${inspected.activity?.summary_counts?.withdrawals ?? 0} wd · ${inspected.activity?.summary_counts?.spot_orders ?? 0} ord`} mono />
              </div>

              {/* Verification Checks */}
              <div className="rounded-lg border border-border bg-background/40 p-3 space-y-2">
                <div className="font-semibold text-xs">Mandatory Verification Status</div>
                <div className="flex flex-wrap gap-1.5">
                  <Flag ok={inspected.account?.email_verified} label="Email" />
                  <Flag ok={inspected.account?.mobile_verified} label="Mobile OTP" />
                  <Flag ok={inspected.account?.digilocker_verified} label="DigiLocker (Prod)" />
                  <Flag ok={inspected.account?.pan_verified} label="PAN Verified" />
                  <Flag ok={inspected.account?.liveness_verified} label="Selfie & Liveness" />
                </div>
                {(inspected.account?.missing_requirements || []).length > 0 ? (
                  <ul className="text-[11px] text-[hsl(var(--warning))] space-y-0.5 pt-1">
                    {inspected.account.missing_requirements.map((m, idx) => (
                      <li key={idx} className="flex items-start gap-1.5">
                        <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" /> {m}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <div className="text-[11px] text-[hsl(var(--up))]">All mandatory provider checks verified.</div>
                )}
              </div>

              {/* Drawer sub-tabs */}
              <div className="flex flex-wrap gap-1.5 border-b border-border pb-2">
                {[
                  { id: "documents", label: `Documents (${inspected.document_references?.length || 0})`, icon: FileText },
                  { id: "activity", label: `Activity (${inspected.activity?.audit_logs?.length || 0})`, icon: Activity },
                  { id: "consents", label: `Consents & Requests (${(inspected.consent_records?.length || 0) + (inspected.verification_requests?.length || 0)})`, icon: KeyRound },
                ].map((t) => {
                  const Icon = t.icon;
                  return (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => setDrawerTab(t.id)}
                      className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium ${
                        drawerTab === t.id ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground hover:bg-muted/40"
                      }`}
                    >
                      <Icon className="h-3.5 w-3.5" /> {t.label}
                    </button>
                  );
                })}
              </div>

              {drawerTab === "documents" ? (
                <div className="space-y-3">
                  <div className="rounded-lg border border-border overflow-x-auto">
                    <table className="w-full text-xs">
                      <thead className="border-b border-border bg-background/40 text-muted-foreground text-left">
                        <tr>
                          <th className="py-2 px-3">Type</th>
                          <th className="py-2 px-3">Document Name</th>
                          <th className="py-2 px-3">Issuer</th>
                          <th className="py-2 px-3">Masked URI</th>
                          <th className="py-2 px-3">Env</th>
                          <th className="py-2 px-3">Verified At</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(inspected.document_references || []).length === 0 ? (
                          <tr>
                            <td colSpan={6} className="py-6 text-center text-muted-foreground">
                              No provider-verified DigiLocker document metadata references recorded yet.
                            </td>
                          </tr>
                        ) : (
                          inspected.document_references.map((d) => (
                            <tr key={d.id} className="border-b border-border/40 font-mono text-[11px]">
                              <td className="py-2 px-3">{d.doc_type}</td>
                              <td className="py-2 px-3 font-sans">{d.doc_name || "—"}</td>
                              <td className="py-2 px-3 font-sans">{d.issuer || "—"}</td>
                              <td className="py-2 px-3 text-muted-foreground">{d.doc_uri_masked}</td>
                              <td className="py-2 px-3">{d.environment}</td>
                              <td className="py-2 px-3 text-muted-foreground">{fmtTs(d.verified_at)}</td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>

                  <div className="rounded-lg border border-border p-3 space-y-2">
                    <div className="font-semibold text-xs">Exchange API Connectors (Trade-Only Check — Zero Secrets Exposed)</div>
                    {(inspected.activity?.exchange_connectors || []).length === 0 ? (
                      <div className="text-muted-foreground">No exchange connectors linked yet.</div>
                    ) : (
                      <div className="flex flex-wrap gap-2">
                        {inspected.activity.exchange_connectors.map((e, i) => (
                          <Badge key={i} variant="outline" className="font-mono text-[10px]">
                            {e.exchange} · {e.environment} · test:{e.last_test_status} · {e.withdrawals_enabled ? "WITHDRAWALS ON (BLOCKED)" : "Trade-Only"}
                          </Badge>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              ) : null}

              {drawerTab === "activity" ? (
                <div className="space-y-3">
                  <div className="rounded-lg border border-border overflow-x-auto">
                    <div className="px-3 py-2 border-b border-border font-semibold bg-background/40">User KYC Audit Trail</div>
                    <table className="w-full text-xs">
                      <thead className="border-b border-border text-muted-foreground text-left">
                        <tr>
                          <th className="py-2 px-3">Time</th>
                          <th className="py-2 px-3">Event</th>
                          <th className="py-2 px-3">Actor</th>
                          <th className="py-2 px-3">Env</th>
                          <th className="py-2 px-3">Hash</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(inspected.activity?.audit_logs || []).length === 0 ? (
                          <tr><td colSpan={5} className="py-5 text-center text-muted-foreground">No KYC activity logged yet.</td></tr>
                        ) : (
                          inspected.activity.audit_logs.map((l) => (
                            <tr key={l.id} className="border-b border-border/40 font-mono text-[11px]">
                              <td className="py-2 px-3 text-muted-foreground whitespace-nowrap">{fmtTs(l.created_at)}</td>
                              <td className="py-2 px-3 font-semibold">{l.event_type}</td>
                              <td className="py-2 px-3">{l.actor_email}</td>
                              <td className="py-2 px-3">{l.environment}</td>
                              <td className="py-2 px-3 text-muted-foreground">{l.entry_hash_prefix}…</td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>

                  <div className="rounded-lg border border-border overflow-x-auto">
                    <div className="px-3 py-2 border-b border-border font-semibold bg-background/40">Compliance Reviews &amp; Admin Actions</div>
                    <table className="w-full text-xs">
                      <thead className="border-b border-border text-muted-foreground text-left">
                        <tr>
                          <th className="py-2 px-3">Time</th>
                          <th className="py-2 px-3">Action</th>
                          <th className="py-2 px-3">Admin</th>
                          <th className="py-2 px-3">Reason</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(inspected.activity?.admin_actions || []).length === 0 ? (
                          <tr><td colSpan={4} className="py-5 text-center text-muted-foreground">No admin actions recorded for this account yet.</td></tr>
                        ) : (
                          inspected.activity.admin_actions.map((a) => (
                            <tr key={a.id} className="border-b border-border/40 font-mono text-[11px]">
                              <td className="py-2 px-3 text-muted-foreground whitespace-nowrap">{fmtTs(a.created_at)}</td>
                              <td className="py-2 px-3 font-semibold">{a.action}</td>
                              <td className="py-2 px-3">{a.actor_email}</td>
                              <td className="py-2 px-3 font-sans">{a.reason || "—"}</td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>

                  <div className="rounded-lg border border-border p-3 space-y-1.5">
                    <div className="font-semibold">Recent Account Notifications</div>
                    {(inspected.activity?.notifications || []).length === 0 ? (
                      <div className="text-muted-foreground">No notifications yet.</div>
                    ) : (
                      inspected.activity.notifications.map((n) => (
                        <div key={n.id} className="flex items-center justify-between gap-2 text-[11px] border-b border-border/30 py-1">
                          <span className="truncate">{n.title}</span>
                          <span className="font-mono text-muted-foreground shrink-0">{fmtTs(n.created_at)}</span>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              ) : null}

              {drawerTab === "consents" ? (
                <div className="space-y-3">
                  <div className="rounded-lg border border-border overflow-x-auto">
                    <div className="px-3 py-2 border-b border-border font-semibold bg-background/40">Explicit Consent Records</div>
                    <table className="w-full text-xs">
                      <thead className="border-b border-border text-muted-foreground text-left">
                        <tr>
                          <th className="py-2 px-3">Time</th>
                          <th className="py-2 px-3">Provider</th>
                          <th className="py-2 px-3">Scope</th>
                          <th className="py-2 px-3">Policy</th>
                          <th className="py-2 px-3">Masked IP</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(inspected.consent_records || []).length === 0 ? (
                          <tr><td colSpan={5} className="py-5 text-center text-muted-foreground">No consent records captured yet.</td></tr>
                        ) : (
                          inspected.consent_records.map((cr) => (
                            <tr key={cr.id} className="border-b border-border/40 font-mono text-[11px]">
                              <td className="py-2 px-3 text-muted-foreground">{fmtTs(cr.consented_at)}</td>
                              <td className="py-2 px-3">{cr.provider}</td>
                              <td className="py-2 px-3 font-sans">{cr.scope}</td>
                              <td className="py-2 px-3">{cr.policy_version}</td>
                              <td className="py-2 px-3 text-muted-foreground">{cr.ip_masked}</td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>

                  <div className="rounded-lg border border-border overflow-x-auto">
                    <div className="px-3 py-2 border-b border-border font-semibold bg-background/40">Provider Verification Requests</div>
                    <table className="w-full text-xs">
                      <thead className="border-b border-border text-muted-foreground text-left">
                        <tr>
                          <th className="py-2 px-3">Created</th>
                          <th className="py-2 px-3">Provider</th>
                          <th className="py-2 px-3">Env</th>
                          <th className="py-2 px-3">Status</th>
                          <th className="py-2 px-3">Failure Reason</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(inspected.verification_requests || []).length === 0 ? (
                          <tr><td colSpan={5} className="py-5 text-center text-muted-foreground">No verification requests yet.</td></tr>
                        ) : (
                          inspected.verification_requests.map((vr) => (
                            <tr key={vr.id} className="border-b border-border/40 font-mono text-[11px]">
                              <td className="py-2 px-3 text-muted-foreground">{fmtTs(vr.created_at)}</td>
                              <td className="py-2 px-3">{vr.provider}</td>
                              <td className="py-2 px-3">{vr.environment}</td>
                              <td className="py-2 px-3">{vr.status}</td>
                              <td className="py-2 px-3 font-sans">{vr.failure_reason || "—"}</td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>
              ) : null}
            </div>

            {/* Inline Decision Footer */}
            <div className="p-3.5 border-t border-border bg-background/70 flex flex-wrap items-center gap-2">
              <Input
                value={drawerReason}
                onChange={(e) => setDrawerReason(e.target.value)}
                placeholder="Decision reason / audit note…"
                className="h-8 text-xs flex-1 min-w-[200px]"
              />
              <Button
                size="sm"
                variant="outline"
                disabled={(inspected.account?.missing_requirements || []).length > 0}
                title={
                  (inspected.account?.missing_requirements || []).length > 0
                    ? `Blocked: ${inspected.account.missing_requirements.join("; ")}`
                    : "Sign off compliance review"
                }
                onClick={() => review(inspected.account.user_id, "APPROVE", drawerReason)}
              >
                Approve
              </Button>
              <Button size="sm" variant="outline" onClick={() => review(inspected.account.user_id, "REQUEST_ADDITIONAL_INFO", drawerReason)}>
                Req Info
              </Button>
              <Button size="sm" variant="outline" onClick={() => review(inspected.account.user_id, "REJECT", drawerReason)}>
                Reject
              </Button>
              <Button size="sm" variant="destructive" onClick={() => review(inspected.account.user_id, "SUSPEND", drawerReason)}>
                Suspend
              </Button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function Stat({ label, value, cls = "text-foreground" }) {
  return (
    <div className="rounded-lg border border-border bg-card p-3">
      <div className="text-[10px] uppercase text-muted-foreground">{label}</div>
      <div className={`font-mono text-xl font-bold mt-1 ${cls}`}>{value}</div>
    </div>
  );
}

function InfoTile({ label, value, mono = false }) {
  return (
    <div className="rounded-lg border border-border bg-background/40 p-2.5">
      <div className="text-[10px] uppercase text-muted-foreground">{label}</div>
      <div className={`text-xs mt-0.5 truncate ${mono ? "font-mono" : ""}`}>{value}</div>
    </div>
  );
}
