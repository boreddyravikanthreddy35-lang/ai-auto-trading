export function currencySymbol(currency) {
  return String(currency || "USD").toUpperCase() === "INR" ? "₹" : "$";
}

export function formatMoney(value, currency = "USD", decimals = 2) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  const num = Number(value);
  const sym = currencySymbol(currency);
  const abs = Math.abs(num);
  const formatted = abs.toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
  return num < 0 ? `-${sym}${formatted}` : `${sym}${formatted}`;
}

export function formatSignedMoney(value, currency = "USD", decimals = 2) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  const num = Number(value);
  const sym = currencySymbol(currency);
  const abs = Math.abs(num);
  const formatted = abs.toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
  if (num > 0) return `+${sym}${formatted}`;
  if (num < 0) return `-${sym}${formatted}`;
  return `${sym}${formatted}`;
}

export function formatSignedPct(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  const num = Number(value);
  const sign = num > 0 ? "+" : "";
  return `${sign}${num.toFixed(2)}%`;
}

export function pnlColorClass(value) {
  const num = Number(value);
  if (!Number.isFinite(num) || num === 0) return "text-muted-foreground";
  return num > 0 ? "text-emerald-400" : "text-rose-400";
}

export function formatShortTime(ts) {
  if (!ts) return "—";
  try {
    const d = new Date(ts);
    if (Number.isNaN(d.getTime())) return String(ts).slice(0, 16);
    return d.toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return String(ts).slice(0, 16);
  }
}

export function formatQty(val) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
  const n = Number(val);
  if (Math.abs(n) === 0) return "0";
  if (Math.abs(n) < 0.001) return n.toFixed(8);
  if (Math.abs(n) < 1) return n.toFixed(6);
  return n.toLocaleString("en-US", { maximumFractionDigits: 4 });
}

export function orderStatusBadgeClass(status) {
  const s = String(status || "").toUpperCase();
  if (s === "FILLED") return "bg-emerald-500/15 text-emerald-400 border-emerald-500/30";
  if (s === "PENDING" || s === "OPEN") return "bg-cyan-500/15 text-cyan-300 border-cyan-500/30";
  if (s === "PARTIALLY_FILLED") return "bg-amber-500/15 text-amber-300 border-amber-500/30";
  if (s === "REJECTED" || s === "FAILED") return "bg-rose-500/15 text-rose-400 border-rose-500/30";
  if (s === "CANCELLED" || s === "EXPIRED") return "bg-muted text-muted-foreground border-border";
  return "bg-muted text-muted-foreground border-border";
}
