import React, { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  XCircle,
  Clock,
  RefreshCw,
  ChevronDown,
  ChevronUp,
  Target,
  ShieldAlert,
  ArrowRight,
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { formatQuotePrice, shortDate, symbolToPair } from "@/lib/format";

const SEV_CLS = {
  CRITICAL: "border-[hsl(var(--down))]/50 bg-[hsl(var(--down))]/15 text-[hsl(var(--down))]",
  HIGH: "border-orange-500/50 bg-orange-500/15 text-orange-400",
  MEDIUM: "border-[hsl(var(--warning))]/50 bg-[hsl(var(--warning))]/15 text-[hsl(var(--warning))]",
  LOW: "border-sky-500/40 bg-sky-500/10 text-sky-400",
  NONE: "border-[hsl(var(--up))]/40 bg-[hsl(var(--up))]/10 text-[hsl(var(--up))]",
  INFO: "border-border bg-muted/40 text-muted-foreground",
};

const CAT_CLS = {
  TECHNICAL: "border-cyan-500/40 bg-cyan-500/10 text-cyan-400",
  MARKET: "border-sky-500/40 bg-sky-500/10 text-sky-400",
  STRATEGY: "border-amber-500/40 bg-amber-500/10 text-amber-400",
  RISK: "border-[hsl(var(--down))]/40 bg-[hsl(var(--down))]/10 text-[hsl(var(--down))]",
};

export function RejectionExplanationCard({
  analysis,
  onReevaluate,
  reevaluating = false,
  compact = false,
}) {
  const [showPassed, setShowPassed] = useState(false);
  const [showAllFailed, setShowAllFailed] = useState(!compact);

  if (!analysis) return null;

  const decision = String(analysis.final_decision || "WAIT").toUpperCase();
  const isApproved = decision === "BUY" || decision === "SELL";
  const isWait = decision === "WAIT";
  const primary = analysis.primary_rejection;
  const secondary = analysis.secondary_rejections || [];
  const passed = analysis.successful_conditions || [];
  const failed = analysis.failed_conditions || [];
  const improvements = analysis.required_improvements || [];
  const severity = String(analysis.rejection_severity || (isApproved ? "NONE" : "MEDIUM")).toUpperCase();
  const rejectingAgents = analysis.rejecting_agents || [];

  const borderCls = isApproved
    ? "border-[hsl(var(--up))]/40 bg-[hsl(var(--up))]/5"
    : isWait
    ? "border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/5"
    : "border-[hsl(var(--down))]/40 bg-[hsl(var(--down))]/5";

  const titleCls = isApproved
    ? "text-[hsl(var(--up))]"
    : isWait
    ? "text-[hsl(var(--warning))]"
    : "text-[hsl(var(--down))]";

  return (
    <Card className={`border ${borderCls}`} data-testid="rejection-explanation-card">
      <CardHeader className="py-4 px-5 border-b border-border/50">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-start sm:items-center gap-2.5">
            {isApproved ? (
              <CheckCircle2 className="h-5 w-5 text-[hsl(var(--up))] shrink-0" />
            ) : isWait ? (
              <Clock className="h-5 w-5 text-[hsl(var(--warning))] shrink-0" />
            ) : (
              <AlertTriangle className="h-5 w-5 text-[hsl(var(--down))] shrink-0" />
            )}
            <div>
              <CardTitle className={`text-base font-semibold ${titleCls}`}>
                {isApproved
                  ? `Trade Approved — ${symbolToPair(analysis.symbol)} (${decision})`
                  : isWait
                  ? `"Why NOT this trade yet?" — WAIT Audit (${symbolToPair(analysis.symbol)})`
                  : `"Why NOT this trade?" — Rejection Explanation (${symbolToPair(analysis.symbol)})`}
              </CardTitle>
              <CardDescription className="text-xs mt-0.5 font-mono">
                {analysis.direction} · {analysis.current_price ? formatQuotePrice(analysis.current_price, analysis.symbol) : "—"} ·
                {" "}Regime: {analysis.market_regime || "—"} · Strategy: {analysis.selected_strategy || "—"} ·
                {" "}Source: {analysis.data_source || "live"}
                {analysis.evaluated_at ? ` · ${shortDate(analysis.evaluated_at)}` : ""}
              </CardDescription>
            </div>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            <Badge variant="outline" className={`text-[10px] font-mono ${SEV_CLS[severity] || SEV_CLS.MEDIUM}`}>
              Severity: {severity}
            </Badge>
            <Badge variant="outline" className="text-[10px] font-mono border-border">
              Score: {analysis.trade_quality_score ?? "—"}/{analysis.min_required_score ?? 75}
            </Badge>
            {analysis.ai_confidence != null ? (
              <Badge variant="outline" className="text-[10px] font-mono border-primary/40 text-primary">
                AI Conf: {Number(analysis.ai_confidence).toFixed(1)}%
              </Badge>
            ) : null}
            {onReevaluate ? (
              <Button
                size="sm"
                variant="outline"
                onClick={onReevaluate}
                disabled={reevaluating}
                className="h-7 px-2.5 text-xs border-primary/40 text-primary hover:bg-primary/10"
                data-testid="reevaluate-now-btn"
              >
                <RefreshCw className={`h-3 w-3 mr-1 ${reevaluating ? "animate-spin" : ""}`} />
                Re-evaluate
              </Button>
            ) : null}
          </div>
        </div>
      </CardHeader>

      <CardContent className="p-5 space-y-5">
        {/* Primary Rejection Block */}
        {primary ? (
          <div className="rounded-xl border border-[hsl(var(--down))]/35 bg-background/70 p-4 space-y-2" data-testid="primary-rejection-box">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <div className="flex items-center gap-2">
                <ShieldAlert className="h-4 w-4 text-[hsl(var(--down))]" />
                <span className="text-[11px] font-mono font-bold uppercase tracking-wider text-[hsl(var(--down))]">
                  Primary Rejection
                </span>
                <Badge variant="outline" className={`text-[9px] font-mono ${CAT_CLS[primary.category] || CAT_CLS.TECHNICAL}`}>
                  {primary.category}
                </Badge>
                <Badge variant="outline" className={`text-[9px] font-mono ${SEV_CLS[primary.severity] || SEV_CLS.HIGH}`}>
                  {primary.severity}
                </Badge>
              </div>
              {primary.agent ? (
                <span className="text-[10px] font-mono text-muted-foreground">
                  Flagged by: <strong className="text-foreground">{primary.agent}</strong>
                </span>
              ) : null}
            </div>
            <div className="text-sm font-semibold text-foreground">{primary.title}</div>
            <p className="text-xs text-muted-foreground leading-relaxed">{primary.detail}</p>
            {(primary.actual || primary.threshold) ? (
              <div className="flex flex-wrap gap-2 pt-1 font-mono text-[11px]">
                <span className="rounded bg-card border border-border px-2 py-0.5 text-foreground">
                  Actual: <strong>{primary.actual}</strong>
                </span>
                <span className="rounded bg-card border border-border px-2 py-0.5 text-cyan-400">
                  Required: <strong>{primary.threshold}</strong>
                </span>
              </div>
            ) : null}
          </div>
        ) : (
          <div className="rounded-xl border border-[hsl(var(--up))]/35 bg-background/60 p-4 flex items-center gap-3 text-xs">
            <CheckCircle2 className="h-4 w-4 text-[hsl(var(--up))] shrink-0" />
            <span className="text-foreground">
              All mandatory strategy and risk checks passed. Execution remains manual unless you submit an order or enable automated execution.
            </span>
          </div>
        )}

        {/* Rejecting Agents Highlight */}
        {rejectingAgents.length > 0 ? (
          <div className="flex items-center gap-2 flex-wrap text-xs">
            <span className="text-muted-foreground font-medium">Agents contributing to refusal/wait:</span>
            {rejectingAgents.map((name) => (
              <Badge key={name} variant="outline" className="border-orange-500/40 bg-orange-500/10 text-orange-400 text-[10px] font-mono">
                {name}
              </Badge>
            ))}
          </div>
        ) : null}

        {/* Failed Conditions / Secondary Rejections */}
        {(secondary.length > 0 || (isApproved && failed.length > 0)) ? (
          <div className="space-y-2">
            <button
              type="button"
              onClick={() => setShowAllFailed((v) => !v)}
              className="w-full flex items-center justify-between text-xs font-semibold text-foreground hover:text-primary transition-colors"
            >
              <span>
                {isApproved ? "Non-Blocking Warnings" : "Secondary Rejections & Failed Conditions"} ({isApproved ? failed.length : secondary.length})
              </span>
              {showAllFailed ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
            </button>
            {showAllFailed ? (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                {(isApproved ? failed : secondary).map((c, idx) => (
                  <div key={`${c.code}-${idx}`} className="rounded-lg border border-border/80 bg-background/60 p-3 space-y-1">
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <div className="flex items-center gap-1.5">
                        <XCircle className="h-3.5 w-3.5 text-[hsl(var(--down))] shrink-0" />
                        <span className="text-xs font-semibold text-foreground">{c.title}</span>
                      </div>
                      <div className="flex items-center gap-1">
                        <Badge variant="outline" className={`text-[9px] font-mono px-1.5 py-0 ${CAT_CLS[c.category] || CAT_CLS.TECHNICAL}`}>
                          {c.category}
                        </Badge>
                        <Badge variant="outline" className={`text-[9px] font-mono px-1.5 py-0 ${SEV_CLS[c.severity] || SEV_CLS.MEDIUM}`}>
                          {c.severity}
                        </Badge>
                      </div>
                    </div>
                    <p className="text-[11px] text-muted-foreground leading-snug">{c.detail}</p>
                    {(c.actual || c.threshold) ? (
                      <div className="text-[10px] font-mono text-muted-foreground/90 pt-0.5">
                        {c.actual} <span className="text-primary">vs</span> {c.threshold}
                        {c.agent ? ` · ${c.agent}` : ""}
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
            ) : null}
          </div>
        ) : null}

        {/* Required Improvements */}
        {improvements.length > 0 ? (
          <div className="rounded-xl border border-primary/30 bg-primary/5 p-4 space-y-2">
            <div className="flex items-center gap-2 text-xs font-semibold text-primary">
              <Target className="h-4 w-4" />
              <span>Required Improvements Before Re-Evaluation</span>
            </div>
            <ul className="space-y-1.5">
              {improvements.map((imp, idx) => (
                <li key={idx} className="text-xs text-foreground/90 flex items-start gap-2">
                  <ArrowRight className="h-3.5 w-3.5 text-primary shrink-0 mt-0.5" />
                  <span>{imp}</span>
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {/* Passed / Successful Conditions */}
        {passed.length > 0 ? (
          <div className="space-y-2 pt-1 border-t border-border/50">
            <button
              type="button"
              onClick={() => setShowPassed((v) => !v)}
              className="w-full flex items-center justify-between text-xs font-semibold text-[hsl(var(--up))] hover:opacity-90"
            >
              <span>Successful / Passed Conditions ({passed.length})</span>
              {showPassed ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
            </button>
            {showPassed ? (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                {passed.map((c, idx) => (
                  <div key={`${c.code}-${idx}`} className="rounded-lg border border-[hsl(var(--up))]/25 bg-[hsl(var(--up))]/5 p-2.5 flex items-start gap-2">
                    <CheckCircle2 className="h-3.5 w-3.5 text-[hsl(var(--up))] shrink-0 mt-0.5" />
                    <div className="min-w-0">
                      <div className="text-xs font-medium text-foreground">{c.title}</div>
                      <div className="text-[10px] font-mono text-muted-foreground">{c.actual} · {c.detail}</div>
                    </div>
                  </div>
                ))}
              </div>
            ) : null}
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}
