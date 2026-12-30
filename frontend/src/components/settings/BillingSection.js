import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { CreditCard, Download, ExternalLink, Wallet, ArrowUpRight } from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { useSubscription } from "@/context/SubscriptionContext";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import { SectionCard, InfoStat, Spinner } from "./shared";

export default function BillingSection() {
  const { subscription } = useSubscription();
  const [gwConfig, setGwConfig] = useState(null);
  const [transactions, setTransactions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [downloadingId, setDownloadingId] = useState("");

  useEffect(() => {
    let active = true;
    Promise.all([
      api.get("/payment/config").catch(() => ({ data: null })),
      api.get("/payment/transactions", { params: { limit: 30 } }).catch(() => ({ data: { transactions: [] } })),
    ]).then(([cfgRes, txRes]) => {
      if (!active) return;
      if (cfgRes?.data) setGwConfig(cfgRes.data);
      setTransactions(txRes?.data?.transactions || []);
      setLoading(false);
    });
    return () => { active = false; };
  }, []);

  const downloadInvoice = async (tx) => {
    const ref = tx.session_id || tx.id;
    if (!ref) return;
    setDownloadingId(ref);
    try {
      const res = await api.get(`/payments/invoice/${encodeURIComponent(ref)}`, { responseType: "blob" });
      const url = window.URL.createObjectURL(new Blob([res.data], { type: "text/html" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `signalforge-invoice-${String(ref).slice(0, 12)}.html`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
      toast.success("Invoice downloaded");
    } catch (err) {
      toast.error(getErrorMessage(err, "Failed to download invoice"));
    } finally {
      setDownloadingId("");
    }
  };

  const planName = subscription?.plan?.name || "Free";
  const subStatus = subscription?.status || "free";
  const renewalDate = subscription?.expires_at
    ? new Date(subscription.expires_at).toLocaleDateString()
    : "—";

  return (
    <div className="space-y-5">
      <SectionCard
        icon={CreditCard}
        title="Billing & Payment Gateways"
        description="Manage subscription plan, connected gateways (Razorpay, Cashfree, Stripe), and invoices."
        badge={
          <Badge variant="outline" className="border-primary/40 text-primary">
            Plan: {planName} ({subStatus})
          </Badge>
        }
        testId="settings-billing-panel"
      >
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <InfoStat label="Current Plan" value={planName} sub={`Status: ${subStatus.toUpperCase()}`} valueClass="text-primary text-lg" />
          <InfoStat label="Renewal / Expiry" value={renewalDate} sub="UTC billing cycle" />
          <InfoStat
            label="Signals Used Today"
            value={
              subscription?.usage?.signals_limit === -1
                ? `${subscription?.usage?.signals_today ?? 0} / ∞`
                : `${subscription?.usage?.signals_today ?? 0} / ${subscription?.usage?.signals_limit ?? 5}`
            }
            sub={`Active bots: ${subscription?.usage?.active_bots ?? 0}`}
          />
        </div>

        {/* Payment Gateway Status Cards */}
        <div>
          <div className="text-xs uppercase tracking-wider text-muted-foreground mb-2">
            Payment Gateway Connection Status
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
            {["razorpay", "cashfree", "stripe"].map((id) => {
              const g = gwConfig?.gateways?.[id];
              return (
                <div key={id} className="rounded-lg border border-border bg-background/40 p-3.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold capitalize text-sm">{id}</span>
                    <Badge
                      variant="outline"
                      className={
                        g?.configured
                          ? "text-[hsl(var(--up))] border-[hsl(var(--up))]/40"
                          : "text-[hsl(var(--warning))] border-[hsl(var(--warning))]/40"
                      }
                    >
                      {g?.configured ? g.mode || "Ready" : "Not configured"}
                    </Badge>
                  </div>
                  <div className="text-[11px] text-muted-foreground mt-1.5">
                    {g?.configured
                      ? `${g.currency} · Webhook & checkout active`
                      : `Set ${(g?.required_env || []).slice(0, 2).join(", ")}`}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <div className="flex flex-wrap gap-2 pt-1">
          <Link to="/pricing">
            <Button size="sm">
              <ArrowUpRight className="h-3.5 w-3.5 mr-1.5" /> Upgrade / Downgrade Plan
            </Button>
          </Link>
          <Link to="/wallet">
            <Button variant="outline" size="sm">
              <Wallet className="h-3.5 w-3.5 mr-1.5" /> Wallet &amp; Deposits
            </Button>
          </Link>
          <Link to="/pricing">
            <Button variant="outline" size="sm">
              <ExternalLink className="h-3.5 w-3.5 mr-1.5" /> Compare Tiers
            </Button>
          </Link>
        </div>
      </SectionCard>

      <SectionCard
        icon={Download}
        title="Billing & Payment Transaction History"
        description="Verified Razorpay, Cashfree, and Stripe charges with downloadable invoices."
      >
        {loading ? (
          <div className="text-xs text-muted-foreground flex items-center gap-2">
            <Spinner /> Loading billing history…
          </div>
        ) : !transactions.length ? (
          <div className="text-xs text-muted-foreground py-4 text-center border border-dashed border-border rounded-lg">
            No payment gateway transactions recorded yet.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Date</TableHead>
                  <TableHead>Gateway</TableHead>
                  <TableHead>Purpose</TableHead>
                  <TableHead className="text-right">Amount</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead className="text-right">Invoice</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {transactions.map((tx) => {
                  const ref = tx.session_id || tx.id;
                  const paid = String(tx.payment_status || tx.status || "").toLowerCase() === "paid";
                  return (
                    <TableRow key={ref} className="text-xs">
                      <TableCell className="font-mono whitespace-nowrap">
                        {tx.created_at ? new Date(tx.created_at).toLocaleDateString() : "—"}
                      </TableCell>
                      <TableCell className="uppercase font-medium">{tx.gateway || "STRIPE"}</TableCell>
                      <TableCell className="capitalize">
                        {(tx.purpose || "payment").replace("_", " ")}
                        {tx.plan_id ? ` (${tx.plan_id.toUpperCase()})` : ""}
                      </TableCell>
                      <TableCell className="text-right font-mono tabular-nums">
                        {tx.currency === "INR" ? "₹" : "$"}
                        {Number(tx.amount || 0).toLocaleString()} {tx.currency}
                      </TableCell>
                      <TableCell>
                        <Badge
                          variant="outline"
                          className={
                            paid
                              ? "text-[hsl(var(--up))] border-[hsl(var(--up))]/40"
                              : "text-muted-foreground"
                          }
                        >
                          {tx.payment_status || tx.status || "pending"}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-right">
                        <Button
                          variant="ghost"
                          size="sm"
                          disabled={downloadingId === ref}
                          onClick={() => downloadInvoice(tx)}
                        >
                          {downloadingId === ref ? <Spinner /> : <><Download className="h-3.5 w-3.5 mr-1" /> Invoice</>}
                        </Button>
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </div>
        )}
      </SectionCard>
    </div>
  );
}
