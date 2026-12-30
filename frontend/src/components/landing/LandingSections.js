import React, { useState } from "react";
import { Link } from "react-router-dom";
import {
  Brain,
  Activity,
  FlaskConical,
  ShieldCheck,
  Bot,
  KeyRound,
  Lock,
  TrendingUp,
  AlertTriangle,
  FileCheck2,
  UserCheck,
  Wallet,
} from "lucide-react";
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";

const WHY_CARDS = [
  {
    icon: Brain,
    title: "AI-Powered Market Intelligence",
    desc: "Combine deterministic technical indicators (RSI, MACD, EMA, Bollinger, ATR) with optional Claude & Gemini analysis in one workspace.",
  },
  {
    icon: Activity,
    title: "Real-Time Cryptocurrency Analytics",
    desc: "Monitor 1,000+ Global USDT and India INR pairs with live candlestick, area, OHLC bar, and % momentum charts.",
  },
  {
    icon: FlaskConical,
    title: "Advanced Strategy Backtesting",
    desc: "Evaluate SMA crossover, RSI mean-reversion, and MACD strategies on historical candles with equity curves and trade logs.",
  },
  {
    icon: ShieldCheck,
    title: "Intelligent Risk Management",
    desc: "Configure per-trade caps, daily/weekly loss circuit breakers, stop-loss, take-profit, trailing stops, and an Emergency Kill Switch.",
  },
  {
    icon: Bot,
    title: "Automated Trading Workflows",
    desc: "Run isolated Paper Sandbox trading or scheduled bots with active, paused, and stopped state controls and audit trails.",
  },
  {
    icon: KeyRound,
    title: "Secure Trading Integrations",
    desc: "Connect trade-only exchange API keys with withdrawals disabled, stored encrypted on the backend with masked UI display.",
  },
];

const SECURITY_ITEMS = [
  {
    icon: UserCheck,
    title: "Authentication & Session Control",
    desc: "Supports email/password (bcrypt hashing) and Google Sign-In, JWT sessions with server-side revocation, sign-out-all-devices, and optional TOTP 2FA.",
  },
  {
    icon: Lock,
    title: "Encrypted API Credentials",
    desc: "Exchange API keys, secrets, and passphrases are encrypted at rest on the backend using Fernet AEAD and are never exposed back to the browser.",
  },
  {
    icon: FileCheck2,
    title: "Payment & Webhook Verification",
    desc: "Razorpay, Cashfree, and Stripe transactions are verified via cryptographic HMAC-SHA256 signatures and server-side status checks before crediting.",
  },
  {
    icon: ShieldCheck,
    title: "Pre-Trade Risk Controls",
    desc: "Isolated capital vaults prevent bots from accessing remaining wallet balances. Stop-loss, drawdown caps, and an Emergency Stop guard execution.",
  },
  {
    icon: Wallet,
    title: "Non-Custodial Exchange Model",
    desc: "When using live exchange modes, API keys require withdrawals to remain disabled. Live orders are never fabricated when an exchange call fails.",
  },
  {
    icon: AlertTriangle,
    title: "Transparent Risk Disclosures",
    desc: "SignalForge is an analytical and automation software platform — not a registered advisor, broker, or custodian. Profits are never guaranteed.",
  },
];

const FAQ_ITEMS = [
  {
    q: "What is SignalForge?",
    a: "SignalForge is an AI-powered cryptocurrency market analytics, charting, backtesting, and automated trading workspace supporting both Global (USDT) and India (INR) market feeds.",
  },
  {
    q: "How does AI trading analysis work?",
    a: "SignalForge computes technical indicators (RSI, MACD, SMA, EMA, Bollinger Bands, ATR, and volume ratios), runs them through a 5-Agent Risk & Trade Quality engine, and optionally queries Claude Sonnet 4.5 and Gemini 2.5 Pro for structured trade setups.",
  },
  {
    q: "Can beginners use SignalForge?",
    a: "Yes. Beginners can start with the Free plan, explore live charts, inspect Watchlists and Alerts, and practice with a simulated $10,000 Paper Trading balance without risking real funds.",
  },
  {
    q: "Does SignalForge guarantee profits?",
    a: "No. Cryptocurrency markets are highly volatile and carry substantial risk of loss. AI confidence scores and Trade Intelligence ratings are analytical indicators only and never guarantee future returns.",
  },
  {
    q: "Can I practice without real money?",
    a: "Yes. Both the Paper Trading terminal and the isolated AI Auto Trader Paper Sandbox let you test strategies, stop-loss rules, and risk limits using virtual balances and live market prices.",
  },
  {
    q: "How does strategy backtesting work?",
    a: "Select a trading pair, timeframe, and strategy (such as SMA crossover, RSI mean reversion, or MACD) to simulate entries and exits over historical OHLCV candles and inspect equity curves, win rate, and trade logs.",
  },
  {
    q: "What are the subscription plans?",
    a: "Free ($0/month) includes live markets, 5 AI signals/day, paper trading, and basic backtesting. Pro ($19/month) adds 100 AI signals/day, dual-LLM side-by-side analysis, and 3 AI bots. Elite ($49/month) includes unlimited AI signals, unlimited bots, and testnet execution.",
  },
  {
    q: "How can I contact support?",
    a: "Visit our Help Center (/help) for setup guides or submit a tracked support ticket anytime on the Contact page (/contact). You can also manage billing and security directly inside Settings.",
  },
];

