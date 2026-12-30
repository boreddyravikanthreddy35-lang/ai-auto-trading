import React, { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import {
  AlertCircle,
  Camera,
  CheckCircle2,
  Clock,
  CreditCard,
  ExternalLink,
  KeyRound,
  Lock,
  Mail,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Smartphone,
  UserCheck,
  XCircle,
} from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";

const STEP_BADGE_MAP = {
  VERIFIED: "text-[hsl(var(--up))] border-[hsl(var(--up))]/40 bg-[hsl(var(--up))]/10",
  IN_PROGRESS: "text-primary border-primary/40 bg-primary/10",
  REJECTED: "text-[hsl(var(--down))] border-[hsl(var(--down))]/40 bg-[hsl(var(--down))]/10",
  PROVIDER_REQUIRED: "text-[hsl(var(--warning))] border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10",
  ADMIN_REVIEW_REQUIRED: "text-cyan-300 border-cyan-400/40 bg-cyan-400/10",
  PENDING: "text-muted-foreground border-border bg-muted/30",
};

const STEP_LABELS = {
  VERIFIED: "Verified",
  IN_PROGRESS: "In Progress",
  REJECTED: "Rejected",
  PROVIDER_REQUIRED: "Provider Required",
  ADMIN_REVIEW_REQUIRED: "Admin Review Required",
  PENDING: "Pending",
};

const STEP_ICON = {
  email: Mail,
  mobile: Smartphone,
  digilocker: ShieldCheck,
  pan: CreditCard,
  liveness: Camera,
  compliance: UserCheck,
  exchange: KeyRound,
  activation: ShieldCheck,
};

export function KycOnboardingForm({
  account,
  checklist,
  providerReadiness,
  docRefs,
  digilockerCallbackState,
  onClearCallback,
  onUpdated,
}) {
  const [dlConsent, setDlConsent] = useState(false);
  const [dlBusy, setDlBusy] = useState(false);
  const [dlMessage, setDlMessage] = useState("");

  const [mobileInput, setMobileInput] = useState("");
  const [otpCode, setOtpCode] = useState("");
  const [otpNote, setOtpNote] = useState("");
  const [otpBusy, setOtpBusy] = useState(false);

  const [panInput, setPanInput] = useState("");
  const [panBusy, setPanBusy] = useState(false);
  const [panNote, setPanNote] = useState("");

  const [livenessBusy, setLivenessBusy] = useState(false);
  const [livenessNote, setLivenessNote] = useState("");

  const [activateConfirm, setActivateConfirm] = useState(false);
  const [activateBusy, setActivateBusy] = useState(false);

  const dlCfg = providerReadiness?.digilocker || {};
  const kycProv = providerReadiness?.kyc_provider || {};
  const smsCfg = providerReadiness?.sms_otp || {};

  const handleStartDigiLocker = async () => {
    if (!dlConsent) {
      toast.error("Accept the DigiLocker consent disclosure first.");
      return;
    }
    setDlBusy(true);
    setDlMessage("");
    try {
      const { data } = await api.post("/trading-account/digilocker/initiate", {
        consent_accepted: true,
        policy_version: "2026-12",
      });
      if (data?.authorization_url) {
        toast.info("Redirecting to official DigiLocker authorization page…");
        window.location.assign(data.authorization_url);
      } else {
        setDlMessage("Provider did not return an authorization URL.");
      }
    } catch (err) {
      const msg = getErrorMessage(err, "Provider Configuration Required for DigiLocker.");
      setDlMessage(msg);
      toast.error(msg);
    } finally {
      setDlBusy(false);
    }
  };

  const handleRequestOtp = async () => {
    setOtpBusy(true);
    setOtpNote("");
    try {
      const { data } = await api.post("/trading-account/mobile/request-otp", {
        mobile_number: mobileInput.trim() || undefined,
      });
      setOtpNote(data.note || (data.sent ? "OTP dispatched via SMS." : "SMS provider not configured."));
      toast.info(data.sms_provider_configured ? "OTP sent via SMS." : "Provider Configuration Required for SMS OTP.");
      onUpdated?.();
    } catch (err) {
      const msg = getErrorMessage(err, "Could not request SMS OTP.");
      setOtpNote(msg);
      toast.error(msg);
    } finally {
      setOtpBusy(false);
    }
  };

  const handleVerifyOtp = async () => {
    setOtpBusy(true);
    try {
      await api.post("/trading-account/mobile/verify-otp", { code: otpCode.trim() });
      toast.success("Mobile number verified.");
      setOtpCode("");
      onUpdated?.();
    } catch (err) {
      toast.error(getErrorMessage(err, "Invalid or expired OTP."));
    } finally {
      setOtpBusy(false);
    }
  };

  const handleVerifyPan = async () => {
    setPanBusy(true);
    setPanNote("");
    try {
      const { data } = await api.post("/trading-account/pan/verify", { pan_number: panInput.trim().toUpperCase() });
      setPanNote(data.detail || "PAN submitted.");
      setPanInput("");
      toast.info(data.detail || "PAN encrypted and queued.");
      onUpdated?.();
    } catch (err) {
      const msg = getErrorMessage(err, "PAN verification provider required.");
      setPanNote(msg);
      toast.error(msg);
      onUpdated?.();
    } finally {
      setPanBusy(false);
    }
  };

  const handleStartLiveness = async () => {
    setLivenessBusy(true);
    setLivenessNote("");
    try {
      const { data } = await api.post("/trading-account/liveness/initiate");
      setLivenessNote(data.detail || "Liveness session initiated.");
    } catch (err) {
      const msg = getErrorMessage(err, "Provider Configuration Required for Selfie & Liveness.");
      setLivenessNote(msg);
      toast.error(msg);
    } finally {
      setLivenessBusy(false);
    }
  };

  const handleActivateLive = async () => {
    if (!activateConfirm) {
      toast.error("Check the explicit live trading authorization box first.");
      return;
    }
    setActivateBusy(true);
    try {
      await api.post("/trading-account/activate-live", { user_confirmed: true });
      toast.success("Live trading activated.");
      onUpdated?.();
    } catch (err) {
      toast.error(getErrorMessage(err, "Live trading activation blocked."));
    } finally {
      setActivateBusy(false);
    }
  };

  const steps = checklist || [];
  const missingReqs = account?.missing_requirements || [];

  return (
    <div className="space-y-4" data-testid="digilocker-kyc-dashboard">
      {/* OAuth Callback Result Banner */}
      {digilockerCallbackState?.status ? (
        <div
          className={`rounded-xl border p-3.5 text-xs flex items-start justify-between gap-3 ${
            digilockerCallbackState.status === "verified"
              ? "border-[hsl(var(--up))]/40 bg-[hsl(var(--up))]/10 text-[hsl(var(--up))]"
              : digilockerCallbackState.status === "sandbox"
                ? "border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10 text-[hsl(var(--warning))]"
                : "border-[hsl(var(--down))]/40 bg-[hsl(var(--down))]/10 text-[hsl(var(--down))]"
          }`}
        >
          <div className="space-y-0.5">
            <div className="font-semibold">
              {digilockerCallbackState.status === "verified"
                ? "DigiLocker Identity Verification Completed"
                : digilockerCallbackState.status === "sandbox"
                  ? "DigiLocker Sandbox Completed (Not Valid for Production Live Trading)"
                  : "DigiLocker Verification Failed — Please Retry"}
            </div>
            {digilockerCallbackState.reason ? (
              <div className="opacity-90">{digilockerCallbackState.reason}</div>
            ) : digilockerCallbackState.refs ? (
              <div className="opacity-90">Validated {digilockerCallbackState.refs} issued document metadata reference(s).</div>
            ) : null}
          </div>
          <Button size="sm" variant="ghost" className="h-7 text-[11px]" onClick={onClearCallback}>
            Dismiss
          </Button>
        </div>
      ) : null}

      {/* Primary DigiLocker OAuth 2.0 Verification Card */}
      <div className="rounded-xl border border-primary/35 bg-card p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <h2 className="font-display font-semibold text-lg flex items-center gap-2">
              <ShieldCheck className="h-5 w-5 text-primary" /> Verify Identity with DigiLocker
            </h2>
            <p className="text-xs text-muted-foreground max-w-2xl leading-relaxed">
              Official OAuth 2.0 / PKCE identity verification via DigiLocker. SignalForge obtains explicit consent, validates authorized issued-document metadata references on the backend, and <strong>never collects or stores DigiLocker passwords, Aadhaar OTPs, raw 12-digit Aadhaar numbers, or raw PDFs</strong>.
            </p>
          </div>
          <Badge
            variant="outline"
            className={`text-[10px] font-mono ${
              account?.digilocker_verified
                ? STEP_BADGE_MAP.VERIFIED
                : dlCfg.configured
                  ? STEP_BADGE_MAP.PENDING
                  : STEP_BADGE_MAP.PROVIDER_REQUIRED
            }`}
          >
            {account?.digilocker_verified
              ? "Verified (Production)"
              : dlCfg.configured
                ? `Configured (${String(dlCfg.environment || "sandbox").toUpperCase()})`
                : "Provider Configuration Required"}
          </Badge>
        </div>

        <label className="flex items-start gap-2.5 text-xs text-muted-foreground cursor-pointer rounded-lg border border-border/70 bg-background/40 p-3">
          <input
            type="checkbox"
            checked={dlConsent}
            onChange={(e) => setDlConsent(e.target.checked)}
            className="mt-0.5"
            data-testid="digilocker-consent-checkbox"
          />
          <span>
            I explicitly consent to redirect to the official DigiLocker authorization page so SignalForge can validate authorized identity document metadata (no raw Aadhaar number or password stored) in accordance with our{" "}
            <Link to="/privacy" className="text-primary hover:underline">Privacy Policy</Link>,{" "}
            <Link to="/terms" className="text-primary hover:underline">Terms</Link>, and{" "}
            <Link to="/risk-disclosure" className="text-primary hover:underline">Risk Disclosure</Link>.
          </span>
        </label>

        <div className="flex flex-wrap items-center gap-3">
          <Button
            onClick={handleStartDigiLocker}
            disabled={dlBusy || !dlConsent || account?.digilocker_verified}
            data-testid="verify-with-digilocker-btn"
            className="font-semibold"
          >
            {dlBusy ? (
              <><RefreshCw className="h-4 w-4 mr-2 animate-spin" /> Preparing DigiLocker…</>
            ) : account?.digilocker_verified ? (
              <><CheckCircle2 className="h-4 w-4 mr-2" /> DigiLocker Verified</>
            ) : (
              <><ShieldCheck className="h-4 w-4 mr-2" /> Verify with DigiLocker <ExternalLink className="h-3.5 w-3.5 ml-1.5" /></>
            )}
          </Button>
          {!dlCfg.configured ? (
            <span className="text-[11px] text-[hsl(var(--warning))] flex items-center gap-1.5">
              <Lock className="h-3.5 w-3.5 shrink-0" />
              Provider Configuration Required: official DigiLocker partner credentials are not yet configured on this server.
            </span>
          ) : null}
        </div>

        {dlMessage ? (
          <div className="rounded-lg border border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10 p-3 text-xs text-[hsl(var(--warning))]">
            {dlMessage}
          </div>
        ) : null}

        {docRefs?.length > 0 ? (
          <div className="pt-2 border-t border-border/60 space-y-1.5">
            <div className="text-[11px] font-semibold text-muted-foreground">Validated Document Metadata References (no raw PDFs stored)</div>
            <div className="flex flex-wrap gap-2">
              {docRefs.map((d) => (
                <Badge key={d.id} variant="outline" className="font-mono text-[10px]">
                  {d.doc_type} · {d.environment}
                </Badge>
              ))}
            </div>
          </div>
        ) : null}
      </div>

      {/* 8-Step Verification Dashboard */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        <div className="lg:col-span-8 space-y-3">
          {steps.map((s) => {
            const Icon = STEP_ICON[s.key] || ShieldCheck;
            const badgeCls = STEP_BADGE_MAP[s.status] || STEP_BADGE_MAP.PENDING;
            const statusText = STEP_LABELS[s.status] || s.status;
            return (
              <div
                key={s.key}
                className="rounded-xl border border-border bg-card p-4 space-y-3"
                data-testid={`kyc-step-${s.key}`}
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex items-start gap-3">
                    <div className={`h-8 w-8 rounded-lg border flex items-center justify-center shrink-0 ${badgeCls}`}>
                      {s.status === "VERIFIED" ? (
                        <CheckCircle2 className="h-4 w-4" />
                      ) : s.status === "REJECTED" ? (
                        <XCircle className="h-4 w-4" />
                      ) : s.status === "IN_PROGRESS" ? (
                        <Clock className="h-4 w-4" />
                      ) : (
                        <Icon className="h-4 w-4" />
                      )}
                    </div>
                    <div>
                      <div className="text-sm font-semibold text-foreground">
                        Step {s.step}: {s.label}
                      </div>
                      <div className="text-xs text-muted-foreground mt-0.5">{s.detail}</div>
                    </div>
                  </div>
                  <Badge variant="outline" className={`text-[10px] font-mono ${badgeCls}`}>
                    {statusText}
                  </Badge>
                </div>

                {/* Inline step-specific controls */}
                {s.key === "mobile" && s.status !== "VERIFIED" ? (
                  <div className="pl-11 space-y-2 text-xs">
                    <div className="flex flex-wrap gap-2">
                      <Input
                        value={mobileInput}
                        onChange={(e) => setMobileInput(e.target.value)}
                        placeholder="+919876543210"
                        className="h-8 w-44 font-mono text-xs"
                      />
                      <Button type="button" size="sm" variant="outline" onClick={handleRequestOtp} disabled={otpBusy} className="h-8 text-xs">
                        Request OTP
                      </Button>
                      <Input
                        value={otpCode}
                        onChange={(e) => setOtpCode(e.target.value)}
                        placeholder="6-digit OTP"
                        maxLength={6}
                        className="h-8 w-28 font-mono text-xs"
                      />
                      <Button type="button" size="sm" variant="outline" onClick={handleVerifyOtp} disabled={otpBusy || otpCode.length < 6} className="h-8 text-xs">
                        Verify
                      </Button>
                    </div>
                    {!smsCfg.configured ? (
                      <div className="text-[11px] text-[hsl(var(--warning))]">
                        Provider Configuration Required: configure an authorized SMS OTP provider on the backend before live OTP delivery.
                      </div>
                    ) : null}
                    {otpNote ? <div className="text-[11px] text-muted-foreground">{otpNote}</div> : null}
                  </div>
                ) : null}

                {s.key === "pan" && s.status !== "VERIFIED" ? (
                  <div className="pl-11 space-y-2 text-xs">
                    <div className="flex flex-wrap gap-2">
                      <Input
                        value={panInput}
                        onChange={(e) => setPanInput(e.target.value.toUpperCase())}
                        placeholder="ABCDE1234F"
                        maxLength={10}
                        className="h-8 w-40 font-mono text-xs uppercase"
                      />
                      <Button type="button" size="sm" variant="outline" onClick={handleVerifyPan} disabled={panBusy || panInput.length !== 10} className="h-8 text-xs">
                        {panBusy ? "Checking…" : "Verify PAN"}
                      </Button>
                    </div>
                    {!kycProv.configured ? (
                      <div className="text-[11px] text-[hsl(var(--warning))]">
                        Provider Configuration Required: PAN is encrypted &amp; masked locally; live verification awaits authorized provider credentials.
                      </div>
                    ) : null}
                    {panNote ? <div className="text-[11px] text-muted-foreground">{panNote}</div> : null}
                  </div>
                ) : null}

                {s.key === "liveness" && s.status !== "VERIFIED" ? (
                  <div className="pl-11 space-y-2 text-xs">
                    <Button type="button" size="sm" variant="outline" onClick={handleStartLiveness} disabled={livenessBusy} className="h-8 text-xs">
                      {kycProv.configured ? "Start Selfie & Liveness Check" : "Provider Configuration Required"}
                    </Button>
                    {livenessNote ? <div className="text-[11px] text-[hsl(var(--warning))]">{livenessNote}</div> : null}
                  </div>
                ) : null}

                {s.key === "exchange" ? (
                  <div className="pl-11">
                    <Link to="/settings?tab=exchanges">
                      <Button size="sm" variant="outline" className="h-8 text-xs">
                        Connect Trade-Only Exchange API →
                      </Button>
                    </Link>
                  </div>
                ) : null}

                {s.key === "activation" && !account?.live_trading_activated ? (
                  <div className="pl-11 space-y-2 text-xs">
                    <label className="flex items-start gap-2 text-muted-foreground cursor-pointer">
                      <input
                        type="checkbox"
                        checked={activateConfirm}
                        onChange={(e) => setActivateConfirm(e.target.checked)}
                        className="mt-0.5"
                      />
                      <span>I authorize live trade execution strictly through my connected trade-only exchange API (withdrawals disabled).</span>
                    </label>
                    <Button
                      size="sm"
                      onClick={handleActivateLive}
                      disabled={activateBusy || !account?.live_trading_eligible || !activateConfirm}
                      className="h-8 text-xs"
                    >
                      Activate Live Trading
                    </Button>
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>

        {/* Right Compliance & Non-Custodial Summary Rail */}
        <div className="lg:col-span-4 space-y-3">
          <div className="rounded-xl border border-border bg-card p-4 space-y-3 text-xs">
            <div className="font-display font-semibold text-sm flex items-center gap-2">
              <ShieldAlert className="h-4 w-4 text-[hsl(var(--warning))]" /> Compliance &amp; Regulatory Status
            </div>
            <p className="text-muted-foreground leading-relaxed">
              SignalForge does <strong>not</strong> claim FIU-India registration, government licensing, or legal authorization. Live trading remains strictly locked until authorized provider verification and compliance review are completed.
            </p>
            {missingReqs.length > 0 ? (
              <div className="space-y-1.5 pt-2 border-t border-border/60">
                <div className="text-[11px] font-semibold text-foreground">Remaining Requirements ({missingReqs.length})</div>
                <ul className="space-y-1 text-[11px] text-[hsl(var(--warning))]">
                  {missingReqs.map((r, i) => (
                    <li key={i} className="flex items-start gap-1.5">
                      <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                      <span>{r}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ) : (
              <div className="text-[hsl(var(--up))] font-medium">All mandatory identity checks completed.</div>
            )}
          </div>

          <div className="rounded-xl border border-primary/30 bg-primary/5 p-4 space-y-2 text-xs">
            <div className="font-display font-semibold text-sm text-foreground">Exchange-Custody Model</div>
            <p className="text-muted-foreground leading-relaxed">
              For security, customer funds stay directly inside your own exchange account. Connect trade-only API keys (withdrawals disabled). Subscription billing is strictly separate from trading capital.
            </p>
            <div className="flex flex-wrap gap-2 pt-1">
              <Link to="/settings?tab=exchanges"><Button size="sm" variant="outline" className="h-7 text-[11px]">Exchange APIs →</Button></Link>
              <Link to="/spot-trading"><Button size="sm" variant="outline" className="h-7 text-[11px]">Demo Spot Desk →</Button></Link>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
