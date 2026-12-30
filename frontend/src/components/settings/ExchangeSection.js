import React, { useState } from "react";
import { toast } from "sonner";
import {
  Key, Shield, PlugZap, CheckCircle2, XCircle, Plus, Trash2, Star, AlertTriangle, Lock,
} from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { SectionCard, Spinner } from "./shared";

const EXCHANGE_ORDER = [
  {
    id: "binance_spot",
    name: "SignalForge Global Spot",
    category: "Spot Live",
    requiresPassphrase: false,
    docsUrl: "https://www.binance.com/en/my/settings/api-management",
    hint: "Sign in → Profile → API Management → Create API (enable Reading + Spot Trading, keep Withdrawals OFF).",
  },
  {
    id: "binance_testnet",
    name: "SignalForge Testnet",
    category: "Free Sandbox",
    requiresPassphrase: false,
    docsUrl: "https://testnet.binance.vision/",
    hint: "Sign in with GitHub → Generate HMAC_SHA256 Key → copy API Key & Secret (no real money required).",
  },
  {
    id: "binance_futures",
    name: "SignalForge Futures",
    category: "Futures (Optional)",
    requiresPassphrase: false,
    docsUrl: "https://www.binance.com/en/my/settings/api-management",
    hint: "API Management → enable Reading + Futures only (keep Withdrawals OFF; IP restrict recommended).",
  },
  {
    id: "coindcx",
    name: "SignalForge India Spot",
    category: "India INR/Spot",
    requiresPassphrase: false,
    docsUrl: "https://coindcx.com/api-dashboard",
    hint: "Sign in → Profile → API Dashboard → Create API Key → copy Key & Secret (Trade only, Withdrawals OFF).",
  },
  {
    id: "bybit",
    name: "SignalForge Global Pro",
    category: "Unified V5",
    requiresPassphrase: false,
    docsUrl: "https://www.bybit.com/app/user/api-management",
    hint: "Account → API → Create New Key → System-generated → Read-Write Spot/Derivatives (Withdrawals OFF).",
  },
  {
    id: "okx",
    name: "SignalForge Global V5",
    category: "V5 Spot",
    requiresPassphrase: true,
    docsUrl: "https://www.okx.com/account/my-api",
    hint: "Profile → API → Create V5 API Key → set your Passphrase → Read + Trade (Withdraw OFF).",
  },
  {
    id: "kucoin",
    name: "SignalForge Spot Plus",
    category: "Spot V2",
    requiresPassphrase: true,
    docsUrl: "https://www.kucoin.com/account/api",
    hint: "Profile → API Management → Create API → set Passphrase → General + Spot Trade (Transfer/Withdraw OFF).",
  },
];

