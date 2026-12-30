import React, { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import {
  Bot as BotIcon, Play, Pause, Trash2, RefreshCw, Settings2, Eye,
  ShieldAlert, OctagonX, Crown,
} from "lucide-react";
import { api, getErrorMessage } from "@/lib/api";
import { formatUSD } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter,
} from "@/components/ui/dialog";
import { EmptyState, ErrorState } from "@/components/States";
import { UpgradeBanner } from "@/components/UpgradeBanner";
import { useSubscription } from "@/context/SubscriptionContext";
import { BotFormDialog } from "@/components/bots/BotFormDialog";
import { BotDetailsPanel } from "@/components/bots/BotDetailsPanel";
import {
  STATUS_META, fmtRelativeNext, fmtTime, getBotMode, getBotStatus, modeBadgeClass,
} from "@/components/bots/botUtils";

const FILTER_TABS = [
  { id: "all", label: "All Bots" },
  { id: "running", label: "Running" },
  { id: "paused", label: "Paused" },
  { id: "stopped", label: "Stopped" },
  { id: "error", label: "Errors" },
  { id: "paper", label: "Paper" },
  { id: "live", label: "Live / Testnet" },
];

export default function BotsPage() {
  const [bots, setBots] = useState(null);
  const [error, setError] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [filter, setFilter] = useState("all");
  const [runningId, setRunningId] = useState(null);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deleting, setDeleting] = useState(false);
  const [emStopping, setEmStopping] = useState(false);

  const { subscription } = useSubscription();
  const planId = subscription?.plan_id || "free";
  const planName = subscription?.plan?.name || "Free";
  const maxBots = subscription?.plan?.limits?.max_bots ?? 0;
  const currentCount = bots?.length ?? 0;
  const isAtLimit = planId === "free" || (maxBots !== -1 && currentCount >= maxBots);

  const load = useCallback(async () => {
    setError(null);
    try {
      const { data } = await api.get("/bots");
      const list = data.bots || [];
      setBots(list);
      setSelectedId((cur) => {
        if (cur && list.some((b) => b.id === cur)) return cur;
        return list.length > 0 ? list[0].id : null;
      });
    } catch (e) {
      setError(getErrorMessage(e, "Failed to load bots"));
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const filteredBots = useMemo(() => {
    if (!bots) return [];
    return bots.filter((b) => {
      const st = getBotStatus(b);
      const md = getBotMode(b);
      if (filter === "all") return true;
      if (filter === "paper") return md === "paper";
      if (filter === "live") return md === "live" || md === "testnet";
      return st === filter;
    });
  }, [bots, filter]);

  const selected = useMemo(
    () => (bots || []).find((b) => b.id === selectedId) || null,
    [bots, selectedId]
  );

  const handleRunNow = async (bot) => {
    if (runningId === bot.id) return;
    setRunningId(bot.id);
    try {
      toast.info(`Running ${bot.name}…`);
      const { data } = await api.post(`/bots/${bot.id}/run`);
      if (data.status === "executed") toast.success(`Bot executed: ${data.signal?.action} ${bot.symbol}`);
      else if (data.status === "skipped") toast(`Skipped: ${data.skip_reason || "guardrail blocked trade"}`);
      else toast.error(`Bot error: ${data.error || "unknown error"}`);
      setSelectedId(bot.id);
      await load();
    } catch (err) {
      toast.error(getErrorMessage(err, "Run failed"));
    } finally {
      setRunningId(null);
    }
  };

  const handleEmergencyStopAll = async () => {
    setEmStopping(true);
    try {
      const { data } = await api.post("/bots/emergency-stop");
      toast.warning(`Emergency Stop: halted ${data.bots_stopped} bot(s), cancelled ${data.pending_orders_cancelled} pending order(s).`);
      await load();
    } catch (e) {
      toast.error(getErrorMessage(e, "Emergency stop failed"));
    } finally {
      setEmStopping(false);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await api.delete(`/bots/${deleteTarget.id}`);
      toast.success(`Deleted ${deleteTarget.name}`);
      setDeleteTarget(null);
      await load();
    } catch (e) {
      toast.error(getErrorMessage(e, "Delete failed"));
    } finally {
      setDeleting(false);
    }
  };

  const counts = useMemo(() => {
    const list = bots || [];
    return {
      all: list.length,
      running: list.filter((b) => getBotStatus(b) === "running").length,
      paused: list.filter((b) => getBotStatus(b) === "paused").length,
      stopped: list.filter((b) => getBotStatus(b) === "stopped").length,
      error: list.filter((b) => getBotStatus(b) === "error").length,
      paper: list.filter((b) => getBotMode(b) === "paper").length,
      live: list.filter((b) => getBotMode(b) !== "paper").length,
    };
  }, [bots]);

  return (
    <div className="px-4 md:px-6 lg:px-8 py-6 pb-24 space-y-5">
      {/* Header */}
      <div className="flex items-start justify-between flex-wrap gap-3">
        <div>
          <div className="flex items-center gap-2.5 flex-wrap">
            <h1 className="font-display font-semibold text-2xl md:text-3xl tracking-tight">AI Trading Bots</h1>
            <Badge variant="outline" className="font-mono text-xs border-primary/40 text-primary">
              <Crown className="h-3 w-3 mr-1" />
              {currentCount} / {maxBots === -1 ? "∞" : maxBots} ({planName})
            </Badge>
          </div>
          <p className="text-sm text-muted-foreground mt-1">
            Automated Claude & Gemini trading bots with backend scheduling, 5-Agent decision checks, and real execution analytics.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" onClick={load} data-testid="refresh-bots-btn">
            <RefreshCw className="h-3.5 w-3.5 mr-1.5" /> Refresh
          </Button>
          {(bots || []).length > 0 ? (
            <Button variant="destructive" size="sm" onClick={handleEmergencyStopAll} disabled={emStopping} data-testid="bots-emergency-stop-all-btn">
              <OctagonX className="h-3.5 w-3.5 mr-1.5" /> {emStopping ? "Stopping…" : "Emergency Stop All"}
            </Button>
          ) : null}
          <BotFormDialog
            onSaved={load}
            disabledByLimit={isAtLimit}
            currentCount={currentCount}
            maxBots={maxBots}
            planName={planName}
          />
        </div>
      </div>

      {/* 5-Agent Protection Strip */}
      <div className="rounded-lg border border-[hsl(var(--success))]/40 bg-[hsl(var(--success))]/8 px-4 py-2.5 flex items-start gap-2 text-xs">
        <ShieldAlert className="h-4 w-4 text-[hsl(var(--success))] shrink-0 mt-0.5" />
        <div className="text-muted-foreground">
          <strong className="text-foreground">5-Agent Risk Protection Active:</strong> Every execution passes 7 backend checks (active status, mode confirmation, balance, risk limits, Trend/Liquidity/Volume/Sentiment/Risk agents, exchange requirements, and order confirmation). Paper and Live/Testnet modes are strictly isolated.
        </div>
      </div>

      {error ? <ErrorState message={error} onRetry={load} /> : null}

      {isAtLimit ? (
        <UpgradeBanner
          title={planId === "free" ? "AI Bots need a Pro plan" : `Bot limit reached (${currentCount}/${maxBots})`}
          body={
            planId === "free"
              ? "Free plan cannot run scheduled bots. Upgrade to Pro for 3 bots or Elite for unlimited."
              : `Your ${planName} plan allows ${maxBots} bots (${currentCount} currently used). Delete an existing bot or upgrade to Elite for unlimited bots.`
          }
          requiredPlan={planId === "free" ? "Pro" : "Elite"}
          testId="bots-upgrade-banner"
        />
      ) : null}

      {/* Filter Pills */}
      {bots && bots.length > 0 ? (
        <div className="flex flex-wrap items-center gap-1.5" data-testid="bot-filter-bar">
          {FILTER_TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setFilter(t.id)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium border transition-colors ${
                filter === t.id
                  ? "bg-primary/15 border-primary text-primary"
                  : "bg-card border-border text-muted-foreground hover:text-foreground"
              }`}
            >
              {t.label} <span className="font-mono ml-1 opacity-75">{counts[t.id] ?? 0}</span>
            </button>
          ))}
        </div>
      ) : null}

      {bots === null ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-5 space-y-3">
            {[1, 2, 3].map((n) => (
              <div key={n} className="h-44 rounded-xl border border-border bg-card animate-pulse" />
            ))}
          </div>
          <div className="lg:col-span-7 h-96 rounded-xl border border-border bg-card animate-pulse" />
        </div>
      ) : bots.length === 0 ? (
        <EmptyState
          title="No bots yet"
          description="Create your first AI trading bot. Choose the coin, timeframe, AI model, confidence threshold, and risk limits."
          action={
            <BotFormDialog
              onSaved={load}
              triggerLabel="Create your first bot"
              disabledByLimit={isAtLimit}
              currentCount={currentCount}
              maxBots={maxBots}
              planName={planName}
            />
          }
        />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
          {/* Left: Bot Cards */}
          <div className="lg:col-span-5 space-y-3">
            {filteredBots.length === 0 ? (
              <div className="rounded-xl border border-dashed border-border p-6 text-center text-xs text-muted-foreground">
                No bots match the <strong>{FILTER_TABS.find((f) => f.id === filter)?.label}</strong> filter.
              </div>
            ) : (
              filteredBots.map((b) => (
                <BotCard
                  key={b.id}
                  bot={b}
                  active={selected?.id === b.id}
                  running={runningId === b.id}
                  onSelect={() => setSelectedId(b.id)}
                  onRunNow={() => handleRunNow(b)}
                  onChange={load}
                  onDeleteAsk={() => setDeleteTarget(b)}
                />
              ))
            )}
          </div>

          {/* Right: Comprehensive Bot Details Dashboard */}
          <div className="lg:col-span-7">
            {selected ? (
              <BotDetailsPanel
                bot={selected}
                onChange={load}
                onClose={() => setSelectedId(null)}
                onDeleteAsk={() => setDeleteTarget(selected)}
                onRunNow={handleRunNow}
                runningId={runningId}
              />
            ) : (
              <div className="rounded-xl border border-dashed border-border p-10 text-center text-sm text-muted-foreground">
                Select a bot on the left to inspect its 5-Agent decisions, performance charts, risk limits, and execution history.
              </div>
            )}
          </div>
        </div>
      )}

      {/* In-app Delete Confirmation Dialog */}
      <Dialog open={Boolean(deleteTarget)} onOpenChange={(o) => !o && setDeleteTarget(null)}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Delete Bot “{deleteTarget?.name}”?</DialogTitle>
          </DialogHeader>
          <p className="text-sm text-muted-foreground">
            This will safely pause and unschedule the bot before removing its configuration. Historical trade records remain preserved in your ledger.
          </p>
          <DialogFooter className="gap-2">
            <Button variant="outline" onClick={() => setDeleteTarget(null)} disabled={deleting}>Cancel</Button>
            <Button variant="destructive" onClick={confirmDelete} disabled={deleting}>
              {deleting ? "Deleting…" : "Confirm Delete"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function BotCard({ bot, active, running, onSelect, onRunNow, onChange, onDeleteAsk }) {
  const statusKey = getBotStatus(bot);
  const stMeta = STATUS_META[statusKey];
  const mode = getBotMode(bot);
  const pnl = Number(bot.realized_pnl || 0);

  const toggle = async (e) => {
    e.stopPropagation();
    try {
      await api.patch(`/bots/${bot.id}`, { active: !bot.active });
      toast.success(bot.active ? "Bot paused" : "Bot resumed");
      onChange();
    } catch (err) {
      toast.error(getErrorMessage(err, "Update failed"));
    }
  };

  return (
    <div
      onClick={onSelect}
      data-testid={`bot-card-${bot.id}`}
      className={`rounded-xl border bg-card p-4 cursor-pointer transition-all ${
        active
          ? "border-primary shadow-[0_0_0_1px_rgba(0,212,255,0.3)]"
          : "border-border hover:border-primary/40"
      }`}
    >
      {/* Top row */}
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <BotIcon className="h-4 w-4 text-primary shrink-0" />
          <div className="font-display font-semibold truncate">{bot.name}</div>
          <Badge variant="outline" className={`text-[9px] uppercase shrink-0 ${modeBadgeClass(mode)}`}>
            {mode}
          </Badge>
        </div>
        <Badge variant="outline" className={`text-[10px] shrink-0 ${stMeta.badge}`}>
          <span className={`inline-block h-1.5 w-1.5 rounded-full mr-1.5 ${stMeta.dot}`} />
          {stMeta.label}
        </Badge>
      </div>

      {/* Spec grid */}
      <div className="mt-3 grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
        <Kv label="Symbol" value={bot.symbol} />
        <Kv label="TF / Every" value={`${bot.timeframe} · ${bot.interval_minutes}m`} />
        <Kv label="Model" value={bot.model === "claude" ? "Claude" : "Gemini"} />
        <Kv label="Size / Conf." value={`${formatUSD(bot.size_usd)} · ${Math.round((bot.min_confidence || 0) * 100)}%`} />
      </div>

      {/* Telemetry row */}
      <div className="mt-2.5 pt-2.5 border-t border-border/60 grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px]">
        <div>
          <div className="text-[10px] uppercase text-muted-foreground">Last Signal</div>
          <div className="font-mono font-medium text-foreground">
            {bot.last_signal_action
              ? `${bot.last_signal_action}${bot.last_signal_confidence !== undefined ? ` ${Math.round(bot.last_signal_confidence * 100)}%` : ""}`
              : "—"}
          </div>
        </div>
        <div>
          <div className="text-[10px] uppercase text-muted-foreground">Trades</div>
          <div className="font-mono text-foreground">{bot.total_trades ?? 0}</div>
        </div>
        <div>
          <div className="text-[10px] uppercase text-muted-foreground">Realized P&L</div>
          <div className={`font-mono font-semibold ${pnl > 0 ? "text-[hsl(var(--up))]" : pnl < 0 ? "text-[hsl(var(--down))]" : "text-foreground"}`}>
            {formatUSD(pnl)}
          </div>
        </div>
        <div>
          <div className="text-[10px] uppercase text-muted-foreground">Next Run</div>
          <div className="font-mono text-muted-foreground truncate" title={fmtTime(bot.next_run_at)}>
            {bot.active ? fmtRelativeNext(bot.next_run_at) : "Paused"}
          </div>
        </div>
      </div>

      <div className="mt-1.5 text-[10px] text-muted-foreground font-mono">
        Last run: {fmtTime(bot.last_execution_at)}
      </div>

      {/* Action buttons (all 5) */}
      <div className="mt-3 flex flex-wrap items-center gap-1.5" onClick={(e) => e.stopPropagation()}>
        <Button size="sm" variant="outline" onClick={onRunNow} disabled={running} className="h-7 px-2.5 text-xs" data-testid="bot-run-now-btn">
          <Play className="h-3 w-3 mr-1" /> {running ? "Running…" : "Run Now"}
        </Button>
        <Button size="sm" variant="outline" onClick={toggle} className="h-7 px-2.5 text-xs" data-testid="bot-toggle-btn">
          {bot.active ? <><Pause className="h-3 w-3 mr-1" /> Pause</> : <><Play className="h-3 w-3 mr-1" /> Resume</>}
        </Button>
        <BotFormDialog
          bot={bot}
          onSaved={onChange}
          triggerLabel={<><Settings2 className="h-3 w-3 mr-1" /> Edit</>}
          triggerVariant="outline"
          triggerSize="sm"
        />
        <Button size="sm" variant="ghost" onClick={onSelect} className="h-7 px-2 text-xs text-primary">
          <Eye className="h-3 w-3 mr-1" /> Details
        </Button>
        <div className="flex-1" />
        <Button size="sm" variant="ghost" onClick={onDeleteAsk} className="h-7 w-7 p-0" data-testid="bot-delete-btn" title="Delete Bot">
          <Trash2 className="h-3.5 w-3.5 text-muted-foreground hover:text-[hsl(var(--down))]" />
        </Button>
      </div>
    </div>
  );
}

function Kv({ label, value }) {
  return (
    <div className="min-w-0">
      <div className="uppercase tracking-wider text-[10px] text-muted-foreground">{label}</div>
      <div className="text-xs text-foreground font-mono tabular-nums truncate">{value}</div>
    </div>
  );
}
