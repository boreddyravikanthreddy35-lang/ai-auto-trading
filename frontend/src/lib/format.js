export function isNationalSymbol(sym) {
  return Boolean(sym && String(sym).toUpperCase().endsWith("INR"));
}

export function formatUSD(n, opts = {}) {
  if (n === null || n === undefined || isNaN(n)) return "—";
  const abs = Math.abs(n);
  const digits = opts.digits ?? (abs === 0 ? 2 : abs >= 1 ? 2 : abs >= 0.01 ? 4 : abs >= 0.0001 ? 8 : 10);
  return Number(n).toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function formatINR(n, opts = {}) {
  if (n === null || n === undefined || isNaN(n)) return "—";
  const abs = Math.abs(n);
  const digits = opts.digits ?? (abs === 0 ? 2 : abs >= 1 ? 2 : abs >= 0.01 ? 4 : 6);
  return Number(n).toLocaleString("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function formatQuotePrice(n, symbol, opts = {}) {
  return isNationalSymbol(symbol) ? formatINR(n, opts) : formatUSD(n, opts);
}

export function formatNumber(n, digits = 2) {
  if (n === null || n === undefined || isNaN(n)) return "—";
  return Number(n).toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function formatCompact(n) {
  if (n === null || n === undefined || isNaN(n)) return "—";
  return new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 2 }).format(n);
}

export function formatPercent(n, digits = 2) {
  if (n === null || n === undefined || isNaN(n)) return "—";
  const sign = n > 0 ? "+" : "";
  return `${sign}${Number(n).toFixed(digits)}%`;
}

export function clsxColor(n) {
  if (n === null || n === undefined || isNaN(n)) return "text-muted-foreground";
  if (n > 0) return "text-[hsl(var(--up))]";
  if (n < 0) return "text-[hsl(var(--down))]";
  return "text-muted-foreground";
}

export function symbolToPair(sym) {
  if (!sym) return "";
  const up = String(sym).toUpperCase();
  if (up.endsWith("USDT") && up.length > 4) return up.slice(0, -4) + "/USDT";
  if (up.endsWith("INR") && up.length > 3) return up.slice(0, -3) + "/INR";
  return up;
}

export function shortDate(iso) {
  if (!iso) return "—";
  try {
    const d = new Date(iso);
    return d.toLocaleString("en-US", { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
  } catch { return iso; }
}

/**
 * Map internal exchange/provider identifiers to clean SignalForge-owned feed labels
 * for UI display (never alters underlying live data or exchange API Settings).
 */
export function formatFeedLabel(raw) {
  const s = String(raw || "").trim().toLowerCase();
  if (!s) return "SignalForge Live";
  if (s.includes("signalforge") || s.includes("+")) return "SignalForge Unified Feed";
  if (s.includes("inr") || s.includes("coindcx")) return "SignalForge India INR";
  if (s.includes("coingecko")) return "SignalForge Market Index";
  if (s.includes("bybit") || s.includes("binance") || s.includes("kraken") || s.includes("kucoin")) {
    return "SignalForge Global Spot";
  }
  return "SignalForge Live Feed";
}
