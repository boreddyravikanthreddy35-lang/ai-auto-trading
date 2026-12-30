import React, { useState } from "react";
import { Link } from "react-router-dom";
import { FlaskConical, ArrowRight, ShieldAlert, TrendingUp } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Slider } from "@/components/ui/slider";

export function DemoTradingSection({ isAuthenticated }) {
  const [virtualBudget, setVirtualBudget] = useState(10000);
  const [riskPct, setRiskPct] = useState(2);
  const [slPct, setSlPct] = useState(2.5);
  const [tpPct, setTpPct] = useState(5);

  const maxLossUsd = (virtualBudget * riskPct) / 100;
  const estPosition = slPct > 0 ? maxLossUsd / (slPct / 100) : 0;
  const estProfit = (estPosition * tpPct) / 100;
  const rr = slPct > 0 ? (tpPct / slPct).toFixed(2) : "—";

  return (
    <section id="demo-trading" className="max-w-7xl mx-auto px-4 sm:px-6 py-14 border-t border-border/60">
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
        <div className="lg:col-span-6 space-y-4">
          <Badge variant="outline" className="border-primary/40 bg-primary/10 text-primary font-mono text-[11px]">
            SIMULATED · ZERO REAL FUNDS
          </Badge>
          <h2 className="font-display font-semibold text-2xl md:text-3xl tracking-tight">
            Practice Risk-Free with Interactive Demo Trading
          </h2>
          <p className="text-sm text-muted-foreground leading-relaxed max-w-xl">
            Every Free account includes a simulated <strong className="text-foreground">$10,000 paper trading balance</strong> and
            an isolated AI sandbox vault. Explore live charts, inspect AI trade intelligence signals, test stop-loss &amp; take-profit
            sizing, and review complete simulated trade logs before ever connecting an exchange API.
          </p>
          <ul className="space-y-2 text-sm text-muted-foreground">
            <li className="flex items-center gap-2"><TrendingUp className="h-4 w-4 text-primary shrink-0" /> Simulated orders run on live exchange price feeds</li>
            <li className="flex items-center gap-2"><FlaskConical className="h-4 w-4 text-primary shrink-0" /> Historical strategy backtesting with equity curves</li>
            <li className="flex items-center gap-2"><ShieldAlert className="h-4 w-4 text-primary shrink-0" /> Completely isolated from real funds and main wallet</li>
          </ul>
          <div className="pt-2 flex flex-wrap gap-3">
            <Link to={isAuthenticated ? "/spot-trading" : "/signup"}>
              <Button size="lg" className="h-11 px-6" data-testid="try-demo-trading-btn">
                Try Demo Trading <ArrowRight className="h-4 w-4 ml-1.5" />
              </Button>
            </Link>
            <Link to={isAuthenticated ? "/backtest" : "/signup"}>
              <Button size="lg" variant="outline" className="h-11 px-6">
                Open Backtester
              </Button>
            </Link>
          </div>
        </div>

        {/* Interactive Simulated Risk Sizing Calculator */}
        <div className="lg:col-span-6">
          <div className="rounded-2xl border border-border bg-card p-5 sm:p-6 space-y-4">
            <div className="flex items-center justify-between border-b border-border pb-3">
              <div>
                <div className="font-display font-semibold text-sm">Interactive Position Risk Simulator</div>
                <div className="text-[11px] text-muted-foreground">Adjust virtual parameters to preview risk-reward math</div>
              </div>
              <Badge variant="outline" className="text-[10px] font-mono border-[hsl(var(--warning))]/40 text-[hsl(var(--warning))]">
                DEMO ONLY
              </Badge>
            </div>

            <div className="space-y-3.5 text-xs">
              <SimSlider label="Virtual Balance" value={virtualBudget} min={1000} max={50000} step={1000} display={`$${virtualBudget.toLocaleString()}`} onChange={setVirtualBudget} />
              <SimSlider label="Max Risk per Trade" value={riskPct} min={0.5} max={5} step={0.5} display={`${riskPct.toFixed(1)}%`} onChange={setRiskPct} />
              <SimSlider label="Stop-Loss Distance" value={slPct} min={1} max={10} step={0.5} display={`${slPct.toFixed(1)}%`} onChange={setSlPct} />
              <SimSlider label="Take-Profit Target" value={tpPct} min={1} max={20} step={0.5} display={`${tpPct.toFixed(1)}%`} onChange={setTpPct} />
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 pt-2 border-t border-border/60 font-mono">
              <SimStat label="Max Loss" value={`-$${maxLossUsd.toFixed(0)}`} cls="text-[hsl(var(--down))]" />
              <SimStat label="Target Gain" value={`+$${estProfit.toFixed(0)}`} cls="text-[hsl(var(--up))]" />
              <SimStat label="Pos. Size" value={`$${Math.min(virtualBudget, estPosition).toFixed(0)}`} cls="text-foreground" />
              <SimStat label="R : R" value={`1 : ${rr}`} cls={Number(rr) >= 1.5 ? "text-primary" : "text-[hsl(var(--warning))]"} />
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

function SimSlider({ label, value, min, max, step, display, onChange }) {
  return (
    <div className="space-y-1.5">
      <div className="flex justify-between">
        <span className="text-muted-foreground">{label}</span>
        <span className="font-mono font-semibold text-foreground">{display}</span>
      </div>
      <Slider min={min} max={max} step={step} value={[value]} onValueChange={([v]) => onChange(v)} />
    </div>
  );
}

function SimStat({ label, value, cls }) {
  return (
    <div className="rounded-lg border border-border/70 bg-background/40 p-2.5 text-center">
      <div className="text-[10px] uppercase text-muted-foreground">{label}</div>
      <div className={`text-sm font-semibold mt-0.5 tabular-nums ${cls}`}>{value}</div>
    </div>
  );
}
