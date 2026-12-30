import React from "react";
import { Globe, BarChart3, Gauge, TrendingUp, TrendingDown, PieChart } from "lucide-react";
import { formatCompact, formatPercent, clsxColor } from "@/lib/format";
import { Skeleton } from "@/components/ui/skeleton";
import { Sparkline } from "@/components/Charts";

function fngColor(val) {
  if (val == null) return "text-muted-foreground";
  if (val >= 65) return "text-[hsl(var(--up))]";
  if (val >= 45) return "text-primary";
  if (val >= 25) return "text-[hsl(var(--warning))]";
  return "text-[hsl(var(--danger))]";
}

function fngBarColor(val) {
  if (val == null) return "bg-muted";
  if (val >= 65) return "bg-[hsl(var(--up))]";
  if (val >= 45) return "bg-primary";
  if (val >= 25) return "bg-[hsl(var(--warning))]";
  return "bg-[hsl(var(--danger))]";
}

export const DashboardMarketStats = React.memo(function DashboardMarketStats({
  stats,
  loading,
  totalMcapSparkline = [],
  totalVolSparkline = [],
}) {
  const g = stats?.global || {};
  const fng = stats?.fear_greed || {};
  const mcapChg = g.market_cap_change_pct_24h;
  const fngVal = fng.value != null ? Number(fng.value) : null;
  const volRatio =
    g.total_market_cap_usd && g.total_volume_24h_usd
      ? ((g.total_volume_24h_usd / g.total_market_cap_usd) * 100).toFixed(2)
      : null;

  if (loading && !g.total_market_cap_usd && fngVal == null) {
    return (
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3 mb-5">
        {Array.from({ length: 6 }).map((_, i) => (
          <div key={i} className="rounded-xl border border-border bg-card p-3.5 space-y-2.5">
            <Skeleton className="h-3 w-20" />
            <Skeleton className="h-6 w-24" />
            <Skeleton className="h-3 w-16" />
          </div>
        ))}
      </div>
    );
  }

  return (
    <section
      className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3 mb-5"
      data-testid="market-overview-kpis"
    >
      {/* 1. Total Market Cap */}
      <StatCard
        icon={Globe}
        label="Total Market Cap"
        value={g.total_market_cap_usd ? `$${formatCompact(g.total_market_cap_usd)}` : "—"}
        sub={
          mcapChg != null ? (
            <span className={`font-mono tabular-nums ${clsxColor(mcapChg)}`}>
              {formatPercent(mcapChg)} (24h)
            </span>
          ) : (
            "Live global cap"
          )
        }
        sparkPoints={totalMcapSparkline}
        sparkColor={mcapChg >= 0 ? "hsl(152 62% 45%)" : "hsl(0 72% 52%)"}
      />

      {/* 2. 24H Trading Volume */}
      <StatCard
        icon={BarChart3}
        label="24H Trading Vol"
        value={g.total_volume_24h_usd ? `$${formatCompact(g.total_volume_24h_usd)}` : "—"}
        sub={volRatio ? `${volRatio}% of mcap` : "Global spot vol"}
        sparkPoints={totalVolSparkline}
        sparkColor="hsl(188 92% 45%)"
      />

      {/* 3. BTC Dominance */}
      <DomCard
        icon={PieChart}
        label="BTC Dominance"
        value={g.btc_dominance != null ? `${Number(g.btc_dominance).toFixed(1)}%` : "—"}
        pct={Number(g.btc_dominance || 0)}
        barClass="bg-amber-400"
        sub="Share of total cap"
      />

      {/* 4. ETH Dominance */}
      <DomCard
        icon={PieChart}
        label="ETH Dominance"
        value={g.eth_dominance != null ? `${Number(g.eth_dominance).toFixed(1)}%` : "—"}
        pct={Number(g.eth_dominance || 0)}
        barClass="bg-primary"
        sub="Share of total cap"
      />

      {/* 5. Fear & Greed Index */}
      <div className="rounded-xl border border-border bg-card p-3.5 flex flex-col justify-between min-h-[108px] hover:border-primary/30 transition-colors">
        <div className="flex items-center justify-between gap-1 text-[11px] text-muted-foreground font-medium">
          <span className="truncate">Fear &amp; Greed</span>
          <Gauge className="h-3.5 w-3.5 text-primary shrink-0" />
        </div>
        <div className="flex items-end justify-between gap-2 my-1">
          <div>
            <div className={`text-xl font-mono font-semibold tabular-nums leading-none ${fngColor(fngVal)}`}>
              {fngVal != null ? fngVal : "—"}
              {fngVal != null ? <span className="text-xs text-muted-foreground font-normal">/100</span> : null}
            </div>
            <div className="text-[11px] text-muted-foreground mt-1">
              {fng.classification || "Unavailable"}
            </div>
          </div>
          {fng.history_7d?.length > 1 ? (
            <Sparkline
              points={fng.history_7d}
              stroke={fngVal >= 50 ? "hsl(152 62% 45%)" : "hsl(38 92% 50%)"}
              width={54}
              height={26}
            />
          ) : null}
        </div>
        <div className="h-1.5 rounded-full bg-muted overflow-hidden">
          <div
            className={`h-full rounded-full transition-all duration-300 ${fngBarColor(fngVal)}`}
            style={{ width: `${Math.max(0, Math.min(100, fngVal || 0))}%` }}
          />
        </div>
      </div>

      {/* 6. Market Cap Change 24H */}
      <div className="rounded-xl border border-border bg-card p-3.5 flex flex-col justify-between min-h-[108px] hover:border-primary/30 transition-colors">
        <div className="flex items-center justify-between gap-1 text-[11px] text-muted-foreground font-medium">
          <span className="truncate">Mcap Change 24h</span>
          {mcapChg >= 0 ? (
            <TrendingUp className="h-3.5 w-3.5 text-[hsl(var(--up))] shrink-0" />
          ) : (
            <TrendingDown className="h-3.5 w-3.5 text-[hsl(var(--down))] shrink-0" />
          )}
        </div>
        <div className={`text-xl font-mono font-semibold tabular-nums leading-none my-1 ${clsxColor(mcapChg)}`}>
          {mcapChg != null ? formatPercent(mcapChg) : "—"}
        </div>
        <div className="text-[11px] text-muted-foreground truncate">
          {g.active_cryptocurrencies
            ? `${g.active_cryptocurrencies.toLocaleString()} active coins`
            : "Market momentum"}
        </div>
      </div>
    </section>
  );
});

