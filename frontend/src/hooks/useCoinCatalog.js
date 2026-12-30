import { useEffect, useState } from "react";
import { api } from "@/lib/api";

const FALLBACK_COINS = [
  "BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT", "DOGEUSDT",
  "POLUSDT", "LTCUSDT", "TRXUSDT", "TONUSDT", "SUIUSDT", "PEPEUSDT", "SHIBUSDT",
  "AVAXUSDT", "DOTUSDT", "LINKUSDT", "UNIUSDT", "NEARUSDT", "APTUSDT", "BCHUSDT",
  "ARBUSDT", "OPUSDT", "INJUSDT", "FETUSDT", "RENDERUSDT", "AAVEUSDT", "TAOUSDT",
  "BONKUSDT", "WIFUSDT", "ONDOUSDT", "ENAUSDT",
  "BTCINR", "ETHINR", "SOLINR", "BNBINR", "XRPINR", "ADAINR", "DOGEINR",
  "POLINR", "SHIBINR", "PEPEINR", "LTCINR", "TRXINR", "TONINR", "SUIINR",
  "AVAXINR", "LINKINR", "DOTINR", "UNIINR", "USDTINR",
].map((sym) => {
  const isInr = sym.endsWith("INR");
  const base = isInr ? sym.slice(0, -3) : sym.slice(0, -4);
  return {
    symbol: sym,
    base: base.toLowerCase(),
    base_upper: base,
    quote: isInr ? "INR" : "USDT",
    scope: isInr ? "NATIONAL" : "INTERNATIONAL",
    exchange: isInr ? "SignalForge India INR" : "SignalForge Global Spot",
    name: base,
    price: 0,
    price_change_percent: 0,
  };
});

let _cachedCatalog = null;
let _cachedAt = 0;
let _inflightPromise = null;

async function fetchCatalogCached() {
  const now = Date.now();
  if (_cachedCatalog && now - _cachedAt < 60_000) {
    return _cachedCatalog;
  }
  if (_inflightPromise) return _inflightPromise;
  _inflightPromise = api
    .get("/market/symbols", { params: { scope: "all", limit: 2000 }, timeout: 25000 })
    .then(({ data }) => {
      const list = Array.isArray(data?.symbols) && data.symbols.length ? data.symbols : FALLBACK_COINS;
      const result = {
        coins: list,
        totalCount: data?.total_count || list.length,
        internationalCount: data?.international_count || list.filter((c) => c.scope === "INTERNATIONAL").length,
        nationalCount: data?.national_count || list.filter((c) => c.scope === "NATIONAL").length,
      };
      _cachedCatalog = result;
      _cachedAt = Date.now();
      return result;
    })
    .catch(() => ({
      coins: FALLBACK_COINS,
      totalCount: FALLBACK_COINS.length,
      internationalCount: FALLBACK_COINS.filter((c) => c.scope === "INTERNATIONAL").length,
      nationalCount: FALLBACK_COINS.filter((c) => c.scope === "NATIONAL").length,
    }))
    .finally(() => {
      _inflightPromise = null;
    });
  return _inflightPromise;
}

export function useCoinCatalog() {
  const [state, setState] = useState(
    _cachedCatalog || {
      coins: FALLBACK_COINS,
      totalCount: FALLBACK_COINS.length,
      internationalCount: FALLBACK_COINS.filter((c) => c.scope === "INTERNATIONAL").length,
      nationalCount: FALLBACK_COINS.filter((c) => c.scope === "NATIONAL").length,
    }
  );
  const [loading, setLoading] = useState(!_cachedCatalog);

  useEffect(() => {
    let active = true;
    fetchCatalogCached().then((res) => {
      if (!active) return;
      setState(res);
      setLoading(false);
    });
    return () => {
      active = false;
    };
  }, []);

  return {
    ...state,
    loading,
  };
}
