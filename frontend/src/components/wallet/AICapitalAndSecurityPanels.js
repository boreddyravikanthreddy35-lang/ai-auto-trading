import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import {
  ShieldCheck,
  Lock,
  ArrowDownLeft,
  ArrowUpRight,
  CheckCircle2,
  AlertTriangle,
  Download,
  Landmark,
  Trash2,
  Plus,
  KeyRound,
} from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from "@/components/ui/dialog";

function fmtNum(v, dec = 2) {
  return Number(v || 0).toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec });
}

function signedUsd(v) {
  const num = Number(v || 0);
  return `${num >= 0 ? "+" : "-"}$${fmtNum(Math.abs(num))}`;
}

export function WalletBreakdownStrip({ summary }) {
  if (!summary) return null;
  const ai = summary.ai_capital || {};
  const paper = summary.paper_trading_separate || {};
  const ex = summary.exchange_summary || {};
  const withdrawableUsdt = summary.withdrawable_usdt ?? summary.usdt_available ?? 0;
  const liveNetPnl = Number(summary.total_realized_pnl || 0) + Number(summary.total_unrealized_pnl || 0);
  const paperNetPnl = Number(paper.realized_pnl_usdt || 0) + Number(paper.unrealized_pnl_usdt || 0);
  return (
    <div className="space-y-3" data-testid="wallet-balance-separation-strip">
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        <div className="rounded-xl border border-border bg-card p-3.5">
          <div className="text-[10px] uppercase tracking-wider text-muted-foreground font-semibold">Available Balance</div>
          <div className="font-mono text-lg font-bold text-[hsl(var(--up))] mt-1">${fmtNum(summary.usdt_available)}</div>
          <div className="text-[10px] font-mono text-muted-foreground">
            ₹{Number(summary.inr_available_equiv || 0).toLocaleString("en-IN", { maximumFractionDigits: 2 })} eq.
          </div>
        </div>
        <div className="rounded-xl border border-border bg-card p-3.5">
          <div className="text-[10px] uppercase tracking-wider text-muted-foreground font-semibold">Withdrawable</div>
          <div className="font-mono text-lg font-bold text-foreground mt-1">${fmtNum(withdrawableUsdt)}</div>
          <div className="text-[10px] text-muted-foreground">Unlocked · user-only</div>
        </div>
        <div className="rounded-xl border border-border bg-card p-3.5">
          <div className="text-[10px] uppercase tracking-wider text-muted-foreground font-semibold">AI Allocated (Live)</div>
          <div className="font-mono text-lg font-bold text-primary mt-1">${fmtNum(ai.allocated_usdt)}</div>
          <div className="text-[10px] font-mono text-muted-foreground">
            In trades ${fmtNum(ai.reserved_usdt)} · Profit ${fmtNum(ai.profit_vault_usdt)}
          </div>
        </div>
        <div className="rounded-xl border border-border bg-card p-3.5">
          <div className="text-[10px] uppercase tracking-wider text-muted-foreground font-semibold">Live Profit (Realized + Unrealized)</div>
          <div className={`font-mono text-lg font-bold mt-1 ${liveNetPnl >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}`}>
            {signedUsd(liveNetPnl)}
          </div>
          <div className="text-[10px] font-mono text-muted-foreground">
            Realized {signedUsd(summary.total_realized_pnl)} · Unrealized {signedUsd(summary.total_unrealized_pnl)}
          </div>
          <div className="text-[10px] font-mono text-muted-foreground/80">
            Fees: Trade ${fmtNum(ai.trading_fees_usdt || 0, 4)} · Fund ${fmtNum(ai.funding_fees_usdt || 0, 4)}
          </div>
        </div>
        <div className="rounded-xl border border-primary/30 bg-primary/5 p-3.5">
          <div className="text-[10px] uppercase tracking-wider text-primary font-semibold flex items-center justify-between">
            <span>Paper Balance</span>
            <Badge variant="outline" className="text-[8px] border-primary/40 text-primary px-1 py-0">SIMULATED</Badge>
          </div>
          <div className="font-mono text-lg font-bold text-foreground mt-1">${fmtNum(paper.cash_usdt || 0)}</div>
          <div className={`text-[10px] font-mono ${paperNetPnl >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}`}>
            Realized {signedUsd(paper.realized_pnl_usdt)} · Unrealized {signedUsd(paper.unrealized_pnl_usdt)}
          </div>
          <div className="text-[10px] text-muted-foreground">
            Paper AI ${fmtNum(paper.ai_allocated_usdt || 0)} · {ex.connected_count ?? 0} verified exchange(s) · <Link to="/settings?tab=exchanges" className="text-primary hover:underline">Keys →</Link>
          </div>
        </div>
      </div>
      <div className="text-[11px] text-muted-foreground flex items-center gap-1.5 px-1">
        <ShieldCheck className="h-3.5 w-3.5 text-primary shrink-0" />
        <span>
          <strong>Strict User Control:</strong> Live AI Auto Trading can only allocate capital from your verified, payment-gateway-funded Main Wallet. Simulated Paper balances and profits are shown separately and never mixed with real wallet funds.
        </span>
      </div>
    </div>
  );
}