function StatCard({ icon: Icon, label, value, sub, sparkPoints, sparkColor }) {
  return (
    <div className="rounded-xl border border-border bg-card p-3.5 flex flex-col justify-between min-h-[108px] hover:border-primary/30 transition-colors">
      <div className="flex items-center justify-between gap-1 text-[11px] text-muted-foreground font-medium">
        <span className="truncate">{label}</span>
        <Icon className="h-3.5 w-3.5 text-primary shrink-0" />
      </div>
      <div className="flex items-end justify-between gap-2 my-1">
        <div className="text-xl font-mono font-semibold tabular-nums leading-none text-foreground">
          {value}
        </div>
        {sparkPoints?.length > 1 ? (
          <Sparkline points={sparkPoints} stroke={sparkColor} width={54} height={26} />
        ) : null}
      </div>
      <div className="text-[11px] text-muted-foreground truncate">{sub}</div>
    </div>
  );
}

function DomCard({ icon: Icon, label, value, pct, barClass, sub }) {
  return (
    <div className="rounded-xl border border-border bg-card p-3.5 flex flex-col justify-between min-h-[108px] hover:border-primary/30 transition-colors">
      <div className="flex items-center justify-between gap-1 text-[11px] text-muted-foreground font-medium">
        <span className="truncate">{label}</span>
        <Icon className="h-3.5 w-3.5 text-primary shrink-0" />
      </div>
      <div className="text-xl font-mono font-semibold tabular-nums leading-none text-foreground my-1">
        {value}
      </div>
      <div className="space-y-1">
        <div className="h-1.5 rounded-full bg-muted overflow-hidden">
          <div
            className={`h-full rounded-full transition-all duration-300 ${barClass}`}
            style={{ width: `${Math.max(0, Math.min(100, pct))}%` }}
          />
        </div>
        <div className="text-[10px] text-muted-foreground">{sub}</div>
      </div>
    </div>
  );
}
