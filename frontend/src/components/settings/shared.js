import React from "react";
import { Badge } from "@/components/ui/badge";
import { Switch } from "@/components/ui/switch";

export function SectionCard({ icon: Icon, title, description, badge, accent = false, testId, children }) {
  return (
    <section
      data-testid={testId}
      className={`rounded-xl border bg-card p-5 md:p-6 space-y-5 ${
        accent ? "border-[hsl(var(--danger))]/45" : "border-border"
      }`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border/70 pb-4">
        <div className="flex items-start gap-3">
          {Icon ? (
            <div
              className={`h-9 w-9 rounded-lg flex items-center justify-center border shrink-0 ${
                accent
                  ? "bg-[hsl(var(--danger))]/10 border-[hsl(var(--danger))]/40 text-[hsl(var(--danger))]"
                  : "bg-primary/10 border-primary/30 text-primary"
              }`}
            >
              <Icon className="h-4 w-4" />
            </div>
          ) : null}
          <div>
            <h2 className="font-display font-semibold text-base md:text-lg leading-tight text-foreground">
              {title}
            </h2>
            {description ? (
              <p className="text-xs text-muted-foreground mt-0.5">{description}</p>
            ) : null}
          </div>
        </div>
        {badge ? <div>{badge}</div> : null}
      </div>
      {children}
    </section>
  );
}

export function ToggleRow({ label, description, checked, onCheckedChange, disabled = false, testId }) {
  return (
    <div className="flex items-center justify-between gap-4 rounded-lg border border-border/60 bg-background/35 px-3.5 py-2.5">
      <div className="min-w-0">
        <div className="text-sm font-medium text-foreground">{label}</div>
        {description ? <div className="text-xs text-muted-foreground mt-0.5">{description}</div> : null}
      </div>
      <Switch
        checked={Boolean(checked)}
        onCheckedChange={onCheckedChange}
        disabled={disabled}
        data-testid={testId}
      />
    </div>
  );
}

export function TradingModeBadge({ mode }) {
  const m = String(mode || "PAPER").toUpperCase();
  if (m === "LIVE") {
    return (
      <Badge variant="outline" className="border-[hsl(var(--danger))]/50 bg-[hsl(var(--danger))]/12 text-[hsl(var(--danger))] font-mono text-[11px] uppercase tracking-wider">
        ● Live Trading
      </Badge>
    );
  }
  if (m === "TESTNET") {
    return (
      <Badge variant="outline" className="border-[hsl(var(--warning))]/50 bg-[hsl(var(--warning))]/12 text-[hsl(var(--warning))] font-mono text-[11px] uppercase tracking-wider">
        ● Exchange Testnet
      </Badge>
    );
  }
  return (
    <Badge variant="outline" className="border-primary/50 bg-primary/12 text-primary font-mono text-[11px] uppercase tracking-wider">
      ● Paper Trading
    </Badge>
  );
}

export function InfoStat({ label, value, sub, valueClass = "text-foreground" }) {
  return (
    <div className="rounded-lg border border-border/70 bg-background/40 p-3">
      <div className="text-[10px] uppercase tracking-wider text-muted-foreground">{label}</div>
      <div className={`mt-1 text-base font-mono font-semibold tabular-nums ${valueClass}`}>{value}</div>
      {sub ? <div className="text-[11px] text-muted-foreground mt-0.5">{sub}</div> : null}
    </div>
  );
}

export function Spinner({ className = "h-3.5 w-3.5" }) {
  return (
    <span
      className={`${className} border-2 border-current border-t-transparent rounded-full animate-spin inline-block`}
      aria-hidden="true"
    />
  );
}

export function formatSignedUSD(val, decimals = 4, showPlus = true) {
  const n = Number(val ?? 0);
  if (!Number.isFinite(n)) return "$0.00";
  const abs = Math.abs(n).toFixed(decimals);
  if (n < 0) return `-$${abs}`;
  if (n > 0 && showPlus) return `+$${abs}`;
  return `$${abs}`;
}

export function parseUserAgent(ua) {
  const s = String(ua || "").trim();
  if (!s) return "Browser Session";
  let browser = "Browser";
  if (/Edg\//i.test(s)) browser = "Edge";
  else if (/OPR\/|Opera/i.test(s)) browser = "Opera";
  else if (/Chrome\//i.test(s) && !/Chromium/i.test(s)) browser = "Chrome";
  else if (/Firefox\//i.test(s)) browser = "Firefox";
  else if (/Safari\//i.test(s) && !/Chrome\//i.test(s)) browser = "Safari";
  else if (/curl|python|httpx|axios/i.test(s)) browser = "API Client";

  let os = "";
  if (/Windows NT 10/i.test(s)) os = "Windows";
  else if (/Windows/i.test(s)) os = "Windows";
  else if (/iPhone|iPad|iOS/i.test(s)) os = "iOS";
  else if (/Android/i.test(s)) os = "Android";
  else if (/Mac OS X|Macintosh/i.test(s)) os = "macOS";
  else if (/Linux/i.test(s)) os = "Linux";

  return os ? `${browser} on ${os}` : browser;
}
