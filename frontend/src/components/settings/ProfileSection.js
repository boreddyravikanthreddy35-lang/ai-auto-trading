import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { User as UserIcon, LogOut, MonitorSmartphone, Trash2, KeyRound, ShieldAlert, Download, ShieldOff } from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { SectionCard, InfoStat, Spinner, parseUserAgent } from "./shared";

export default function ProfileSection({ onNavigateSection }) {
  const { user, signOut, refresh } = useAuth();
  const [name, setName] = useState(user?.name || "");
  const [savingProfile, setSavingProfile] = useState(false);
  const [sessions, setSessions] = useState([]);
  const [sessionsLoading, setSessionsLoading] = useState(true);
  const [showAllSessions, setShowAllSessions] = useState(false);
  const [revokingOthers, setRevokingOthers] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [confirmEmail, setConfirmEmail] = useState("");
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    setName(user?.name || "");
  }, [user?.name]);

  const loadSessions = async () => {
    setSessionsLoading(true);
    try {
      const { data } = await api.get("/auth/sessions");
      setSessions(data.sessions || []);
    } catch {
      setSessions([]);
    } finally {
      setSessionsLoading(false);
    }
  };

  useEffect(() => {
    loadSessions();
  }, []);

  const saveProfile = async (e) => {
    e.preventDefault();
    if (!name.trim()) return toast.error("Display name cannot be empty");
    setSavingProfile(true);
    try {
      await api.patch("/auth/profile", { name: name.trim() });
      await refresh();
      toast.success("Profile updated");
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to update profile"));
    } finally {
      setSavingProfile(false);
    }
  };

  const revokeSession = async (sid) => {
    try {
      await api.delete(`/auth/sessions/${sid}`);
      toast.success("Session revoked");
      loadSessions();
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to revoke session"));
    }
  };

  const revokeOtherSessions = async () => {
    setRevokingOthers(true);
    try {
      const { data } = await api.post("/auth/sessions/revoke-others");
      toast.success(`Revoked ${data?.revoked_count ?? 0} other session(s)`);
      loadSessions();
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to revoke other sessions"));
    } finally {
      setRevokingOthers(false);
    }
  };

  const exportAccountData = () => {
    const payload = {
      exported_at: new Date().toISOString(),
      profile: {
        id: user?.id,
        name: user?.name,
        email: user?.email,
        provider: user?.provider,
        role: user?.role || (user?.is_admin ? "super_admin" : "user"),
        two_factor_enabled: Boolean(user?.two_factor_enabled),
        created_at: user?.created_at,
      },
      active_sessions: sessions.map((s) => ({
        device: parseUserAgent(s.user_agent),
        ip: s.ip,
        provider: s.provider,
        is_current: Boolean(s.is_current),
        created_at: s.created_at,
      })),
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "signalforge-account-data.json";
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.URL.revokeObjectURL(url);
    toast.success("Downloaded account data JSON");
  };

  const logoutAll = async () => {
    if (!window.confirm("Sign out from ALL devices including this browser?")) return;
    try {
      await api.post("/auth/logout-all");
      toast.success("Signed out from all devices");
      signOut();
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to sign out all devices"));
    }
  };

  const handleDeleteAccount = async () => {
    if (confirmEmail.trim().toLowerCase() !== String(user?.email || "").toLowerCase()) {
      return toast.error("Type your exact account email to confirm deletion");
    }
    setDeleting(true);
    try {
      await api.delete("/auth/account", { data: { confirm_email: confirmEmail.trim() } });
      toast.success("Account deleted permanently");
      signOut();
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to delete account"));
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="space-y-5">
      <SectionCard
        icon={UserIcon}
        title="Profile & Account"
        description="View identity details, edit your profile, and manage active device sessions."
        badge={
          <Badge variant="outline" className="uppercase font-mono text-[11px]">
            {user?.provider || "EMAIL"}
          </Badge>
        }
        testId="settings-profile-section"
      >
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <InfoStat label="Name" value={user?.name || "—"} valueClass="text-sm font-sans text-foreground break-words" />
          <InfoStat label="Email" value={user?.email || "—"} valueClass="text-xs font-mono text-foreground break-all" />
          <InfoStat label="Auth Provider" value={(user?.provider || "email").toUpperCase()} valueClass="text-sm text-primary" />
          <InfoStat
            label="Member Since"
            value={user?.created_at ? new Date(user.created_at).toLocaleDateString() : "—"}
            valueClass="text-sm text-foreground"
          />
        </div>

        <form onSubmit={saveProfile} className="grid grid-cols-1 sm:grid-cols-[1fr_auto] gap-3 items-end pt-1">
          <div>
            <Label htmlFor="profile-name">Display Name</Label>
            <Input
              id="profile-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Your name"
              className="mt-1"
              data-testid="profile-name-input"
            />
          </div>
          <Button type="submit" disabled={savingProfile} data-testid="profile-save-btn">
            {savingProfile ? <><Spinner className="mr-2 h-3.5 w-3.5" /> Saving…</> : "Save Profile"}
          </Button>
        </form>

        <div className="flex flex-wrap gap-2 pt-2 border-t border-border/60">
          <Button variant="outline" size="sm" onClick={() => onNavigateSection?.("security")}>
            <KeyRound className="h-3.5 w-3.5 mr-1.5" /> Change Password / 2FA
          </Button>
          <Button variant="outline" size="sm" onClick={exportAccountData} data-testid="export-my-data-btn">
            <Download className="h-3.5 w-3.5 mr-1.5" /> Export My Data (JSON)
          </Button>
          <Button variant="outline" size="sm" onClick={signOut} data-testid="settings-logout-btn">
            <LogOut className="h-3.5 w-3.5 mr-1.5" /> Sign Out
          </Button>
          <Button variant="outline" size="sm" onClick={logoutAll} data-testid="settings-logout-all-btn">
            <LogOut className="h-3.5 w-3.5 mr-1.5" /> Sign Out All Devices
          </Button>
        </div>
      </SectionCard>

      <SectionCard
        icon={MonitorSmartphone}
        title="Active Sessions"
        description="Devices currently authenticated with your SignalForge account."
        badge={
          <div className="flex items-center gap-2">
            {sessions.filter((s) => !s.is_current).length > 0 ? (
              <Button
                variant="outline"
                size="sm"
                onClick={revokeOtherSessions}
                disabled={revokingOthers}
                className="h-7 text-xs"
                data-testid="revoke-other-sessions-btn"
              >
                {revokingOthers ? <Spinner className="mr-1.5" /> : <ShieldOff className="h-3.5 w-3.5 mr-1.5" />}
                Revoke Other Sessions
              </Button>
            ) : null}
            <Badge variant="outline" className="font-mono text-xs">{sessions.length} active</Badge>
          </div>
        }
      >
        {sessionsLoading ? (
          <div className="text-xs text-muted-foreground flex items-center gap-2">
            <Spinner /> Loading sessions…
          </div>
        ) : !sessions.length ? (
          <div className="text-xs text-muted-foreground">
            Current browser session active. Sign in again to record device session fingerprints.
          </div>
        ) : (
          <div className="space-y-2">
            {(showAllSessions ? sessions : sessions.slice(0, 5)).map((s) => (
              <div
                key={s.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border/70 bg-background/40 px-3.5 py-2.5 text-xs"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-medium text-foreground" title={s.user_agent || ""}>
                      {parseUserAgent(s.user_agent)}
                    </span>
                    {s.is_current ? (
                      <Badge variant="outline" className="text-[10px] border-primary/40 text-primary">
                        Current
                      </Badge>
                    ) : null}
                  </div>
                  <div className="text-muted-foreground font-mono mt-0.5">
                    IP: {s.ip || "—"} · Provider: {(s.provider || "email").toUpperCase()} ·{" "}
                    {s.created_at ? new Date(s.created_at).toLocaleString() : ""}
                  </div>
                </div>
                {!s.is_current ? (
                  <Button variant="ghost" size="sm" onClick={() => revokeSession(s.id)}>
                    Revoke
                  </Button>
                ) : null}
              </div>
            ))}
            {sessions.length > 5 ? (
              <div className="pt-1">
                <Button
                  variant="ghost"
                  size="sm"
                  className="text-xs text-primary"
                  onClick={() => setShowAllSessions((v) => !v)}
                >
                  {showAllSessions ? "Show fewer sessions" : `Show all ${sessions.length} sessions`}
                </Button>
              </div>
            ) : null}
          </div>
        )}
      </SectionCard>

      <SectionCard
        icon={ShieldAlert}
        title="Danger Zone — Delete Account"
        description="Permanently remove your profile, API keys, settings, watchlists, and bot configurations."
        accent
      >
        <Button
          variant="destructive"
          size="sm"
          onClick={() => setDeleteOpen(true)}
          data-testid="open-delete-account-btn"
        >
          <Trash2 className="h-3.5 w-3.5 mr-1.5" /> Delete Account
        </Button>

        <Dialog open={deleteOpen} onOpenChange={setDeleteOpen}>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Delete your SignalForge account?</DialogTitle>
              <DialogDescription>
                This action is irreversible. All saved exchange keys, settings, bots, alerts, and session tokens will be deleted permanently.
              </DialogDescription>
            </DialogHeader>
            <div className="space-y-2 py-2">
              <Label>Type <span className="font-mono text-foreground">{user?.email}</span> to confirm</Label>
              <Input
                value={confirmEmail}
                onChange={(e) => setConfirmEmail(e.target.value)}
                placeholder={user?.email}
                className="font-mono text-xs"
              />
            </div>
            <DialogFooter>
              <Button variant="outline" onClick={() => setDeleteOpen(false)}>Cancel</Button>
              <Button variant="destructive" onClick={handleDeleteAccount} disabled={deleting}>
                {deleting ? <><Spinner className="mr-2" /> Deleting…</> : "Confirm Permanent Delete"}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      </SectionCard>
    </div>
  );
}