export function AICapitalManagementCard({ summary, onUpdated }) {
  const [amount, setAmount] = useState("2000");
  const [currency, setCurrency] = useState("INR");
  const [busy, setBusy] = useState(false);
  const [reconcileResult, setReconcileResult] = useState(null);
  const [showConfirm, setShowConfirm] = useState(false);
  const [ackChecked, setAckChecked] = useState(false);

  const ai = summary?.ai_capital || {};
  const inrRate = Number(summary?.inr_per_usdt || 88);
  const walletAvailUsdt = Number(summary?.usdt_available || 0);
  const numericAmt = parseFloat(amount) || 0;
  const estUsdt = currency === "INR" ? numericAmt / inrRate : numericAmt;
  const remainingAfter = Math.max(0, walletAvailUsdt - estUsdt);

  const openAllocConfirm = () => {
    if (!numericAmt || numericAmt <= 0) return toast.error("Enter a valid allocation amount");
    setAckChecked(false);
    setShowConfirm(true);
  };

  const handleConfirmAlloc = async () => {
    if (!ackChecked) return toast.error("Check the authorization confirmation box first");
    setBusy(true);
    try {
      await api.post("/wallet/allocate-ai", {
        amount: numericAmt,
        currency,
        mode: "LIVE",
        user_confirmed: true,
      });
      toast.success(`Authorized ${currency} ${numericAmt.toLocaleString()} into AI Allocation Ledger`);
      setShowConfirm(false);
      onUpdated?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Allocation failed"));
    } finally {
      setBusy(false);
    }
  };

  const handleRelease = async () => {
    if (!numericAmt || numericAmt <= 0) return toast.error("Enter a valid release amount");
    setBusy(true);
    try {
      await api.post("/wallet/release-ai", { amount: numericAmt, currency, mode: "LIVE" });
      toast.success(`Released ${currency} ${numericAmt.toLocaleString()} back to wallet available balance`);
      onUpdated?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Release failed (cannot release reserved trade capital)"));
    } finally {
      setBusy(false);
    }
  };

  const handleReconcile = async () => {
    setBusy(true);
    try {
      const { data } = await api.get("/wallet/reconcile");
      setReconcileResult(data);
      if (data.balanced) {
        toast.success(`Ledger reconciled cleanly (${data.entries_checked} entries verified)`);
      } else {
        toast.warning(`${data.discrepancies.length} ledger discrepancy found`);
      }
    } catch (e) {
      toast.error(getErrorMessage(e, "Reconciliation check failed"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="rounded-xl border border-border bg-card p-5 space-y-4" data-testid="ai-capital-management-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="font-display font-semibold flex items-center gap-2">
            <Lock className="h-4 w-4 text-primary" /> User-Controlled AI Trading Capital Management
          </div>
          <div className="text-xs text-muted-foreground">
            Available wallet balance: <span className="font-mono text-foreground">${fmtNum(walletAvailUsdt)} USDT</span>. Every allocation requires fresh explicit authorization and posts to the immutable double-entry AI Allocation Ledger.
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Button size="sm" variant="outline" onClick={handleReconcile} disabled={busy} className="h-8 text-xs">
            <ShieldCheck className="h-3.5 w-3.5 mr-1.5 text-primary" /> Verify Ledger
          </Button>
          <Link to="/auto-ai-trader">
            <Button size="sm" variant="ghost" className="h-8 text-xs text-primary">Open AI Trader →</Button>
          </Link>
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-5 gap-3 text-xs font-mono">
        <div className="rounded-lg border border-border/70 bg-background/40 p-3">
          <div className="text-muted-foreground">Authorized Cap (LIVE)</div>
          <div className="text-base font-bold text-foreground mt-0.5">${fmtNum(ai.allocated_usdt)}</div>
        </div>
        <div className="rounded-lg border border-border/70 bg-background/40 p-3">
          <div className="text-muted-foreground">Reserved in Trades</div>
          <div className="text-base font-bold text-[hsl(var(--warning))] mt-0.5">${fmtNum(ai.reserved_usdt)}</div>
        </div>
        <div className="rounded-lg border border-border/70 bg-background/40 p-3">
          <div className="text-muted-foreground">Available for AI</div>
          <div className="text-base font-bold text-[hsl(var(--up))] mt-0.5">${fmtNum(ai.available_usdt)}</div>
        </div>
        <div className="rounded-lg border border-border/70 bg-background/40 p-3">
          <div className="text-muted-foreground">Separated Profit Vault</div>
          <div className="text-base font-bold text-primary mt-0.5">${fmtNum(ai.profit_vault_usdt)}</div>
        </div>
        <div className="rounded-lg border border-border/70 bg-background/40 p-3">
          <div className="text-muted-foreground">Live AI P&amp;L (R / U)</div>
          <div className={`text-sm font-bold mt-0.5 ${Number(ai.total_pnl_usdt || 0) >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}`}>
            {signedUsd(ai.realized_pnl_usdt)} / {signedUsd(ai.unrealized_pnl_usdt)}
          </div>
        </div>
      </div>

      {walletAvailUsdt <= 0 ? (
        <div className="rounded-lg border border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10 px-3 py-2 text-xs text-[hsl(var(--warning))] flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>Main Wallet available balance is $0.00. Deposit funds via Payment Gateway (Razorpay / Cashfree / Stripe) above before allocating to LIVE AI Trading.</span>
        </div>
      ) : null}

      <div className="flex flex-wrap items-center gap-2">
        <div className="inline-flex rounded-lg border border-border bg-background p-0.5 text-xs">
          {["INR", "USDT"].map((c) => (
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
        <Input
          type="number"
          min="1"
          step="any"
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
          className="h-8 w-36 font-mono text-xs bg-background"
          placeholder={`Amount (${currency})`}
        />
        <Button size="sm" onClick={openAllocConfirm} disabled={busy || walletAvailUsdt <= 0} className="h-8 text-xs">
          <ArrowDownLeft className="h-3.5 w-3.5 mr-1" /> Authorize &amp; Allocate
        </Button>
        <Button size="sm" variant="outline" onClick={handleRelease} disabled={busy} className="h-8 text-xs">
          <ArrowUpRight className="h-3.5 w-3.5 mr-1" /> Release Available Capital
        </Button>
      </div>

      {reconcileResult ? (
        <div
          className={`rounded-lg border p-3 text-xs flex items-center gap-2 ${
            reconcileResult.balanced
              ? "border-[hsl(var(--up))]/40 bg-[hsl(var(--up))]/10 text-[hsl(var(--up))]"
              : "border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10 text-[hsl(var(--warning))]"
          }`}
        >
          {reconcileResult.balanced ? <CheckCircle2 className="h-4 w-4 shrink-0" /> : <AlertTriangle className="h-4 w-4 shrink-0" />}
          <span className="font-mono">
            {reconcileResult.balanced
              ? `Balanced: ${reconcileResult.entries_checked} immutable ledger entries match cached balances.`
              : `Warning: ${reconcileResult.discrepancies.length} asset discrepancy detected — review ledger audit.`}
          </span>
        </div>
      ) : null}

      {/* Explicit User Authorization Modal */}
      <Dialog open={showConfirm} onOpenChange={setShowConfirm}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Lock className="h-4 w-4 text-primary" /> Confirm AI Capital Allocation
            </DialogTitle>
          </DialogHeader>
          <div className="space-y-3 text-xs">
            <div className="rounded-lg border border-border bg-background/50 p-3 space-y-1.5 font-mono">
              <div className="flex justify-between"><span className="text-muted-foreground">Available Wallet Balance</span><span>${fmtNum(walletAvailUsdt)} USDT</span></div>
              <div className="flex justify-between"><span className="text-muted-foreground">Amount to Allocate</span><span className="text-primary font-semibold">{currency} {numericAmt.toLocaleString()} (≈ ${fmtNum(estUsdt)})</span></div>
              <div className="flex justify-between border-t border-border/60 pt-1.5"><span className="text-muted-foreground">Remaining Unallocated</span><span className="text-[hsl(var(--up))]">${fmtNum(remainingAfter)} USDT</span></div>
            </div>
            <label className="flex items-start gap-2 cursor-pointer text-muted-foreground">
              <input type="checkbox" checked={ackChecked} onChange={(e) => setAckChecked(e.target.checked)} className="mt-0.5" />
              <span>
                I explicitly authorize moving <strong className="text-foreground">${fmtNum(estUsdt)} USDT</strong> into my separate AI Allocation Ledger. AI may never access my remaining unallocated funds or initiate withdrawals.
              </span>
            </label>
          </div>
          <DialogFooter className="gap-2">
            <Button variant="outline" onClick={() => setShowConfirm(false)}>Cancel</Button>
            <Button onClick={handleConfirmAlloc} disabled={busy || !ackChecked}>
              {busy ? "Authorizing…" : "Confirm & Allocate"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

export function WithdrawalAllowlistCard() {
  const [rows, setRows] = useState([]);
  const [network, setNetwork] = useState("TRC20");
  const [label, setLabel] = useState("");
  const [address, setAddress] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const { data } = await api.get("/wallet/withdrawal-allowlist");
      setRows(data?.allowlist || []);
    } catch {
      /* silent */
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleAdd = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api.post("/wallet/withdrawal-allowlist", { network, label, address });
      toast.success("Allowlist address added (withdrawals on this network are now restricted to allowlisted addresses)");
      setLabel("");
      setAddress("");
      load();
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to save allowlist address"));
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (id) => {
    try {
      await api.delete(`/wallet/withdrawal-allowlist/${id}`);
      toast.success("Removed from withdrawal allowlist");
      load();
    } catch {
      toast.error("Failed to remove address");
    }
  };

  return (
    <div className="rounded-xl border border-border bg-card p-5 space-y-4">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <div className="font-display font-semibold flex items-center gap-2 text-sm">
          <KeyRound className="h-4 w-4 text-primary" /> Crypto Withdrawal Allowlist
        </div>
        <Badge variant="outline" className="text-[10px] font-mono border-primary/40 text-primary">
          {rows.length > 0 ? "Enforced" : "Optional"}
        </Badge>
      </div>
      <div className="text-xs text-muted-foreground">
        When you add an address for a network, crypto withdrawals on that network are restricted exclusively to your allowlisted addresses.
      </div>
      {rows.length > 0 ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs">
          {rows.map((r) => (
            <div key={r.id} className="rounded-lg border border-border/70 bg-background/40 p-2.5 flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="font-semibold text-foreground">{r.label} <Badge variant="outline" className="text-[9px] ml-1">{r.network}</Badge></div>
                <div className="font-mono text-muted-foreground truncate">{r.address}</div>
              </div>
              <Button size="icon" variant="ghost" className="h-7 w-7 text-muted-foreground hover:text-[hsl(var(--down))]" onClick={() => handleDelete(r.id)}>
                <Trash2 className="h-3.5 w-3.5" />
              </Button>
            </div>
          ))}
        </div>
      ) : null}
      <form onSubmit={handleAdd} className="grid grid-cols-1 sm:grid-cols-4 gap-2 text-xs">
        <select value={network} onChange={(e) => setNetwork(e.target.value)} className="h-8 rounded-md border border-border bg-background px-2 font-mono">
          {["TRC20", "ERC20", "BEP20", "POLYGON", "BTC", "SOL"].map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
        <Input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Label (e.g. Cold Wallet)" className="h-8 text-xs bg-background" required />
        <Input value={address} onChange={(e) => setAddress(e.target.value)} placeholder="Destination address" className="h-8 text-xs font-mono bg-background" required />
        <Button type="submit" size="sm" disabled={busy} className="h-8 text-xs">
          <Plus className="h-3.5 w-3.5 mr-1" /> Allowlist
        </Button>
      </form>
    </div>
  );
}

export function BeneficiariesCard() {
  const [list, setList] = useState([]);
  const [mode, setMode] = useState("UPI");
  const [label, setLabel] = useState("");
  const [holder, setHolder] = useState("");
  const [upiId, setUpiId] = useState("");
  const [bankAcc, setBankAcc] = useState("");
  const [ifsc, setIfsc] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const { data } = await api.get("/wallet/beneficiaries");
      setList(data?.beneficiaries || []);
    } catch {
      /* silent */
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleAdd = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api.post("/wallet/beneficiaries", {
        mode,
        label,
        account_holder: holder,
        upi_id: mode === "UPI" ? upiId : undefined,
        bank_account: mode === "BANK" ? bankAcc : undefined,
        ifsc: mode === "BANK" ? ifsc : undefined,
      });
      toast.success("Beneficiary saved (queued for provider verification)");
      setLabel(""); setHolder(""); setUpiId(""); setBankAcc(""); setIfsc("");
      load();
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to save beneficiary"));
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (id) => {
    try {
      await api.delete(`/wallet/beneficiaries/${id}`);
      toast.success("Beneficiary removed");
      load();
    } catch {
      toast.error("Failed to remove beneficiary");
    }
  };

  return (
    <div className="rounded-xl border border-border bg-card p-5 space-y-4">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <div className="font-display font-semibold flex items-center gap-2 text-sm">
          <Landmark className="h-4 w-4 text-primary" /> Saved INR Payout Beneficiaries
        </div>
        <Badge variant="outline" className="text-[10px] font-mono border-border">Security Logged</Badge>
      </div>

      {list.length > 0 ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
          {list.map((b) => (
            <div key={b.id} className="rounded-lg border border-border/70 bg-background/40 p-3 flex items-center justify-between gap-2 text-xs">
              <div className="min-w-0">
                <div className="font-semibold text-foreground flex items-center gap-1.5">
                  {b.label} <Badge variant="outline" className="text-[9px] font-mono">{b.mode}</Badge>
                </div>
                <div className="text-muted-foreground font-mono truncate">{b.account_holder} · {b.destination_masked}</div>
                <div className="text-[10px] font-mono text-[hsl(var(--warning))] mt-0.5">{b.verification_status}</div>
              </div>
              <Button size="icon" variant="ghost" className="h-7 w-7 text-muted-foreground hover:text-[hsl(var(--down))]" onClick={() => handleDelete(b.id)}>
                <Trash2 className="h-3.5 w-3.5" />
              </Button>
            </div>
          ))}
        </div>
      ) : null}

      <form onSubmit={handleAdd} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2 text-xs">
        <select
          value={mode}
          onChange={(e) => setMode(e.target.value)}
          className="h-8 rounded-md border border-border bg-background px-2 font-mono text-xs"
        >
          <option value="UPI">UPI</option>
          <option value="BANK">Bank (IFSC)</option>
        </select>
        <Input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Label (e.g. Primary Bank)" className="h-8 text-xs bg-background" required />
        <Input value={holder} onChange={(e) => setHolder(e.target.value)} placeholder="Account holder name" className="h-8 text-xs bg-background" required />
        {mode === "UPI" ? (
          <Input value={upiId} onChange={(e) => setUpiId(e.target.value)} placeholder="name@okbank" className="h-8 text-xs font-mono bg-background" required />
        ) : (
          <>
            <Input value={bankAcc} onChange={(e) => setBankAcc(e.target.value)} placeholder="Account number" className="h-8 text-xs font-mono bg-background" required />
            <Input value={ifsc} onChange={(e) => setIfsc(e.target.value)} placeholder="IFSC (e.g. HDFC0001234)" className="h-8 text-xs font-mono bg-background" required />
          </>
        )}
        <Button type="submit" size="sm" disabled={busy} className="h-8 text-xs">
          <Plus className="h-3.5 w-3.5 mr-1" /> Save
        </Button>
      </form>
    </div>
  );
}

export function WalletExportButton({ activeTab }) {
  const mapKind = {
    gateway_orders: "payments",
    transactions: "ledger",
    deposits: "deposits",
    withdrawals: "withdrawals",
  };
  const kind = mapKind[activeTab] || "ledger";
  const handleExport = async () => {
    try {
      const res = await api.get("/wallet/export", { params: { kind }, responseType: "blob" });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = `signalforge_wallet_${kind}.csv`;
      a.click();
      URL.revokeObjectURL(url);
      toast.success(`Exported ${kind} CSV`);
    } catch {
      toast.error("CSV export failed (sign in required)");
    }
  };
  return (
    <Button size="sm" variant="outline" onClick={handleExport} className="h-7 px-2.5 text-xs ml-auto">
      <Download className="h-3 w-3 mr-1" /> Export CSV
    </Button>
  );
}
