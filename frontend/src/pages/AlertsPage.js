import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import {
  AlertTriangle,
  ArrowUpDown,
  ArrowUpRight,
  Bell,
  Check,
  CheckCircle2,
  Download,
  Edit3,
  Monitor,
  Pause,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Sparkles,
  Trash2,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";

import { api, getErrorMessage } from "@/lib/api";
import {
  formatCompact,
  formatPercent,
  formatQuotePrice,
  isNationalSymbol,
  shortDate,
  symbolToPair,
} from "@/lib/format";
import {
  ALERT_CONDITIONS,
  DESKTOP_KEY,
  NOTIF_CAT_STYLE,
  NOTIF_FILTERS,
  SOUND_KEY,
  buildNotifWsUrl,
  conditionMeta,
  playNotifTone,
} from "@/lib/notificationsShared";
import { CoinSelector } from "@/components/CoinSelector";
import { EmptyState, ErrorState } from "@/components/States";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";

function safeCsvCell(v) {
  const s = v == null ? "" : String(v);
  if (s && ["=", "+", "-", "@", "\t", "\r"].includes(s[0])) {
    return Number.isNaN(Number(s)) ? `'${s}` : s;
  }
  return `"${s.replace(/"/g, '""')}"`;
}

export default function AlertsPage() {
  const nav = useNavigate();
  const [viewTab, setViewTab] = useState("combined"); // combined | alerts | notifications

  // ── Price Alerts state ───────────────────────────────────────────────────
  const [alerts, setAlerts] = useState(null);
  const [alertSummary, setAlertSummary] = useState({ total: 0, active: 0, paused: 0, triggered: 0 });
  const [alertsError, setAlertsError] = useState(null);
  const [checking, setChecking] = useState(false);
  const [alertSearch, setAlertSearch] = useState("");
  const [alertStatusFilter, setAlertStatusFilter] = useState("ALL"); // ALL | ACTIVE | PAUSED | TRIGGERED

  // Create / Edit Alert Dialog
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editingAlert, setEditingAlert] = useState(null);
  const [symbol, setSymbol] = useState("BTCUSDT");
  const [condition, setCondition] = useState("above");
  const [threshold, setThreshold] = useState("");
  const [livePreviewPrice, setLivePreviewPrice] = useState(null);
  const [savingAlert, setSavingAlert] = useState(false);

  // ── Notification Center state ────────────────────────────────────────────
  const [notifs, setNotifs] = useState([]);
  const [notifsLoading, setNotifsLoading] = useState(true);
  const [notifsError, setNotifsError] = useState(null);
  const [unread, setUnread] = useState(0);
  const [categoryCounts, setCategoryCounts] = useState({ ALL: 0 });
  const [wsState, setWsState] = useState("reconnecting");
  const [notifFilterCat, setNotifFilterCat] = useState("ALL");
  const [notifSearch, setNotifSearch] = useState("");
  const [notifSort, setNotifSort] = useState("newest");
  const [onlyUnread, setOnlyUnread] = useState(false);
  const [markingAll, setMarkingAll] = useState(false);
  const [confirmClearMode, setConfirmClearMode] = useState(null); // null | "all" | "read"
  const [exportingNotifs, setExportingNotifs] = useState(false);

  const [soundOn, setSoundOn] = useState(() => {
    try { return localStorage.getItem(SOUND_KEY) === "true"; } catch { return false; }
  });
  const [desktopOn, setDesktopOn] = useState(() => {
    try { return localStorage.getItem(DESKTOP_KEY) === "true"; } catch { return false; }
  });
  const soundRef = useRef(soundOn);
  const desktopRef = useRef(desktopOn);
  const seenIdsRef = useRef(new Set());
  soundRef.current = soundOn;
  desktopRef.current = desktopOn;

  // ── Loaders ──────────────────────────────────────────────────────────────
  const loadAlerts = useCallback(async () => {
    setAlertsError(null);
    try {
      const { data } = await api.get("/watch/alerts", { params: { include_live: true } });
      setAlerts(data?.alerts || []);
      setAlertSummary(data?.summary || { total: 0, active: 0, paused: 0, triggered: 0 });
    } catch (e) {
      setAlertsError(getErrorMessage(e, "Failed to load price alerts"));
    }
  }, []);

  const loadNotifications = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setNotifsLoading(true);
    setNotifsError(null);
    try {
      const { data } = await api.get("/notifications", {
        params: { limit: 250, sort: notifSort },
      });
      const list = data?.notifications || [];
      for (const n of list) seenIdsRef.current.add(n.id);
      setNotifs(list);
      setUnread(Number(data?.unread_count || 0));
      setCategoryCounts(data?.category_counts || { ALL: list.length });
    } catch (e) {
      setNotifsError(getErrorMessage(e, "Failed to load notifications"));
    } finally {
      if (!silent) setNotifsLoading(false);
    }
  }, [notifSort]);

  useEffect(() => { loadAlerts(); }, [loadAlerts]);
  useEffect(() => { loadNotifications(); }, [loadNotifications]);

  // Persistent real-time WebSocket synced with backend notifications
  useEffect(() => {
    let ws = null;
    let closed = false;
    let retryTimer = null;
    let pingTimer = null;
    let attempt = 0;

    const connect = () => {
      if (closed) return;
      const token = localStorage.getItem("sf_token");
      if (!token) {
        setWsState("disconnected");
        return;
      }
      const url = buildNotifWsUrl(token);
      if (!url) return;
      try {
        ws = new WebSocket(url);
      } catch {
        setWsState("disconnected");
        return;
      }
      ws.onopen = () => {
        if (closed) return;
        attempt = 0;
        setWsState("connected");
        pingTimer = setInterval(() => {
          try { if (ws?.readyState === WebSocket.OPEN) ws.send("ping"); } catch {}
        }, 25000);
      };
      ws.onmessage = (evt) => {
        if (closed) return;
        try {
          const msg = JSON.parse(evt.data);
          if (msg.type === "connected") {
            setWsState("connected");
            if (typeof msg.unread_count === "number") setUnread(msg.unread_count);
          } else if (msg.type === "unread_update") {
            if (typeof msg.unread_count === "number") setUnread(msg.unread_count);
            if (msg.read_id) {
              setNotifs((prev) => prev.map((x) => (x.id === msg.read_id ? { ...x, read: true, is_read: true } : x)));
            } else if (msg.unread_count === 0) {
              setNotifs((prev) => prev.map((x) => ({ ...x, read: true, is_read: true })));
            }
          } else if (msg.type === "cleared") {
            setNotifs([]);
            setUnread(0);
            setCategoryCounts({ ALL: 0 });
          } else if (msg.type === "notification" && msg.notification) {
            const n = msg.notification;
            if (seenIdsRef.current.has(n.id)) return;
            seenIdsRef.current.add(n.id);
            setNotifs((prev) => [n, ...prev].slice(0, 250));
            const cat = String(n.category || "SYSTEM").toUpperCase();
            setCategoryCounts((prev) => ({
              ...prev,
              ALL: (prev.ALL || 0) + 1,
              [cat]: (prev[cat] || 0) + 1,
            }));
            if (typeof msg.unread_count === "number") setUnread(msg.unread_count);
            else setUnread((u) => u + 1);
            if (soundRef.current) playNotifTone(cat);
            if (
              desktopRef.current &&
              typeof Notification !== "undefined" &&
              Notification.permission === "granted" &&
              document.visibilityState === "hidden"
            ) {
              try { new Notification(n.title, { body: n.message || n.body }); } catch {}
            }
            if (String(n.event_type || "").toUpperCase() === "PRICE_ALERT") {
              loadAlerts();
            }
          }
        } catch {}
      };
      ws.onerror = () => { if (!closed) setWsState("reconnecting"); };
      ws.onclose = () => {
        if (pingTimer) clearInterval(pingTimer);
        if (closed) return;
        setWsState("reconnecting");
        attempt += 1;
        retryTimer = setTimeout(connect, Math.min(12000, 1500 * Math.pow(1.6, attempt - 1)));
      };
    };

    connect();
    return () => {
      closed = true;
      if (pingTimer) clearInterval(pingTimer);
      if (retryTimer) clearTimeout(retryTimer);
      try { ws?.close(); } catch {}
    };
  }, [loadAlerts]);

  // Live price preview inside Create/Edit Alert dialog
  useEffect(() => {
    if (!dialogOpen || !symbol) return;
    let active = true;
    api.get("/market/live", { params: { symbols: symbol } })
      .then(({ data }) => {
        if (!active) return;
        const rows = data?.tickers || [];
        const match = Array.isArray(rows) ? rows.find((t) => String(t.symbol || "").toUpperCase() === symbol) : null;
        const px = Number(match?.price || match?.lastPrice || 0);
        setLivePreviewPrice(px > 0 ? px : null);
      })
      .catch(() => { if (active) setLivePreviewPrice(null); });
    return () => { active = false; };
  }, [dialogOpen, symbol]);

  // ── Sound / Desktop / Test Controls ──────────────────────────────────────
  const toggleSound = () => {
    const next = !soundOn;
    setSoundOn(next);
    try { localStorage.setItem(SOUND_KEY, String(next)); } catch {}
    if (next) playNotifTone("EXECUTED");
  };

  const toggleDesktop = async () => {
    if (typeof Notification === "undefined") {
      toast.info("Browser desktop notifications are not supported on this device.");
      return;
    }
    if (!desktopOn && Notification.permission !== "granted") {
      const perm = await Notification.requestPermission();
      if (perm !== "granted") {
        toast.info("Desktop notification permission declined.");
        return;
      }
    }
    const next = !desktopOn;
    setDesktopOn(next);
    try { localStorage.setItem(DESKTOP_KEY, String(next)); } catch {}
  };

  const triggerTestFeedback = () => {
    playNotifTone("PROFIT");
    toast.success("Test alert chime played", {
      description: "Browser audio & toast alerts are working.",
    });
    if (typeof Notification !== "undefined" && Notification.permission === "granted" && desktopOn) {
      try {
        new Notification("SignalForge Test Alert", { body: "Desktop notifications are active." });
      } catch {}
    }
  };

  // ── Price Alert Actions ──────────────────────────────────────────────────
  const openCreateDialog = () => {
    setEditingAlert(null);
    setSymbol("BTCUSDT");
    setCondition("above");
    setThreshold("");
    setDialogOpen(true);
  };

  const openEditDialog = (a) => {
    setEditingAlert(a);
    setSymbol(a.symbol);
    setCondition(a.condition || "above");
    setThreshold(String(a.threshold ?? ""));
    setDialogOpen(true);
  };

  const applyPresetPct = (pct) => {
    if (!livePreviewPrice || !Number.isFinite(livePreviewPrice)) {
      toast.info("Live price unavailable for preset calculation.");
      return;
    }
    const target = livePreviewPrice * (1 + pct / 100);
    setCondition(pct >= 0 ? "above" : "below");
    const decimals = target >= 100 ? 2 : target >= 1 ? 4 : 6;
    setThreshold(target.toFixed(decimals));
  };

  const saveAlert = async () => {
    const th = parseFloat(threshold);
    if (!Number.isFinite(th) || th <= 0) {
      toast.error("Enter a valid positive threshold.");
      return;
    }
    setSavingAlert(true);
    try {
      if (editingAlert) {
        await api.patch(`/watch/alerts/${editingAlert.id}`, {
          condition,
          threshold: th,
          reset_triggered: Boolean(editingAlert.triggered),
        });
        toast.success(`Updated alert for ${symbolToPair(editingAlert.symbol)}`);
      } else {
        await api.post("/watch/alerts", { symbol, condition, threshold: th, enabled: true });
        toast.success(`Alert created for ${symbolToPair(symbol)}`);
      }
      setDialogOpen(false);
      setThreshold("");
      loadAlerts();
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to save alert"));
    } finally {
      setSavingAlert(false);
    }
  };

  const toggleAlertEnabled = async (a) => {
    try {
      await api.patch(`/watch/alerts/${a.id}`, { enabled: !a.enabled });
      toast.success(a.enabled ? "Alert paused" : "Alert resumed");
      loadAlerts();
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to update alert"));
    }
  };

  const resetAlert = async (a) => {
    try {
      await api.patch(`/watch/alerts/${a.id}`, { reset_triggered: true, enabled: true });
      toast.success(`Re-armed alert for ${symbolToPair(a.symbol)}`);
      loadAlerts();
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to reset alert"));
    }
  };

  const deleteAlert = async (id) => {
    try {
      await api.delete(`/watch/alerts/${id}`);
      toast.success("Alert deleted");
      loadAlerts();
    } catch (e) {
      toast.error(getErrorMessage(e, "Delete failed"));
    }
  };

  const checkNow = async () => {
    setChecking(true);
    try {
      const { data } = await api.post("/watch/alerts/check");
      if (data.triggered?.length) {
        toast.success(`${data.triggered.length} alert(s) triggered`);
      } else {
        toast.info(`Checked ${data.checked} alert(s). None triggered yet.`);
      }
      loadAlerts();
      loadNotifications({ silent: true });
    } catch (e) {
      toast.error(getErrorMessage(e, "Check failed"));
    } finally {
      setChecking(false);
    }
  };

  const exportAlertsCsv = () => {
    const rows = alerts || [];
    const header = ["Symbol", "Condition", "Threshold", "Current Price", "Distance %", "Status", "Created", "Triggered At", "Triggered Price"];
    const lines = [header.join(",")];
    for (const a of rows) {
      const st = a.triggered ? "TRIGGERED" : a.enabled ? "ACTIVE" : "PAUSED";
      lines.push([
        safeCsvCell(a.symbol),
        safeCsvCell(a.condition),
        safeCsvCell(a.threshold),
        safeCsvCell(a.current_price ?? ""),
        safeCsvCell(a.distance_pct ?? ""),
        safeCsvCell(st),
        safeCsvCell(a.created_at),
        safeCsvCell(a.triggered_at ?? ""),
        safeCsvCell(a.triggered_price ?? ""),
      ].join(","));
    }
    const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const el = document.createElement("a");
    el.href = url;
    el.download = "signalforge-price-alerts.csv";
    document.body.appendChild(el);
    el.click();
    el.remove();
    URL.revokeObjectURL(url);
    toast.success("Exported price alerts CSV");
  };

  // ── Notification Center Actions ──────────────────────────────────────────
  const markAllRead = async () => {
    if (markingAll) return;
    setMarkingAll(true);
    try {
      const params = notifFilterCat !== "ALL" ? { category: notifFilterCat } : undefined;
      await api.post("/notifications/mark-read", null, { params });
      if (notifFilterCat === "ALL") {
        setNotifs((prev) => prev.map((x) => ({ ...x, read: true, is_read: true })));
        setUnread(0);
      } else {
        setNotifs((prev) =>
          prev.map((x) =>
            String(x.category || "SYSTEM").toUpperCase() === notifFilterCat
              ? { ...x, read: true, is_read: true }
              : x
          )
        );
        loadNotifications({ silent: true });
      }
      toast.success(notifFilterCat === "ALL" ? "All notifications marked as read" : `Marked ${notifFilterCat} read`);
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to mark read"));
    } finally {
      setMarkingAll(false);
    }
  };

  const markOneRead = async (n) => {
    if (n.read || n.is_read) return;
    setNotifs((prev) => prev.map((x) => (x.id === n.id ? { ...x, read: true, is_read: true } : x)));
    setUnread((u) => Math.max(0, u - 1));
    try {
      await api.post(`/notifications/${n.id}/read`);
    } catch {
      loadNotifications({ silent: true });
    }
  };

  const deleteNotification = async (e, id) => {
    e.stopPropagation();
    const removed = notifs.find((x) => x.id === id);
    setNotifs((prev) => prev.filter((x) => x.id !== id));
    if (removed && !(removed.read || removed.is_read)) setUnread((u) => Math.max(0, u - 1));
    try {
      await api.delete(`/notifications/${id}`);
      loadNotifications({ silent: true });
    } catch {}
  };

  const clearNotifications = async (modeType) => {
    try {
      const params = {
        only_read: modeType === "read" ? true : undefined,
        category: notifFilterCat !== "ALL" ? notifFilterCat : undefined,
      };
      const { data } = await api.delete("/notifications/clear", { params });
      toast.success(`Cleared ${data?.deleted ?? 0} notification(s). Trading records preserved.`);
      setConfirmClearMode(null);
      loadNotifications({ silent: true });
    } catch (e) {
      toast.error(getErrorMessage(e, "Failed to clear notifications"));
    }
  };

  const exportNotificationsCsv = async () => {
    setExportingNotifs(true);
    try {
      const resp = await api.get("/notifications/export", {
        params: {
          category: notifFilterCat !== "ALL" ? notifFilterCat : undefined,
          only_unread: onlyUnread || undefined,
          search: notifSearch.trim() || undefined,
        },
        responseType: "blob",
      });
      const blob = new Blob([resp.data], { type: "text/csv;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const el = document.createElement("a");
      el.href = url;
      el.download = "signalforge-notifications.csv";
      document.body.appendChild(el);
      el.click();
      el.remove();
      URL.revokeObjectURL(url);
      toast.success("Exported notifications CSV");
    } catch (e) {
      toast.error(getErrorMessage(e, "Export failed"));
    } finally {
      setExportingNotifs(false);
    }
  };

  // ── Filtered Views ───────────────────────────────────────────────────────
  const visibleAlerts = useMemo(() => {
    if (!alerts) return null;
    const q = alertSearch.trim().toUpperCase();
    return alerts.filter((a) => {
      if (q && !String(a.symbol || "").toUpperCase().includes(q)) return false;
      if (alertStatusFilter === "ACTIVE" && (a.triggered || !a.enabled)) return false;
      if (alertStatusFilter === "PAUSED" && (a.triggered || a.enabled)) return false;
      if (alertStatusFilter === "TRIGGERED" && !a.triggered) return false;
      return true;
    });
  }, [alerts, alertSearch, alertStatusFilter]);

  const visibleNotifs = useMemo(() => {
    const sq = notifSearch.trim().toLowerCase();
    let list = notifs.filter((n) => {
      const isRead = Boolean(n.is_read ?? n.read);
      if (onlyUnread && isRead) return false;
      if (notifFilterCat !== "ALL" && String(n.category || "SYSTEM").toUpperCase() !== notifFilterCat) return false;
      if (
        sq &&
        !String(n.symbol || "").toLowerCase().includes(sq) &&
        !String(n.title || "").toLowerCase().includes(sq) &&
        !String(n.message || n.body || "").toLowerCase().includes(sq) &&
        !String(n.event_type || "").toLowerCase().includes(sq)
      ) {
        return false;
      }
      return true;
    });
    if (notifSort === "oldest") list = [...list].reverse();
    return list;
  }, [notifs, onlyUnread, notifFilterCat, notifSearch, notifSort]);

  const wsDot =
    wsState === "connected"
      ? "bg-emerald-400"
      : wsState === "reconnecting"
      ? "bg-amber-400"
      : "bg-rose-400";

  const alertsPanel = (
    <section className="rounded-xl border border-border bg-card overflow-hidden flex flex-col" data-testid="price-alerts-panel">
      <div className="px-4 py-3.5 border-b border-border space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-display font-semibold text-base flex items-center gap-2">
              <Bell className="h-4 w-4 text-primary" />
              Price Alerts
              <Badge variant="outline" className="text-[10px] font-mono">{alertSummary.total}</Badge>
            </h2>
            <p className="text-xs text-muted-foreground mt-0.5">
              5 condition types with live price tracking &amp; distance to target.
            </p>
          </div>
          <div className="flex items-center gap-1.5">
            <Button variant="outline" size="sm" className="h-7 text-xs px-2.5" onClick={exportAlertsCsv} disabled={!(alerts?.length)}>
              <Download className="h-3 w-3 mr-1" /> CSV
            </Button>
            <Button variant="outline" size="sm" className="h-7 text-xs px-2.5" onClick={checkNow} disabled={checking} data-testid="check-alerts-btn">
              <RefreshCw className={`h-3 w-3 mr-1 ${checking ? "animate-spin" : ""}`} /> Check now
            </Button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative flex-1 min-w-[160px]">
            <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 top-1/2 -translate-y-1/2" />
            <Input
              value={alertSearch}
              onChange={(e) => setAlertSearch(e.target.value)}
              placeholder="Filter symbol…"
              className="h-7 pl-8 text-xs"
              data-testid="alerts-search-input"
            />
          </div>
          <div className="flex flex-wrap gap-1">
            {["ALL", "ACTIVE", "PAUSED", "TRIGGERED"].map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => setAlertStatusFilter(st)}
                className={`px-2 py-0.5 rounded text-[10px] font-mono border transition-colors ${
                  alertStatusFilter === st
                    ? "bg-primary/15 text-primary border-primary/40 font-semibold"
                    : "border-border text-muted-foreground hover:text-foreground"
                }`}
              >
                {st}
              </button>
            ))}
          </div>
        </div>
      </div>

      {alertsError ? <div className="p-4"><ErrorState message={alertsError} onRetry={loadAlerts} /></div> : null}

      {visibleAlerts === null ? (
        <div className="p-6 text-sm text-muted-foreground">Loading price alerts…</div>
      ) : visibleAlerts.length === 0 ? (
        <div className="p-6">
          <EmptyState
            title={alerts?.length ? "No matching alerts" : "No alerts yet"}
            description={
              alerts?.length
                ? "Try clearing your search or status filter."
                : "Add a price alert to be notified when a coin crosses your threshold."
            }
          />
        </div>
      ) : (
        <div className="divide-y divide-border/60 max-h-[640px] overflow-y-auto" data-testid="alerts-table">
          {visibleAlerts.map((a) => {
            const cmeta = conditionMeta(a.condition);
            const dist = a.distance_pct;
            const thrLabel =
              cmeta.unit === "pct"
                ? `${Number(a.threshold).toFixed(2)}%`
                : cmeta.unit === "vol"
                ? formatCompact(a.threshold)
                : formatQuotePrice(a.threshold, a.symbol);
            return (
              <div key={a.id} className="px-4 py-3 space-y-2 hover:bg-muted/20 transition-colors" data-testid={`alert-row-${a.symbol}`}>
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <Link to={`/coin/${a.symbol}`} className="font-semibold text-sm hover:text-primary inline-flex items-center gap-1">
                        {symbolToPair(a.symbol)}
                        <ArrowUpRight className="h-3 w-3 opacity-60" />
                      </Link>
                      <Badge variant="outline" className="text-[9px] px-1 py-0 uppercase">
                        {isNationalSymbol(a.symbol) ? "IN INR" : "Global"}
                      </Badge>
                      <Badge variant="outline" className="text-[9px] font-mono px-1.5 py-0 border-cyan-500/40 text-cyan-300">
                        {cmeta.short} {thrLabel}
                      </Badge>
                    </div>
                    <div className="text-[11px] font-mono text-muted-foreground mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-0.5">
                      <span>
                        Live:{" "}
                        <strong className="text-foreground">
                          {a.current_price != null ? formatQuotePrice(a.current_price, a.symbol) : "—"}
                        </strong>
                        {a.change_pct != null && (
                          <span className={`ml-1 ${a.change_pct >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                            ({formatPercent(a.change_pct)})
                          </span>
                        )}
                      </span>
                      {dist != null && !a.triggered && (
                        <span className="text-cyan-300">
                          {dist >= 0 ? `+${dist.toFixed(2)}%` : `${dist.toFixed(2)}%`} to target
                        </span>
                      )}
                      {a.price_stale && <span className="text-amber-400">STALE</span>}
                    </div>
                    <div className="text-[10px] text-muted-foreground mt-0.5">
                      Created {shortDate(a.created_at)}
                      {a.triggered && a.triggered_at
                        ? ` · Triggered ${shortDate(a.triggered_at)}${a.triggered_price != null ? ` @ ${formatQuotePrice(a.triggered_price, a.symbol)}` : ""}`
                        : ""}
                    </div>
                  </div>

                  {a.triggered ? (
                    <Badge variant="outline" className="text-amber-300 border-amber-400/50 text-[10px]">
                      <CheckCircle2 className="h-3 w-3 mr-1" /> Triggered
                    </Badge>
                  ) : a.enabled ? (
                    <Badge variant="outline" className="text-emerald-400 border-emerald-500/40 text-[10px]">Active</Badge>
                  ) : (
                    <Badge variant="outline" className="text-muted-foreground border-border text-[10px]">Paused</Badge>
                  )}
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
                  <div className="flex items-center gap-1">
                    <Button
                      variant="outline"
                      size="sm"
                      className="h-6 text-[10px] px-2 border-emerald-500/40 text-emerald-400"
                      onClick={() => nav(`/spot-trading?symbol=${encodeURIComponent(a.symbol)}&side=BUY`)}
                    >
                      Buy
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      className="h-6 text-[10px] px-2 border-rose-500/40 text-rose-400"
                      onClick={() => nav(`/spot-trading?symbol=${encodeURIComponent(a.symbol)}&side=SELL`)}
                    >
                      Sell
                    </Button>
                  </div>
                  <div className="flex items-center gap-1">
                    {a.triggered ? (
                      <Button variant="ghost" size="sm" className="h-6 text-[10px] px-2 text-cyan-400" onClick={() => resetAlert(a)}>
                        <RotateCcw className="h-3 w-3 mr-1" /> Reset
                      </Button>
                    ) : (
                      <Button variant="ghost" size="sm" className="h-6 text-[10px] px-2" onClick={() => toggleAlertEnabled(a)}>
                        {a.enabled ? <><Pause className="h-3 w-3 mr-1" /> Pause</> : <><Play className="h-3 w-3 mr-1" /> Resume</>}
                      </Button>
                    )}
                    <Button variant="ghost" size="icon" className="h-6 w-6" title="Edit alert" onClick={() => openEditDialog(a)} data-testid="alert-edit-btn">
                      <Edit3 className="h-3.5 w-3.5 text-muted-foreground hover:text-foreground" />
                    </Button>
                    <Button variant="ghost" size="icon" className="h-6 w-6" title="Delete alert" onClick={() => deleteAlert(a.id)} aria-label="Delete alert">
                      <Trash2 className="h-3.5 w-3.5 text-muted-foreground hover:text-rose-400" />
                    </Button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );

  const notificationsPanel = (
    <section className="rounded-xl border border-border bg-card overflow-hidden flex flex-col" data-testid="notifications-hub-panel">
      <div className="px-4 py-3.5 border-b border-border space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <h2 className="font-display font-semibold text-base">Notification Center</h2>
            <Badge variant="outline" className="text-[10px] font-mono uppercase px-1.5 py-0 flex items-center gap-1" data-testid="alerts-ws-status">
              <span className={`h-1.5 w-1.5 rounded-full ${wsDot}`} />
              {wsState === "connected" ? "Live WS" : wsState === "reconnecting" ? "Syncing" : "Offline"}
            </Badge>
          </div>
          <div className="flex items-center gap-1.5">
            <Button
              variant="outline"
              size="sm"
              className="h-7 text-xs px-2.5"
              onClick={exportNotificationsCsv}
              disabled={exportingNotifs}
              data-testid="notif-export-csv"
            >
              <Download className="h-3 w-3 mr-1" /> {exportingNotifs ? "…" : "CSV"}
            </Button>
            <Button
              variant="outline"
              size="sm"
              className="h-7 text-xs px-2.5"
              onClick={() => loadNotifications()}
            >
              <RefreshCw className="h-3 w-3" />
            </Button>
          </div>
        </div>

        {/* Search + Sort + Unread Toggle */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative flex-1 min-w-[160px]">
            <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 top-1/2 -translate-y-1/2" />
            <Input
              value={notifSearch}
              onChange={(e) => setNotifSearch(e.target.value)}
              placeholder="Search symbol, event, message…"
              className="h-7 pl-8 text-xs"
              data-testid="alerts-notif-search"
            />
          </div>
          <Button
            variant={onlyUnread ? "default" : "outline"}
            size="sm"
            className="h-7 px-2.5 text-[10px] font-mono"
            onClick={() => setOnlyUnread((v) => !v)}
            data-testid="alerts-unread-only-btn"
          >
            Unread only
          </Button>
          <Button
            variant="outline"
            size="sm"
            className="h-7 px-2.5 text-[10px] font-mono"
            onClick={() => setNotifSort((s) => (s === "newest" ? "oldest" : "newest"))}
          >
            <ArrowUpDown className="h-3 w-3 mr-1" />
            {notifSort === "newest" ? "Newest" : "Oldest"}
          </Button>
        </div>

        {/* Category filter pills with counts */}
        <div className="flex flex-wrap gap-1">
          {NOTIF_FILTERS.map((cat) => {
            const cnt = categoryCounts[cat] ?? 0;
            return (
              <button
                key={cat}
                type="button"
                onClick={() => setNotifFilterCat(cat)}
                data-testid={`alerts-notif-filter-${cat}`}
                className={`px-2 py-0.5 rounded text-[10px] font-mono whitespace-nowrap border transition-colors flex items-center gap-1 ${
                  notifFilterCat === cat
                    ? "bg-primary/15 border-primary/40 text-primary font-semibold"
                    : "border-border/70 bg-background/40 text-muted-foreground hover:text-foreground"
                }`}
              >
                <span>{cat}</span>
                {cnt > 0 && <span className="opacity-70">{cnt}</span>}
              </button>
            );
          })}
        </div>

        {/* Bulk Actions Row */}
        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] pt-0.5">
          <span className="text-muted-foreground font-mono">
            {unread} unread · {visibleNotifs.length} shown
          </span>
          <div className="flex flex-wrap items-center gap-3">
            {unread > 0 && (
              <button
                type="button"
                onClick={markAllRead}
                disabled={markingAll}
                className="text-primary hover:underline inline-flex items-center gap-1 whitespace-nowrap disabled:opacity-50"
                data-testid="alerts-mark-all-read"
              >
                <Check className="h-3 w-3" />
                {markingAll ? "Marking…" : notifFilterCat === "ALL" ? "Mark all read" : `Mark ${notifFilterCat} read`}
              </button>
            )}
            {notifs.length > 0 && !confirmClearMode && (
              <>
                <button
                  type="button"
                  onClick={() => setConfirmClearMode("read")}
                  className="text-muted-foreground hover:text-foreground inline-flex items-center gap-1 whitespace-nowrap"
                >
                  Clear read
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmClearMode("all")}
                  className="text-muted-foreground hover:text-rose-400 inline-flex items-center gap-1 whitespace-nowrap"
                >
                  <Trash2 className="h-3 w-3" /> Clear all
                </button>
              </>
            )}
          </div>
        </div>

        {confirmClearMode && (
          <div className="rounded-md border border-rose-500/35 bg-rose-500/10 px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-[11px]">
            <span>
              Clear {confirmClearMode === "read" ? "read" : "all"}{notifFilterCat !== "ALL" ? ` ${notifFilterCat}` : ""} notifications? (Trading records stay safe.)
            </span>
            <div className="flex gap-1.5">
              <Button size="sm" variant="outline" className="h-6 px-2 text-[10px]" onClick={() => setConfirmClearMode(null)}>Cancel</Button>
              <Button size="sm" variant="destructive" className="h-6 px-2 text-[10px]" onClick={() => clearNotifications(confirmClearMode)}>Confirm</Button>
            </div>
          </div>
        )}
      </div>

      {notifsError ? (
        <div className="p-4"><ErrorState message={notifsError} onRetry={loadNotifications} /></div>
      ) : notifsLoading ? (
        <div className="p-6 text-sm text-muted-foreground">Loading notification feed…</div>
      ) : !visibleNotifs.length ? (
        <div className="p-10 text-center text-xs text-muted-foreground space-y-1.5">
          <Bell className="h-6 w-6 mx-auto opacity-35" />
          <div>No notifications match the current filter.</div>
        </div>
      ) : (
        <div className="divide-y divide-border/60 max-h-[640px] overflow-y-auto" data-testid="alerts-notifications-list">
          {visibleNotifs.map((n) => {
            const cat = String(n.category || "SYSTEM").toUpperCase();
            const isRisk = String(n.status || "").toUpperCase().includes("RISK");
            const style = isRisk
              ? { icon: AlertTriangle, cls: "text-orange-400 border-orange-400/40 bg-orange-400/10", accent: "border-l-orange-400" }
              : NOTIF_CAT_STYLE[cat] || NOTIF_CAT_STYLE.SYSTEM;
            const Icon = style.icon;
            const isRead = Boolean(n.is_read ?? n.read);
            const msg = n.message || n.body || "";

            return (
              <div
                key={n.id}
                onClick={() => markOneRead(n)}
                className={`group px-4 py-3 border-l-2 ${style.accent} cursor-pointer transition-colors hover:bg-muted/25 ${
                  isRead ? "opacity-70" : "bg-primary/[0.03]"
                }`}
              >
                <div className="flex items-start gap-2.5">
                  <div className={`h-7 w-7 rounded-lg border flex items-center justify-center shrink-0 mt-0.5 ${style.cls}`}>
                    <Icon className="h-3.5 w-3.5" />
                  </div>
                  <div className="flex-1 min-w-0 space-y-1">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      {!isRead && <span className="h-1.5 w-1.5 rounded-full bg-primary shrink-0" />}
                      <Badge variant="outline" className={`text-[9px] font-mono px-1.5 py-0 ${style.cls}`}>
                        {isRisk ? "RISK ALERT" : cat}
                      </Badge>
                      {n.symbol && (
                        <Link
                          to={`/coin/${n.symbol}`}
                          onClick={(e) => e.stopPropagation()}
                          className="hover:opacity-80"
                        >
                          <Badge variant="secondary" className="text-[9px] font-mono px-1.5 py-0">
                            {symbolToPair(n.symbol)}
                          </Badge>
                        </Link>
                      )}
                      {n.status && (
                        <span className="text-[9px] font-mono uppercase text-muted-foreground ml-auto">
                          {n.status}
                        </span>
                      )}
                    </div>
                    <div className="text-xs font-semibold text-foreground leading-snug">{n.title}</div>
                    {msg && <div className="text-[11px] text-muted-foreground leading-relaxed break-words">{msg}</div>}
                    {(n.confidence != null || n.setup_quality != null || n.risk_assessment || n.order_id) && (
                      <div className="flex flex-wrap gap-1.5 pt-0.5 font-mono text-[10px]">
                        {n.confidence != null && (
                          <span className="rounded bg-background/70 border border-border/70 px-1.5 py-0.5">
                            Conf: <strong>{Number(n.confidence).toFixed(2)}%</strong>
                          </span>
                        )}
                        {n.setup_quality != null && (
                          <span className="rounded bg-background/70 border border-border/70 px-1.5 py-0.5 text-cyan-400">
                            Quality: <strong>{n.setup_quality}/100</strong>
                          </span>
                        )}
                        {n.risk_assessment && (
                          <span className="rounded bg-background/70 border border-border/70 px-1.5 py-0.5 text-muted-foreground">
                            Risk: {n.risk_assessment}
                          </span>
                        )}
                        {n.order_id && (
                          <span className="rounded bg-background/70 border border-border/70 px-1.5 py-0.5 text-muted-foreground">
                            #{String(n.order_id).slice(0, 10)}
                          </span>
                        )}
                      </div>
                    )}
                    <div className="text-[10px] font-mono text-muted-foreground/75">{shortDate(n.created_at)}</div>
                  </div>
                  <button
                    type="button"
                    onClick={(e) => deleteNotification(e, n.id)}
                    aria-label="Delete notification"
                    className="opacity-0 group-hover:opacity-100 transition-opacity text-muted-foreground hover:text-rose-400 p-0.5 shrink-0"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );

  return (
    <div className="px-4 md:px-6 lg:px-8 py-6 pb-24 space-y-6">
      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <div>
          <h1 className="font-display font-semibold text-2xl md:text-3xl tracking-tight">Alerts &amp; Notifications</h1>
          <p className="text-sm text-muted-foreground mt-1">
            Combined Price Alerts manager and real-time AI / Order Notification Center.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            className={`h-8 text-xs gap-1.5 ${soundOn ? "border-primary/50 text-primary" : ""}`}
            onClick={toggleSound}
            data-testid="alerts-sound-toggle"
          >
            {soundOn ? <Volume2 className="h-3.5 w-3.5" /> : <VolumeX className="h-3.5 w-3.5" />}
            Sound {soundOn ? "On" : "Off"}
          </Button>
          <Button
            variant="outline"
            size="sm"
            className={`h-8 text-xs gap-1.5 ${desktopOn ? "border-primary/50 text-primary" : ""}`}
            onClick={toggleDesktop}
            data-testid="alerts-desktop-toggle"
          >
            <Monitor className="h-3.5 w-3.5" />
            Desktop {desktopOn ? "On" : "Off"}
          </Button>
          <Button variant="outline" size="sm" className="h-8 text-xs gap-1.5" onClick={triggerTestFeedback} data-testid="alerts-test-btn">
            <Sparkles className="h-3.5 w-3.5" /> Test Alert
          </Button>
          <Button onClick={openCreateDialog} size="sm" className="h-8 text-xs" data-testid="alert-add-button">
            <Plus className="h-4 w-4 mr-1.5" /> New alert
          </Button>
        </div>
      </div>

      {/* Summary KPIs */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3" data-testid="alerts-kpi-strip">
        <KpiTile label="Active Price Alerts" value={alertSummary.active} sub={`${alertSummary.paused} paused`} valueClass="text-emerald-400" />
        <KpiTile label="Triggered Alerts" value={alertSummary.triggered} sub={`${alertSummary.total} total rules`} valueClass={alertSummary.triggered > 0 ? "text-amber-300" : ""} />
        <KpiTile label="Unread Notifications" value={unread} sub={wsState === "connected" ? "Live WebSocket" : wsState} valueClass={unread > 0 ? "text-cyan-300" : ""} />
        <KpiTile label="Logged Events" value={categoryCounts.ALL ?? notifs.length} sub="AI, orders, SL/TP & price" />
      </div>

      {/* View Switcher */}
      <div className="flex items-center justify-between flex-wrap gap-2">
        <Tabs value={viewTab} onValueChange={setViewTab}>
          <TabsList className="h-9">
            <TabsTrigger value="combined" className="text-xs px-3.5" data-testid="alerts-tab-combined">Combined View</TabsTrigger>
            <TabsTrigger value="alerts" className="text-xs px-3.5" data-testid="alerts-tab-rules">Price Alerts ({alertSummary.total})</TabsTrigger>
            <TabsTrigger value="notifications" className="text-xs px-3.5" data-testid="alerts-tab-notifs">Notifications ({categoryCounts.ALL ?? notifs.length})</TabsTrigger>
          </TabsList>
        </Tabs>
      </div>

      {/* Combined or Focused Panels */}
      {viewTab === "combined" ? (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
          <div className="xl:col-span-5">{alertsPanel}</div>
          <div className="xl:col-span-7">{notificationsPanel}</div>
        </div>
      ) : viewTab === "alerts" ? (
        alertsPanel
      ) : (
        notificationsPanel
      )}

      {/* Create / Edit Alert Dialog */}
      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{editingAlert ? `Edit alert — ${symbolToPair(editingAlert.symbol)}` : "Create price alert"}</DialogTitle>
            <DialogDescription>
              Monitors live market feeds across Global (USDT) and India (INR) pairs.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-4">
            {!editingAlert && (
              <div>
                <Label>Symbol (Global &amp; India)</Label>
                <CoinSelector
                  value={symbol}
                  onChange={setSymbol}
                  testId="alert-symbol-select"
                  className="mt-1 w-full"
                />
              </div>
            )}

            {livePreviewPrice != null && (
              <div className="rounded-lg border border-border bg-muted/25 px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="font-mono">
                  Live {symbolToPair(symbol)}: <strong>{formatQuotePrice(livePreviewPrice, symbol)}</strong>
                </span>
                <div className="flex items-center gap-1">
                  {[-5, -2, 2, 5].map((pct) => (
                    <button
                      key={pct}
                      type="button"
                      onClick={() => applyPresetPct(pct)}
                      className={`px-1.5 py-0.5 rounded text-[10px] font-mono border ${
                        pct >= 0
                          ? "border-emerald-500/40 text-emerald-400 hover:bg-emerald-500/10"
                          : "border-rose-500/40 text-rose-400 hover:bg-rose-500/10"
                      }`}
                    >
                      {pct > 0 ? `+${pct}%` : `${pct}%`}
                    </button>
                  ))}
                </div>
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <Label>Condition</Label>
                <Select value={condition} onValueChange={setCondition}>
                  <SelectTrigger className="mt-1" data-testid="alert-condition-select"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {ALERT_CONDITIONS.map((c) => (
                      <SelectItem key={c.value} value={c.value}>{c.label}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div>
                <Label>
                  Threshold{" "}
                  {conditionMeta(condition).unit === "pct"
                    ? "(%)"
                    : conditionMeta(condition).unit === "vol"
                    ? "(24h Vol)"
                    : `(${isNationalSymbol(symbol) ? "₹ INR" : "$ USD"})`}
                </Label>
                <Input
                  data-testid="alert-threshold-input"
                  type="number"
                  step="any"
                  value={threshold}
                  onChange={(e) => setThreshold(e.target.value)}
                  className="mt-1 font-mono"
                  placeholder={
                    conditionMeta(condition).unit === "pct"
                      ? "e.g. 5"
                      : conditionMeta(condition).unit === "vol"
                      ? "e.g. 100000000"
                      : isNationalSymbol(symbol)
                      ? "e.g. 6000000"
                      : "e.g. 70000"
                  }
                />
              </div>
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDialogOpen(false)}>Cancel</Button>
            <Button onClick={saveAlert} disabled={savingAlert} data-testid="alert-submit-button">
              {savingAlert ? "Saving…" : editingAlert ? "Save Changes" : "Create alert"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function KpiTile({ label, value, sub, valueClass = "" }) {
  return (
    <div className="rounded-xl border border-border bg-card px-3.5 py-3">
      <div className="text-[10px] uppercase tracking-wider text-muted-foreground font-medium">{label}</div>
      <div className={`font-mono tabular-nums font-semibold text-xl mt-1 ${valueClass}`}>{value}</div>
      {sub && <div className="text-[10px] text-muted-foreground mt-0.5">{sub}</div>}
    </div>
  );
}
