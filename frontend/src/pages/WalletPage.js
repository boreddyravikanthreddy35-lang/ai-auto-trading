import React, { useState, useEffect, useCallback } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import {
  CreditCard, ArrowUpRight, ArrowDownLeft, RefreshCw, ShieldCheck, AlertCircle, Wallet as WalletIcon
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { api, getErrorMessage } from "@/lib/api";
import { openRazorpayCheckout, openCashfreeCheckout } from "@/lib/paymentSdk";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  WalletBreakdownStrip,
  AICapitalManagementCard,
  BeneficiariesCard,
  WithdrawalAllowlistCard,
  WalletExportButton,
} from "@/components/wallet/AICapitalAndSecurityPanels";

function fmt(n, dec = 2) {
  if (n === null || n === undefined || isNaN(n)) return "—";
  return Number(n).toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec });
}

function fmtCrypto(n) {
  if (!n || isNaN(n)) return "0";
  const num = Number(n);
  if (num === 0) return "0";
  if (num >= 1) return num.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 6 });
  return num.toFixed(8).replace(/0+$/, "");
}

function PnlBadge({ value }) {
  if (value === null || value === undefined || isNaN(value)) return null;
  const pos = Number(value) >= 0;
  return (
    <span className={pos ? "text-[hsl(var(--up))] font-semibold text-xs" : "text-[hsl(var(--down))] font-semibold text-xs"}>
      {pos ? "+" : ""}{fmt(value)}
    </span>
  );
}

const GATEWAY_TABS = [
  { id: "razorpay", label: "Razorpay (INR)", desc: "UPI · GPay · PhonePe · Cards" },
  { id: "cashfree", label: "Cashfree (INR)", desc: "UPI · Cards · NetBanking" },
  { id: "stripe", label: "Stripe (USD)", desc: "Global Cards · Apple Pay" },
];

