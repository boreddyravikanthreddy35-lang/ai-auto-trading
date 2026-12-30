import React, { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import {
  TrendingUp,
  AlertTriangle,
  ShieldCheck,
  CheckCircle2,
  Search,
  Send,
  ArrowRight,
  Clock,
  Lock,
} from "lucide-react";

import { api, getErrorMessage } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { BackButton } from "@/components/BackButton";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { LandingFooter } from "@/components/landing/LandingSections";
import { DOC_NAV, POLICY_DOCS, POLICY_VERSION } from "@/data/legalPolicies";

export default function LegalAndCompanyPage({ pageKey }) {
  const { user } = useAuth();
  const doc = POLICY_DOCS[pageKey] || null;
  const isContact = pageKey === "contact";
  const isHelp = pageKey === "help";

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: "instant" });
    const navItem = DOC_NAV.find((n) => n.key === pageKey);
    document.title = navItem
      ? `${navItem.title} — SignalForge`
      : "SignalForge — Policies & Help";
  }, [pageKey]);

  return (
    <div className="min-h-screen bg-background text-foreground flex flex-col overflow-x-hidden">
      {/* Compact Sticky Header */}
      <header className="sticky top-0 z-40 border-b border-border/70 bg-background/90 backdrop-blur-md">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <BackButton fallbackTo="/" label="Back" />
            <Link to="/" className="flex items-center gap-2 shrink-0">
              <div className="h-8 w-8 rounded-lg bg-primary/15 border border-primary/30 flex items-center justify-center">
                <TrendingUp className="h-4 w-4 text-primary" />
              </div>
              <span className="font-display font-semibold text-base tracking-tight hidden sm:inline">
                SignalForge
              </span>
            </Link>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <Link to="/">
              <Button variant="ghost" size="sm">Home</Button>
            </Link>
            <Link to={user ? "/dashboard" : "/signup"}>
              <Button size="sm">
                {user ? "Open Dashboard" : "Get Started"} <ArrowRight className="h-3.5 w-3.5 ml-1" />
              </Button>
            </Link>
          </div>
        </div>
      </header>

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 py-10">
        {/* Horizontal Mobile/Tablet Quick Tabs */}
        <div className="lg:hidden flex items-center gap-1.5 overflow-x-auto pb-4 mb-6 border-b border-border/60">
          {DOC_NAV.map((item) => (
            <Link
              key={item.key}
              to={item.path}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium whitespace-nowrap border transition-colors ${
                item.key === pageKey
                  ? "bg-primary/15 border-primary/40 text-primary"
                  : "border-border bg-card text-muted-foreground hover:text-foreground"
              }`}
            >
              {item.title}
            </Link>
          ))}
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
          {/* Desktop Left Sidebar Navigation */}
          <aside className="hidden lg:block lg:col-span-3 sticky top-24 space-y-6">
            {["Legal", "Company"].map((group) => (
              <div key={group} className="space-y-1.5">
                <div className="px-3 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                  {group}
                </div>
                {DOC_NAV.filter((n) => n.group === group).map((item) => {
                  const active = item.key === pageKey;
                  return (
                    <Link
                      key={item.key}
                      to={item.path}
                      className={`block px-3 py-2 rounded-lg text-sm transition-colors ${
                        active
                          ? "bg-primary/12 text-primary font-medium border border-primary/30"
                          : "text-muted-foreground hover:text-foreground hover:bg-card"
                      }`}
                    >
                      {item.title}
                    </Link>
                  );
                })}
              </div>
            ))}

            <div className="rounded-xl border border-border bg-card p-4 text-xs text-muted-foreground space-y-2">
              <div className="flex items-center gap-1.5 text-foreground font-semibold">
                <Lock className="h-3.5 w-3.5 text-primary" /> Policy Version
              </div>
              <div className="font-mono text-[11px]">v{POLICY_VERSION}</div>
              {user ? (
                user.policies_accepted ? (
                  <div className="flex items-start gap-1.5 text-[hsl(var(--up))] text-[11px]">
                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                    <span>
                      Accepted on {user.policy_accepted_at ? new Date(user.policy_accepted_at).toLocaleDateString() : "file"}
                    </span>
                  </div>
                ) : (
                  <div className="text-[hsl(var(--warning))] text-[11px]">
                    Pending acceptance — open Dashboard to confirm.
                  </div>
                )
              ) : (
                <div className="text-[11px]">Required upon account registration and sign-in.</div>
              )}
            </div>
          </aside>

          {/* Main Document / Help / Contact Area */}
          <article className="lg:col-span-9 min-w-0">
            {isContact ? (
              <ContactSection user={user} />
            ) : isHelp ? (
              <HelpCenterSection doc={doc} />
            ) : (
              <PolicyDocumentSection doc={doc} pageKey={pageKey} user={user} />
            )}
          </article>
        </div>
      </main>

      <LandingFooter />
    </div>
  );
}

function PolicyDocumentSection({ doc, pageKey, user }) {
  if (!doc) return null;
  const isWarn = doc.callout?.tone === "warning";

  return (
    <div className="space-y-6" data-testid={`policy-page-${pageKey}`}>
      <div className="space-y-2 border-b border-border pb-6">
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="outline" className="text-[11px] font-mono text-primary border-primary/35 bg-primary/10">
            {doc.eyebrow}
          </Badge>
          {user?.policies_accepted && ["terms", "privacy", "security", "risk"].includes(pageKey) ? (
            <Badge variant="outline" className="text-[11px] font-mono text-[hsl(var(--up))] border-[hsl(var(--up))]/40 bg-[hsl(var(--up))]/10">
              <CheckCircle2 className="h-3 w-3 mr-1" /> Accepted by {user.email}
            </Badge>
          ) : null}
        </div>
        <h1 className="font-display font-semibold text-2xl sm:text-3xl md:text-4xl tracking-tight">
          {doc.title}
        </h1>
        <p className="text-sm sm:text-base text-muted-foreground leading-relaxed max-w-3xl">
          {doc.subtitle}
        </p>
      </div>

      {doc.callout ? (
        <div
          className={`rounded-xl border p-4 sm:p-5 flex items-start gap-3 ${
            isWarn
              ? "border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10"
              : "border-primary/35 bg-primary/10"
          }`}
        >
          {isWarn ? (
            <AlertTriangle className="h-5 w-5 text-[hsl(var(--warning))] shrink-0 mt-0.5" />
          ) : (
            <ShieldCheck className="h-5 w-5 text-primary shrink-0 mt-0.5" />
          )}
          <div className="space-y-1 text-sm">
            <div className="font-display font-semibold text-foreground">{doc.callout.title}</div>
            <p className="text-muted-foreground leading-relaxed">{doc.callout.text}</p>
          </div>
        </div>
      ) : null}

      <div className="space-y-5">
        {doc.sections.map((sec) => (
          <section key={sec.heading} className="rounded-xl border border-border bg-card p-5 sm:p-6 space-y-3">
            <h2 className="font-display font-semibold text-lg text-foreground">{sec.heading}</h2>
            {(sec.paragraphs || []).map((p, idx) => (
              <p key={idx} className="text-sm text-muted-foreground leading-relaxed">
                {p}
              </p>
            ))}
            {(sec.bullets || []).length ? (
              <ul className="space-y-2 text-sm text-muted-foreground list-disc pl-5">
                {sec.bullets.map((b, idx) => (
                  <li key={idx} className="leading-relaxed">{b}</li>
                ))}
              </ul>
            ) : null}
          </section>
        ))}
      </div>

      <div className="rounded-xl border border-border/70 bg-card/50 p-4 flex flex-wrap items-center justify-between gap-3 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1.5 font-mono">
          <Clock className="h-3.5 w-3.5" /> Effective Date: {POLICY_VERSION}
        </span>
        <div className="flex flex-wrap gap-3">
          <Link to="/terms" className="hover:text-foreground underline underline-offset-4">Terms</Link>
          <Link to="/privacy" className="hover:text-foreground underline underline-offset-4">Privacy</Link>
          <Link to="/security" className="hover:text-foreground underline underline-offset-4">Security</Link>
          <Link to="/risk-disclosure" className="hover:text-foreground underline underline-offset-4">Risk Disclosure</Link>
          <Link to="/contact" className="hover:text-foreground underline underline-offset-4">Contact Support</Link>
        </div>
      </div>
    </div>
  );
}

function HelpCenterSection({ doc }) {
  const [query, setQuery] = useState("");
  const guides = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return doc.guides || [];
    return (doc.guides || []).filter(
      (g) =>
        g.title.toLowerCase().includes(q) ||
        g.category.toLowerCase().includes(q) ||
        g.steps.some((s) => s.toLowerCase().includes(q))
    );
  }, [doc, query]);

  return (
    <div className="space-y-6" data-testid="help-center-page">
      <div className="space-y-2 border-b border-border pb-6">
        <Badge variant="outline" className="text-[11px] font-mono text-primary border-primary/35 bg-primary/10">
          {doc.eyebrow}
        </Badge>
        <h1 className="font-display font-semibold text-2xl sm:text-3xl md:text-4xl tracking-tight">
          {doc.title}
        </h1>
        <p className="text-sm sm:text-base text-muted-foreground leading-relaxed max-w-3xl">
          {doc.subtitle}
        </p>
        <div className="relative max-w-md pt-2">
          <Search className="h-4 w-4 text-muted-foreground absolute left-3 top-[calc(50%+4px)] -translate-y-1/2" />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search guides (e.g., 2FA, API key, Emergency Stop)…"
            className="pl-9 h-10"
            data-testid="help-search-input"
          />
        </div>
      </div>

      {guides.length ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {guides.map((g) => (
            <div key={g.title} className="rounded-xl border border-border bg-card p-5 space-y-3">
              <Badge variant="outline" className="text-[10px] uppercase font-mono">
                {g.category}
              </Badge>
              <h2 className="font-display font-semibold text-base text-foreground">{g.title}</h2>
              <ol className="space-y-2 text-sm text-muted-foreground list-decimal pl-5">
                {g.steps.map((s, idx) => (
                  <li key={idx} className="leading-relaxed">{s}</li>
                ))}
              </ol>
            </div>
          ))}
        </div>
      ) : (
        <div className="rounded-xl border border-border bg-card p-8 text-center text-sm text-muted-foreground">
          No guides matched &ldquo;{query}&rdquo;. Try contacting support below.
        </div>
      )}

      <div className="rounded-xl border border-primary/30 bg-primary/10 p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="font-display font-semibold text-foreground">Still need help?</div>
          <p className="text-xs text-muted-foreground">
            Submit a support inquiry with your invoice ID or exchange error message (never share API secrets or passwords).
          </p>
        </div>
        <Link to="/contact">
          <Button size="sm">Contact Support <ArrowRight className="h-3.5 w-3.5 ml-1" /></Button>
        </Link>
      </div>
    </div>
  );
}

function ContactSection({ user }) {
  const [name, setName] = useState(user?.name || "");
  const [email, setEmail] = useState(user?.email || "");
  const [category, setCategory] = useState("general");
  const [subject, setSubject] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [ticket, setTicket] = useState(null);

  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    try {
      const { data } = await api.post("/support/contact", {
        name: name.trim(),
        email: email.trim(),
        category,
        subject: subject.trim(),
        message: message.trim(),
      });
      setTicket(data);
      toast.success(`Inquiry received (${data.ticket_id})`);
      setSubject("");
      setMessage("");
    } catch (err) {
      toast.error(getErrorMessage(err, "Could not submit your inquiry"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6" data-testid="contact-page">
      <div className="space-y-2 border-b border-border pb-6">
        <Badge variant="outline" className="text-[11px] font-mono text-primary border-primary/35 bg-primary/10">
          Support &amp; Inquiries
        </Badge>
        <h1 className="font-display font-semibold text-2xl sm:text-3xl md:text-4xl tracking-tight">
          Contact SignalForge
        </h1>
        <p className="text-sm sm:text-base text-muted-foreground leading-relaxed max-w-2xl">
          Questions about billing, exchange API connections, security reports, or account policies? Log a support ticket directly below.
        </p>
      </div>

      <div className="rounded-xl border border-[hsl(var(--warning))]/35 bg-[hsl(var(--warning))]/10 p-4 flex items-start gap-2.5 text-xs text-muted-foreground">
        <AlertTriangle className="h-4 w-4 text-[hsl(var(--warning))] shrink-0 mt-0.5" />
        <span>
          <strong className="text-foreground">Security reminder:</strong> Never share your password, 2FA backup codes, UPI PIN, or exchange API secret in any message.
        </span>
      </div>

      {ticket ? (
        <div className="rounded-xl border border-[hsl(var(--up))]/40 bg-[hsl(var(--up))]/10 p-6 space-y-2" data-testid="contact-success-card">
          <div className="flex items-center gap-2 text-[hsl(var(--up))] font-display font-semibold text-lg">
            <CheckCircle2 className="h-5 w-5" /> Inquiry Logged
          </div>
          <p className="text-sm text-foreground">
            Reference Ticket ID: <span className="font-mono font-bold text-primary">{ticket.ticket_id}</span>
          </p>
          <p className="text-xs text-muted-foreground">{ticket.message}</p>
          <div className="pt-2">
            <Button variant="outline" size="sm" onClick={() => setTicket(null)}>
              Send Another Message
            </Button>
          </div>
        </div>
      ) : null}

      <form onSubmit={submit} className="rounded-xl border border-border bg-card p-5 sm:p-6 space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div className="space-y-1.5">
            <Label htmlFor="contact-name">Your Name</Label>
            <Input id="contact-name" required minLength={2} value={name} onChange={(e) => setName(e.target.value)} placeholder="Alex Rivera" />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="contact-email">Email Address</Label>
            <Input id="contact-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" />
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div className="space-y-1.5">
            <Label htmlFor="contact-category">Category</Label>
            <select
              id="contact-category"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
            >
              <option value="general">General Inquiry</option>
              <option value="billing">Billing &amp; Subscription</option>
              <option value="exchange_api">Exchange API Setup</option>
              <option value="security">Security Report</option>
              <option value="bug_report">Bug Report</option>
              <option value="legal">Legal &amp; Privacy</option>
            </select>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="contact-subject">Subject</Label>
            <Input id="contact-subject" required minLength={3} value={subject} onChange={(e) => setSubject(e.target.value)} placeholder="Brief summary of your question" />
          </div>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="contact-message">Message</Label>
          <Textarea
            id="contact-message"
            required
            minLength={10}
            rows={5}
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            placeholder="Describe your question, invoice ID, or error message (no secrets)…"
          />
        </div>

        <Button type="submit" disabled={busy} data-testid="contact-submit-btn">
          {busy ? "Submitting…" : <><Send className="h-4 w-4 mr-1.5" /> Submit Inquiry</>}
        </Button>
      </form>
    </div>
  );
}
