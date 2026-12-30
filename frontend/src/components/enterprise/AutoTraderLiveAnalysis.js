import React, { useEffect, useState } from "react";
import { Activity, ChevronDown, ChevronUp } from "lucide-react";
import { useLiveMarket } from "@/hooks/useLiveMarket";
import { LiveMarketPanel } from "@/components/LiveMarketPanel";
import { CoinSelector } from "@/components/CoinSelector";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { symbolToPair } from "@/lib/format";

export function AutoTraderLiveAnalysis({
  selectedSymbol,
  onSelectSymbol,
  activePositions = [],
  scannerCoins = [],
}) {
  const [expanded, setExpanded] = useState(true);
  const [intervalMs, setIntervalMs] = useState(4000);
  const live = useLiveMarket({
    scope: "all",
    limit: 60,
    intervalMs,
    useWebSocket: expanded,
  });

  // Auto-sync to first active position once when user has open trades & still on default BTCUSDT
  const [autoPicked, setAutoPicked] = useState(false);
  useEffect(() => {
    if (!autoPicked && activePositions.length > 0 && activePositions[0]?.symbol) {
      onSelectSymbol?.(activePositions[0].symbol);
      setAutoPicked(true);
    }
  }, [activePositions, autoPicked, onSelectSymbol]);

  const quickCoins = Array.from(
    new Set([
      ...activePositions.map((p) => p.symbol).filter(Boolean),
      ...scannerCoins.slice(0, 6).map((c) => c.symbol).filter(Boolean),
      "BTCUSDT",
      "ETHUSDT",
    ])
  ).slice(0, 8);

  return (
    <section
      className="rounded-xl border border-border bg-card/60 overflow-hidden"
      data-testid="auto-trader-live-analysis"
    >
      <div className="px-4 py-3 border-b border-border/70 flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex items-center gap-2 flex-wrap min-w-0">
          <Activity className="h-4 w-4 text-primary shrink-0" />
          <h2 className="font-display font-semibold text-sm md:text-base text-foreground">
            Live Market &amp; Bar Analysis
          </h2>
          <Badge variant="outline" className="text-[10px] font-mono border-primary/40 text-primary">
            {symbolToPair(selectedSymbol)}
          </Badge>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <div className="hidden sm:flex items-center gap-1 flex-wrap">
            {quickCoins.map((sym) => (
              <button
                key={sym}
                type="button"
                onClick={() => onSelectSymbol?.(sym)}
                className={`px-2 py-0.5 rounded text-[10px] font-mono border transition-colors ${
                  selectedSymbol === sym
                    ? "border-primary bg-primary/15 text-primary font-semibold"
                    : "border-border bg-background/60 text-muted-foreground hover:text-foreground"
                }`}
              >
                {sym.replace(/USDT$/i, "")}
              </button>
            ))}
          </div>
          <CoinSelector
            value={selectedSymbol}
            onChange={(sym) => onSelectSymbol?.(sym)}
            className="w-40"
            testId="auto-trader-chart-symbol"
          />
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setExpanded((v) => !v)}
            className="h-8 px-2 text-xs text-muted-foreground hover:text-foreground"
            data-testid="toggle-live-analysis-btn"
          >
            {expanded ? (
              <>
                <ChevronUp className="h-3.5 w-3.5 mr-1" /> Hide
              </>
            ) : (
              <>
                <ChevronDown className="h-3.5 w-3.5 mr-1" /> Show
              </>
            )}
          </Button>
        </div>
      </div>

      {expanded ? (
        <div className="p-3 md:p-4">
          <LiveMarketPanel
            live={live}
            selectedSymbol={selectedSymbol}
            onSelectSymbol={onSelectSymbol}
            intervalMs={intervalMs}
            onIntervalChange={setIntervalMs}
            chartHeight={380}
          />
        </div>
      ) : null}
    </section>
  );
}