export default function WalletPage() {
  const { user } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const userId = user?.id || localStorage.getItem("user_id") || "default_user";

  const [summary, setSummary] = useState(null);
  const [transactions, setTransactions] = useState([]);
  const [gatewayOrders, setGatewayOrders] = useState([]);
  const [deposits, setDeposits] = useState([]);
  const [withdrawals, setWithdrawals] = useState([]);
  const [aiDecisions, setAiDecisions] = useState([]);
  const [orders, setOrders] = useState([]);
  const [gwConfig, setGwConfig] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [activeTab, setActiveTab] = useState("gateway_orders");
  const [lastUpdated, setLastUpdated] = useState(null);

  // Add Funds (Real Payment Gateway) modal
  const [showAddFunds, setShowAddFunds] = useState(false);
  const [payGateway, setPayGateway] = useState("razorpay");
  const [amtInr, setAmtInr] = useState("1000");
  const [amtUsd, setAmtUsd] = useState("50");
  const [cfPhone, setCfPhone] = useState("9876543210");
  const [payLoading, setPayLoading] = useState(false);
  const [payMsg, setPayMsg] = useState("");

  // INR Payout modal
  const [showPayoutModal, setShowPayoutModal] = useState(false);
  const [payoutAmt, setPayoutAmt] = useState("1000");
  const [payoutMode, setPayoutMode] = useState("UPI");
  const [payoutUpi, setPayoutUpi] = useState("");
  const [payoutBankAcc, setPayoutBankAcc] = useState("");
  const [payoutIfsc, setPayoutIfsc] = useState("");
  const [payoutName, setPayoutName] = useState("");
  const [payoutLoading, setPayoutLoading] = useState(false);
  const [payoutMsg, setPayoutMsg] = useState("");

  // Crypto Withdrawal modal (7-stage withdrawal pipeline)
  const [showWithdraw, setShowWithdraw] = useState(false);
  const [withdrawAsset, setWithdrawAsset] = useState("USDT");
  const [withdrawAmt, setWithdrawAmt] = useState("");
  const [withdrawDest, setWithdrawDest] = useState("");
  const [withdrawNet, setWithdrawNet] = useState("TRC20");
  const [withdrawTotp, setWithdrawTotp] = useState("");
  const [withdrawLoading, setWithdrawLoading] = useState(false);
  const [withdrawMsg, setWithdrawMsg] = useState("");

  const fetchAll = useCallback(async () => {
    try {
      const [sumRes, txRes, gwTxRes, depRes, wdRes, decRes, ordRes, cfgRes] = await Promise.all([
        api.get("/wallet/summary", { params: { user_id: userId } }),
        api.get("/wallet/transactions", { params: { user_id: userId, limit: 50 } }),
        api.get("/payment/transactions", { params: { limit: 30 } }).catch(() => ({ data: { transactions: [] } })),
        api.get("/wallet/deposit-history", { params: { user_id: userId, limit: 50 } }),
        api.get("/wallet/withdrawal-history", { params: { user_id: userId, limit: 50 } }),
        api.get("/ai-decisions", { params: { user_id: userId, limit: 30 } }).catch(() => ({ data: { decisions: [] } })),
        api.get("/orders", { params: { user_id: userId, limit: 30 } }).catch(() => ({ data: { orders: [] } })),
        api.get("/payment/config").catch(() => ({ data: null })),
      ]);

      if (sumRes.data?.status === "ok") setSummary(sumRes.data);
      if (txRes.data?.status === "ok") setTransactions(txRes.data.transactions || []);
      setGatewayOrders(gwTxRes.data?.transactions || []);
      if (depRes.data?.status === "ok") setDeposits(depRes.data.deposits || []);
      if (wdRes.data?.status === "ok") setWithdrawals(wdRes.data.withdrawals || []);
      setAiDecisions(decRes.data?.decisions || []);
      setOrders(ordRes.data?.orders || []);
      if (cfgRes.data) setGwConfig(cfgRes.data);

      setLastUpdated(new Date().toLocaleTimeString());
      setError("");
    } catch (e) {
      setError(getErrorMessage(e, "Failed to load wallet data."));
    } finally {
      setLoading(false);
    }
  }, [userId]);

  useEffect(() => {
    fetchAll();
    const interval = setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      fetchAll();
    }, 12000);
    return () => clearInterval(interval);
  }, [fetchAll]);

  // Set default gateway tab to first configured gateway once loaded
  useEffect(() => {
    const gws = gwConfig?.gateways;
    if (!gws) return;
    const configured = ["razorpay", "cashfree", "stripe"].find((id) => gws[id]?.configured);
    if (configured) setPayGateway(configured);
  }, [gwConfig]);

  // Verify Stripe / Cashfree redirect completions on /wallet
  useEffect(() => {
    const stripeSid = searchParams.get("stripe_session_id");
    const cfOrderId = searchParams.get("cf_order_id");
    const cancelled = searchParams.get("stripe_cancelled");

    if (cancelled) {
      toast.info("Stripe checkout cancelled.");
      setSearchParams({}, { replace: true });
      return;
    }

    if (stripeSid) {
      api.get(`/payment/stripe/verify-session/${encodeURIComponent(stripeSid)}`)
        .then(({ data }) => {
          if (data.status === "success" || data.payment_status === "paid") {
            toast.success(`Stripe deposit verified! Credited $${data.usdt_credited} USDT.`);
            fetchAll();
          } else {
            toast.info(`Stripe session status: ${data.payment_status || data.status}`);
          }
        })
        .catch((e) => toast.error(getErrorMessage(e, "Stripe verification failed")))
        .finally(() => setSearchParams({}, { replace: true }));
    } else if (cfOrderId) {
      api.post("/payment/cashfree/verify", { order_id: cfOrderId })
        .then(({ data }) => {
          if (data.status === "success" || data.payment_status === "paid") {
            toast.success(`Cashfree deposit verified! Credited $${data.usdt_credited} USDT.`);
            fetchAll();
          } else {
            toast.info(`Cashfree order status: ${data.payment_status || data.status}`);
          }
        })
        .catch((e) => toast.error(getErrorMessage(e, "Cashfree verification failed")))
        .finally(() => setSearchParams({}, { replace: true }));
    }
  }, [searchParams, setSearchParams, fetchAll]);

  const inrRate = Number(gwConfig?.inr_per_usdt || 88);
  const selectedGwInfo = gwConfig?.gateways?.[payGateway];

  const handleRealGatewayDeposit = async () => {
    setPayMsg("");
    setPayLoading(true);

    try {
      if (payGateway === "stripe") {
        const usdVal = parseFloat(amtUsd);
        if (!usdVal || usdVal < 1) {
          setPayMsg("Enter at least $1.00 USD");
          setPayLoading(false);
          return;
        }
        const { data } = await api.post("/payment/stripe/create-checkout", {
          amount_usd: usdVal,
          origin_url: window.location.origin,
        });
        if (data.checkout_url) {
          window.location.href = data.checkout_url;
          return;
        }
        setPayMsg("Stripe did not return a checkout URL.");
        setPayLoading(false);
        return;
      }

      const inrVal = parseFloat(amtInr);
      if (!inrVal || inrVal < 10) {
        setPayMsg("Minimum INR deposit is ₹10");
        setPayLoading(false);
        return;
      }

      if (payGateway === "razorpay") {
        const { data: orderData } = await api.post("/payment/razorpay/create-order", {
          amount_inr: inrVal,
        });

        await openRazorpayCheckout(orderData, {
          name: user?.name || "Trader",
          email: user?.email || "",
          description: `Wallet Deposit ₹${inrVal.toLocaleString("en-IN")} (≈ $${(inrVal / inrRate).toFixed(2)} USDT)`,
          onVerify: async (rzpPayload) => {
            try {
              const { data: verifyData } = await api.post("/payment/razorpay/verify-payment", {
                ...rzpPayload,
                amount_inr: inrVal,
              });
              toast.success(`Credited +$${verifyData.usdt_credited} USDT via Razorpay!`);
              setShowAddFunds(false);
              setPayMsg("");
              fetchAll();
            } catch (err) {
              setPayMsg(getErrorMessage(err, "Payment signature verification failed"));
            } finally {
              setPayLoading(false);
            }
          },
          onDismiss: () => setPayLoading(false),
          onError: (msg) => {
            setPayMsg(msg);
            setPayLoading(false);
          },
        });
        return;
      }

      if (payGateway === "cashfree") {
        const { data: orderData } = await api.post("/payment/cashfree/create-order", {
          amount_inr: inrVal,
          customer_phone: cfPhone || "9876543210",
          return_url: `${window.location.origin}/wallet?cf_order_id={order_id}`,
        });

        await openCashfreeCheckout(orderData, {
          onComplete: async (orderId) => {
            try {
              const { data: verifyData } = await api.post("/payment/cashfree/verify", { order_id: orderId });
              if (verifyData.status === "success" || verifyData.payment_status === "paid") {
                toast.success(`Credited +$${verifyData.usdt_credited} USDT via Cashfree!`);
                setShowAddFunds(false);
                setPayMsg("");
                fetchAll();
              } else {
                setPayMsg(`Payment status: ${verifyData.payment_status || "pending"}. Please complete payment in Cashfree.`);
              }
            } catch (err) {
              setPayMsg(getErrorMessage(err, "Cashfree verification failed"));
            } finally {
              setPayLoading(false);
            }
          },
          onError: (msg) => {
            setPayMsg(msg);
            setPayLoading(false);
          },
        });
      }
    } catch (e) {
      setPayMsg(getErrorMessage(e, "Failed to initiate payment"));
      setPayLoading(false);
    }
  };

  const handlePayoutSubmit = async () => {
    const amountVal = parseFloat(payoutAmt);
    if (!amountVal || amountVal < 100) {
      setPayoutMsg("Minimum INR withdrawal is ₹100");
      return;
    }
    const address = payoutMode === "UPI" ? payoutUpi.trim() : `${payoutBankAcc.trim()} (${payoutIfsc.trim()})`;
    if (!address || (payoutMode === "BANK" && (!payoutBankAcc.trim() || !payoutIfsc.trim() || !payoutName.trim()))) {
      setPayoutMsg(`Enter complete ${payoutMode === "UPI" ? "UPI ID" : "Account Holder Name, Account Number & IFSC"}`);
      return;
    }

    setPayoutLoading(true);
    setPayoutMsg("");
    try {
      const { data } = await api.post("/payment/payout/request", {
        amount_inr: amountVal,
        payout_mode: payoutMode,
        payout_address: address,
        account_holder_name: payoutName,
      });
      toast.success(`INR payout submitted (${data.payout_status})`);
      setPayoutMsg(`Submitted ₹${amountVal.toLocaleString("en-IN")} (${data.payout_status}) · Ref: ${data.utr_reference}`);
      setTimeout(() => {
        setShowPayoutModal(false);
        setPayoutMsg("");
        fetchAll();
      }, 1800);
    } catch (e) {
      setPayoutMsg(getErrorMessage(e, "Payout failed"));
    } finally {
      setPayoutLoading(false);
    }
  };

  const handleCryptoWithdraw = async () => {
    const amt = parseFloat(withdrawAmt);
    if (!amt || amt <= 0) return setWithdrawMsg("Enter a valid amount");
    if (!withdrawDest.trim()) return setWithdrawMsg("Enter a destination wallet address");
    setWithdrawLoading(true);
    setWithdrawMsg("");
    try {
      const { data } = await api.post("/withdrawals/request", {
        asset: withdrawAsset,
        amount: amt,
        destination_address: withdrawDest.trim(),
        network: withdrawNet,
        totp_code: withdrawTotp.trim() || undefined,
      });
      toast.info(`Withdrawal reserved (${data.result?.status || "PENDING_REVIEW"}) — awaiting custody/compliance review.`);
      setWithdrawMsg(`Status: ${data.result?.status || "PENDING_REVIEW"} · Funds reserved (no fake on-chain hash).`);
      setTimeout(() => {
        setShowWithdraw(false);
        setWithdrawMsg("");
        setWithdrawAmt("");
        setWithdrawDest("");
        setWithdrawTotp("");
        fetchAll();
      }, 1500);
    } catch (e) {
      setWithdrawMsg(getErrorMessage(e, "Withdrawal failed"));
    } finally {
      setWithdrawLoading(false);
    }
  };

  if (loading) {
    return (
      <div className="px-4 md:px-6 lg:px-8 py-16 text-center text-sm text-muted-foreground">
        Loading wallet…
      </div>
    );
  }

  const assets = summary?.assets || [];
  const totalValue = summary?.total_value_usdt || 0;
  const unrealizedPnl = summary?.total_unrealized_pnl || 0;
  const realizedPnl = summary?.total_realized_pnl || 0;
  const usdtBal = assets.find((a) => a.asset === "USDT");
  const usdtAvail = usdtBal?.available || 0;
  const usdtLocked = usdtBal?.locked || 0;

  return (
    <div className="px-4 md:px-6 lg:px-8 py-6 pb-24 space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display font-semibold text-2xl md:text-3xl tracking-tight flex items-center gap-2.5">
            <WalletIcon className="h-6 w-6 text-primary" /> Wallet & Payment Gateways
          </h1>
          <p className="text-xs text-muted-foreground mt-1">
            {lastUpdated ? `Last synced ${lastUpdated}` : "Syncing…"} · Double-entry ledger backed by verified payment gateways
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" onClick={fetchAll} data-testid="wallet-refresh-btn">
            <RefreshCw className="h-3.5 w-3.5 mr-1.5" /> Refresh
          </Button>
          <Button size="sm" onClick={() => setShowAddFunds(true)} data-testid="wallet-add-funds-btn">
            <CreditCard className="h-3.5 w-3.5 mr-1.5" /> Add Funds (INR / USD)
          </Button>
        </div>
      </div>

      {error ? (
        <div className="rounded-xl border border-[hsl(var(--down))]/40 bg-[hsl(var(--down))]/10 px-4 py-3 text-sm text-[hsl(var(--down))]">
          {error}
        </div>
      ) : null}

      {/* Gateway Readiness Strip */}
      {gwConfig?.gateways ? (
        <div className="rounded-xl border border-border bg-card px-4 py-3 flex flex-wrap items-center justify-between gap-3" data-testid="gateway-status-strip">
          <div className="flex items-center gap-2 text-xs font-medium">
            <ShieldCheck className="h-4 w-4 text-primary" />
            <span>Payment Gateways:</span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {GATEWAY_TABS.map((g) => {
              const info = gwConfig.gateways[g.id];
              return (
                <Badge
                  key={g.id}
                  variant="outline"
                  className={
                    info?.configured
                      ? "text-[hsl(var(--up))] border-[hsl(var(--up))]/40"
                      : "text-[hsl(var(--warning))] border-[hsl(var(--warning))]/40"
                  }
                >
                  {g.label}: {info?.configured ? info.mode : "Credentials needed"}
                </Badge>
              );
            })}
            <span className="text-xs text-muted-foreground font-mono">1 USDT = ₹{inrRate.toFixed(2)}</span>
          </div>
        </div>
      ) : null}

      {/* Portfolio Overview */}
      <div className="rounded-xl border border-border bg-card p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="text-xs uppercase tracking-wider text-muted-foreground">Total Wallet Value</div>
            <div className="font-mono tabular-nums text-3xl md:text-4xl font-bold mt-1" data-testid="wallet-total-value">
              ${fmt(totalValue)}
            </div>
            <div className="mt-4 flex flex-wrap gap-6 text-sm">
              <div>
                <div className="text-[11px] uppercase text-muted-foreground">Unrealized P&amp;L (Live)</div>
                <div className="flex items-baseline gap-1.5">
                  <PnlBadge value={unrealizedPnl} />
                  <span className="text-[11px] font-mono text-muted-foreground">
                    ({(summary?.total_unrealized_pnl_inr || 0) >= 0 ? "+" : ""}₹{fmt(summary?.total_unrealized_pnl_inr || 0)})
                  </span>
                </div>
              </div>
              <div>
                <div className="text-[11px] uppercase text-muted-foreground">Realized P&amp;L (Live)</div>
                <div className="flex items-baseline gap-1.5">
                  <PnlBadge value={realizedPnl} />
                  <span className="text-[11px] font-mono text-muted-foreground">
                    ({(summary?.total_realized_pnl_inr || 0) >= 0 ? "+" : ""}₹{fmt(summary?.total_realized_pnl_inr || 0)})
                  </span>
                </div>
              </div>
              <div>
                <div className="text-[11px] uppercase text-muted-foreground">USDT Available</div>
                <div className="font-mono font-semibold text-[hsl(var(--up))]">${fmt(usdtAvail)}</div>
              </div>
              <div>
                <div className="text-[11px] uppercase text-muted-foreground">USDT Locked</div>
                <div className="font-mono font-semibold text-[hsl(var(--warning))]">${fmt(usdtLocked)}</div>
              </div>
            </div>
          </div>
          <div className="text-right text-xs text-muted-foreground">
            SPOT Wallet · {assets.length} asset(s)
          </div>
        </div>

        <div className="mt-5 flex flex-wrap gap-2.5">
          <Button onClick={() => setShowAddFunds(true)} data-testid="wallet-deposit-gateway-btn">
            <ArrowDownLeft className="h-4 w-4 mr-1.5" /> Add Money (Razorpay / Cashfree / Stripe)
          </Button>
          <Button variant="outline" onClick={() => setShowPayoutModal(true)} data-testid="wallet-inr-payout-btn">
            <ArrowUpRight className="h-4 w-4 mr-1.5" /> Withdraw INR (UPI / Bank)
          </Button>
          <Button variant="outline" onClick={() => setShowWithdraw(true)} data-testid="wallet-crypto-withdraw-btn">
            <ArrowUpRight className="h-4 w-4 mr-1.5" /> Crypto Withdraw
          </Button>
        </div>
      </div>

      {/* Strict Balance Separation Strip (Live Ledger / AI Vault / Exchanges / Paper Simulated) */}
      <WalletBreakdownStrip summary={summary} />

      {/* AI Trading Capital Management (Allocate / Release / Reconcile) */}
      <AICapitalManagementCard summary={summary} onUpdated={fetchAll} />

      {/* Asset Accounts */}
      <div className="rounded-xl border border-border bg-card p-5">
        <div className="font-display font-semibold mb-1">Asset Accounts</div>
        <div className="text-xs text-muted-foreground mb-4">SPOT Ledger Balances</div>
        {assets.length === 0 ? (
          <div className="py-8 text-center text-sm text-muted-foreground space-y-3">
            <div>No funded assets yet. Add funds via Razorpay, Cashfree, or Stripe to begin.</div>
            <Button size="sm" onClick={() => setShowAddFunds(true)}>Add Funds via Gateway</Button>
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {assets.map((a) => (
              <div key={a.asset} className="rounded-lg border border-border bg-background/40 p-4">
                <div className="flex items-center justify-between text-xs text-muted-foreground">
                  <span className="font-display font-semibold text-sm text-foreground">{a.asset}</span>
                  {a.locked > 0 ? <Badge variant="outline" className="text-[10px]">LOCKED</Badge> : null}
                </div>
                <div className="mt-2 font-mono text-lg font-semibold">
                  {a.asset === "USDT" ? `$${fmt(a.total)}` : fmtCrypto(a.total)}
                </div>
                <div className="text-xs text-muted-foreground font-mono">≈ ${fmt(a.value_usdt)} USD</div>
                <div className="mt-2 pt-2 border-t border-border/60 text-xs flex justify-between font-mono">
                  <span className="text-muted-foreground">Available</span>
                  <span className="text-[hsl(var(--up))]">
                    {a.asset === "USDT" ? `$${fmt(a.available)}` : fmtCrypto(a.available)}
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Saved INR Payout Beneficiaries & Crypto Withdrawal Allowlist */}
      <BeneficiariesCard />
      <WithdrawalAllowlistCard />

      {/* History Tabs */}
      <div className="rounded-xl border border-border bg-card p-5">
        <div className="flex flex-wrap items-center gap-2 border-b border-border pb-3 mb-4">
          {[
            { key: "gateway_orders", label: `Gateway Orders (${gatewayOrders.length})` },
            { key: "transactions", label: `Ledger Transactions (${transactions.length})` },
            { key: "deposits", label: `Deposit History (${deposits.length})` },
            { key: "withdrawals", label: `Withdrawal History (${withdrawals.length})` },
            { key: "orders", label: `Trade Orders (${orders.length})` },
            { key: "ai_decisions", label: `AI Decisions (${aiDecisions.length})` },
          ].map((t) => (
            <button
              key={t.key}
              type="button"
              onClick={() => setActiveTab(t.key)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                activeTab === t.key ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground hover:bg-muted/40"
              }`}
            >
              {t.label}
            </button>
          ))}
          <WalletExportButton activeTab={activeTab} />
        </div>

        {activeTab === "gateway_orders" && (
          gatewayOrders.length === 0 ? (
            <div className="py-8 text-center text-sm text-muted-foreground">No payment gateway transactions yet.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted-foreground border-b border-border">
                    <th className="py-2 pr-3">Time</th>
                    <th className="py-2 pr-3">Gateway</th>
                    <th className="py-2 pr-3">Purpose</th>
                    <th className="py-2 pr-3">Order / Session</th>
                    <th className="py-2 pr-3">Amount</th>
                    <th className="py-2 pr-3">Payment Status</th>
                  </tr>
                </thead>
                <tbody>
                  {gatewayOrders.map((g, i) => (
                    <tr key={g.id || i} className="border-b border-border/40 text-xs">
                      <td className="py-2.5 pr-3 text-muted-foreground">{g.created_at ? new Date(g.created_at).toLocaleString() : "—"}</td>
                      <td className="py-2.5 pr-3"><Badge variant="outline">{g.gateway}</Badge></td>
                      <td className="py-2.5 pr-3">{g.purpose === "subscription" ? `Plan: ${g.plan_id}` : "Wallet Deposit"}</td>
                      <td className="py-2.5 pr-3 font-mono text-muted-foreground">{g.session_id}</td>
                      <td className="py-2.5 pr-3 font-mono">{g.currency} {fmt(g.amount)}</td>
                      <td className="py-2.5 pr-3">
                        <Badge variant="outline" className={g.payment_status === "paid" ? "text-[hsl(var(--up))]" : ""}>
                          {g.payment_status || g.status}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        )}

        {activeTab === "transactions" && (
          transactions.length === 0 ? (
            <div className="py-8 text-center text-sm text-muted-foreground">No ledger transactions yet.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted-foreground border-b border-border">
                    <th className="py-2 pr-3">Time</th>
                    <th className="py-2 pr-3">Type</th>
                    <th className="py-2 pr-3">Asset</th>
                    <th className="py-2 pr-3">Amount</th>
                    <th className="py-2 pr-3">Fee</th>
                    <th className="py-2 pr-3">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {transactions.map((tx, i) => {
                    const meta = tx.metadata || {};
                    const amt = meta.quote_amount || meta.quote_received || meta.amount || 0;
                    return (
                      <tr key={i} className="border-b border-border/40 text-xs">
                        <td className="py-2.5 pr-3 text-muted-foreground">{new Date(tx.created_at).toLocaleString()}</td>
                        <td className="py-2.5 pr-3"><Badge variant="outline">{tx.type}</Badge></td>
                        <td className="py-2.5 pr-3">{meta.symbol || "USDT"}</td>
                        <td className="py-2.5 pr-3 font-mono">${fmt(amt)}</td>
                        <td className="py-2.5 pr-3 font-mono text-muted-foreground">{fmt(meta.fee || 0, 4)}</td>
                        <td className="py-2.5 pr-3">{tx.status}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )
        )}

        {activeTab === "deposits" && (
          deposits.length === 0 ? (
            <div className="py-8 text-center text-sm text-muted-foreground">No deposits recorded yet.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted-foreground border-b border-border">
                    <th className="py-2 pr-3">Time</th>
                    <th className="py-2 pr-3">Ref / Tx</th>
                    <th className="py-2 pr-3">Asset</th>
                    <th className="py-2 pr-3">Amount</th>
                    <th className="py-2 pr-3">Notes</th>
                    <th className="py-2 pr-3">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {deposits.map((d, i) => (
                    <tr key={i} className="border-b border-border/40 text-xs">
                      <td className="py-2.5 pr-3 text-muted-foreground">{new Date(d.created_at || d.confirmed_at).toLocaleString()}</td>
                      <td className="py-2.5 pr-3 font-mono text-primary">{d.tx_hash || d.id?.slice(0, 12)}</td>
                      <td className="py-2.5 pr-3">{d.asset || "USDT"}</td>
                      <td className="py-2.5 pr-3 font-mono text-[hsl(var(--up))]">+${fmt(d.amount)}</td>
                      <td className="py-2.5 pr-3 text-muted-foreground">{d.notes || "—"}</td>
                      <td className="py-2.5 pr-3"><Badge variant="outline">{d.status || "CREDITED"}</Badge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        )}

        {activeTab === "withdrawals" && (
          withdrawals.length === 0 ? (
            <div className="py-8 text-center text-sm text-muted-foreground">No withdrawals recorded yet.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted-foreground border-b border-border">
                    <th className="py-2 pr-3">Time</th>
                    <th className="py-2 pr-3">Ref / Tx</th>
                    <th className="py-2 pr-3">Asset</th>
                    <th className="py-2 pr-3">Amount</th>
                    <th className="py-2 pr-3">Notes</th>
                    <th className="py-2 pr-3">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {withdrawals.map((w, i) => (
                    <tr key={i} className="border-b border-border/40 text-xs">
                      <td className="py-2.5 pr-3 text-muted-foreground">{new Date(w.created_at || w.completed_at).toLocaleString()}</td>
                      <td className="py-2.5 pr-3 font-mono text-[hsl(var(--warning))]">{w.tx_hash || w.id?.slice(0, 12)}</td>
                      <td className="py-2.5 pr-3">{w.asset || "USDT"}</td>
                      <td className="py-2.5 pr-3 font-mono text-[hsl(var(--down))]">-${fmt(w.amount)}</td>
                      <td className="py-2.5 pr-3 text-muted-foreground">{w.notes || "—"}</td>
                      <td className="py-2.5 pr-3"><Badge variant="outline">{w.status || "PENDING_SETTLEMENT"}</Badge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        )}

        {activeTab === "orders" && (
          orders.length === 0 ? (
            <div className="py-8 text-center text-sm text-muted-foreground">No trade orders yet.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted-foreground border-b border-border">
                    <th className="py-2 pr-3">Time</th>
                    <th className="py-2 pr-3">Symbol</th>
                    <th className="py-2 pr-3">Side</th>
                    <th className="py-2 pr-3">Quote</th>
                    <th className="py-2 pr-3">Fill Price</th>
                    <th className="py-2 pr-3">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {orders.map((o, i) => (
                    <tr key={i} className="border-b border-border/40 text-xs">
                      <td className="py-2.5 pr-3 text-muted-foreground">{new Date(o.created_at).toLocaleString()}</td>
                      <td className="py-2.5 pr-3 font-semibold">{o.symbol}</td>
                      <td className="py-2.5 pr-3">{o.side}</td>
                      <td className="py-2.5 pr-3 font-mono">${fmt(o.quote_amount)}</td>
                      <td className="py-2.5 pr-3 font-mono">{o.average_fill_price ? `$${fmt(o.average_fill_price, 4)}` : "—"}</td>
                      <td className="py-2.5 pr-3"><Badge variant="outline">{o.status}</Badge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        )}

        {activeTab === "ai_decisions" && (
          aiDecisions.length === 0 ? (
            <div className="py-8 text-center text-sm text-muted-foreground">No AI decisions recorded yet.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted-foreground border-b border-border">
                    <th className="py-2 pr-3">Time</th>
                    <th className="py-2 pr-3">Symbol</th>
                    <th className="py-2 pr-3">Decision</th>
                    <th className="py-2 pr-3">Confidence</th>
                    <th className="py-2 pr-3">Risk</th>
                  </tr>
                </thead>
                <tbody>
                  {aiDecisions.map((d, i) => (
                    <tr key={i} className="border-b border-border/40 text-xs">
                      <td className="py-2.5 pr-3 text-muted-foreground">{new Date(d.created_at).toLocaleString()}</td>
                      <td className="py-2.5 pr-3 font-semibold">{d.symbol}</td>
                      <td className="py-2.5 pr-3">{d.decision}</td>
                      <td className="py-2.5 pr-3 font-mono">{fmt(d.confidence, 1)}%</td>
                      <td className="py-2.5 pr-3">{d.risk_verdict || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        )}
      </div>

      {/* Add Funds Modal (Razorpay / Cashfree / Stripe) */}
      {showAddFunds ? (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4" onClick={() => setShowAddFunds(false)}>
          <div className="w-full max-w-md rounded-2xl border border-border bg-card p-6 space-y-4" onClick={(e) => e.stopPropagation()} data-testid="add-funds-modal">
            <div className="flex items-center justify-between">
              <h2 className="font-display font-semibold text-lg">Add Funds via Payment Gateway</h2>
              <Badge variant="outline" className="text-[11px]">Verified Checkout</Badge>
            </div>

            <div className="grid grid-cols-3 gap-2">
              {GATEWAY_TABS.map((g) => {
                const active = payGateway === g.id;
                const ok = gwConfig?.gateways?.[g.id]?.configured;
                return (
                  <button
                    key={g.id}
                    type="button"
                    onClick={() => { setPayGateway(g.id); setPayMsg(""); }}
                    data-testid={`wallet-gw-tab-${g.id}`}
                    className={`rounded-lg border p-2 text-left transition-colors ${
                      active ? "border-primary bg-primary/10" : "border-border bg-background/40 hover:bg-muted/40"
                    }`}
                  >
                    <div className="font-display font-semibold text-xs">{g.label}</div>
                    <div className={`text-[10px] mt-0.5 ${ok ? "text-[hsl(var(--up))]" : "text-[hsl(var(--warning))]"}`}>
                      {ok ? "Ready" : "Keys needed"}
                    </div>
                  </button>
                );
              })}
            </div>

            {gwConfig && !selectedGwInfo?.configured ? (
              <div className="rounded-lg border border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10 p-3 text-xs flex items-start gap-2">
                <AlertCircle className="h-4 w-4 text-[hsl(var(--warning))] shrink-0 mt-0.5" />
                <div>
                  Set <code className="text-foreground">{(selectedGwInfo?.required_env || []).join(", ")}</code> in{" "}
                  <code className="text-foreground">backend/.env</code> to accept payments through this gateway.
                </div>
              </div>
            ) : null}

            {payGateway === "stripe" ? (
              <div className="space-y-3">
                <div>
                  <label className="text-xs uppercase tracking-wider text-muted-foreground block mb-1.5">Amount (USD)</label>
                  <input
                    className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm font-mono"
                    type="number"
                    min="1"
                    value={amtUsd}
                    onChange={(e) => setAmtUsd(e.target.value)}
                  />
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {[10, 25, 50, 100, 250, 500].map((v) => (
                    <button
                      key={v}
                      type="button"
                      onClick={() => setAmtUsd(String(v))}
                      className={`px-2.5 py-1 rounded text-xs font-mono border ${
                        amtUsd === String(v) ? "border-primary bg-primary/15 text-primary" : "border-border text-muted-foreground"
                      }`}
                    >
                      ${v}
                    </button>
                  ))}
                </div>
                <div className="rounded-lg border border-border bg-background/50 p-3 text-xs flex justify-between">
                  <span className="text-muted-foreground">USDT Credited (1:1):</span>
                  <span className="font-mono font-semibold text-[hsl(var(--up))]">
                    ${(parseFloat(amtUsd) || 0).toFixed(2)} USDT
                  </span>
                </div>
              </div>
            ) : (
              <div className="space-y-3">
                <div>
                  <label className="text-xs uppercase tracking-wider text-muted-foreground block mb-1.5">Deposit Amount (INR ₹)</label>
                  <input
                    className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm font-mono"
                    type="number"
                    min="10"
                    value={amtInr}
                    onChange={(e) => setAmtInr(e.target.value)}
                  />
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {[500, 1000, 2500, 5000, 10000, 25000].map((v) => (
                    <button
                      key={v}
                      type="button"
                      onClick={() => setAmtInr(String(v))}
                      className={`px-2.5 py-1 rounded text-xs font-mono border ${
                        amtInr === String(v) ? "border-primary bg-primary/15 text-primary" : "border-border text-muted-foreground"
                      }`}
                    >
                      ₹{v.toLocaleString("en-IN")}
                    </button>
                  ))}
                </div>
                {payGateway === "cashfree" ? (
                  <div>
                    <label className="text-xs uppercase tracking-wider text-muted-foreground block mb-1.5">Mobile Number (Required by Cashfree)</label>
                    <input
                      className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm font-mono"
                      type="tel"
                      value={cfPhone}
                      onChange={(e) => setCfPhone(e.target.value)}
                      placeholder="10-digit mobile number"
                    />
                  </div>
                ) : null}
                <div className="rounded-lg border border-border bg-background/50 p-3 text-xs space-y-1">
                  <div className="flex justify-between text-muted-foreground">
                    <span>Exchange Rate:</span>
                    <span className="font-mono text-foreground">1 USDT = ₹{inrRate.toFixed(2)}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">USDT Credited:</span>
                    <span className="font-mono font-semibold text-[hsl(var(--up))]">
                      ≈ ${((parseFloat(amtInr) || 0) / inrRate).toFixed(2)} USDT
                    </span>
                  </div>
                </div>
              </div>
            )}

            {payMsg ? (
              <div className="text-xs text-[hsl(var(--down))] font-medium">{payMsg}</div>
            ) : null}

            <div className="flex gap-2 pt-1">
              <Button className="flex-1" onClick={handleRealGatewayDeposit} disabled={payLoading} data-testid="wallet-proceed-pay-btn">
                {payLoading
                  ? "Processing…"
                  : payGateway === "stripe"
                    ? `Pay $${Number(amtUsd || 0).toFixed(2)} via Stripe`
                    : `Pay ₹${Number(amtInr || 0).toLocaleString("en-IN")} via ${payGateway === "razorpay" ? "Razorpay" : "Cashfree"}`}
              </Button>
              <Button variant="outline" onClick={() => setShowAddFunds(false)}>Cancel</Button>
            </div>
          </div>
        </div>
      ) : null}

      {/* INR Bank/UPI Payout Modal */}
      {showPayoutModal ? (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4" onClick={() => setShowPayoutModal(false)}>
          <div className="w-full max-w-md rounded-2xl border border-border bg-card p-6 space-y-4" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between">
              <h2 className="font-display font-semibold text-lg">Withdraw INR (UPI / Bank)</h2>
              <Badge variant="outline" className="text-[11px]">
                {gwConfig?.gateways?.razorpay?.payouts_configured ? "RazorpayX" : "Queued Payout"}
              </Badge>
            </div>

            <div className="grid grid-cols-2 gap-2">
              {["UPI", "BANK"].map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => setPayoutMode(m)}
                  className={`py-2 rounded-lg text-xs font-semibold border ${
                    payoutMode === m ? "border-primary bg-primary/15 text-primary" : "border-border text-muted-foreground"
                  }`}
                >
                  {m === "UPI" ? "UPI Transfer" : "Bank IMPS / NEFT"}
                </button>
              ))}
            </div>

            <div>
              <label className="text-xs uppercase text-muted-foreground block mb-1">Amount (INR ₹)</label>
              <input
                className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm font-mono"
                type="number"
                min="100"
                value={payoutAmt}
                onChange={(e) => setPayoutAmt(e.target.value)}
              />
            </div>

            {payoutMode === "UPI" ? (
              <div>
                <label className="text-xs uppercase text-muted-foreground block mb-1">UPI ID (VPA)</label>
                <input
                  className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm"
                  type="text"
                  placeholder="e.g. name@okhdfcbank"
                  value={payoutUpi}
                  onChange={(e) => setPayoutUpi(e.target.value)}
                />
              </div>
            ) : (
              <div className="space-y-2">
                <input
                  className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm"
                  placeholder="Account Holder Full Name"
                  value={payoutName}
                  onChange={(e) => setPayoutName(e.target.value)}
                />
                <input
                  className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm font-mono"
                  placeholder="Bank Account Number"
                  value={payoutBankAcc}
                  onChange={(e) => setPayoutBankAcc(e.target.value)}
                />
                <input
                  className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm font-mono"
                  placeholder="IFSC Code (e.g. HDFC0001234)"
                  value={payoutIfsc}
                  onChange={(e) => setPayoutIfsc(e.target.value.toUpperCase())}
                />
              </div>
            )}

            <div className="text-xs text-muted-foreground font-mono">
              Available: ${fmt(usdtAvail)} USDT · Debit: ${((parseFloat(payoutAmt) || 0) / inrRate).toFixed(2)} USDT (+0.1% fee)
            </div>

            {payoutMsg ? <div className="text-xs font-medium text-primary">{payoutMsg}</div> : null}

            <div className="flex gap-2">
              <Button className="flex-1" onClick={handlePayoutSubmit} disabled={payoutLoading}>
                {payoutLoading ? "Submitting…" : `Request ₹${Number(payoutAmt || 0).toLocaleString("en-IN")} Payout`}
              </Button>
              <Button variant="outline" onClick={() => setShowPayoutModal(false)}>Cancel</Button>
            </div>
          </div>
        </div>
      ) : null}

      {/* Crypto Withdraw Modal */}
      {showWithdraw ? (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4" onClick={() => setShowWithdraw(false)}>
          <div className="w-full max-w-md rounded-2xl border border-border bg-card p-6 space-y-4" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between">
              <h2 className="font-display font-semibold text-lg">Crypto Withdrawal</h2>
              <Badge variant="outline" className="text-[10px] border-[hsl(var(--warning))]/40 text-[hsl(var(--warning))]">PENDING_REVIEW</Badge>
            </div>
            <div className="rounded-lg border border-border bg-background/50 p-2.5 text-[11px] text-muted-foreground">
              Funds are locked safely while address format, limits, and custody compliance are reviewed. No simulated or fake blockchain hashes are issued.
            </div>
            <div className="grid grid-cols-2 gap-2">
              <select
                className="rounded-lg border border-border bg-background px-3 py-2 text-sm"
                value={withdrawAsset}
                onChange={(e) => setWithdrawAsset(e.target.value)}
              >
                {["USDT", "BTC", "ETH", "SOL"].map((a) => <option key={a} value={a}>{a}</option>)}
              </select>
              <select
                className="rounded-lg border border-border bg-background px-3 py-2 text-sm"
                value={withdrawNet}
                onChange={(e) => setWithdrawNet(e.target.value)}
              >
                {["TRC20", "ERC20", "BEP20", "POLYGON", "BTC", "SOL"].map((n) => <option key={n} value={n}>{n}</option>)}
              </select>
            </div>
            <input
              className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm font-mono"
              type="number"
              placeholder="Amount"
              value={withdrawAmt}
              onChange={(e) => setWithdrawAmt(e.target.value)}
            />
            <input
              className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm font-mono"
              placeholder="Destination wallet address"
              value={withdrawDest}
              onChange={(e) => setWithdrawDest(e.target.value)}
            />
            <input
              className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm font-mono"
              placeholder="2FA Authenticator Code (if 2FA enabled)"
              value={withdrawTotp}
              onChange={(e) => setWithdrawTotp(e.target.value)}
              maxLength={6}
            />
            {withdrawMsg ? <div className="text-xs font-medium text-primary">{withdrawMsg}</div> : null}
            <div className="flex gap-2">
              <Button className="flex-1" variant="destructive" onClick={handleCryptoWithdraw} disabled={withdrawLoading}>
                {withdrawLoading ? "Processing…" : "Submit Withdrawal"}
              </Button>
              <Button variant="outline" onClick={() => setShowWithdraw(false)}>Cancel</Button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
