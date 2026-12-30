import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Wallet, ArrowUpRight } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import { SectionCard, InfoStat, Spinner, formatSignedUSD } from "./shared";

export default function WalletSettingsSection() {
  const { user } = useAuth();
  const userId = user?.id || "default_user";
  const [summary, setSummary] = useState(null);
  const [deposits, setDeposits] = useState([]);
  const [withdrawals, setWithdrawals] = useState([]);
  const [txs, setTxs] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    Promise.all([
      api.get("/wallet/summary", { params: { user_id: userId } }).catch(() => ({ data: null })),
      api.get("/wallet/deposit-history", { params: { user_id: userId, limit: 20 } }).catch(() => ({ data: { deposits: [] } })),
      api.get("/wallet/withdrawal-history", { params: { user_id: userId, limit: 20 } }).catch(() => ({ data: { withdrawals: [] } })),
      api.get("/wallet/transactions", { params: { user_id: userId, limit: 25 } }).catch(() => ({ data: { transactions: [] } })),
    ]).then(([sumRes, depRes, wdRes, txRes]) => {
      if (!alive) return;
      setSummary(sumRes?.data);
      setDeposits(depRes?.data?.deposits || []);
      setWithdrawals(wdRes?.data?.withdrawals || []);
      setTxs(txRes?.data?.transactions || []);
      setLoading(false);
    });
    return () => { alive = false; };
  }, [userId]);

  const totalPortfolio = Number(summary?.total_value_usdt ?? 0);
  const usdtAsset = (summary?.assets || []).find((a) => a.asset === "USDT");
  const availableUsdt = Number(summary?.usdt_available ?? usdtAsset?.available ?? 0);
  const lockedUsdt = Number(summary?.usdt_locked ?? usdtAsset?.locked ?? 0);
  const liveRealized = Number(summary?.total_realized_pnl ?? 0);
  const liveUnrealized = Number(summary?.total_unrealized_pnl ?? 0);
  const paper = summary?.paper_trading_separate || {};

  return (
    <SectionCard
      icon={Wallet}
      title="Wallet & Balance Management"
      description="Strictly separates your real Spot Ledger wallet from simulated Paper Trading Sandbox balances."
      badge={
        <Link to="/wallet">
          <Button variant="outline" size="sm">
            Open Full Wallet <ArrowUpRight className="h-3.5 w-3.5 ml-1" />
          </Button>
        </Link>
      }
      testId="settings-wallet-section"
    >
      {loading ? (
        <div className="text-xs text-muted-foreground flex items-center gap-2 py-4">
          <Spinner /> Loading wallet snapshot…
        </div>
      ) : (
        <>
          <div className="space-y-2">
            <div className="flex items-center gap-2 text-[11px] uppercase tracking-wider text-muted-foreground">
              <span className="h-2 w-2 rounded-full bg-[hsl(var(--up))]" /> Real Spot Wallet (Double-Entry Ledger)
            </div>
            <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
              <InfoStat label="Real Portfolio Value" value={`$${totalPortfolio.toFixed(2)}`} valueClass="text-primary" />
              <InfoStat label="Available USDT" value={`$${availableUsdt.toFixed(2)}`} />
              <InfoStat label="Locked / Reserved" value={`$${lockedUsdt.toFixed(2)}`} />
              <InfoStat label="Live Realized P&L" value={formatSignedUSD(liveRealized, 4)} valueClass={liveRealized >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--danger))]"} />
              <InfoStat label="Live Unrealized P&L" value={formatSignedUSD(liveUnrealized, 4)} valueClass={liveUnrealized >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--danger))]"} />
            </div>
          </div>

          <div className="space-y-2 pt-1 border-t border-border/60">
            <div className="flex items-center gap-2 text-[11px] uppercase tracking-wider text-muted-foreground">
              <span className="h-2 w-2 rounded-full bg-primary" /> Paper Trading Sandbox (Simulated — Separate)
            </div>
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              <InfoStat label="Paper Cash" value={`$${Number(paper.cash_usdt ?? 0).toFixed(2)}`} />
              <InfoStat label="Paper AI Allocated" value={`$${Number(paper.ai_allocated_usdt ?? 0).toFixed(2)}`} sub={`Invested: $${Number(paper.ai_invested_usdt ?? 0).toFixed(2)}`} />
              <InfoStat label="Paper Realized P&L" value={formatSignedUSD(paper.realized_pnl_usdt ?? 0, 4)} valueClass={Number(paper.realized_pnl_usdt ?? 0) >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--danger))]"} />
              <InfoStat label="Paper Unrealized P&L" value={formatSignedUSD(paper.unrealized_pnl_usdt ?? 0, 4)} sub={`${paper.open_positions_count ?? 0} open`} valueClass={Number(paper.unrealized_pnl_usdt ?? 0) >= 0 ? "text-[hsl(var(--up))]" : "text-[hsl(var(--danger))]"} />
            </div>
          </div>

          <Tabs defaultValue="transactions" className="w-full">
            <TabsList>
              <TabsTrigger value="transactions">Transactions ({txs.length})</TabsTrigger>
              <TabsTrigger value="deposits">Deposits ({deposits.length})</TabsTrigger>
              <TabsTrigger value="withdrawals">Withdrawals ({withdrawals.length})</TabsTrigger>
            </TabsList>

            <TabsContent value="transactions" className="pt-3">
              {!txs.length ? (
                <EmptyWallet msg="No wallet ledger transactions recorded yet." />
              ) : (
                <SimpleTable
                  rows={txs}
                  cols={[
                    ["Date", (r) => r.created_at ? new Date(r.created_at).toLocaleDateString() : "—"],
                    ["Type", (r) => (r.entry_type || r.type || "entry").toUpperCase()],
                    ["Asset", (r) => r.asset || r.metadata?.asset || "USDT"],
                    ["Amount", (r) => {
                      const val = r.amount ?? r.metadata?.amount ?? r.metadata?.quote_amount ?? 0;
                      return Number(val).toFixed(4);
                    }],
                    ["Fee", (r) => Number(r.fee ?? r.metadata?.fee ?? 0).toFixed(4)],
                    ["Status", (r) => <Badge variant="outline" className="text-[10px]">{r.status || "settled"}</Badge>],
                  ]}
                />
              )}
            </TabsContent>

            <TabsContent value="deposits" className="pt-3">
              {!deposits.length ? (
                <EmptyWallet msg="No deposits recorded yet. Use Wallet & Deposits to fund via Razorpay, Cashfree, or Stripe." />
              ) : (
                <SimpleTable
                  rows={deposits}
                  cols={[
                    ["Date", (r) => r.created_at ? new Date(r.created_at).toLocaleDateString() : "—"],
                    ["Asset", (r) => r.asset || "USDT"],
                    ["Amount", (r) => Number(r.amount || 0).toFixed(4)],
                    ["Status", (r) => <Badge variant="outline" className="text-[10px] text-[hsl(var(--up))]">{r.status || "completed"}</Badge>],
                  ]}
                />
              )}
            </TabsContent>

            <TabsContent value="withdrawals" className="pt-3">
              {!withdrawals.length ? (
                <EmptyWallet msg="No withdrawals recorded yet." />
              ) : (
                <SimpleTable
                  rows={withdrawals}
                  cols={[
                    ["Date", (r) => r.created_at ? new Date(r.created_at).toLocaleDateString() : "—"],
                    ["Asset", (r) => r.asset || "USDT"],
                    ["Amount", (r) => Number(r.amount || 0).toFixed(4)],
                    ["Status", (r) => <Badge variant="outline" className="text-[10px]">{r.status || "pending"}</Badge>],
                  ]}
                />
              )}
            </TabsContent>
          </Tabs>
        </>
      )}
    </SectionCard>
  );
}

function EmptyWallet({ msg }) {
  return (
    <div className="text-xs text-muted-foreground py-4 text-center border border-dashed border-border rounded-lg">
      {msg}
    </div>
  );
}

function SimpleTable({ rows, cols }) {
  return (
    <div className="overflow-x-auto">
      <Table>
        <TableHeader>
          <TableRow>
            {cols.map(([h]) => <TableHead key={h}>{h}</TableHead>)}
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((r, i) => (
            <TableRow key={r.id || i} className="text-xs font-mono">
              {cols.map(([h, fn]) => <TableCell key={h}>{fn(r)}</TableCell>)}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
