import React, { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { motion } from "framer-motion";
import {
  Check, Sparkles, ShieldCheck, Zap, Crown, ArrowRight, CreditCard, AlertCircle
} from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { openRazorpayCheckout, openCashfreeCheckout } from "@/lib/paymentSdk";
import { useAuth } from "@/context/AuthContext";
import { useSubscription } from "@/context/SubscriptionContext";
import { BackButton } from "@/components/BackButton";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";

const planIconMap = {
  free: ShieldCheck,
  pro: Zap,
  elite: Crown,
};

const GATEWAYS = [
  { id: "razorpay", label: "Razorpay (INR)", subtitle: "UPI · GPay · PhonePe · Cards" },
  { id: "cashfree", label: "Cashfree (INR)", subtitle: "UPI · Cards · NetBanking" },
  { id: "stripe", label: "Stripe (USD)", subtitle: "Global Cards · Apple Pay" },
];

export default function PricingPage() {
  const [plans, setPlans] = useState(null);
  const [gwStatus, setGwStatus] = useState(null);
  const [gateway, setGateway] = useState("razorpay");
  const [busyPlan, setBusyPlan] = useState(null);
  const { user } = useAuth();
  const { subscription, refresh } = useSubscription();
  const nav = useNavigate();

  useEffect(() => {
    (async () => {
      try {
        const [plansRes, cfgRes] = await Promise.all([
          api.get("/payments/plans"),
          api.get("/payment/config").catch(() => ({ data: null })),
        ]);
        setPlans(plansRes.data?.plans || []);
        const gws = cfgRes?.data?.gateways || null;
        setGwStatus(gws);
        if (gws) {
          const preferred = ["razorpay", "cashfree", "stripe"].find((id) => gws[id]?.configured);
          if (preferred) setGateway(preferred);
        }
      } catch {
        setPlans([]);
      }
    })();
  }, []);

  const selectedGwInfo = gwStatus?.[gateway];
  const isInrGateway = gateway === "razorpay" || gateway === "cashfree";

  const startCheckout = async (planId) => {
    if (!user) return nav("/signup", { state: { from: { pathname: "/pricing" } } });
    setBusyPlan(planId);
    try {
      const { data } = await api.post("/payments/checkout", {
        plan_id: planId,
        origin_url: window.location.origin,
        gateway,
      });

      if (gateway === "stripe") {
        if (data.checkout_url) {
          window.location.href = data.checkout_url;
          return;
        }
        toast.error("Failed to create Stripe Checkout session");
        return;
      }

      if (gateway === "razorpay") {
        await openRazorpayCheckout(data, {
          name: user?.name || "Trader",
          email: user?.email || "",
          description: `SignalForge ${planId.toUpperCase()} Monthly Subscription`,
          onVerify: async (rzpPayload) => {
            try {
              const verifyRes = await api.post("/payments/razorpay/verify", rzpPayload);
              if (verifyRes.data?.status === "ok" || verifyRes.data?.status === "success") {
                toast.success(`Upgraded to ${planId.toUpperCase()}!`);
                await refresh();
                nav(`/billing/success?session_id=${encodeURIComponent(data.order_id)}`);
              } else {
                toast.error("Payment verification failed");
              }
            } catch (err) {
              toast.error(getErrorMessage(err, "Payment verification failed"));
            } finally {
              setBusyPlan(null);
            }
          },
          onDismiss: () => setBusyPlan(null),
          onError: (msg) => {
            toast.error(msg);
            setBusyPlan(null);
          },
        });
        return;
      }

      if (gateway === "cashfree") {
        await openCashfreeCheckout(data, {
          onComplete: async (orderId) => {
            try {
              const verifyRes = await api.post("/payments/cashfree/verify", { order_id: orderId });
              if (verifyRes.data?.payment_status === "paid" || verifyRes.data?.status === "success") {
                toast.success(`Upgraded to ${planId.toUpperCase()}!`);
                await refresh();
                nav(`/billing/success?cf_order_id=${encodeURIComponent(orderId)}`);
              } else {
                nav(`/billing/success?cf_order_id=${encodeURIComponent(orderId)}`);
              }
            } catch (err) {
              toast.error(getErrorMessage(err, "Cashfree verification failed"));
            } finally {
              setBusyPlan(null);
            }
          },
          onError: (msg) => {
            toast.error(msg);
            setBusyPlan(null);
          },
        });
        return;
      }
    } catch (e) {
      toast.error(getErrorMessage(e, "Checkout failed"));
      setBusyPlan(null);
    }
  };

  return (
    <div className="min-h-screen bg-background text-foreground">
      <div className="relative">
        <div className="absolute inset-0 hero-glow pointer-events-none" />

        {/* Header */}
        <header className="relative border-b border-border/60">
          <div className="max-w-7xl mx-auto px-6 h-14 flex items-center justify-between">
            <BackButton fallbackTo={user ? "/dashboard" : "/"} testId="pricing-back-btn" />
            <div className="text-xs text-muted-foreground flex items-center gap-1.5">
              <CreditCard className="h-3.5 w-3.5 text-primary" />
              Secured Checkout · Razorpay · Cashfree · Stripe
            </div>
          </div>
        </header>

        <div className="relative max-w-6xl mx-auto px-6 pt-12 pb-8 text-center">
          <Badge className="mb-4 bg-primary/10 text-primary border-primary/30" variant="outline">
            <Sparkles className="h-3 w-3 mr-1" /> Choose your plan
          </Badge>
          <h1 className="font-display font-semibold text-3xl md:text-5xl leading-tight tracking-tight">
            Trade smarter with an AI analyst.
          </h1>
          <p className="mt-3 text-muted-foreground max-w-xl mx-auto">
            Upgrade via Razorpay (UPI/Cards/NetBanking), Cashfree, or Stripe for expanded daily AI signals, automated trading bots, and priority execution.
          </p>
          {subscription ? (
            <div className="mt-4 text-xs text-muted-foreground">
              Currently on <span className="text-foreground font-medium">{subscription.plan?.name || "Free"}</span>
              {subscription.expires_at ? ` · renews ${new Date(subscription.expires_at).toLocaleDateString()}` : ""}
            </div>
          ) : null}

          {/* Payment Gateway Selector */}
          <div className="mt-8 max-w-2xl mx-auto">
            <div className="text-xs uppercase tracking-wider text-muted-foreground mb-2.5">
              Select Payment Gateway
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5" data-testid="pricing-gateway-selector">
              {GATEWAYS.map((g) => {
                const info = gwStatus?.[g.id];
                const configured = Boolean(info?.configured);
                const active = gateway === g.id;
                return (
                  <button
                    key={g.id}
                    type="button"
                    onClick={() => setGateway(g.id)}
                    data-testid={`gateway-select-${g.id}`}
                    className={`rounded-xl border px-3.5 py-2.5 text-left transition-colors ${
                      active
                        ? "border-primary bg-primary/10"
                        : "border-border bg-card hover:bg-muted/40"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-display font-semibold text-sm">{g.label}</span>
                      <Badge
                        variant="outline"
                        className={`text-[10px] ${
                          configured
                            ? "text-[hsl(var(--up))] border-[hsl(var(--up))]/40"
                            : "text-[hsl(var(--warning))] border-[hsl(var(--warning))]/40"
                        }`}
                      >
                        {configured ? (info?.mode || "Ready") : "Setup Needed"}
                      </Badge>
                    </div>
                    <div className="text-[11px] text-muted-foreground mt-0.5">{g.subtitle}</div>
                  </button>
                );
              })}
            </div>

            {gwStatus && !selectedGwInfo?.configured ? (
              <div className="mt-3 rounded-lg border border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10 px-4 py-2.5 text-xs text-left flex items-start gap-2">
                <AlertCircle className="h-4 w-4 text-[hsl(var(--warning))] shrink-0 mt-0.5" />
                <div>
                  <span className="font-medium text-foreground">
                    {GATEWAYS.find((g) => g.id === gateway)?.label} credentials not configured yet.
                  </span>{" "}
                  <span className="text-muted-foreground">
                    Set {(selectedGwInfo?.required_env || []).join(", ")} in{" "}
                    <code className="text-foreground">backend/.env</code> to process live or sandbox checkout.
                  </span>
                </div>
              </div>
            ) : null}
          </div>
        </div>
      </div>

      {/* Plan cards */}
      <section className="max-w-6xl mx-auto px-6 pb-20">
        {!plans ? (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {[0, 1, 2].map((i) => (
              <div key={i} className="rounded-2xl border border-border bg-card p-6 h-80 animate-pulse" />
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {plans.map((p) => {
              const Icon = planIconMap[p.id] || ShieldCheck;
              const isCurrent = subscription?.plan_id === p.id;
              const isPro = p.id === "pro";
              return (
                <motion.div
                  key={p.id}
                  initial={{ opacity: 0, y: 8 }}
                  whileInView={{ opacity: 1, y: 0 }}
                  viewport={{ once: true }}
                  transition={{ duration: 0.3 }}
                  className={`relative rounded-2xl border ${isPro ? "border-primary/60 ring-1 ring-primary/40" : "border-border"} bg-card p-6 flex flex-col`}
                  data-testid={`pricing-card-${p.id}`}
                >
                  {isPro ? (
                    <div className="absolute -top-3 left-1/2 -translate-x-1/2">
                      <Badge className="bg-primary text-primary-foreground">Most popular</Badge>
                    </div>
                  ) : null}
                  {isCurrent ? (
                    <div className="absolute -top-3 right-4">
                      <Badge variant="outline" className="bg-background text-[hsl(var(--success))] border-[hsl(var(--success))]/40">Current plan</Badge>
                    </div>
                  ) : null}
                  <div className="flex items-center gap-2">
                    <div className="h-9 w-9 rounded-lg bg-primary/10 border border-primary/20 flex items-center justify-center">
                      <Icon className="h-4 w-4 text-primary" />
                    </div>
                    <div>
                      <div className="font-display text-lg font-semibold">{p.name}</div>
                      <div className="text-xs text-muted-foreground">{p.description}</div>
                    </div>
                  </div>
                  <div className="mt-5 flex items-baseline gap-2">
                    {isInrGateway && p.price_monthly > 0 && p.price_inr ? (
                      <>
                        <span className="font-display text-4xl font-semibold">
                          ₹{Number(p.price_inr).toLocaleString("en-IN")}
                        </span>
                        <span className="text-sm text-muted-foreground">
                          / month (${Number(p.price_monthly).toFixed(0)})
                        </span>
                      </>
                    ) : (
                      <>
                        <span className="font-display text-4xl font-semibold">
                          ${Number(p.price_monthly).toFixed(0)}
                        </span>
                        <span className="text-sm text-muted-foreground">/ month</span>
                      </>
                    )}
                  </div>
                  <ul className="mt-5 space-y-2 flex-1">
                    {p.features.map((f) => (
                      <li key={f} className="flex items-start gap-2 text-sm">
                        <Check className="h-4 w-4 text-primary shrink-0 mt-0.5" />
                        <span>{f}</span>
                      </li>
                    ))}
                  </ul>
                  <div className="mt-6">
                    {p.id === "free" ? (
                      <Button variant="outline" className="w-full" disabled={isCurrent} onClick={() => nav(user ? "/dashboard" : "/signup")} data-testid="pricing-cta-free">
                        {isCurrent ? "You're on Free" : (user ? "Go to dashboard" : "Sign up free")}
                      </Button>
                    ) : (
                      <Button
                        className="w-full"
                        disabled={isCurrent || busyPlan === p.id}
                        onClick={() => startCheckout(p.id)}
                        data-testid={`pricing-cta-${p.id}`}
                      >
                        {isCurrent ? "Current plan" : busyPlan === p.id ? (
                          <><span className="h-4 w-4 border-2 border-primary-foreground border-t-transparent rounded-full animate-spin mr-2" /> Starting checkout…</>
                        ) : (
                          <>Upgrade to {p.name} <ArrowRight className="h-4 w-4 ml-1" /></>
                        )}
                      </Button>
                    )}
                  </div>
                </motion.div>
              );
            })}
          </div>
        )}

        {/* Billing info */}
        <div className="mt-12 grid grid-cols-1 md:grid-cols-3 gap-4 text-sm">
          <FaqCard
            title="Verified Gateway Billing"
            body="All subscription upgrades are verified server-side via HMAC-SHA256 signatures and gateway payment lookup before your plan is activated."
          />
          <FaqCard
            title="Supported Payment Methods"
            body="Pay in INR using UPI (GPay, PhonePe, Paytm), Cards, or NetBanking via Razorpay/Cashfree, or pay globally in USD via Stripe Checkout."
          />
          <FaqCard
            title="Billing Cycle"
            body="Each upgrade activates your plan for 30 days. You can also fund your trading wallet directly from the Wallet page via the same gateways."
          />
        </div>
      </section>
    </div>
  );
}

function FaqCard({ title, body }) {
  return (
    <div className="rounded-xl border border-border bg-card p-5">
      <div className="font-display font-semibold">{title}</div>
      <div className="mt-1 text-muted-foreground text-sm">{body}</div>
    </div>
  );
}
