import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { Shield, Lock, KeyRound, History, LogOut } from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Textarea } from "@/components/ui/textarea";
import { SectionCard, ToggleRow, InfoStat, Spinner, parseUserAgent } from "./shared";

export default function SecuritySection({ security, securitySummary, onSaved }) {
  const { user, signOut, refresh } = useAuth();
  const [secAlerts, setSecAlerts] = useState(security?.security_alerts_enabled !== false);
  const [ipText, setIpText] = useState((security?.ip_whitelist || []).join("\n"));
  const [savingSec, setSavingSec] = useState(false);

  // Password change
  const [curPw, setCurPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const [confirmPw, setConfirmPw] = useState("");
  const [changingPw, setChangingPw] = useState(false);

  // 2FA TOTP
  const [setupData, setSetupData] = useState(null);
  const [totpCode, setTotpCode] = useState("");
  const [backupCodes, setBackupCodes] = useState([]);
  const [disableCode, setDisableCode] = useState("");
  const [busy2fa, setBusy2fa] = useState(false);

  // Login activity
  const [activity, setActivity] = useState([]);

  useEffect(() => {
    if (security) {
      setSecAlerts(security.security_alerts_enabled !== false);
      setIpText((security.ip_whitelist || []).join("\n"));
    }
  }, [security]);

  useEffect(() => {
    api.get("/auth/login-activity")
      .then(({ data }) => setActivity(data.activity || []))
      .catch(() => setActivity([]));
  }, []);

  const saveSecurity = async () => {
    setSavingSec(true);
    try {
      const ips = ipText.split(/[\n,\s]+/).map((s) => s.trim()).filter(Boolean);
      await api.put("/settings/security", {
        security_alerts_enabled: secAlerts,
        ip_whitelist: ips,
      });
      toast.success("Security & IP whitelist settings saved");
      await onSaved?.();
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to save security settings"));
    } finally {
      setSavingSec(false);
    }
  };

  const handlePasswordChange = async (e) => {
    e.preventDefault();
    if (newPw.length < 8) return toast.error("New password must be at least 8 characters");
    if (newPw !== confirmPw) return toast.error("Passwords do not match");
    setChangingPw(true);
    try {
      const { data } = await api.post("/auth/change-password", {
        current_password: curPw,
        new_password: newPw,
      });
      if (data.token) localStorage.setItem("sf_token", data.token);
      setCurPw(""); setNewPw(""); setConfirmPw("");
      toast.success("Password updated; older device sessions invalidated");
      await refresh();
    } catch (err) {
      toast.error(getErrorMessage(err, "Password update failed"));
    } finally {
      setChangingPw(false);
    }
  };

  const start2faSetup = async () => {
    setBusy2fa(true);
    setBackupCodes([]);
    try {
      const { data } = await api.post("/auth/2fa/setup");
      setSetupData(data);
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to initialize 2FA"));
    } finally {
      setBusy2fa(false);
    }
  };

  const enable2fa = async () => {
    setBusy2fa(true);
    try {
      const { data } = await api.post("/auth/2fa/enable", { code: totpCode.trim() });
      setBackupCodes(data.backup_codes || []);
      setSetupData(null);
      setTotpCode("");
      await refresh();
      toast.success("Two-Factor Authentication enabled!");
    } catch (err) {
      toast.error(getErrorMessage(err, "Invalid 2FA code"));
    } finally {
      setBusy2fa(false);
    }
  };

  const disable2fa = async () => {
    if (!disableCode.trim()) return toast.error("Enter a 6-digit 2FA code, backup code, or password");
    setBusy2fa(true);
    try {
      await api.post("/auth/2fa/disable", { code: disableCode.trim(), password: disableCode.trim() });
      setDisableCode("");
      await refresh();
      toast.success("2FA disabled");
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to disable 2FA"));
    } finally {
      setBusy2fa(false);
    }
  };

  const logoutAll = async () => {
    if (!window.confirm("Invalidate ALL active sessions across every device?")) return;
    try {
      await api.post("/auth/logout-all");
      toast.success("All sessions revoked");
      signOut();
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to revoke sessions"));
    }
  };

  return (
    <div className="space-y-5">
      <SectionCard
        icon={Shield}
        title="Security & Privacy"
        description="Two-factor authentication, password security, API encryption, IP whitelist, and login audit trail."
        badge={
          <Badge variant="outline" className={user?.two_factor_enabled ? "text-[hsl(var(--up))] border-[hsl(var(--up))]/40" : "text-[hsl(var(--warning))] border-[hsl(var(--warning))]/40"}>
            {user?.two_factor_enabled ? "2FA Active" : "2FA Not Enabled"}
          </Badge>
        }
        testId="settings-security-section"
      >
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <InfoStat label="Credential Encryption" value="Fernet AEAD" sub={securitySummary?.encryption || "AES-128-CBC + HMAC-SHA256"} valueClass="text-sm text-[hsl(var(--up))]" />
          <InfoStat label="Active Sessions" value={securitySummary?.active_sessions ?? 1} sub="Server-verified JWTs" />
          <InfoStat label="Two-Factor Auth" value={user?.two_factor_enabled ? "ENABLED" : "OFF"} sub="RFC 6238 TOTP" valueClass={user?.two_factor_enabled ? "text-[hsl(var(--up))]" : "text-[hsl(var(--warning))]"} />
        </div>

        {/* 2FA Block */}
        <div className="rounded-xl border border-border bg-background/35 p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="font-semibold text-sm flex items-center gap-2">
                <Lock className="h-4 w-4 text-primary" /> Two-Factor Authentication (TOTP)
              </div>
              <div className="text-xs text-muted-foreground">Protect your account using Google Authenticator, Authy, or 1Password.</div>
            </div>
            {!user?.two_factor_enabled ? (
              <Button size="sm" onClick={start2faSetup} disabled={busy2fa} data-testid="setup-2fa-btn">
                {busy2fa ? <Spinner /> : "Enable 2FA"}
              </Button>
            ) : null}
          </div>

          {setupData ? (
            <div className="space-y-3 rounded-lg border border-primary/30 bg-primary/5 p-3 text-xs">
              <div className="text-foreground font-medium">{setupData.instructions}</div>
              <div>
                <span className="text-muted-foreground">Manual Secret Key:</span>
                <div className="font-mono text-sm text-primary bg-background/70 rounded px-2.5 py-1.5 mt-1 select-all break-all">
                  {setupData.secret}
                </div>
              </div>
              <div className="flex flex-wrap gap-2 items-center">
                <Input value={totpCode} onChange={(e) => setTotpCode(e.target.value)} placeholder="6-digit code" className="max-w-[160px] font-mono text-xs" maxLength={6} />
                <Button size="sm" onClick={enable2fa} disabled={busy2fa}>Verify &amp; Activate</Button>
                <Button size="sm" variant="ghost" onClick={() => setSetupData(null)}>Cancel</Button>
              </div>
            </div>
          ) : null}

          {backupCodes.length > 0 ? (
            <div className="rounded-lg border border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/8 p-3 text-xs space-y-2">
              <div className="font-semibold text-foreground">Save these single-use backup codes now (shown once):</div>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 font-mono">
                {backupCodes.map((c) => (
                  <div key={c} className="rounded bg-background/70 px-2 py-1 text-center">{c}</div>
                ))}
              </div>
            </div>
          ) : null}

          {user?.two_factor_enabled ? (
            <div className="flex flex-wrap gap-2 items-center pt-1">
              <Input value={disableCode} onChange={(e) => setDisableCode(e.target.value)} placeholder="6-digit code / backup code" className="max-w-[240px] font-mono text-xs" />
              <Button size="sm" variant="destructive" onClick={disable2fa} disabled={busy2fa}>Disable 2FA</Button>
            </div>
          ) : null}
        </div>

        {/* Password change */}
        <form onSubmit={handlePasswordChange} className="rounded-xl border border-border bg-background/35 p-4 space-y-3">
          <div className="font-semibold text-sm flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-primary" /> Password Management
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <Label className="block whitespace-nowrap">Current Password</Label>
              <Input type="password" value={curPw} onChange={(e) => setCurPw(e.target.value)} placeholder="For email accounts" className="mt-1 text-xs" />
            </div>
            <div>
              <Label>New Password (min 8 chars)</Label>
              <Input type="password" value={newPw} onChange={(e) => setNewPw(e.target.value)} placeholder="••••••••" className="mt-1 text-xs" />
            </div>
            <div>
              <Label>Confirm New Password</Label>
              <Input type="password" value={confirmPw} onChange={(e) => setConfirmPw(e.target.value)} placeholder="••••••••" className="mt-1 text-xs" />
            </div>
          </div>
          <div className="flex justify-between items-center flex-wrap gap-2">
            <Button type="button" variant="outline" size="sm" onClick={logoutAll}>
              <LogOut className="h-3.5 w-3.5 mr-1.5" /> Logout All Devices
            </Button>
            <Button type="submit" size="sm" disabled={changingPw}>
              {changingPw ? <><Spinner className="mr-1.5" /> Updating…</> : "Update Password"}
            </Button>
          </div>
        </form>

        {/* IP Whitelist + Security Alerts */}
        <div className="space-y-3">
          <ToggleRow
            label="Security Notifications"
            description="Notify immediately on new logins, password changes, or API permission warnings"
            checked={secAlerts}
            onCheckedChange={setSecAlerts}
          />
          <div>
            <Label>Allowed IP Whitelist (one IPv4 or CIDR per line)</Label>
            <Textarea
              rows={3}
              value={ipText}
              onChange={(e) => setIpText(e.target.value)}
              placeholder={"203.0.113.10\n198.51.100.0/24"}
              className="mt-1 font-mono text-xs"
            />
          </div>
          <div className="flex justify-end">
            <Button size="sm" onClick={saveSecurity} disabled={savingSec} data-testid="save-security-btn">
              {savingSec ? <><Spinner className="mr-1.5" /> Saving…</> : "Save Security Settings"}
            </Button>
          </div>
        </div>
      </SectionCard>

      <SectionCard
        icon={History}
        title="Login Activity History"
        description="Recent authentication events recorded for your account."
      >
        {!activity.length ? (
          <div className="text-xs text-muted-foreground">No login events recorded yet. Events populate automatically on each sign-in.</div>
        ) : (
          <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
            {activity.map((ev) => (
              <div key={ev.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border/60 bg-background/35 px-3 py-2 text-xs">
                <div className="min-w-0">
                  <span className="font-mono text-foreground">{ev.ip || "unknown"}</span>
                  <span className="text-muted-foreground" title={ev.user_agent || ""}>
                    {" "}· {(ev.provider || "email").toUpperCase()} · {parseUserAgent(ev.user_agent)}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  <Badge variant="outline" className={ev.status === "success" ? "text-[hsl(var(--up))]" : "text-[hsl(var(--danger))]"}>
                    {ev.status}
                  </Badge>
                  <span className="font-mono text-muted-foreground">
                    {ev.created_at ? new Date(ev.created_at).toLocaleString() : ""}
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}
      </SectionCard>
    </div>
  );
}
