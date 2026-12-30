import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import {
  Bell,
  Check,
  Trash2,
  Volume2,
  VolumeX,
  Search,
  AlertTriangle,
  Monitor,
  X,
  ArrowUpDown,
  ArrowUpRight,
} from "lucide-react";

import { api } from "@/lib/api";
import { shortDate, symbolToPair } from "@/lib/format";
import {
  NOTIF_FILTERS as FILTERS,
  NOTIF_CAT_STYLE as CAT_STYLE,
  SOUND_KEY,
  DESKTOP_KEY,
  buildNotifWsUrl,
  playNotifTone as playTone,
} from "@/lib/notificationsShared";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";

export function NotificationCenter() {
  const [items, setItems] = useState([]);
  const [unread, setUnread] = useState(0);
  const [open, setOpen] = useState(false);
  const [wsState, setWsState] = useState("reconnecting"); // connected | reconnecting | disconnected
  const [filterCat, setFilterCat] = useState("ALL");
  const [search, setSearch] = useState("");
  const [sortOrder, setSortOrder] = useState("newest");
  const [confirmClear, setConfirmClear] = useState(false);
  const [markingAll, setMarkingAll] = useState(false);

  const [soundOn, setSoundOn] = useState(() => {
    try {
      return localStorage.getItem(SOUND_KEY) === "true";
    } catch {
      return false;
    }
  });
  const [desktopOn, setDesktopOn] = useState(() => {
    try {
      return localStorage.getItem(DESKTOP_KEY) === "true";
    } catch {
      return false;
    }
  });

  const soundRef = useRef(soundOn);
  const desktopRef = useRef(desktopOn);
  const seenIdsRef = useRef(new Set());
  soundRef.current = soundOn;
  desktopRef.current = desktopOn;

  const loadHistory = useCallback(async () => {
    try {
      const { data } = await api.get("/notifications", { params: { limit: 150, sort: "newest" } });
      const list = data?.notifications || [];
      for (const n of list) seenIdsRef.current.add(n.id);
      setItems(list);
      setUnread(Number(data?.unread_count || 0));
    } catch {
      /* silent */
    }
  }, []);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  // Persistent authenticated WebSocket with exponential backoff reconnect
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
          try {
            if (ws?.readyState === WebSocket.OPEN) ws.send("ping");
          } catch {}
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
              setItems((prev) => prev.map((x) => (x.id === msg.read_id ? { ...x, read: true, is_read: true } : x)));
            } else if (msg.unread_count === 0) {
              setItems((prev) => prev.map((x) => ({ ...x, read: true, is_read: true })));
            }
          } else if (msg.type === "cleared") {
            setItems([]);
            setUnread(0);
          } else if (msg.type === "notification" && msg.notification) {
            const n = msg.notification;
            if (seenIdsRef.current.has(n.id)) return;
            seenIdsRef.current.add(n.id);
            setItems((prev) => [n, ...prev].slice(0, 200));
            if (typeof msg.unread_count === "number") setUnread(msg.unread_count);
            else setUnread((u) => u + 1);

            toast(n.title, {
              description: n.message || n.body,
            });
            if (soundRef.current) playTone(n.category || "SYSTEM");
            if (
              desktopRef.current &&
              typeof Notification !== "undefined" &&
              Notification.permission === "granted" &&
              document.visibilityState === "hidden"
            ) {
              try {
                new Notification(n.title, { body: n.message || n.body });
              } catch {}
            }
          }
        } catch {
          /* ignore malformed frame */
        }
      };

      ws.onerror = () => {
        if (!closed) setWsState("reconnecting");
      };

      ws.onclose = () => {
        if (pingTimer) clearInterval(pingTimer);
        if (closed) return;
        setWsState("reconnecting");
        attempt += 1;
        const delay = Math.min(12000, 1500 * Math.pow(1.6, attempt - 1));
        retryTimer = setTimeout(connect, delay);
      };
    };

    connect();
    return () => {
      closed = true;
      if (pingTimer) clearInterval(pingTimer);
      if (retryTimer) clearTimeout(retryTimer);
      try {
        ws?.close();
      } catch {}
    };
  }, []);

  const toggleSound = () => {
    const next = !soundOn;
    setSoundOn(next);
    try {
      localStorage.setItem(SOUND_KEY, String(next));
    } catch {}
    if (next) playTone("EXECUTED");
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
    try {
      localStorage.setItem(DESKTOP_KEY, String(next));
    } catch {}
  };

  const markAllRead = async () => {
    if (markingAll) return;
    setMarkingAll(true);
    try {
      await api.post("/notifications/mark-read");
      setItems((prev) => prev.map((x) => ({ ...x, read: true, is_read: true })));
      setUnread(0);
      toast.success("All notifications marked as read");
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Failed to mark notifications as read");
      loadHistory();
    } finally {
      setMarkingAll(false);
    }
  };

  const markOneRead = async (n) => {
    if (n.read || n.is_read) return;
    setItems((prev) => prev.map((x) => (x.id === n.id ? { ...x, read: true, is_read: true } : x)));
    setUnread((u) => Math.max(0, u - 1));
    try {
      await api.post(`/notifications/${n.id}/read`);
    } catch {
      loadHistory();
    }
  };

  const deleteOne = async (e, id) => {
    e.stopPropagation();
    const removed = items.find((x) => x.id === id);
    setItems((prev) => prev.filter((x) => x.id !== id));
    if (removed && !(removed.read || removed.is_read)) setUnread((u) => Math.max(0, u - 1));
    try {
      await api.delete(`/notifications/${id}`);
    } catch {}
  };

  const clearAll = async () => {
    try {
      await api.delete("/notifications/clear");
      setItems([]);
      setUnread(0);
      setConfirmClear(false);
      toast.success("Notification history cleared (trading records preserved)");
    } catch {
      toast.error("Failed to clear notification history");
    }
  };

  const visibleItems = useMemo(() => {
    const sq = search.trim().toLowerCase();
    let list = items.filter((n) => {
      if (filterCat !== "ALL" && String(n.category || "SYSTEM").toUpperCase() !== filterCat) return false;
      if (
        sq &&
        !String(n.symbol || "").toLowerCase().includes(sq) &&
        !String(n.title || "").toLowerCase().includes(sq) &&
        !String(n.message || n.body || "").toLowerCase().includes(sq)
      ) {
        return false;
      }
      return true;
    });
    if (sortOrder === "oldest") {
      list = [...list].reverse();
    }
    return list;
  }, [items, filterCat, search, sortOrder]);

  const localUnread = useMemo(
    () => items.filter((n) => !(n.is_read ?? n.read)).length,
    [items]
  );
  const effectiveUnread = Math.max(unread, localUnread);

  const wsDot =
    wsState === "connected"
      ? "bg-[hsl(var(--up))]"
      : wsState === "reconnecting"
        ? "bg-[hsl(var(--warning))]"
        : "bg-[hsl(var(--down))]";

  return (
    <Popover open={open} onOpenChange={(v) => { setOpen(v); setConfirmClear(false); if (v) loadHistory(); }}>
      <PopoverTrigger asChild>
        <Button variant="ghost" size="icon" className="relative" aria-label="Open Notification Center" data-testid="notifications-bell">
          <Bell className="h-4 w-4" />
          <span className={`absolute bottom-1 right-1 h-1.5 w-1.5 rounded-full ${wsDot}`} title={`WS: ${wsState}`} />
          {effectiveUnread > 0 ? (
            <span
              className="absolute -top-0.5 -right-0.5 h-4 min-w-4 px-1 rounded-full bg-[hsl(var(--warning))] text-[10px] font-bold text-black flex items-center justify-center"
              data-testid="notifications-unread-count"
            >
              {effectiveUnread > 99 ? "99+" : effectiveUnread}
            </span>
          ) : null}
        </Button>
      </PopoverTrigger>

      <PopoverContent
        side="bottom"
        align="end"
        sideOffset={8}
        collisionPadding={12}
        avoidCollisions
        className="w-[min(calc(100vw-24px),440px)] max-h-[min(82vh,640px)] p-0 bg-card border-border shadow-2xl flex flex-col overflow-hidden"
        data-testid="notifications-popover"
      >
        {/* Header */}
        <div className="shrink-0 px-4 py-3 border-b border-border flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <div className="font-display font-semibold text-sm text-foreground">Notification Center</div>
            <Badge variant="outline" className="text-[9px] font-mono uppercase px-1.5 py-0 flex items-center gap-1" data-testid="notif-ws-status">
              <span className={`h-1.5 w-1.5 rounded-full ${wsDot}`} />
              {wsState === "connected" ? "Live WS" : wsState === "reconnecting" ? "Syncing" : "Offline"}
            </Badge>
          </div>
          <div className="flex items-center gap-1 shrink-0">
            <Button
              variant="ghost"
              size="icon"
              className={`h-7 w-7 ${soundOn ? "text-primary" : "text-muted-foreground"}`}
              onClick={toggleSound}
              title={soundOn ? "Disable alert sounds" : "Enable alert sounds"}
              data-testid="notif-sound-toggle"
            >
              {soundOn ? <Volume2 className="h-3.5 w-3.5" /> : <VolumeX className="h-3.5 w-3.5" />}
            </Button>
            <Button
              variant="ghost"
              size="icon"
              className={`h-7 w-7 ${desktopOn ? "text-primary" : "text-muted-foreground"}`}
              onClick={toggleDesktop}
              title={desktopOn ? "Disable desktop notifications" : "Enable desktop notifications"}
              data-testid="notif-desktop-toggle"
            >
              <Monitor className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>

        {/* Search + Sort + Bulk Actions */}
        <div className="shrink-0 px-3 py-2.5 border-b border-border/70 space-y-2 bg-background/30">
          <div className="flex items-center gap-2">
            <div className="relative flex-1">
              <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 top-1/2 -translate-y-1/2" />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search symbol (e.g. BTCUSDT)…"
                className="h-7 pl-8 text-xs bg-card"
                data-testid="notif-search-input"
              />
            </div>
            <Button
              variant="outline"
              size="sm"
              className="h-7 px-2 text-[10px] font-mono shrink-0"
              onClick={() => setSortOrder((s) => (s === "newest" ? "oldest" : "newest"))}
              data-testid="notif-sort-btn"
            >
              <ArrowUpDown className="h-3 w-3 mr-1" />
              {sortOrder === "newest" ? "Newest" : "Oldest"}
            </Button>
          </div>

          {/* Category filter pills */}
          <div className="flex flex-wrap gap-1">
            {FILTERS.map((cat) => (
              <button
                key={cat}
                type="button"
                onClick={() => setFilterCat(cat)}
                data-testid={`notif-filter-${cat}`}
                className={`px-2 py-0.5 rounded text-[10px] font-mono whitespace-nowrap border transition-colors ${
                  filterCat === cat
                    ? "bg-primary/15 border-primary/40 text-primary font-semibold"
                    : "border-border/70 bg-card text-muted-foreground hover:text-foreground"
                }`}
              >
                {cat}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center justify-between text-[11px] pt-0.5 gap-x-3 gap-y-1.5 pr-1">
            <span className="text-muted-foreground font-mono whitespace-nowrap">
              {effectiveUnread} unread · {visibleItems.length} shown
            </span>
            <div className="flex items-center gap-3 shrink-0 ml-auto">
              {effectiveUnread > 0 ? (
                <button
                  type="button"
                  onClick={markAllRead}
                  disabled={markingAll}
                  className="text-primary hover:underline inline-flex items-center gap-0.5 whitespace-nowrap disabled:opacity-50"
                  data-testid="notifications-mark-read"
                >
                  <Check className="h-3 w-3 shrink-0" /> {markingAll ? "Marking…" : "Mark all read"}
                </button>
              ) : items.length > 0 ? (
                <span className="text-muted-foreground/75 inline-flex items-center gap-0.5 font-mono text-[10px] whitespace-nowrap">
                  <Check className="h-3 w-3 text-[hsl(var(--up))]" /> All read
                </span>
              ) : null}
              {items.length > 0 && !confirmClear ? (
                <button type="button" onClick={() => setConfirmClear(true)} className="text-muted-foreground hover:text-[hsl(var(--down))] inline-flex items-center gap-0.5 whitespace-nowrap" data-testid="notif-clear-trigger">
                  <Trash2 className="h-3 w-3 shrink-0" /> Clear all
                </button>
              ) : null}
            </div>
          </div>

          {confirmClear ? (
            <div className="rounded-md border border-[hsl(var(--down))]/35 bg-[hsl(var(--down))]/10 px-2.5 py-2 flex items-center justify-between gap-2 text-[11px]">
              <span className="text-foreground">Clear notifications? (Trades stay safe)</span>
              <div className="flex gap-1 shrink-0">
                <Button size="sm" variant="outline" className="h-6 px-2 text-[10px]" onClick={() => setConfirmClear(false)}>Cancel</Button>
                <Button size="sm" variant="destructive" className="h-6 px-2 text-[10px]" onClick={clearAll} data-testid="notif-clear-confirm">Clear</Button>
              </div>
            </div>
          ) : null}
        </div>

        {/* Scrollable List */}
        {!visibleItems.length ? (
          <div className="p-8 text-center text-xs text-muted-foreground space-y-1">
            <Bell className="h-6 w-6 mx-auto opacity-35 mb-2" />
            <div>No notifications match this filter.</div>
          </div>
        ) : (
          <div
            className="flex-1 min-h-0 overflow-y-auto overscroll-contain divide-y divide-border/60"
            data-testid="notifications-list"
          >
              {visibleItems.map((n) => {
                const cat = String(n.category || "SYSTEM").toUpperCase();
                const isRisk = String(n.status || "").toUpperCase().includes("RISK");
                const style = isRisk
                  ? { icon: AlertTriangle, cls: "text-orange-400 border-orange-400/40 bg-orange-400/10", accent: "border-l-orange-400" }
                  : CAT_STYLE[cat] || CAT_STYLE.SYSTEM;
                const Icon = style.icon;
                const isRead = Boolean(n.is_read ?? n.read);
                const msg = n.message || n.body || "";

                return (
                  <div
                    key={n.id}
                    onClick={() => markOneRead(n)}
                    className={`group relative px-3.5 py-3 border-l-2 ${style.accent} cursor-pointer transition-colors hover:bg-muted/30 ${
                      isRead ? "opacity-70" : "bg-primary/[0.03]"
                    }`}
                    data-testid={`notif-item-${cat}`}
                  >
                    <div className="flex items-start gap-2.5">
                      <div className={`h-7 w-7 rounded-lg border flex items-center justify-center shrink-0 mt-0.5 ${style.cls}`}>
                        <Icon className="h-3.5 w-3.5" />
                      </div>
                      <div className="flex-1 min-w-0 space-y-1">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          {!isRead ? <span className="h-1.5 w-1.5 rounded-full bg-primary shrink-0" /> : null}
                          <Badge variant="outline" className={`text-[9px] font-mono px-1.5 py-0 ${style.cls}`}>
                            {isRisk ? "RISK ALERT" : cat}
                          </Badge>
                          {n.symbol ? (
                            <Badge variant="secondary" className="text-[9px] font-mono px-1.5 py-0">
                              {symbolToPair(n.symbol)}
                            </Badge>
                          ) : null}
                          {n.status ? (
                            <span className="text-[9px] font-mono uppercase text-muted-foreground ml-auto pr-5">
                              {n.status}
                            </span>
                          ) : null}
                        </div>

                        <div className="text-xs font-semibold text-foreground leading-snug pr-4">
                          {n.title}
                        </div>

                        {msg ? (
                          <div className="text-[11px] text-muted-foreground leading-relaxed break-words">
                            {msg}
                          </div>
                        ) : null}

                        {/* Structured AI / Execution Metric Pills */}
                        {n.confidence != null || n.setup_quality != null || n.risk_assessment || n.order_id ? (
                          <div className="flex flex-wrap gap-1.5 pt-0.5 font-mono text-[10px]">
                            {n.confidence != null ? (
                              <span className="rounded bg-background/70 border border-border/70 px-1.5 py-0.5 text-foreground">
                                Conf: <strong>{Number(n.confidence).toFixed(2)}%</strong>
                              </span>
                            ) : null}
                            {n.setup_quality != null ? (
                              <span className="rounded bg-background/70 border border-border/70 px-1.5 py-0.5 text-cyan-400">
                                Quality: <strong>{n.setup_quality}/100</strong>
                              </span>
                            ) : null}
                            {n.risk_assessment ? (
                              <span className="rounded bg-background/70 border border-border/70 px-1.5 py-0.5 text-muted-foreground">
                                Risk: {n.risk_assessment}
                              </span>
                            ) : null}
                            {n.order_id ? (
                              <span className="rounded bg-background/70 border border-border/70 px-1.5 py-0.5 text-muted-foreground">
                                #{String(n.order_id).slice(0, 10)}
                              </span>
                            ) : null}
                          </div>
                        ) : null}

                        <div className="text-[10px] font-mono text-muted-foreground/70 pt-0.5">
                          {shortDate(n.created_at)}
                        </div>
                      </div>

                      <button
                        type="button"
                        onClick={(e) => deleteOne(e, n.id)}
                        aria-label="Delete notification"
                        className="opacity-0 group-hover:opacity-100 transition-opacity text-muted-foreground hover:text-[hsl(var(--down))] p-0.5 shrink-0"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                );
              })}
          </div>
        )}

        {/* Footer link to combined Alerts & Notifications Hub */}
        <div className="shrink-0 px-3.5 py-2 border-t border-border bg-background/40 flex items-center justify-between text-[11px]">
          <span className="text-muted-foreground">Price alerts &amp; live logs</span>
          <Link
            to="/alerts"
            onClick={() => setOpen(false)}
            className="text-cyan-400 hover:underline inline-flex items-center gap-1 font-medium whitespace-nowrap"
            data-testid="notif-open-alerts-hub"
          >
            Open Alerts Hub <ArrowUpRight className="h-3 w-3" />
          </Link>
        </div>
      </PopoverContent>
    </Popover>
  );
}
