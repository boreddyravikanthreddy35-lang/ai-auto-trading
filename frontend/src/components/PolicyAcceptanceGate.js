import React, { useState } from "react";
import { ShieldCheck, AlertTriangle, LogOut, ExternalLink } from "lucide-react";
import { toast } from "sonner";
import { useAuth } from "@/context/AuthContext";
import { getErrorMessage } from "@/lib/api";
import { Checkbox } from "@/components/ui/checkbox";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { POLICY_VERSION } from "@/data/legalPolicies";

export function PolicyAcceptanceGate() {
  const { user, acceptPolicies, signOut } = useAuth();
  const [terms, setTerms] = useState(false);
  const [privacy, setPrivacy] = useState(false);
  const [security, setSecurity] = useState(false);
  const [risk, setRisk] = useState(false);
  const [busy, setBusy] = useState(false);

  const allAccepted = terms && privacy && security && risk;

  const handleConfirm = async () => {
    if (!allAccepted || busy) return;
    setBusy(true);
    try {
      await acceptPolicies({
        accept_terms: terms,
        accept_privacy: privacy,
        accept_security: security,
        acknowledge_risk: risk,
        policy_version: user?.required_policy_version || POLICY_VERSION,
      });
      toast.success("Policies accepted — welcome to SignalForge");
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to record policy acceptance"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="min-h-screen bg-background text-foreground flex items-center justify-center p-4 sm:p-6"
      data-testid="policy-acceptance-gate"
    >
      <div className="w-full max-w-2xl rounded-2xl border border-border bg-card shadow-2xl p-6 sm:p-8 space-y-6">
        <div className="space-y-2 border-b border-border pb-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <div className="h-9 w-9 rounded-lg bg-primary/15 border border-primary/30 flex items-center justify-center">
                <ShieldCheck className="h-5 w-5 text-primary" />
              </div>
              <h1 className="font-display font-semibold text-xl sm:text-2xl tracking-tight">
                Review &amp; Accept Trading Policies
              </h1>
            </div>
            <Badge variant="outline" className="font-mono text-[11px] text-primary border-primary/40">
              v{user?.required_policy_version || POLICY_VERSION}
            </Badge>
          </div>
          <p className="text-sm text-muted-foreground">
            Signed in as <span className="text-foreground font-mono text-xs">{user?.email}</span>. Every SignalForge user must accept our updated Terms, Privacy, Security, and Risk policies before accessing trading and analytics tools.
          </p>
        </div>

        <div className="rounded-xl border border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10 p-4 flex items-start gap-3 text-xs sm:text-sm">
          <AlertTriangle className="h-5 w-5 text-[hsl(var(--warning))] shrink-0 mt-0.5" />
          <div className="space-y-1">
            <div className="font-display font-semibold text-foreground">
              Zero Responsibility for Profit or Loss
            </div>
            <p className="text-muted-foreground leading-relaxed">
              SignalForge provides market analytics and automation software only — not financial advice, brokerage, or custody. You bear 100% responsibility for any manual, AI-assisted, or automated trading profits, losses, slippage, fees, or exchange outages.
            </p>
          </div>
        </div>

        <div className="space-y-3 text-sm">
          <ConsentRow
            id="gate-terms"
            checked={terms}
            onCheckedChange={setTerms}
            href="/terms"
            linkLabel="Terms of Service"
            text="I accept the Terms of Service and agree that SignalForge is not responsible for any trading profits, losses, slippage, exchange errors, or financial decisions."
          />
          <ConsentRow
            id="gate-privacy"
            checked={privacy}
            onCheckedChange={setPrivacy}
            href="/privacy"
            linkLabel="Privacy Policy"
            text="I accept the Privacy Policy governing account metadata, policy audit timestamps, trading logs, and Fernet-encrypted API credentials."
          />
          <ConsentRow
            id="gate-security"
            checked={security}
            onCheckedChange={setSecurity}
            href="/security"
            linkLabel="Security Policy"
            text="I accept the Trading Security Policy: I will keep exchange API withdrawal permissions disabled, protect my account/2FA, and manage risk caps and Emergency Stop."
          />
          <ConsentRow
            id="gate-risk"
            checked={risk}
            onCheckedChange={setRisk}
            href="/risk-disclosure"
            linkLabel="Risk Disclosure"
            text="I acknowledge the Cryptocurrency Risk Disclosure: digital asset trading involves high risk of loss, and AI confidence scores do not guarantee future returns."
          />
        </div>

        <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3 pt-4 border-t border-border">
          <Button variant="ghost" onClick={signOut} className="text-muted-foreground hover:text-foreground">
            <LogOut className="h-4 w-4 mr-1.5" /> Decline &amp; Sign Out
          </Button>
          <Button
            onClick={handleConfirm}
            disabled={!allAccepted || busy}
            className="h-11 px-6"
            data-testid="policy-accept-submit-btn"
          >
            {busy ? "Recording Acceptance…" : "I Agree & Continue"}
          </Button>
        </div>
      </div>
    </div>
  );
}

function ConsentRow({ id, checked, onCheckedChange, href, linkLabel, text }) {
  return (
    <label
      htmlFor={id}
      className="flex items-start gap-3 rounded-xl border border-border bg-background/40 p-3.5 cursor-pointer hover:border-primary/40 transition-colors"
    >
      <Checkbox
        id={id}
        checked={checked}
        onCheckedChange={(v) => onCheckedChange(Boolean(v))}
        className="mt-0.5"
        data-testid={`${id}-checkbox`}
      />
      <span className="text-xs sm:text-sm text-muted-foreground leading-relaxed flex-1">
        {text}{" "}
        <a
          href={href}
          target="_blank"
          rel="noopener noreferrer"
          onClick={(e) => e.stopPropagation()}
          className="inline-flex items-center gap-1 text-primary underline underline-offset-4 font-medium"
        >
          Read {linkLabel} <ExternalLink className="h-3 w-3" />
        </a>
      </span>
    </label>
  );
}