export default function ExchangeSection({ exchanges, onRefresh }) {
  const keys = exchanges?.keys || [];
  const [selectedExchange, setSelectedExchange] = useState("binance_testnet");
  const [label, setLabel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [apiSecret, setApiSecret] = useState("");
  const [passphrase, setPassphrase] = useState("");
  const [expiresAt, setExpiresAt] = useState("");
  const [ipListText, setIpListText] = useState("");
  const [withdrawalsDisabled, setWithdrawalsDisabled] = useState(true);
  const [setAsDefault, setSetAsDefault] = useState(false);
  const [saving, setSaving] = useState(false);
  const [testingId, setTestingId] = useState("");
  const [lastTestMap, setLastTestMap] = useState({});

  const exMeta = EXCHANGE_ORDER.find((e) => e.id === selectedExchange) || EXCHANGE_ORDER[0];

  const handleAddKey = async (e) => {
    e.preventDefault();
    if (!label.trim() || !apiKey.trim() || !apiSecret.trim()) {
      return toast.error("Label, API key, and API secret are required");
    }
    if (!withdrawalsDisabled) {
      return toast.error("Confirm withdrawals are disabled on this API key before connecting");
    }
    if (exMeta.requiresPassphrase && !passphrase.trim()) {
      return toast.error(`${exMeta.name} requires an API passphrase`);
    }
    setSaving(true);
    try {
      const ipWhitelist = ipListText
        .split(/[\s,]+/)
        .map((s) => s.trim())
        .filter(Boolean);
      await api.post("/settings/exchanges", {
        exchange: selectedExchange,
        label: label.trim(),
        api_key: apiKey.trim(),
        api_secret: apiSecret.trim(),
        passphrase: passphrase.trim(),
        enabled: true,
        is_default: setAsDefault,
        withdrawals_disabled: true,
        expires_at: expiresAt || null,
        ip_whitelist: ipWhitelist,
      });
      toast.success(`${exMeta.name} API key encrypted & saved`);
      setLabel("");
      setApiKey("");
      setApiSecret("");
      setPassphrase("");
      setExpiresAt("");
      setIpListText("");
      await onRefresh?.();
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to save API key"));
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async (k) => {
    setTestingId(k.id);
    try {
      const { data } = await api.post(`/settings/exchanges/${k.id}/test`);
      setLastTestMap((prev) => ({ ...prev, [k.id]: data.result }));
      if (data.result?.status === "ok") {
        if (data.result.warning) toast.warning(data.result.warning);
        else toast.success(`${k.exchange_name} authenticated successfully`);
      } else if (data.result?.status === "geo_restricted") {
        toast.error(`${k.exchange_name} is geo-restricted from this region`);
      } else {
        toast.error(`${k.exchange_name}: ${data.result?.error || "Connection failed"}`);
      }
      await onRefresh?.();
    } catch (err) {
      toast.error(getErrorMessage(err, "API test failed"));
    } finally {
      setTestingId("");
    }
  };

  const toggleEnabled = async (k, val) => {
    try {
      await api.patch(`/settings/exchanges/${k.id}`, { enabled: val });
      toast.success(`${k.label} ${val ? "enabled" : "disabled"}`);
      await onRefresh?.();
    } catch (err) {
      toast.error(getErrorMessage(err, "Update failed"));
    }
  };

  const markDefault = async (k) => {
    try {
      await api.post(`/settings/exchanges/${k.id}/default`);
      toast.success(`${k.label} set as default exchange`);
      await onRefresh?.();
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to set default"));
    }
  };

  const removeKey = async (k) => {
    if (!window.confirm(`Disconnect and permanently delete API key "${k.label}"?`)) return;
    try {
      await api.delete(`/settings/exchanges/${k.id}`);
      toast.success("API key disconnected & deleted");
      await onRefresh?.();
    } catch (err) {
      toast.error(getErrorMessage(err, "Delete failed"));
    }
  };

  return (
    <div className="space-y-5">
      <SectionCard
        icon={Key}
        title="Multi-Exchange API Integrations"
        description="Connect your own Spot, Testnet, Futures, or India INR exchange API keys with encrypted backend storage."
        badge={
          <Badge variant="outline" className="text-[hsl(var(--up))] border-[hsl(var(--up))]/40 gap-1">
            <Lock className="h-3 w-3" /> Fernet Encrypted
          </Badge>
        }
        testId="settings-exchanges-section"
      >
        <div className="flex items-start gap-2.5 rounded-lg border border-primary/30 bg-primary/5 p-3 text-xs text-muted-foreground">
          <Shield className="h-4 w-4 text-primary shrink-0 mt-0.5" />
          <div>
            API keys &amp; secrets are <strong className="text-foreground">encrypted at rest on the backend</strong> and are never returned to the browser after saving. Always create Trade-Only keys with <strong className="text-foreground">Withdrawals disabled</strong>. Connection tests execute real signed REST calls — never simulated statuses.
          </div>
        </div>

        {/* Supported Exchange Tiles */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
          {EXCHANGE_ORDER.map((ex) => {
            const count = keys.filter((k) => k.exchange === ex.id).length;
            const okCount = keys.filter((k) => k.exchange === ex.id && k.last_test_status === "ok").length;
            const active = selectedExchange === ex.id;
            return (
              <button
                key={ex.id}
                type="button"
                onClick={() => setSelectedExchange(ex.id)}
                className={`rounded-lg border p-2.5 text-left transition-colors ${
                  active
                    ? "border-primary bg-primary/10"
                    : "border-border bg-background/40 hover:bg-muted/40"
                }`}
              >
                <div className="text-xs font-semibold text-foreground leading-snug">{ex.name}</div>
                <div className="text-[10px] text-muted-foreground mt-0.5">{ex.category}</div>
                <div className="mt-1.5 text-[10px] font-mono">
                  {okCount > 0 ? (
                    <span className="text-[hsl(var(--up))]">{okCount} connected</span>
                  ) : count > 0 ? (
                    <span className="text-primary">{count} saved</span>
                  ) : (
                    <span className="text-muted-foreground">Not linked</span>
                  )}
                </div>
              </button>
            );
          })}
        </div>

        {/* Selected Connector Key Setup Guide */}
        <div className="rounded-lg border border-border bg-muted/20 p-3 flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="space-y-0.5 min-w-0">
            <div className="font-semibold text-foreground">Where to find your {exMeta.name} API key:</div>
            <div className="text-muted-foreground">{exMeta.hint}</div>
          </div>
          <a
            href={exMeta.docsUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center px-3 py-1.5 rounded-md border border-primary/40 bg-primary/10 text-primary font-medium hover:bg-primary/20 whitespace-nowrap shrink-0"
          >
            Open API Key Console ↗
          </a>
        </div>

        {/* Add API Key Form */}
        <form onSubmit={handleAddKey} className="rounded-xl border border-border/80 bg-background/35 p-4 space-y-3.5">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <div className="text-sm font-semibold flex items-center gap-2">
              <Plus className="h-4 w-4 text-primary" /> Add New Exchange API Key
            </div>
            <div className="w-52">
              <Select value={selectedExchange} onValueChange={setSelectedExchange}>
                <SelectTrigger className="h-8 text-xs"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {EXCHANGE_ORDER.map((ex) => (
                    <SelectItem key={ex.id} value={ex.id}>{ex.name}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <Label>Key Label</Label>
              <Input value={label} onChange={(e) => setLabel(e.target.value)} placeholder={`e.g. Primary ${exMeta.name}`} className="mt-1 text-xs" data-testid="exchange-label-input" />
            </div>
            <div>
              <Label>Optional Expiry Date (for Alerts)</Label>
              <Input type="date" value={expiresAt} onChange={(e) => setExpiresAt(e.target.value)} className="mt-1 text-xs font-mono" />
            </div>
            <div>
              <Label>API Key</Label>
              <Input value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder={`Paste ${exMeta.name} API key`} className="mt-1 font-mono text-xs" autoComplete="off" data-testid="exchange-key-input" />
            </div>
            <div>
              <Label>API Secret</Label>
              <Input type="password" value={apiSecret} onChange={(e) => setApiSecret(e.target.value)} placeholder="Paste API secret (never shown again)" className="mt-1 font-mono text-xs" autoComplete="new-password" data-testid="exchange-secret-input" />
            </div>
            {exMeta.requiresPassphrase ? (
              <div>
                <Label>{exMeta.name} Passphrase</Label>
                <Input type="password" value={passphrase} onChange={(e) => setPassphrase(e.target.value)} placeholder="API Passphrase" className="mt-1 font-mono text-xs" autoComplete="new-password" />
              </div>
            ) : null}
            <div className={exMeta.requiresPassphrase ? "" : "sm:col-span-2"}>
              <Label>IP Whitelist (optional, comma-separated IPv4/CIDR)</Label>
              <Input value={ipListText} onChange={(e) => setIpListText(e.target.value)} placeholder="e.g. 203.0.113.10, 198.51.100.0/24" className="mt-1 font-mono text-xs" />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <div className="flex flex-wrap items-center gap-4 text-xs">
              <label className="flex items-center gap-2 cursor-pointer">
                <Checkbox checked={withdrawalsDisabled} onCheckedChange={(v) => setWithdrawalsDisabled(Boolean(v))} />
                <span className="text-foreground">I confirm withdrawal permissions are disabled</span>
              </label>
              <label className="flex items-center gap-2 cursor-pointer">
                <Checkbox checked={setAsDefault} onCheckedChange={(v) => setSetAsDefault(Boolean(v))} />
                <span className="text-muted-foreground">Set as default exchange</span>
              </label>
            </div>
            <Button type="submit" disabled={saving} data-testid="exchange-save-btn">
              {saving ? <><Spinner className="mr-2" /> Encrypting &amp; Saving…</> : "Save Encrypted Key"}
            </Button>
          </div>
        </form>

        {/* Connected Keys List */}
        <div className="space-y-3">
          <div className="text-xs uppercase tracking-wider text-muted-foreground">
            Saved Exchange Accounts ({keys.length})
          </div>
          {!keys.length ? (
            <div className="rounded-lg border border-dashed border-border p-5 text-center text-xs text-muted-foreground">
              No exchange API keys connected yet. Add one above to test connectivity &amp; verify permissions.
            </div>
          ) : (
            keys.map((k) => {
              const liveTest = lastTestMap[k.id];
              const perms = liveTest?.permissions || k.permissions || {};
              const status = liveTest?.status || k.last_test_status || "untested";
              const expAlert = k.expiry_alert;
              return (
                <div
                  key={k.id}
                  className="rounded-xl border border-border bg-background/40 p-4 space-y-3"
                  data-testid={`exchange-key-row-${k.exchange}`}
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold text-sm text-foreground">{k.label}</span>
                        <Badge variant="outline" className="text-[10px] font-mono">{k.exchange_name}</Badge>
                        {k.is_default ? (
                          <Badge variant="outline" className="text-[10px] border-primary/50 text-primary">
                            <Star className="h-2.5 w-2.5 mr-1" /> Default
                          </Badge>
                        ) : null}
                        <Badge
                          variant="outline"
                          className={
                            status === "ok"
                              ? "text-[hsl(var(--up))] border-[hsl(var(--up))]/40"
                              : status === "geo_restricted" || status === "auth_error" || status === "error"
                                ? "text-[hsl(var(--danger))] border-[hsl(var(--danger))]/40"
                                : "text-muted-foreground"
                          }
                        >
                          {status === "ok" ? "Connected" : status === "untested" ? "Untested" : status.replace("_", " ")}
                        </Badge>
                      </div>
                      <div className="text-xs font-mono text-muted-foreground mt-1">
                        Key: {k.api_key_masked || "••••••••"} · Secret: <span className="text-[hsl(var(--up))]">Encrypted</span>
                        {k.has_passphrase ? " · Passphrase: Encrypted" : ""}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <Switch checked={Boolean(k.enabled)} onCheckedChange={(val) => toggleEnabled(k, val)} />
                      {!k.is_default ? (
                        <Button variant="outline" size="sm" onClick={() => markDefault(k)}>
                          Set Default
                        </Button>
                      ) : null}
                      <Button variant="outline" size="sm" disabled={testingId === k.id} onClick={() => handleTest(k)}>
                        {testingId === k.id ? <><Spinner className="mr-1.5" /> Testing…</> : <><PlugZap className="h-3.5 w-3.5 mr-1.5" /> Test API</>}
                      </Button>
                      <Button variant="ghost" size="icon" onClick={() => removeKey(k)} title="Disconnect key">
                        <Trash2 className="h-4 w-4 text-[hsl(var(--danger))]" />
                      </Button>
                    </div>
                  </div>

                  {/* Permission flags & expiry alerts */}
                  <div className="flex flex-wrap gap-2 text-[11px]">
                    {perms.read != null ? (
                      <Badge variant="outline" className={perms.read ? "text-[hsl(var(--up))]" : "text-muted-foreground"}>
                        Read: {perms.read ? "Yes" : "No"}
                      </Badge>
                    ) : null}
                    {perms.spot_trade != null ? (
                      <Badge variant="outline" className={perms.spot_trade ? "text-[hsl(var(--up))]" : "text-muted-foreground"}>
                        Spot Trade: {perms.spot_trade ? "Yes" : "No"}
                      </Badge>
                    ) : null}
                    {perms.withdrawals_enabled === true ? (
                      <Badge variant="outline" className="text-[hsl(var(--danger))] border-[hsl(var(--danger))]/50">
                        <AlertTriangle className="h-3 w-3 mr-1" /> Withdrawals ENABLED (Blocked)
                      </Badge>
                    ) : (
                      <Badge variant="outline" className="text-[hsl(var(--up))] border-[hsl(var(--up))]/40">
                        <CheckCircle2 className="h-3 w-3 mr-1" /> Withdrawals Disabled
                      </Badge>
                    )}
                    {perms.ip_restricted === true ? (
                      <Badge variant="outline" className="text-primary">IP Restricted</Badge>
                    ) : null}
                    {expAlert ? (
                      <Badge
                        variant="outline"
                        className={
                          expAlert.level === "expired"
                            ? "text-[hsl(var(--danger))] border-[hsl(var(--danger))]/50"
                            : expAlert.level === "warning"
                              ? "text-[hsl(var(--warning))] border-[hsl(var(--warning))]/50"
                              : "text-muted-foreground"
                        }
                      >
                        {expAlert.message}
                      </Badge>
                    ) : null}
                  </div>

                  {(liveTest?.error || k.last_test_error) && status !== "ok" ? (
                    <div className="flex items-start gap-2 rounded-lg border border-[hsl(var(--danger))]/30 bg-[hsl(var(--danger))]/5 p-2.5 text-xs text-muted-foreground">
                      <XCircle className="h-3.5 w-3.5 text-[hsl(var(--danger))] shrink-0 mt-0.5" />
                      <span className="break-words">{liveTest?.error || k.last_test_error}</span>
                    </div>
                  ) : null}

                  {liveTest?.account?.balances?.length ? (
                    <div className="text-xs font-mono text-muted-foreground">
                      Verified balances: {liveTest.account.balances.slice(0, 6).map((b) => `${b.asset}=${b.free}`).join(" · ")}
                    </div>
                  ) : null}
                </div>
              );
            })
          )}
        </div>
      </SectionCard>
    </div>
  );
}
