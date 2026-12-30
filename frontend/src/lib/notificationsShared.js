import {
  AlertCircle,
  Award,
  CheckCircle2,
  Clock,
  PauseCircle,
  Server,
  SkipForward,
  TrendingDown,
  TrendingUp,
  XCircle,
} from "lucide-react";

export const NOTIF_FILTERS = [
  "ALL",
  "BUY",
  "SELL",
  "HOLD",
  "WAIT",
  "SKIPPED",
  "EXECUTED",
  "FAILED",
  "PROFIT",
  "LOSS",
  "SYSTEM",
];

export const SOUND_KEY = "sf_notif_sound_enabled";
export const DESKTOP_KEY = "sf_notif_desktop_enabled";

export const ALERT_CONDITIONS = [
  { value: "above", label: "Price rises above", short: "ABOVE", unit: "price" },
  { value: "below", label: "Price falls below", short: "BELOW", unit: "price" },
  { value: "pct_change_up", label: "24h gain ≥ (%)", short: "24H +%", unit: "pct" },
  { value: "pct_change_down", label: "24h drop ≥ (%)", short: "24H -%", unit: "pct" },
  { value: "volume_above", label: "24h volume ≥", short: "VOL ≥", unit: "vol" },
];

export const NOTIF_CAT_STYLE = {
  BUY: { icon: TrendingUp, cls: "text-[hsl(var(--up))] border-[hsl(var(--up))]/40 bg-[hsl(var(--up))]/10", accent: "border-l-[hsl(var(--up))]" },
  SELL: { icon: TrendingDown, cls: "text-[hsl(var(--down))] border-[hsl(var(--down))]/40 bg-[hsl(var(--down))]/10", accent: "border-l-[hsl(var(--down))]" },
  HOLD: { icon: PauseCircle, cls: "text-amber-400 border-amber-400/40 bg-amber-400/10", accent: "border-l-amber-400" },
  WAIT: { icon: Clock, cls: "text-sky-400 border-sky-400/40 bg-sky-400/10", accent: "border-l-sky-400" },
  SKIPPED: { icon: SkipForward, cls: "text-slate-300 border-slate-500/40 bg-slate-500/10", accent: "border-l-slate-500" },
  EXECUTED: { icon: CheckCircle2, cls: "text-[hsl(var(--up))] border-[hsl(var(--up))]/40 bg-[hsl(var(--up))]/10", accent: "border-l-[hsl(var(--up))]" },
  FAILED: { icon: XCircle, cls: "text-[hsl(var(--down))] border-[hsl(var(--down))]/40 bg-[hsl(var(--down))]/10", accent: "border-l-[hsl(var(--down))]" },
  PROFIT: { icon: Award, cls: "text-emerald-400 border-emerald-400/40 bg-emerald-400/10", accent: "border-l-emerald-400" },
  LOSS: { icon: AlertCircle, cls: "text-orange-400 border-orange-400/40 bg-orange-400/10", accent: "border-l-orange-400" },
  SYSTEM: { icon: Server, cls: "text-cyan-400 border-cyan-400/40 bg-cyan-400/10", accent: "border-l-cyan-400" },
};

export function buildNotifWsUrl(token) {
  const backend = process.env.REACT_APP_BACKEND_URL || "";
  let base;
  if (backend && /^https?:\/\//i.test(backend)) {
    base = backend.replace(/^http/i, "ws").replace(/\/$/, "");
  } else if (typeof window !== "undefined") {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const host =
      window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1"
        ? `${window.location.hostname}:8000`
        : window.location.host;
    base = `${proto}//${host}`;
  } else {
    return null;
  }
  return `${base}/api/notifications/ws?token=${encodeURIComponent(token)}`;
}

// Subtle Web Audio API tones (zero external asset dependencies)
export function playNotifTone(category) {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.connect(gain);
    gain.connect(ctx.destination);

    const toneMap = {
      BUY: [587.33, 783.99, 0.14],
      SELL: [523.25, 392.0, 0.14],
      EXECUTED: [659.25, 880.0, 0.18],
      PROFIT: [783.99, 1046.5, 0.2],
      LOSS: [349.23, 261.63, 0.18],
      FAILED: [240.0, 180.0, 0.22],
      SYSTEM: [440.0, 493.88, 0.1],
    };
    const [f1, f2, dur] = toneMap[category] || toneMap.SYSTEM;
    osc.type = category === "FAILED" || category === "LOSS" ? "triangle" : "sine";
    osc.frequency.setValueAtTime(f1, ctx.currentTime);
    osc.frequency.linearRampToValueAtTime(f2, ctx.currentTime + dur * 0.6);
    gain.gain.setValueAtTime(0.08, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + dur);
    osc.start(ctx.currentTime);
    osc.stop(ctx.currentTime + dur);
    setTimeout(() => ctx.close().catch(() => {}), 350);
  } catch {
    /* ignore blocked autoplay */
  }
}

export function conditionMeta(condition) {
  return ALERT_CONDITIONS.find((c) => c.value === condition) || ALERT_CONDITIONS[0];
}
