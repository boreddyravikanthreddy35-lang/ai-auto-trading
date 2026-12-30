import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { RefreshCw, ShieldCheck, KeyRound, Lock } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { shortDate } from "@/lib/format";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

export function ExchangeConnectionsTab() {
  const [exchanges, setExchanges] = useState([]);
  const [loading, setLoading] = useState(false);
  const [syncingId, setSyncingId] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.get("/enterprise/exchanges");
      setExchanges(res.data?.exchanges || []);
    } catch {
      /* silent */
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleSync = async (id) => {
    setSyncingId(id);
    try {
      const res = await api.post("/enterprise/exchanges/sync-balance", { exchange: id });
      toast.success(`${res.data.display_name} synced (${res.data.latency_ms} ms)`);
      load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Balance sync failed");
    } finally {
      setSyncingId(null);
    }
  };

  return (
    <div className="space-y-4" data-testid="enterprise-exchanges-tab">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-xs text-muted-foreground flex items-center gap-1.5">
          <Lock className="h-3.5 w-3.5 text-primary" />
          API secrets stay encrypted exclusively on the backend. Withdrawals must remain disabled.
        </div>
        <div className="flex items-center gap-2">
          <Link to="/settings?tab=exchanges">
            <Button size="sm" variant="outline" className="h-8 text-xs">
              <KeyRound className="h-3.5 w-3.5 mr-1.5" /> Manage API Keys
            </Button>
          </Link>
          <Button size="sm" variant="ghost" onClick={load} disabled={loading} className="h-8 text-xs">
            <RefreshCw className={`h-3.5 w-3.5 mr-1 ${loading ? "animate-spin" : ""}`} /> Refresh
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
        {exchanges.map((ex) => {
          const ok = ex.last_test_status === "ok";
          return (
            <Card key={ex.id} className="border-border bg-card">
              <CardContent className="p-4 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <div className="text-sm font-semibold text-foreground">{ex.display_name}</div>
                    <div className="text-[10px] font-mono uppercase text-muted-foreground">{ex.category}</div>
                  </div>
                  <Badge
                    variant="outline"
                    className={`text-[9px] font-mono ${
                      ok
                        ? "border-[hsl(var(--up))]/40 text-[hsl(var(--up))] bg-[hsl(var(--up))]/10"
                        : ex.configured
                        ? "border-[hsl(var(--warning))]/40 text-[hsl(var(--warning))] bg-[hsl(var(--warning))]/10"
                        : "border-border text-muted-foreground"
                    }`}
                  >
                    {ok ? "CONNECTED" : ex.configured ? String(ex.last_test_status || "CONFIGURED").toUpperCase() : "NOT CONFIGURED"}
                  </Badge>
                </div>

                {ex.masked_key ? (
                  <div className="text-[11px] font-mono text-muted-foreground flex items-center gap-1.5">
                    <ShieldCheck className="h-3.5 w-3.5 text-primary" /> {ex.masked_key}
                  </div>
                ) : null}

                {ex.last_synced_at ? (
                  <div className="text-[10px] font-mono text-muted-foreground">
                    Synced: {shortDate(ex.last_synced_at)}
                  </div>
                ) : null}

                {(ex.last_balances || []).length > 0 ? (
                  <div className="pt-1.5 border-t border-border/50 space-y-1 text-[10px] font-mono">
                    {ex.last_balances.slice(0, 4).map((b) => (
                      <div key={b.asset} className="flex justify-between">
                        <span className="text-muted-foreground">{b.asset}</span>
                        <span className="text-foreground">{Number(b.free || 0).toFixed(6)}</span>
                      </div>
                    ))}
                  </div>
                ) : null}

                {ex.configured ? (
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={syncingId === ex.id}
                    onClick={() => handleSync(ex.id)}
                    className="w-full h-7 text-xs"
                  >
                    <RefreshCw className={`h-3 w-3 mr-1.5 ${syncingId === ex.id ? "animate-spin" : ""}`} />
                    Sync Verified Balance
                  </Button>
                ) : null}
              </CardContent>
            </Card>
          );
        })}
      </div>
    </div>
  );
}
