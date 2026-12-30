import React, { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import {
  UserCheck, Copy, Download, ShieldCheck, ShieldAlert, Wallet, Bot as BotIcon,
  FileText, RefreshCw, KeyRound,
} from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { KycOnboardingForm } from "@/components/account/KycOnboardingForm";

const STATUS_BADGE = {
  KYC_APPROVED: "text-[hsl(var(--up))] border-[hsl(var(--up))]/40 bg-[hsl(var(--up))]/10",
  ACCOUNT_ACTIVE: "text-[hsl(var(--up))] border-[hsl(var(--up))]/40 bg-[hsl(var(--up))]/10",
  VERIFICATION_IN_PROGRESS: "text-primary border-primary/40 bg-primary/10",
  KYC_PENDING: "text-[hsl(var(--warning))] border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10",
  REGISTRATION_PENDING: "text-[hsl(var(--warning))] border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10",
  KYC_REJECTED: "text-[hsl(var(--down))] border-[hsl(var(--down))]/40 bg-[hsl(var(--down))]/10",
  ACCOUNT_SUSPENDED: "text-[hsl(var(--down))] border-[hsl(var(--down))]/40 bg-[hsl(var(--down))]/10",
};

export default function TradingAccountPage() {
  const { user } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState(() => {
    const t = searchParams.get("tab");
    return t === "kyc" || t === "statements" ? t : "overview";
  });
  const [currency, setCurrency] = useState("INR");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [dlCallbackState, setDlCallbackState] = useState(() => {
    const st = searchParams.get("digilocker");
    return st ? { status: st, reason: searchParams.get("reason") || "", refs: searchParams.get("refs") || "" } : null;
  });

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const { data } = await api.get("/trading-account/summary");
      setSummary(data);
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to load trading account"));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const acct = summary?.account || {};
  const m = summary?.metrics || {};
  const rate = Number(summary?.inr_per_usdt || 88);

  const fmt = (usd) => {
    const val = Number(usd || 0);
    if (currency === "INR") {
      return `₹${(val * rate).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    }
    return `$${val.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  };

  const copyId = () => {
    if (!acct.trading_account_id) return;
    navigator.clipboard?.writeText(acct.trading_account_id);
    toast.success("Copied Trading Account ID");
  };

  const downloadStatement = async () => {
    try {
      const res = await api.get("/trading-account/statement", {
        params: { date_from: dateFrom || undefined, date_to: dateTo || undefined },
        responseType: "blob",
      });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${acct.trading_account_id || "signalforge"}_statement.csv`;
      a.click();
      URL.revokeObjectURL(url);
      toast.success("Account statement downloaded");
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to export statement"));
    }
  };

  const handleActivateLive = async () => {
    try {
      await api.post("/trading-account/activate-live");
      toast.success("Live trading account activated.");
      load();
    } catch (e) {
      toast.error(getErrorMessage(e, "Live trading activation blocked by compliance gate"));
    }
  };

  if (loading && !summary) {
    return <div className="px-6 py-16 text-center text-sm text-muted-foreground">Loading your trading account…</div>;
  }

  return (
    <div className="px-4 md:px-6 lg:px-8 py-6 pb-24 space-y-5">
      {/* Header Card */}
      <div className="rounded-xl border border-border bg-card p-5 flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1.5">
          <div className="flex items-center gap-2 flex-wrap">
            <UserCheck className="h-5 w-5 text-primary" />
            <h1 className="font-display font-semibold text-2xl tracking-tight">Crypto Trading Account</h1>
            <Badge variant="outline" className={`text-[10px] font-mono ${STATUS_BADGE[acct.kyc_status] || ""}`}>
              {String(acct.kyc_status || "KYC_PENDING").replace(/_/g, " ")}
            </Badge>
          </div>
          <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
            <span>Holder: <strong className="text-foreground">{acct.account_holder_name || user?.name}</strong></span>
            <span className="inline-flex items-center gap-1 font-mono text-primary">
              ID: {acct.trading_account_id}
              <button type="button" onClick={copyId} className="hover:text-foreground" title="Copy ID"><Copy className="h-3 w-3" /></button>
            </span>
            <span>Opened: {acct.created_at ? new Date(acct.created_at).toLocaleDateString() : "—"}</span>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-border bg-background p-0.5 text-xs">
            {["INR", "USD"].map((c) => (
              <button
                key={c}
                type="button"
                onClick={() => setCurrency(c)}
                className={`px-2.5 py-1 rounded font-mono ${currency === c ? "bg-primary text-primary-foreground font-semibold" : "text-muted-foreground"}`}
              >
                {c}
              </button>
            ))}
          </div>
          <Button size="sm" variant="outline" onClick={load}><RefreshCw className="h-3.5 w-3.5 mr-1.5" /> Refresh</Button>
          <Button size="sm" onClick={downloadStatement}><Download className="h-3.5 w-3.5 mr-1.5" /> Statement CSV</Button>
        </div>
      </div>

      {/* Compliance Gate Banner */}
      {!acct.live_trading_eligible ? (
        <div className="rounded-xl border border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10 p-3.5 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex items-start gap-2">
            <ShieldAlert className="h-4 w-4 text-[hsl(var(--warning))] shrink-0 mt-0.5" />
            <span>
              <strong className="text-foreground">Real-Money Trading Locked (Compliance Gate):</strong> Complete KYC approval and verify trade-only exchange API credentials before activating live funds. Paper Sandbox remains available for safe testing.
            </span>
          </div>
          <Button size="sm" variant="outline" onClick={() => setTab("kyc")}>Complete KYC</Button>
        </div>
      ) : (
        <div className="rounded-xl border border-[hsl(var(--up))]/40 bg-[hsl(var(--up))]/10 p-3.5 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex items-center gap-2 text-[hsl(var(--up))]">
            <ShieldCheck className="h-4 w-4" />
            <span>KYC Approved. Exchange connections verified: {m.exchange_connected_count ?? 0}.</span>
          </div>
          {!acct.live_trading_activated ? (
            <Button size="sm" onClick={handleActivateLive}>Activate Live Trading</Button>
          ) : null}
        </div>
      )}

      {/* Tabs */}
      <div className="flex flex-wrap gap-1.5 border-b border-border pb-2">
        {[
          { id: "overview", label: "Account Overview" },
          { id: "kyc", label: "KYC & Compliance" },
          { id: "statements", label: "Account Statements" },
        ].map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id)}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium ${tab === t.id ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground hover:bg-muted/40"}`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "overview" && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <Card label="Total Portfolio Value" value={fmt(m.total_portfolio_value_usdt)} />
            <Card label="Wallet Available Balance" value={fmt(m.available_balance_usdt)} cls="text-[hsl(var(--up))]" />
            <Card label="Allocated AI Capital (Live)" value={fmt(m.allocated_capital_usdt)} cls="text-primary" />
            <Card label="Locked Balance" value={fmt(m.locked_balance_usdt)} cls="text-[hsl(var(--warning))]" />
            <Card label="Total Deposits" value={fmt(m.total_deposits_usdt)} />
            <Card label="Total Withdrawals" value={fmt(m.total_withdrawals_usdt)} />
            <Card label="Realized P&L (Live)" value={fmt(m.realized_pnl_usdt)} cls={(m.realized_pnl_usdt || 0) >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"} />
            <Card label="Unrealized P&L (Live)" value={fmt(m.unrealized_pnl_usdt)} cls={(m.unrealized_pnl_usdt || 0) >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"} />
            <Card label="Trading Fees (Live)" value={fmt(m.trading_fees_usdt)} />
            <Card label="Funding Fees (Live)" value={fmt(m.funding_fees_usdt)} />
            <Card label="AI Trading Status" value={`${m.ai_trading_status} (${m.ai_execution_mode})`} />
            <Card label="Paper Vault (Simulated)" value={fmt(m.paper_vault_allocated_usdt_separate)} sub="Strictly isolated" />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <Link to="/wallet" className="rounded-xl border border-border bg-card p-4 hover:border-primary/50 transition-colors flex items-center gap-3">
              <Wallet className="h-5 w-5 text-primary" />
              <div>
                <div className="font-semibold text-sm">Wallet & Manual Allocation</div>
                <div className="text-xs text-muted-foreground">Deposits, withdrawals, allowlist & ledger</div>
              </div>
            </Link>
            <Link to="/auto-ai-trader" className="rounded-xl border border-border bg-card p-4 hover:border-primary/50 transition-colors flex items-center gap-3">
              <BotIcon className="h-5 w-5 text-primary" />
              <div>
                <div className="font-semibold text-sm">AI Automated Trading</div>
                <div className="text-xs text-muted-foreground">Trades strictly inside authorized allocation</div>
              </div>
            </Link>
            <Link to="/settings?tab=exchanges" className="rounded-xl border border-border bg-card p-4 hover:border-primary/50 transition-colors flex items-center gap-3">
              <KeyRound className="h-5 w-5 text-primary" />
              <div>
                <div className="font-semibold text-sm">Exchange API Keys</div>
                <div className="text-xs text-muted-foreground">Encrypted, trade-only, withdrawals disabled</div>
              </div>
            </Link>
          </div>
        </div>
      )}

      {summary?.non_custodial_notice ? (
        <div className="rounded-xl border border-primary/25 bg-primary/5 p-3 text-xs text-muted-foreground">
          <strong className="text-foreground">Non-Custodial &amp; Compliance Notice:</strong> {summary.non_custodial_notice}
        </div>
      ) : null}

      {tab === "kyc" && (
        <KycOnboardingForm
          account={acct}
          checklist={summary?.verification_steps || summary?.compliance_checklist}
          providerReadiness={summary?.provider_readiness}
          docRefs={summary?.document_references}
          digilockerCallbackState={dlCallbackState}
          onClearCallback={() => {
            setDlCallbackState(null);
            setSearchParams((prev) => {
              const n = new URLSearchParams(prev);
              n.delete("digilocker");
              n.delete("reason");
              n.delete("refs");
              return n;
            }, { replace: true });
          }}
          onUpdated={load}
        />
      )}

      {tab === "statements" && (
        <div className="rounded-xl border border-border bg-card p-5 space-y-4 max-w-2xl">
          <div className="font-display font-semibold flex items-center gap-2">
            <FileText className="h-4 w-4 text-primary" /> Download Account Statement (CSV)
          </div>
          <p className="text-xs text-muted-foreground">
            Exports your Trading Account ID ({acct.trading_account_id}), KYC status, immutable ledger entries, and withdrawal records strictly from verified backend data.
          </p>
          <div className="flex flex-wrap gap-3 items-end">
            <div>
              <div className="text-[11px] text-muted-foreground mb-1">From Date</div>
              <Input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} className="h-9 text-xs bg-background" />
            </div>
            <div>
              <div className="text-[11px] text-muted-foreground mb-1">To Date</div>
              <Input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} className="h-9 text-xs bg-background" />
            </div>
            <Button onClick={downloadStatement}><Download className="h-4 w-4 mr-1.5" /> Download CSV</Button>
          </div>
        </div>
      )}

    </div>
  );
}

function Card({ label, value, sub, cls = "text-foreground" }) {
  return (
    <div className="rounded-xl border border-border bg-card p-4">
      <div className="text-[10px] uppercase tracking-wider text-muted-foreground font-semibold">{label}</div>
      <div className={`font-mono text-lg font-bold mt-1 truncate ${cls}`}>{value}</div>
      {sub ? <div className="text-[10px] text-muted-foreground mt-0.5">{sub}</div> : null}
    </div>
  );
}