const INFO_DOCS = {
  privacy: {
    title: "Privacy Policy Summary",
    body: "SignalForge stores account profile metadata, user preferences, trading logs, and encrypted exchange credentials solely to operate your requested workspace features. API secrets are encrypted at rest and never exposed in browser storage or client responses. You may permanently delete your account and associated records anytime from Settings → Profile & Account.",
  },
  terms: {
    title: "Terms of Service Summary",
    body: "By using SignalForge you acknowledge that the platform provides market analytics, backtesting, and automated workflow software on an as-is basis. You are responsible for maintaining API key security (keeping withdrawals disabled), verifying local regulatory compliance, and reviewing orders before enabling live exchange execution.",
  },
  risk: {
    title: "Cryptocurrency Risk Disclosure",
    body: "Trading digital assets involves significant financial risk and can result in partial or total loss of invested capital. Historical backtest results and AI-generated signals do not guarantee future performance. Always test strategies in Paper Trading mode first and never allocate funds you cannot afford to lose.",
  },
  refund: {
    title: "Subscription & Refund Policy",
    body: "Paid subscriptions (Pro and Elite) are billed monthly via Razorpay, Cashfree, or Stripe. You can view invoices and plan expiry dates inside Settings → Billing & Gateways. Canceling stops future renewals while retaining access through the end of the active billing period.",
  },
  support: {
    title: "Help Center & Contact Support",
    body: "For account recovery, billing verification, or exchange API setup help, check the FAQ above and verify gateway/exchange connection statuses in Settings → Exchange APIs or Settings → Billing & Gateways. Keep your invoice ID or exchange test error message handy (never share your API secret or password).",
  },
};

export function WhyChooseSection() {
  return (
    <section id="why-signalforge" className="max-w-7xl mx-auto px-4 sm:px-6 py-14 border-t border-border/60">
      <div className="max-w-2xl mb-10">
        <div className="text-xs uppercase tracking-wider text-primary font-semibold">Platform Value</div>
        <h2 className="font-display font-semibold text-2xl md:text-3xl tracking-tight mt-1">
          Why Traders Choose SignalForge
        </h2>
        <p className="text-sm text-muted-foreground mt-2">
          Built around transparent data, disciplined risk limits, and modular trading workflows.
        </p>
      </div>
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {WHY_CARDS.map((card) => {
          const Icon = card.icon;
          return (
            <div
              key={card.title}
              className="group rounded-xl border border-border bg-card p-5 hover:border-primary/40 transition-colors"
            >
              <div className="h-10 w-10 rounded-lg bg-primary/10 border border-primary/20 flex items-center justify-center group-hover:bg-primary/15 transition-colors">
                <Icon className="h-5 w-5 text-primary" />
              </div>
              <h3 className="mt-4 font-display font-semibold text-base text-foreground">{card.title}</h3>
              <p className="mt-1.5 text-sm text-muted-foreground leading-relaxed">{card.desc}</p>
            </div>
          );
        })}
      </div>
    </section>
  );
}

export function SecurityTrustSection({ onOpenDoc }) {
  return (
    <section id="security" className="max-w-7xl mx-auto px-4 sm:px-6 py-14 border-t border-border/60">
      <div className="flex flex-wrap items-end justify-between gap-4 mb-8">
        <div className="max-w-2xl">
          <div className="text-xs uppercase tracking-wider text-primary font-semibold">Security &amp; Architecture</div>
          <h2 className="font-display font-semibold text-2xl md:text-3xl tracking-tight mt-1">
            Built with Security and Risk Awareness
          </h2>
          <p className="text-sm text-muted-foreground mt-2">
            Every security detail below reflects implemented platform safeguards — no exaggerated claims or profit guarantees.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link to="/risk-disclosure">
            <Button variant="outline" size="sm">Risk Disclosure</Button>
          </Link>
          <Link to="/security">
            <Button variant="outline" size="sm">Security Policy</Button>
          </Link>
          <Link to="/privacy">
            <Button variant="outline" size="sm">Privacy Policy</Button>
          </Link>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {SECURITY_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <div key={item.title} className="rounded-xl border border-border bg-card p-5 space-y-2">
              <div className="flex items-center gap-2.5">
                <Icon className="h-4 w-4 text-primary shrink-0" />
                <h3 className="font-display font-semibold text-sm text-foreground">{item.title}</h3>
              </div>
              <p className="text-xs text-muted-foreground leading-relaxed">{item.desc}</p>
            </div>
          );
        })}
      </div>
    </section>
  );
}

