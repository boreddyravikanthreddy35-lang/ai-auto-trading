import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw, Activity, CheckCircle2, AlertTriangle, XCircle } from "lucide-react";
import { api } from "@/lib/api";
import { shortDate } from "@/lib/format";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

const TONE = {
  OPERATIONAL: "border-[hsl(var(--up))]/40 text-[hsl(var(--up))] bg-[hsl(var(--up))]/10",
  STANDBY: "border-primary/40 text-primary bg-primary/10",
  DEGRADED: "border-[hsl(var(--warning))]/40 text-[hsl(var(--warning))] bg-[hsl(var(--warning))]/10",
  HALTED: "border-orange-500/40 text-orange-400 bg-orange-500/10",
  EMERGENCY_STOP: "border-[hsl(var(--down))]/50 text-[hsl(var(--down))] bg-[hsl(var(--down))]/15",
  DOWN: "border-[hsl(var(--down))]/50 text-[hsl(var(--down))] bg-[hsl(var(--down))]/15",
};

export function SystemHealthTab() {
  const [health, setHealth] = useState(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.get("/enterprise/system-health");
      setHealth(res.data);
    } catch {
      /* silent */
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const meta = health?.meta || {};

  return (
    <div className="space-y-4" data-testid="enterprise-system-health-tab">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Activity className="h-4 w-4 text-primary" />
          <span className="font-semibold text-sm">Subsystem Monitoring</span>
          {health?.overall ? (
            <Badge variant="outline" className={`font-mono text-[10px] ${TONE[health.overall] || TONE.OPERATIONAL}`}>
              {health.overall}
            </Badge>
          ) : null}
        </div>
        <Button size="sm" variant="ghost" onClick={load} disabled={loading} className="h-8 text-xs">
          <RefreshCw className={`h-3.5 w-3.5 mr-1 ${loading ? "animate-spin" : ""}`} /> Check Now
        </Button>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        {(health?.components || []).map((c) => (
          <Card key={c.key} className="border-border bg-card">
            <CardContent className="p-4 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-foreground">{c.name}</span>
                {c.status === "OPERATIONAL" ? (
                  <CheckCircle2 className="h-4 w-4 text-[hsl(var(--up))] shrink-0" />
                ) : c.status === "DEGRADED" || c.status === "HALTED" ? (
                  <AlertTriangle className="h-4 w-4 text-[hsl(var(--warning))] shrink-0" />
                ) : c.status === "STANDBY" ? (
                  <CheckCircle2 className="h-4 w-4 text-primary shrink-0" />
                ) : (
                  <XCircle className="h-4 w-4 text-[hsl(var(--down))] shrink-0" />
                )}
              </div>
              <Badge variant="outline" className={`text-[9px] font-mono ${TONE[c.status] || TONE.STANDBY}`}>
                {c.status}
              </Badge>
              <div className="text-[11px] text-muted-foreground leading-snug">{c.detail}</div>
              {c.latency_ms != null ? (
                <div className="text-[10px] font-mono text-cyan-400">Latency: {c.latency_ms} ms</div>
              ) : null}
            </CardContent>
          </Card>
        ))}
      </div>

      <Card className="border-border bg-card">
        <CardHeader className="py-3 px-5 border-b border-border/60">
          <CardTitle className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
            Live Telemetry Summary
          </CardTitle>
        </CardHeader>
        <CardContent className="p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 text-xs font-mono">
          <div><span className="text-muted-foreground">Last Market Sync:</span> <strong>{meta.last_market_sync ? shortDate(meta.last_market_sync) : "—"}</strong></div>
          <div><span className="text-muted-foreground">Last Trading Cycle:</span> <strong>{meta.last_trading_cycle ? shortDate(meta.last_trading_cycle) : "—"}</strong></div>
          <div><span className="text-muted-foreground">Last Order:</span> <strong>{meta.last_successful_order ? shortDate(meta.last_successful_order) : "None"}</strong></div>
          <div><span className="text-muted-foreground">Market API Latency:</span> <strong>{meta.api_latency_ms ?? "—"} ms</strong></div>
          <div><span className="text-muted-foreground">DB Latency:</span> <strong>{meta.db_latency_ms ?? "—"} ms</strong></div>
          <div><span className="text-muted-foreground">WS Clients:</span> <strong>{meta.ws_clients ?? 0}</strong></div>
          <div className="sm:col-span-2 lg:col-span-3 text-[11px]">
            <span className="text-muted-foreground">Last System Error:</span>{" "}
            <span className={meta.last_system_error ? "text-[hsl(var(--down))]" : "text-[hsl(var(--up))]"}>
              {meta.last_system_error || "None recorded"}
            </span>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
