import React, { useMemo, useState } from "react";
import { Check, ChevronsUpDown, Globe, IndianRupee, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { useCoinCatalog } from "@/hooks/useCoinCatalog";
import { formatQuotePrice, symbolToPair, isNationalSymbol } from "@/lib/format";

export function CoinSelector({
  value,
  onChange,
  testId = "coin-selector",
  className = "",
  placeholder = "Select coin…",
}) {
  const { coins, nationalCount, internationalCount } = useCoinCatalog();
  const [open, setOpen] = useState(false);
  const [scope, setScope] = useState("ALL");
  const [query, setQuery] = useState("");

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return coins
      .filter((c) => {
        if (scope === "NATIONAL" && c.scope !== "NATIONAL") return false;
        if (scope === "INTERNATIONAL" && c.scope !== "INTERNATIONAL") return false;
        if (!q) return true;
        return (
          c.symbol.toLowerCase().includes(q) ||
          (c.name || "").toLowerCase().includes(q) ||
          (c.base || "").toLowerCase().includes(q)
        );
      })
      .slice(0, 120);
  }, [coins, scope, query]);

  const activeCoin = useMemo(
    () => coins.find((c) => c.symbol === value),
    [coins, value]
  );

  const customTicker = useMemo(() => {
    const raw = query.trim().toUpperCase().replace(/[^A-Z0-9]/g, "");
    if (!raw || raw.length < 2) return null;
    if (raw.endsWith("USDT") || raw.endsWith("INR")) return raw;
    return scope === "NATIONAL" ? `${raw}INR` : `${raw}USDT`;
  }, [query, scope]);

  const handleSelect = (sym) => {
    onChange?.(sym);
    setOpen(false);
    setQuery("");
  };

  const isInr = isNationalSymbol(value);

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button
          variant="outline"
          role="combobox"
          aria-expanded={open}
          data-testid={testId}
          className={`justify-between font-mono text-xs h-9 ${className}`}
        >
          <span className="flex items-center gap-1.5 truncate">
            {value ? (
              <>
                <span className="font-semibold text-foreground">{symbolToPair(value)}</span>
                <Badge
                  variant="outline"
                  className={`text-[9px] px-1 py-0 ${
                    isInr
                      ? "border-amber-500/40 text-amber-400"
                      : "border-primary/40 text-primary"
                  }`}
                >
                  {isInr ? "INDIA INR" : "GLOBAL"}
                </Badge>
                {activeCoin?.name && activeCoin.name !== activeCoin.base_upper ? (
                  <span className="text-muted-foreground font-sans truncate hidden sm:inline">
                    · {activeCoin.name}
                  </span>
                ) : null}
              </>
            ) : (
              <span className="text-muted-foreground">{placeholder}</span>
            )}
          </span>
          <ChevronsUpDown className="h-3.5 w-3.5 shrink-0 opacity-60 ml-2" />
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-[340px] sm:w-[390px] p-2" align="start">
        <div className="space-y-2">
          <div className="relative">
            <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 top-2.5" />
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search BTC, ETH, POL, SOL, SHIB, INR…"
              className="h-8 pl-8 text-xs font-mono"
              data-testid={`${testId}-search`}
              autoFocus
            />
          </div>

          <div className="grid grid-cols-3 gap-1 text-[11px]">
            <button
              type="button"
              onClick={() => setScope("ALL")}
              className={`px-2 py-1 rounded font-medium ${
                scope === "ALL" ? "bg-primary text-primary-foreground" : "bg-muted/50 text-muted-foreground hover:text-foreground"
              }`}
            >
              All ({nationalCount + internationalCount})
            </button>
            <button
              type="button"
              onClick={() => setScope("INTERNATIONAL")}
              className={`px-2 py-1 rounded font-medium flex items-center justify-center gap-1 ${
                scope === "INTERNATIONAL" ? "bg-primary text-primary-foreground" : "bg-muted/50 text-muted-foreground hover:text-foreground"
              }`}
            >
              <Globe className="h-3 w-3" /> Global ({internationalCount})
            </button>
            <button
              type="button"
              onClick={() => setScope("NATIONAL")}
              className={`px-2 py-1 rounded font-medium flex items-center justify-center gap-1 ${
                scope === "NATIONAL" ? "bg-primary text-primary-foreground" : "bg-muted/50 text-muted-foreground hover:text-foreground"
              }`}
            >
              <IndianRupee className="h-3 w-3" /> India ({nationalCount})
            </button>
          </div>

          <div className="max-h-64 overflow-y-auto divide-y divide-border/40 pr-1">
            {filtered.map((c) => {
              const selected = c.symbol === value;
              const pct = Number(c.price_change_percent || 0);
              return (
                <button
                  key={c.symbol}
                  type="button"
                  onClick={() => handleSelect(c.symbol)}
                  className={`w-full flex items-center justify-between gap-2 px-2 py-1.5 text-left text-xs rounded hover:bg-muted/50 ${
                    selected ? "bg-primary/10" : ""
                  }`}
                >
                  <div className="flex items-center gap-2 min-w-0">
                    {c.image ? (
                      <img src={c.image} alt="" className="h-5 w-5 rounded-full shrink-0" />
                    ) : (
                      <div className="h-5 w-5 rounded-full bg-muted flex items-center justify-center text-[9px] font-mono shrink-0">
                        {(c.base_upper || c.symbol).slice(0, 2)}
                      </div>
                    )}
                    <div className="min-w-0">
                      <div className="font-mono font-semibold text-foreground flex items-center gap-1.5">
                        <span>{symbolToPair(c.symbol)}</span>
                        <span
                          className={`text-[9px] px-1 rounded ${
                            c.scope === "NATIONAL"
                              ? "bg-amber-500/15 text-amber-400"
                              : "bg-primary/15 text-primary"
                          }`}
                        >
                          {c.scope === "NATIONAL" ? "INR" : "USDT"}
                        </span>
                      </div>
                      <div className="text-[11px] text-muted-foreground truncate">{c.name}</div>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    {Number(c.price || 0) > 0 && (
                      <div className="text-right font-mono">
                        <div className="text-[11px] text-foreground">
                          {formatQuotePrice(c.price, c.symbol)}
                        </div>
                        <div
                          className={`text-[10px] ${
                            pct >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--down))]"
                          }`}
                        >
                          {pct >= 0 ? "+" : ""}
                          {pct.toFixed(2)}%
                        </div>
                      </div>
                    )}
                    {selected && <Check className="h-3.5 w-3.5 text-primary" />}
                  </div>
                </button>
              );
            })}
            {customTicker && !filtered.some((c) => c.symbol === customTicker) && (
              <button
                type="button"
                onClick={() => handleSelect(customTicker)}
                className="w-full px-2 py-2 text-left text-xs text-primary hover:bg-primary/10 rounded font-mono"
              >
                + Use custom pair {symbolToPair(customTicker)}
              </button>
            )}
            {filtered.length === 0 && !customTicker && (
              <div className="p-4 text-center text-xs text-muted-foreground">
                No matching coins found.
              </div>
            )}
          </div>
        </div>
      </PopoverContent>
    </Popover>
  );
}