export function FaqSection() {
  return (
    <section id="faq" className="max-w-4xl mx-auto px-4 sm:px-6 py-14 border-t border-border/60">
      <div className="text-center mb-8">
        <div className="text-xs uppercase tracking-wider text-primary font-semibold">FAQ</div>
        <h2 className="font-display font-semibold text-2xl md:text-3xl tracking-tight mt-1">
          Frequently Asked Questions
        </h2>
        <p className="text-sm text-muted-foreground mt-2">
          Clear answers about AI analysis, paper trading, risk, and billing.
        </p>
      </div>

      <Accordion type="single" collapsible className="space-y-2">
        {FAQ_ITEMS.map((item, idx) => (
          <AccordionItem
            key={item.q}
            value={`faq-${idx}`}
            className="rounded-xl border border-border bg-card px-4 sm:px-5"
          >
            <AccordionTrigger className="text-left text-sm font-medium hover:no-underline py-4">
              {item.q}
            </AccordionTrigger>
            <AccordionContent className="text-sm text-muted-foreground leading-relaxed pb-4">
              {item.a}
            </AccordionContent>
          </AccordionItem>
        ))}
      </Accordion>
    </section>
  );
}

export function LandingFooter({ onOpenDoc }) {
  return (
    <footer className="border-t border-border bg-card/30">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 py-12 space-y-10">
        <div className="grid grid-cols-2 md:grid-cols-5 gap-8 text-xs text-muted-foreground">
          <div className="col-span-2 md:col-span-1 space-y-3">
            <div className="flex items-center gap-2 text-foreground font-display font-semibold text-base">
              <TrendingUp className="h-4 w-4 text-primary" /> SignalForge
            </div>
            <p className="leading-relaxed">
              AI-powered cryptocurrency analytics, live multi-market charting, backtesting, and risk-guarded automation.
            </p>
          </div>

          <div className="space-y-2">
            <div className="text-foreground font-semibold text-xs uppercase tracking-wider">Platform</div>
            <div><Link to="/dashboard" className="hover:text-foreground transition-colors">Dashboard</Link></div>
            <div><Link to="/live-market" className="hover:text-foreground transition-colors">Live Markets</Link></div>
            <div><Link to="/signals" className="hover:text-foreground transition-colors">AI Signals</Link></div>
            <div><Link to="/backtest" className="hover:text-foreground transition-colors">Backtesting</Link></div>
          </div>

          <div className="space-y-2">
            <div className="text-foreground font-semibold text-xs uppercase tracking-wider">Company</div>
            <div><Link to="/about" className="hover:text-foreground transition-colors" data-testid="footer-about-link">About SignalForge</Link></div>
            <div><Link to="/contact" className="hover:text-foreground transition-colors" data-testid="footer-contact-link">Contact</Link></div>
            <div><Link to="/help" className="hover:text-foreground transition-colors" data-testid="footer-help-link">Help Center</Link></div>
          </div>

          <div className="space-y-2">
            <div className="text-foreground font-semibold text-xs uppercase tracking-wider">Legal</div>
            <div><Link to="/privacy" className="hover:text-foreground transition-colors" data-testid="footer-privacy-link">Privacy Policy</Link></div>
            <div><Link to="/terms" className="hover:text-foreground transition-colors" data-testid="footer-terms-link">Terms of Service</Link></div>
            <div><Link to="/security" className="hover:text-foreground transition-colors" data-testid="footer-security-link">Security Policy</Link></div>
            <div><Link to="/risk-disclosure" className="hover:text-foreground transition-colors" data-testid="footer-risk-link">Risk Disclosure</Link></div>
            <div><Link to="/refund-policy" className="hover:text-foreground transition-colors" data-testid="footer-refund-link">Refund Policy</Link></div>
          </div>

          <div className="space-y-2">
            <div className="text-foreground font-semibold text-xs uppercase tracking-wider">Resources</div>
            <div><Link to="/security" className="hover:text-foreground transition-colors">Security Docs</Link></div>
            <div><Link to="/help" className="hover:text-foreground transition-colors">Help Guides</Link></div>
            <div><Link to="/contact" className="hover:text-foreground transition-colors">Support</Link></div>
            <div><Link to="/pricing" className="hover:text-foreground transition-colors">Pricing</Link></div>
          </div>
        </div>

        <div className="pt-6 border-t border-border/60 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 text-[11px] text-muted-foreground">
          <p className="max-w-2xl leading-relaxed">
            SignalForge provides AI-powered market analytics. Cryptocurrency trading involves financial risk. AI-generated signals do not guarantee profits.
          </p>
          <span className="font-mono shrink-0">© {new Date().getFullYear()} SignalForge</span>
        </div>
      </div>
    </footer>
  );
}

export function InfoDocDialog({ docKey, onClose }) {
  const doc = docKey ? INFO_DOCS[docKey] : null;
  return (
    <Dialog open={Boolean(doc)} onOpenChange={(o) => !o && onClose?.()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{doc?.title}</DialogTitle>
          <DialogDescription className="pt-2 leading-relaxed text-sm text-muted-foreground">
            {doc?.body}
          </DialogDescription>
        </DialogHeader>
        <div className="flex justify-end pt-2">
          <Button size="sm" variant="outline" onClick={onClose}>Close</Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

export function useDocModal() {
  const [docKey, setDocKey] = useState(null);
  return { docKey, openDoc: setDocKey, closeDoc: () => setDocKey(null) };
}
