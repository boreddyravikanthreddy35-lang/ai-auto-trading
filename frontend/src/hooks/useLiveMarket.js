import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, getErrorMessage } from "@/lib/api";

function buildWsUrl({ scope, search, limit }) {
  const backend = process.env.REACT_APP_BACKEND_URL || "";
  let base;
  if (backend && /^https?:\/\//i.test(backend)) {
    base = backend.replace(/^http/i, "ws").replace(/\/$/, "");
  } else if (typeof window !== "undefined") {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const host = window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1"
      ? `${window.location.hostname}:8000`
      : window.location.host;
    base = `${proto}//${host}`;
  } else {
    return null;
  }
  const qs = new URLSearchParams({
    scope: scope || "all",
    limit: String(Math.min(600, Math.max(1, limit || 120))),
    search: search?.trim() || "",
  });
  return `${base}/api/market/ws/live?${qs.toString()}`;
}

/**
 * Real-time market feed hook supporting optional WebSocket push with exponential-backoff
 * reconnection, automatic REST polling fallback, tick deduplication, stale detection,
 * and GREEN / YELLOW / RED connectivity status reporting.
 */
export function useLiveMarket({
  symbols = null,
  scope = "all",
  search = "",
  limit = 60,
  intervalMs = 3500,
  enabled = true,
  useWebSocket = false,
} = {}) {
  const [tickers, setTickers] = useState([]);
  const [source, setSource] = useState(null);
  const [timestamp, setTimestamp] = useState(null);
  const [latencyMs, setLatencyMs] = useState(null);
  const [transport, setTransport] = useState(useWebSocket ? "ws" : "poll");
  const [connectionState, setConnectionState] = useState("reconnecting"); // connected | reconnecting | disconnected
  const [breadth, setBreadth] = useState(null);
  const [metaCounts, setMetaCounts] = useState({
    totalCount: 0,
    internationalCount: 0,
    nationalCount: 0,
    filteredCount: 0,
    usdtInrRate: 0,
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [isLive, setIsLive] = useState(true);

  const prevPricesRef = useRef({});
  const prevTickersRef = useRef({});
  const initialPricesRef = useRef({});
  const tickSeqRef = useRef({});
  const lastPacketKeyRef = useRef("");
  const inFlightRef = useRef(false);
  const mountedRef = useRef(true);
  const lastSuccessAtRef = useRef(0);
  const wsActiveRef = useRef(false);

  const symbolsParam = useMemo(() => {
    if (!symbols || !symbols.length) return undefined;
    return Array.isArray(symbols) ? symbols.join(",") : String(symbols);
  }, [symbols]);

  const applyPayload = useCallback((data, tStart = null) => {
    if (!mountedRef.current || !data) return;
    const raw = data?.tickers || [];
    const packetTs = data?.timestamp || Date.now();
    const sigKey = `${raw.length}:${packetTs}:${raw[0]?.symbol || ""}:${raw[0]?.price || ""}`;
    if (sigKey && sigKey === lastPacketKeyRef.current) return;
    lastPacketKeyRef.current = sigKey;

    let anyChanged = raw.length !== Object.keys(prevTickersRef.current).length;
    const nextBySym = {};
    const enriched = raw.map((t) => {
      const sym = t.symbol;
      const price = Number(t.price || 0);
      const pct = Number(t.price_change_percent || 0);
      const vol = Number(t.volume_24h || 0);
      const prev = prevPricesRef.current[sym];
      const prevObj = prevTickersRef.current[sym];
      if (initialPricesRef.current[sym] === undefined && price > 0) {
        initialPricesRef.current[sym] = price;
      }
      const initial = initialPricesRef.current[sym] ?? price;

      if (
        prevObj &&
        prevObj.price === price &&
        Number(prevObj.price_change_percent || 0) === pct &&
        Number(prevObj.volume_24h || 0) === vol &&
        prevObj.tickDir === "flat"
      ) {
        nextBySym[sym] = prevObj;
        return prevObj;
      }

      let tickDir = "flat";
      let tickDelta = 0;
      if (prev !== undefined && price !== prev) {
        tickDelta = price - prev;
        tickDir = tickDelta > 0 ? "up" : "down";
        tickSeqRef.current[sym] = (tickSeqRef.current[sym] || 0) + 1;
      }
      prevPricesRef.current[sym] = price;
      anyChanged = true;

      const nextObj = {
        ...t,
        tickDir,
        tickDelta,
        tickSeq: tickSeqRef.current[sym] || 0,
        sessionDelta: price - initial,
        sessionDeltaPct: initial > 0 ? ((price - initial) / initial) * 100 : 0,
      };
      nextBySym[sym] = nextObj;
      return nextObj;
    });
    prevTickersRef.current = nextBySym;

    if (anyChanged || enriched.length !== 0) {
      setTickers((cur) => (!anyChanged && cur.length === enriched.length ? cur : enriched));
    }
    setSource(data?.source || null);
    setTimestamp(packetTs);
    if (tStart != null) setLatencyMs(Math.max(0, Math.round(performance.now() - tStart)));
    lastSuccessAtRef.current = Date.now();
    setConnectionState("connected");
    if (data?.breadth && typeof data.breadth.total === "number") {
      setBreadth(data.breadth);
    }
    setMetaCounts({
      totalCount: Number(data?.total_count ?? enriched.length),
      internationalCount: Number(data?.international_count ?? 0),
      nationalCount: Number(data?.national_count ?? 0),
      filteredCount: Number(data?.filtered_count ?? enriched.length),
      usdtInrRate: Number(data?.usdt_inr_rate ?? 0),
    });
    setError(null);
    setLoading(false);
  }, []);

  const fetchLive = useCallback(async () => {
    if (inFlightRef.current) return;
    inFlightRef.current = true;
    const t0 = performance.now();
    try {
      const params = symbolsParam
        ? { symbols: symbolsParam }
        : {
            scope: scope || "all",
            search: search?.trim() || undefined,
            limit: limit || 60,
          };
      const { data } = await api.get("/market/live", { params });
      applyPayload(data, t0);
    } catch (e) {
      if (!mountedRef.current) return;
      setError(getErrorMessage(e, "Live feed unavailable"));
      setConnectionState(lastSuccessAtRef.current ? "reconnecting" : "disconnected");
    } finally {
      inFlightRef.current = false;
      if (mountedRef.current) setLoading(false);
    }
  }, [symbolsParam, scope, search, limit, applyPayload]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  // Optional WebSocket stream with exponential backoff reconnect
  useEffect(() => {
    if (!enabled || !isLive || !useWebSocket || symbolsParam) {
      wsActiveRef.current = false;
      setTransport("poll");
      return;
    }
    let ws = null;
    let retryTimer = null;
    let closed = false;
    let attempt = 0;

    const connect = () => {
      if (closed || !mountedRef.current) return;
      const url = buildWsUrl({ scope, search, limit });
      if (!url) return;
      try {
        ws = new WebSocket(url);
      } catch {
        setTransport("poll");
        setConnectionState("reconnecting");
        return;
      }

      ws.onopen = () => {
        if (closed) return;
        attempt = 0;
        wsActiveRef.current = true;
        setTransport("ws");
        setConnectionState("connected");
      };

      ws.onmessage = (evt) => {
        if (closed) return;
        try {
          const msg = JSON.parse(evt.data);
          if (msg?.type === "tickers") {
            applyPayload(msg);
          } else if (msg?.type === "error") {
            setError(msg.detail || "Stream error");
            setConnectionState("reconnecting");
          }
        } catch {
          /* ignore malformed frame */
        }
      };

      ws.onerror = () => {
        if (!closed) setConnectionState("reconnecting");
      };

      ws.onclose = () => {
        wsActiveRef.current = false;
        if (closed || !mountedRef.current) return;
        setTransport("poll");
        setConnectionState(lastSuccessAtRef.current ? "reconnecting" : "disconnected");
        attempt += 1;
        const delay = Math.min(12000, 1500 * Math.pow(1.6, attempt - 1));
        retryTimer = setTimeout(connect, delay);
      };
    };

    connect();
    return () => {
      closed = true;
      wsActiveRef.current = false;
      if (retryTimer) clearTimeout(retryTimer);
      try {
        ws?.close();
      } catch {
        /* ignore */
      }
    };
  }, [enabled, isLive, useWebSocket, symbolsParam, scope, search, limit, applyPayload]);

  // REST polling (immediate seed + fallback whenever WS is inactive)
  useEffect(() => {
    if (!enabled) return;
    fetchLive();
    if (!isLive) return;

    const id = setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      if (wsActiveRef.current) return;
      fetchLive();
    }, Math.max(1500, intervalMs));

    const staleTimer = setInterval(() => {
      if (!mountedRef.current || !lastSuccessAtRef.current) return;
      const age = Date.now() - lastSuccessAtRef.current;
      if (age > 15000) setConnectionState((c) => (c === "connected" ? "reconnecting" : c));
    }, 5000);

    const onVis = () => {
      if (document.visibilityState === "visible" && !wsActiveRef.current) fetchLive();
    };
    document.addEventListener("visibilitychange", onVis);

    return () => {
      clearInterval(id);
      clearInterval(staleTimer);
      document.removeEventListener("visibilitychange", onVis);
    };
  }, [enabled, isLive, intervalMs, fetchLive]);

  const bySymbol = useMemo(() => {
    const map = {};
    for (const t of tickers) map[t.symbol] = t;
    return map;
  }, [tickers]);

  const isStale = Boolean(timestamp && Date.now() - timestamp > 18000);

  return {
    tickers,
    bySymbol,
    source,
    timestamp,
    latencyMs,
    transport,
    connectionState: !isLive ? "reconnecting" : connectionState,
    isStale,
    breadth,
    metaCounts,
    loading,
    error,
    isLive,
    setIsLive,
    refreshNow: fetchLive,
  };
}
