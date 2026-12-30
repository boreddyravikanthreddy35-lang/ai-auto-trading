import React, { useState } from "react";
import { toast } from "sonner";
import { AlertTriangle, Sparkles, Bot, CreditCard, Crown, PauseCircle, PlayCircle, Square, Trash2, Download, Pencil } from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import {
  StatCard,
  StatusPill,
  LoadingBlock,
  ErrorBlock,
  EmptyState,
  StepUpDialog,
  formatSignedUSD,
  downloadAdminCsv,
  fmtDateTime,
} from "@/components/admin/AdminShared";

export function AdminSignalsSection({ data, loading, error, onRefresh }) {
  if (loading && !data) return <LoadingBlock />;
  if (error) return <ErrorBlock message={error} onRetry={onRefresh} />;
  const st = data?.stats || {};

  return (
    <div className="space-y-5" data-testid="admin-signals-section">
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3.5">
        {(data?.models || []).map((m) => (
          <div key={m.id} className="rounded-xl border border-border bg-card p-4 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-display font-semibold text-sm">
                <Sparkles className="h-4 w-4 text-primary" /> {m.name}
              </div>
              <StatusPill status={m.status} />
            </div>
            <div className="text-xs text-muted-foreground">{m.provider}</div>
            <div className="text-[11px] font-mono text-muted-foreground">
              {m.configured ? "Key configured (masked)" : "Key not set in backend"}
              {m.cooling_down ? ` · Cooldown ${m.cooldown_seconds}s` : ""}
            </div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
        <StatCard label="Signal Runs Sampled" value={st.total_signal_runs ?? 0} />
        <StatCard label="Decisions Sampled" value={st.total_decisions_sampled ?? 0} />
        <StatCard label="Risk Rejections" value={st.risk_rejections_sampled ?? 0} tone={st.risk_rejections_sampled > 0 ? "warn" : "up"} />
        <StatCard label="Top Pair" value={st.top_symbols?.[0]?.symbol || "—"} sub={`${st.top_symbols?.[0]?.count || 0} run(s)`} />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded-xl border border-border bg-card p-4 space-y-3">
          <h3 className="font-display font-semibold text-sm">Recent Signal History</h3>
          {!(data?.history || []).length ? (
            <EmptyState message="No AI signal runs recorded yet." />
          ) : (
            <div className="overflow-x-auto max-h-80">
              <table className="w-full text-xs">
                <thead className="border-b border-border text-[10px] uppercase text-muted-foreground">
                  <tr>
                    <th className="text-left py-2 pr-2">Symbol</th>
                    <th className="text-left py-2 px-2">Model</th>
                    <th className="text-left py-2 px-2">TF</th>
                    <th className="text-right py-2 pl-2">Time</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50 font-mono">
                  {data.history.slice(0, 25).map((h) => (
                    <tr key={h.id}>
                      <td className="py-2 pr-2 text-foreground">{h.symbol}</td>
                      <td className="py-2 px-2 text-muted-foreground">{h.model}</td>
                      <td className="py-2 px-2 text-muted-foreground">{h.timeframe}</td>
                      <td className="py-2 pl-2 text-right text-muted-foreground whitespace-nowrap">{fmtDateTime(h.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="rounded-xl border border-border bg-card p-4 space-y-3">
          <h3 className="font-display font-semibold text-sm">Risk Guardrail Rejections / AI Errors</h3>
          {!(data?.errors || []).length ? (
            <EmptyState message="No AI decision rejections recorded." />
          ) : (
            <div className="space-y-2 max-h-80 overflow-y-auto text-xs">
              {data.errors.slice(0, 20).map((err) => (
                <div key={err.id} className="rounded-lg border border-border/70 bg-background/40 p-2.5 space-y-1">
                  <div className="flex justify-between gap-2 font-mono text-[11px]">
                    <span className="text-foreground">{err.decision} · {err.strategy || "engine"}</span>
                    <span className="text-muted-foreground">{fmtDateTime(err.created_at)}</span>
                  </div>
                  <div className="text-muted-foreground">{err.reason}</div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export function AdminBotsSection({ data, loading, error, onRefresh, twoFactorEnabled }) {
  const [target, setTarget] = useState(null);
  const [controlAction, setControlAction] = useState("PAUSE");
  const [pauseAllOpen, setPauseAllOpen] = useState(false);
  const [schedDeleteTarget, setSchedDeleteTarget] = useState(null);
  const [busy, setBusy] = useState(false);

  if (loading && !data) return <LoadingBlock />;
  if (error) return <ErrorBlock message={error} onRetry={onRefresh} />;

  const executeControl = async (stepUp) => {
    if (!target) return;
    setBusy(true);
    try {
      await api.post(`/admin/bots/${target.user_id}/control`, {
        action: controlAction,
        ...stepUp,
      });
      toast.success(`AI Auto Trader ${controlAction.toLowerCase()} completed`);
      setTarget(null);
      onRefresh?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Bot control failed"));
    } finally {
      setBusy(false);
    }
  };

  const executePauseAll = async (stepUp) => {
    setBusy(true);
    try {
      const { data: res } = await api.post("/admin/bots/pause-all", stepUp);
      toast.success(`Paused ${res.paused_ai_traders ?? 0} AI trader(s) & ${res.paused_scheduled_bots ?? 0} bot(s)`);
      setPauseAllOpen(false);
      onRefresh?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Global pause failed"));
    } finally {
      setBusy(false);
    }
  };

  const toggleScheduledBot = async (b) => {
    setBusy(true);
    try {
      await api.post(`/admin/bots/scheduled/${b.id}/toggle`, { reason: "Owner toggled scheduled bot" });
      toast.success("Scheduled bot status toggled");
      onRefresh?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Toggle failed"));
    } finally {
      setBusy(false);
    }
  };

  const deleteScheduledBot = async (stepUp) => {
    if (!schedDeleteTarget) return;
    setBusy(true);
    try {
      await api.delete(`/admin/bots/scheduled/${schedDeleteTarget.id}`, { params: stepUp });
      toast.success("Scheduled bot deleted");
      setSchedDeleteTarget(null);
      onRefresh?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Delete failed"));
    } finally {
      setBusy(false);
    }
  };

  const scheduledBots = data?.scheduled_bots || [];
  const recentRuns = data?.recent_bot_runs || [];

  return (
    <div className="space-y-5" data-testid="admin-bots-section">
      {(data?.alerts || []).length ? (
        <div className="rounded-xl border border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10 p-4 space-y-1.5">
          <div className="flex items-center gap-2 font-display font-semibold text-sm text-foreground">
            <AlertTriangle className="h-4 w-4 text-[hsl(var(--warning))]" /> Abnormal Bot Behavior Alerts
          </div>
          {data.alerts.map((a, i) => (
            <div key={i} className="text-xs text-muted-foreground">
              <span className="font-mono text-foreground">{a.email}</span> — {a.message}
            </div>
          ))}
        </div>
      ) : null}

      <div className="rounded-xl border border-border bg-card overflow-x-auto">
        <div className="px-4 py-3 border-b border-border flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 font-display font-semibold text-sm">
            <Bot className="h-4 w-4 text-primary" /> AI Auto Trader Instances ({data?.ai_traders?.length || 0})
          </div>
          <Button size="sm" variant="outline" className="h-7 text-xs border-[hsl(var(--warning))]/50 text-[hsl(var(--warning))]" onClick={() => setPauseAllOpen(true)}>
            <PauseCircle className="h-3.5 w-3.5 mr-1" /> Pause ALL Active
          </Button>
        </div>
        {!(data?.ai_traders || []).length ? (
          <div className="p-6"><EmptyState message="No AI Auto Trader configs active." /></div>
        ) : (
          <table className="w-full text-xs">
            <thead className="border-b border-border bg-muted/20 text-[10px] uppercase text-muted-foreground">
              <tr>
                <th className="text-left px-3 py-2.5">User</th>
                <th className="text-left px-2.5 py-2.5">Status</th>
                <th className="text-left px-2.5 py-2.5">Mode</th>
                <th className="text-right px-2.5 py-2.5">Allocated</th>
                <th className="text-right px-2.5 py-2.5">Realized P&amp;L</th>
                <th className="text-right px-2.5 py-2.5">Err</th>
                <th className="text-right px-3 py-2.5">Owner Controls</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60 font-mono">
              {data.ai_traders.map((t) => {
                const st = String(t.status || "").toUpperCase();
                return (
                  <tr key={t.user_id}>
                    <td className="px-3 py-2.5 text-foreground max-w-[200px]">
                      <div className="truncate flex items-center gap-1.5">
                        <span className="truncate">{t.email}</span>
                        {t.is_orphaned ? <Badge variant="outline" className="text-[9px] text-muted-foreground">Orphan</Badge> : null}
                      </div>
                    </td>
                    <td className="px-2.5 py-2.5"><StatusPill status={st} /></td>
                    <td className="px-2.5 py-2.5 uppercase text-muted-foreground">{t.execution_mode}</td>
                    <td className="px-2.5 py-2.5 text-right">${Number(t.allocated_usdt || 0).toFixed(2)}</td>
                    <td className={`px-2.5 py-2.5 text-right ${Number(t.realized_pnl_usdt || 0) >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"}`}>
                      {formatSignedUSD(t.realized_pnl_usdt, 2)}
                    </td>
                    <td className="px-2.5 py-2.5 text-right">{t.failed_orders}</td>
                    <td className="px-3 py-2.5 text-right whitespace-nowrap">
                      <div className="inline-flex items-center gap-1 font-sans">
                        {st === "ACTIVE" ? (
                          <Button variant="outline" size="sm" className="h-7 px-2" title="Pause" onClick={() => { setTarget(t); setControlAction("PAUSE"); }}>
                            <PauseCircle className="h-3.5 w-3.5 text-[hsl(var(--warning))]" />
                          </Button>
                        ) : (
                          <Button variant="outline" size="sm" className="h-7 px-2" title="Resume / Activate" onClick={() => { setTarget(t); setControlAction("RESUME"); }}>
                            <PlayCircle className="h-3.5 w-3.5 text-[hsl(var(--up))]" />
                          </Button>
                        )}
                        {st !== "STOPPED" ? (
                          <Button variant="outline" size="sm" className="h-7 px-2" title="Stop" onClick={() => { setTarget(t); setControlAction("STOP"); }}>
                            <Square className="h-3 w-3 text-[hsl(var(--down))]" />
                          </Button>
                        ) : null}
                        <Button variant="ghost" size="sm" className="h-7 px-2" title="Delete config" onClick={() => { setTarget(t); setControlAction("DELETE"); }}>
                          <Trash2 className="h-3.5 w-3.5 text-[hsl(var(--down))]" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      {/* Scheduled Bots Table */}
      <div className="rounded-xl border border-border bg-card overflow-x-auto">
        <div className="px-4 py-3 border-b border-border flex items-center gap-2 font-display font-semibold text-sm">
          <Sparkles className="h-4 w-4 text-primary" /> Scheduled Trading Bots ({scheduledBots.length})
        </div>
        {!scheduledBots.length ? (
          <div className="p-6"><EmptyState message="No scheduled AI bots configured." /></div>
        ) : (
          <table className="w-full text-xs">
            <thead className="border-b border-border bg-muted/20 text-[10px] uppercase text-muted-foreground">
              <tr>
                <th className="text-left px-3 py-2.5">Name / Symbol</th>
                <th className="text-left px-2.5 py-2.5">Model / TF</th>
                <th className="text-left px-2.5 py-2.5">Mode</th>
                <th className="text-left px-2.5 py-2.5">Status</th>
                <th className="text-right px-3 py-2.5">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60 font-mono">
              {scheduledBots.map((b) => (
                <tr key={b.id}>
                  <td className="px-3 py-2.5 text-foreground">
                    <div className="font-sans font-medium">{b.name || b.symbol}</div>
                    <div className="text-[11px] text-muted-foreground">{b.symbol}</div>
                  </td>
                  <td className="px-2.5 py-2.5 text-muted-foreground">{b.model || "—"} · {b.timeframe || "1h"}</td>
                  <td className="px-2.5 py-2.5 uppercase text-muted-foreground">{b.mode || "paper"}</td>
                  <td className="px-2.5 py-2.5"><StatusPill status={b.status || (b.enabled ? "active" : "paused")} /></td>
                  <td className="px-3 py-2.5 text-right whitespace-nowrap">
                    <div className="inline-flex gap-1 font-sans">
                      <Button variant="outline" size="sm" className="h-7 px-2 text-xs" disabled={busy} onClick={() => toggleScheduledBot(b)}>
                        {b.enabled || String(b.status).toLowerCase() === "active" ? "Pause" : "Resume"}
                      </Button>
                      <Button variant="ghost" size="sm" className="h-7 px-2" onClick={() => setSchedDeleteTarget(b)}>
                        <Trash2 className="h-3.5 w-3.5 text-[hsl(var(--down))]" />
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Recent Bot Runs */}
      <div className="rounded-xl border border-border bg-card p-4 space-y-3">
        <h3 className="font-display font-semibold text-sm">Recent Bot Executions ({recentRuns.length})</h3>
        {!recentRuns.length ? (
          <EmptyState message="No scheduled bot runs recorded yet." />
        ) : (
          <div className="overflow-x-auto max-h-60">
            <table className="w-full text-xs font-mono">
              <thead className="border-b border-border text-[10px] uppercase text-muted-foreground">
                <tr>
                  <th className="text-left py-2 pr-2">Symbol</th>
                  <th className="text-left py-2 px-2">Model</th>
                  <th className="text-left py-2 px-2">Status</th>
                  <th className="text-right py-2 pl-2">Time</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                {recentRuns.slice(0, 20).map((r) => (
                  <tr key={r.id}>
                    <td className="py-1.5 pr-2 text-foreground">{r.symbol}</td>
                    <td className="py-1.5 px-2 text-muted-foreground">{r.model || "—"}</td>
                    <td className="py-1.5 px-2"><StatusPill status={r.status} /></td>
                    <td className="py-1.5 pl-2 text-right text-muted-foreground whitespace-nowrap">{fmtDateTime(r.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="rounded-xl border border-border bg-card p-4 space-y-3">
        <h3 className="font-display font-semibold text-sm">Failed / Rejected Bot Orders ({data?.failed_orders?.length || 0})</h3>
        {!(data?.failed_orders || []).length ? (
          <EmptyState message="Zero failed orders recorded." />
        ) : (
          <div className="space-y-2 max-h-72 overflow-y-auto text-xs">
            {data.failed_orders.map((o) => (
              <div key={o.id} className="rounded-lg border border-border/70 bg-background/40 p-2.5 flex flex-wrap justify-between gap-2">
                <div>
                  <span className="font-mono font-semibold text-foreground">{o.side} {o.symbol}</span>{" "}
                  <StatusPill status={o.status} />
                  <div className="text-muted-foreground mt-0.5">{o.error || "Order rejected/failed"}</div>
                </div>
                <span className="font-mono text-[11px] text-muted-foreground">{fmtDateTime(o.created_at)}</span>
              </div>
            ))}
          </div>
        )}
      </div>

      <StepUpDialog
        open={Boolean(target)}
        title={`${controlAction} AI Auto Trader`}
        description={`Applies ${controlAction} to ${target?.email}'s AI Auto Trader config. Logged immutably in admin_audit_logs.`}
        twoFactorEnabled={twoFactorEnabled}
        busy={busy}
        confirmLabel={`Confirm ${controlAction}`}
        onClose={() => setTarget(null)}
        onConfirm={executeControl}
      />

      <StepUpDialog
        open={pauseAllOpen}
        title="Pause ALL Active Bots & AI Traders"
        description="Immediately pauses every active AI Auto Trader and scheduled bot platform-wide."
        twoFactorEnabled={twoFactorEnabled}
        busy={busy}
        confirmLabel="Pause ALL"
        onClose={() => setPauseAllOpen(false)}
        onConfirm={executePauseAll}
      />

      <StepUpDialog
        open={Boolean(schedDeleteTarget)}
        title="Delete Scheduled Bot"
        description={`Permanently deletes scheduled bot ${schedDeleteTarget?.name || schedDeleteTarget?.id}.`}
        twoFactorEnabled={twoFactorEnabled}
        busy={busy}
        confirmLabel="Delete Bot"
        onClose={() => setSchedDeleteTarget(null)}
        onConfirm={deleteScheduledBot}
      />
    </div>
  );
}

export function AdminPaymentsSection({ data, loading, error, onRefresh, twoFactorEnabled }) {
  const [gwFilter, setGwFilter] = useState("all");
  const [target, setTarget] = useState(null);
  const [reviewStatus, setReviewStatus] = useState("pending_review");
  const [busy, setBusy] = useState(false);

  if (loading && !data) return <LoadingBlock />;
  if (error) return <ErrorBlock message={error} onRetry={onRefresh} />;

  const totals = data?.totals || {};
  const txs = (data?.transactions || []).filter((t) => gwFilter === "all" || String(t.gateway || "").toLowerCase() === gwFilter);

  const submitRefund = async (stepUp) => {
    if (!target) return;
    setBusy(true);
    try {
      await api.post(`/admin/payments/${target.id}/refund-review`, {
        review_status: reviewStatus,
        note: stepUp.reason,
        confirm_text: stepUp.confirm_text,
        totp_code: stepUp.totp_code,
      });
      toast.success("Refund review status logged");
      setTarget(null);
      onRefresh?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to update refund review"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5" data-testid="admin-payments-section">
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
        {Object.entries(data?.gateways || {}).map(([gw, info]) => (
          <div key={gw} className="rounded-xl border border-border bg-card p-4 flex items-center justify-between gap-2">
            <div>
              <div className="font-display font-semibold capitalize flex items-center gap-1.5">
                <CreditCard className="h-4 w-4 text-primary" /> {gw}
              </div>
              <div className="text-[11px] font-mono text-muted-foreground mt-0.5">{info.currency || "Multi"}</div>
            </div>
            <StatusPill status={info.configured ? (info.mode || "configured") : "unconfigured"} />
          </div>
        ))}
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
        <StatCard label="Verified Paid (INR)" value={`₹${Number(totals.paid_inr || 0).toLocaleString("en-IN")}`} sub={`${totals.paid_count || 0} settled tx`} tone="up" />
        <StatCard label="Credited (USDT)" value={Number(totals.paid_usdt || 0).toFixed(2)} />
        <StatCard label="Pending / Failed" value={`${totals.pending_count || 0} / ${totals.failed_count || 0}`} tone={totals.failed_count > 0 ? "warn" : "default"} />
        <StatCard label="Refunds Flagged" value={totals.refund_flagged || 0} />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5 text-xs">
          {["all", "razorpay", "cashfree", "stripe"].map((g) => (
            <button
              key={g}
              type="button"
              onClick={() => setGwFilter(g)}
              className={`px-3 py-1 rounded-md border capitalize ${
                gwFilter === g ? "bg-primary/15 border-primary/40 text-primary font-medium" : "border-border bg-card text-muted-foreground"
              }`}
            >
              {g}
            </button>
          ))}
        </div>
        <Button
          variant="outline"
          size="sm"
          className="h-7 text-xs"
          onClick={async () => {
            try {
              await downloadAdminCsv(api, "/admin/export/payments", "signalforge-payments.csv");
              toast.success("Payments CSV downloaded");
            } catch (e) {
              toast.error(getErrorMessage(e, "Export failed"));
            }
          }}
        >
          <Download className="h-3.5 w-3.5 mr-1" /> Export CSV
        </Button>
      </div>

      {!txs.length ? (
        <EmptyState message="No payment transactions found for this gateway filter." />
      ) : (
        <div className="rounded-xl border border-border bg-card overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="border-b border-border bg-muted/20 text-[10px] uppercase text-muted-foreground">
              <tr>
                <th className="text-left px-3 py-2.5">User / Reference</th>
                <th className="text-left px-2.5 py-2.5">Gateway</th>
                <th className="text-right px-2.5 py-2.5">Amount</th>
                <th className="text-left px-2.5 py-2.5">Status</th>
                <th className="text-left px-2.5 py-2.5">Refund Review</th>
                <th className="text-right px-3 py-2.5">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {txs.map((t) => {
                const isPaid = ["paid", "captured", "settled", "completed", "success"].includes(String(t.status || "").toLowerCase());
                return (
                  <tr key={t.id}>
                    <td className="px-3 py-2.5 font-mono max-w-[230px]">
                      <div className="text-foreground truncate">{t.user_email}</div>
                      <div className="text-[10px] text-muted-foreground truncate">{t.payment_id || t.gateway_order_id || t.id}</div>
                    </td>
                    <td className="px-2.5 py-2.5 uppercase font-mono text-muted-foreground">{t.gateway}</td>
                    <td className="px-2.5 py-2.5 text-right font-mono">
                      <div>₹{Number(t.amount_inr || 0).toLocaleString("en-IN")}</div>
                      {Number(t.usdt_credited || 0) > 0 ? (
                        <div className="text-[10px] text-[hsl(var(--up))]">{Number(t.usdt_credited).toFixed(2)} USDT</div>
                      ) : null}
                    </td>
                    <td className="px-2.5 py-2.5"><StatusPill status={t.status} /></td>
                    <td className="px-2.5 py-2.5">{t.refund_review_status ? <StatusPill status={t.refund_review_status} /> : <span className="text-muted-foreground">—</span>}</td>
                    <td className="px-3 py-2.5 text-right whitespace-nowrap">
                      {isPaid ? (
                        <Button variant="outline" size="sm" className="h-7 px-2" onClick={() => { setTarget(t); setReviewStatus(t.refund_review_status || "pending_review"); }}>
                          Review Refund
                        </Button>
                      ) : (
                        <span className="text-[11px] text-muted-foreground">Unpaid</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <StepUpDialog
        open={Boolean(target)}
        title="Manual Refund Review"
        description={`Flagging review status for ₹${target?.amount_inr || 0} (${target?.gateway}). Actual payout/refund must still be executed inside the gateway dashboard.`}
        twoFactorEnabled={twoFactorEnabled}
        busy={busy}
        confirmLabel="Save Review Status"
        onClose={() => setTarget(null)}
        onConfirm={submitRefund}
      >
        <div className="space-y-1.5">
          <Label htmlFor="refund-status">Review Status</Label>
          <select
            id="refund-status"
            value={reviewStatus}
            onChange={(e) => setReviewStatus(e.target.value)}
            className="flex h-9 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground"
          >
            <option value="pending_review">Pending Review</option>
            <option value="approved_manual">Approved (Manual Settlement Needed)</option>
            <option value="refunded_manual">Refunded (Verified Manually)</option>
            <option value="rejected">Rejected</option>
          </select>
        </div>
      </StepUpDialog>
    </div>
  );
}

export function AdminSubscriptionsSection({ data, loading, error, onRefresh, twoFactorEnabled }) {
  const [target, setTarget] = useState(null);
  const [planId, setPlanId] = useState("pro");
  const [days, setDays] = useState(30);
  const [editPlan, setEditPlan] = useState(null);
  const [editPrice, setEditPrice] = useState("");
  const [editSignals, setEditSignals] = useState("");
  const [editBots, setEditBots] = useState("");
  const [busy, setBusy] = useState(false);

  if (loading && !data) return <LoadingBlock />;
  if (error) return <ErrorBlock message={error} onRetry={onRefresh} />;

  const applyOverride = async (stepUp) => {
    if (!target) return;
    setBusy(true);
    try {
      await api.post(`/admin/subscriptions/${target.user_id}/override`, {
        plan_id: planId,
        days: Number(days) || 30,
        ...stepUp,
      });
      toast.success("Subscription updated");
      setTarget(null);
      onRefresh?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to update subscription"));
    } finally {
      setBusy(false);
    }
  };

  const openPlanEditor = (p) => {
    setEditPlan(p);
    setEditPrice(String(p.price_monthly ?? 0));
    setEditSignals(String(p.limits?.signals_per_day ?? 5));
    setEditBots(String(p.limits?.max_bots ?? 0));
  };

  const savePlanPricing = async (stepUp) => {
    if (!editPlan) return;
    setBusy(true);
    try {
      const existing = { ...(data?.plan_overrides || {}) };
      existing[editPlan.id] = {
        price_monthly: editPlan.id === "free" ? 0 : Math.max(0, Number(editPrice) || 0),
        limits: {
          signals_per_day: Number(editSignals),
          max_bots: Number(editBots),
          testnet: editPlan.limits?.testnet ?? (editPlan.id === "elite"),
        },
      };
      await api.patch("/admin/settings", { plan_overrides: existing, ...stepUp });
      toast.success(`${editPlan.name} plan pricing & limits updated live`);
      setEditPlan(null);
      onRefresh?.();
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to update plan catalog"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5" data-testid="admin-subscriptions-section">
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3.5">
        {(data?.plans || []).map((p) => (
          <div key={p.id} className="rounded-xl border border-border bg-card p-4 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <div className="font-display font-semibold flex items-center gap-1.5">
                <Crown className="h-4 w-4 text-primary" /> {p.name}
              </div>
              <div className="flex items-center gap-2">
                <span className="font-mono text-sm font-bold">${p.price_monthly}/mo</span>
                <Button variant="ghost" size="sm" className="h-6 px-1.5" title={`Edit ${p.name} plan`} onClick={() => openPlanEditor(p)}>
                  <Pencil className="h-3 w-3 text-primary" />
                </Button>
              </div>
            </div>
            <div className="text-xs text-muted-foreground">{p.active_users} active subscriber(s)</div>
            <div className="text-[11px] font-mono text-muted-foreground">
              Signals/day: {p.limits?.signals_per_day === -1 ? "Unlimited" : p.limits?.signals_per_day} · Bots: {p.limits?.max_bots === -1 ? "Unlimited" : p.limits?.max_bots}
            </div>
          </div>
        ))}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <StatCard label="Estimated Active MRR (USD)" value={`$${Number(data?.estimated_mrr_usd || 0).toFixed(2)}`} sub={`Total users: ${data?.total_users ?? 0} · Free tier: ${data?.free_users_count ?? 0}`} tone="up" />
        <Button
          variant="outline"
          size="sm"
          onClick={async () => {
            try {
              await downloadAdminCsv(api, "/admin/export/subscriptions", "signalforge-subscriptions.csv");
              toast.success("Subscriptions CSV downloaded");
            } catch (e) {
              toast.error(getErrorMessage(e, "Export failed"));
            }
          }}
        >
          <Download className="h-3.5 w-3.5 mr-1.5" /> Export CSV
        </Button>
      </div>

      <div className="rounded-xl border border-border bg-card overflow-x-auto">
        {!(data?.subscriptions || []).length ? (
          <div className="p-6"><EmptyState message="No subscription records found." /></div>
        ) : (
          <table className="w-full text-xs">
            <thead className="border-b border-border bg-muted/20 text-[10px] uppercase text-muted-foreground">
              <tr>
                <th className="text-left px-3 py-2.5">User</th>
                <th className="text-left px-2.5 py-2.5">Plan</th>
                <th className="text-left px-2.5 py-2.5">State</th>
                <th className="text-left px-2.5 py-2.5">Expires</th>
                <th className="text-right px-3 py-2.5">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {data.subscriptions.map((s) => (
                <tr key={s.user_id}>
                  <td className="px-3 py-2.5 font-mono text-foreground">{s.email}</td>
                  <td className="px-2.5 py-2.5"><StatusPill status={s.plan_id} /></td>
                  <td className="px-2.5 py-2.5"><StatusPill status={s.is_active ? "active" : (s.plan_id === "free" ? "free" : "expired")} /></td>
                  <td className="px-2.5 py-2.5 font-mono text-muted-foreground">{fmtDateTime(s.expires_at)}</td>
                  <td className="px-3 py-2.5 text-right whitespace-nowrap">
                    <Button variant="outline" size="sm" className="h-7 px-2" onClick={() => { setTarget(s); setPlanId(s.plan_id || "pro"); }}>
                      Override Plan
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <StepUpDialog
        open={Boolean(target)}
        title="Override User Subscription"
        description={`Manually adjust subscription tier for ${target?.email}. Audited in admin_audit_logs.`}
        twoFactorEnabled={twoFactorEnabled}
        busy={busy}
        confirmLabel="Apply Override"
        onClose={() => setTarget(null)}
        onConfirm={applyOverride}
      >
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-1.5">
            <Label>Plan</Label>
            <select value={planId} onChange={(e) => setPlanId(e.target.value)} className="flex h-9 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground">
              <option value="free">Free</option>
              <option value="pro">Pro</option>
              <option value="elite">Elite</option>
            </select>
          </div>
          <div className="space-y-1.5">
            <Label>Duration (Days)</Label>
            <Input type="number" min={1} max={365} value={days} onChange={(e) => setDays(e.target.value)} className="h-9 font-mono" />
          </div>
        </div>
      </StepUpDialog>

      <StepUpDialog
        open={Boolean(editPlan)}
        title={`Edit ${editPlan?.name || ""} Plan Pricing & Limits`}
        description="Updates apply dynamically across /api/payments/plans and checkout validation without code redeployment."
        twoFactorEnabled={twoFactorEnabled}
        busy={busy}
        confirmLabel="Save Plan"
        onClose={() => setEditPlan(null)}
        onConfirm={savePlanPricing}
      >
        <div className="grid grid-cols-3 gap-2.5 text-xs">
          <div>
            <Label>Monthly USD</Label>
            <Input type="number" min={0} step="0.01" disabled={editPlan?.id === "free"} value={editPrice} onChange={(e) => setEditPrice(e.target.value)} className="mt-1 h-8 font-mono" />
          </div>
          <div>
            <Label>Signals/Day (-1=∞)</Label>
            <Input type="number" min={-1} value={editSignals} onChange={(e) => setEditSignals(e.target.value)} className="mt-1 h-8 font-mono" />
          </div>
          <div>
            <Label>Max Bots (-1=∞)</Label>
            <Input type="number" min={-1} value={editBots} onChange={(e) => setEditBots(e.target.value)} className="mt-1 h-8 font-mono" />
          </div>
        </div>
      </StepUpDialog>
    </div>
  );
}
