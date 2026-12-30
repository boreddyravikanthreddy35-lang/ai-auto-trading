export const TIMEFRAMES = ["5m", "15m", "30m", "1h", "4h", "1d"];

export const AGENT_ORDER = ["trend", "liquidity", "volume", "sentiment", "risk"];

export const STATUS_META = {
  running: {
    label: "Running",
    dot: "bg-[hsl(var(--up))]",
    badge: "text-[hsl(var(--up))] border-[hsl(var(--up))]/40 bg-[hsl(var(--up))]/10",
  },
  paused: {
    label: "Paused",
    dot: "bg-[hsl(var(--warning))]",
    badge: "text-[hsl(var(--warning))] border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10",
  },
  error: {
    label: "Error",
    dot: "bg-[hsl(var(--down))]",
    badge: "text-[hsl(var(--down))] border-[hsl(var(--down))]/40 bg-[hsl(var(--down))]/10",
  },
  stopped: {
    label: "Stopped",
    dot: "bg-muted-foreground",
    badge: "text-muted-foreground border-border bg-muted/30",
  },
};

export function getBotStatus(bot) {
  if (!bot) return "stopped";
  const raw = String(bot.status || "").toLowerCase();
  if (raw && STATUS_META[raw]) return raw;
  if (bot.emergency_stopped) return "stopped";
  if (bot.last_run_status === "error" && Number(bot.consecutive_failures || 0) > 0) return "error";
  if (bot.active) return "running";
  if (bot.last_execution_at) return "paused";
  return "stopped";
}

export function getBotMode(bot) {
  const raw = String(bot?.trading_mode || "").toLowerCase();
  if (raw === "live" || raw === "testnet" || raw === "paper") return raw;
  return bot?.use_testnet ? "testnet" : "paper";
}

export function modeBadgeClass(mode) {
  if (mode === "live") return "text-[hsl(var(--down))] border-[hsl(var(--down))]/40 bg-[hsl(var(--down))]/10";
  if (mode === "testnet") return "text-[hsl(var(--warning))] border-[hsl(var(--warning))]/40 bg-[hsl(var(--warning))]/10";
  return "text-primary border-primary/40 bg-primary/10";
}

export function fmtTime(iso) {
  if (!iso) return "—";
  try {
    const d = new Date(iso);
    if (isNaN(d.getTime())) return "—";
    return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
  } catch {
    return "—";
  }
}

export function fmtRelativeNext(iso) {
  if (!iso) return "Not scheduled";
  try {
    const diffMs = new Date(iso).getTime() - Date.now();
    if (isNaN(diffMs)) return "—";
    if (diffMs <= 0) return "Due now";
    const mins = Math.round(diffMs / 60000);
    if (mins < 60) return `In ${mins}m`;
    const hrs = Math.floor(mins / 60);
    return `In ${hrs}h ${mins % 60}m`;
  } catch {
    return "—";
  }
}
