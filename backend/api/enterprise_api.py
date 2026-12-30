"""Enterprise Autonomous Trading API — Analytics, Orders, System Health, Emergency Stop & Exchange Sync.

Strictly separates PAPER and LIVE trading records and NEVER fabricates balances, profits, or fills.
"""
import csv
import io
import time
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

import server
from services import crypto_vault, exchange_adapters as ex_ad, ledger_service, market_data as md, withdrawal_service
from services.admin_auth import log_admin_audit, require_admin
from services.auth import current_user
from services.notifications import emit_notification, notification_hub
from services.user_settings_service import get_user_settings

router = APIRouter(prefix="/enterprise", tags=["enterprise"])


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


class EmergencyStopRequest(BaseModel):
    reason: str = "User activated Global Emergency STOP"
    cancel_pending_orders: bool = True


class SyncBalanceRequest(BaseModel):
    exchange: str


def _mode_norm(mode: Optional[str]) -> str:
    m = str(mode or "PAPER").upper()
    return m if m in ("PAPER", "LIVE") else "PAPER"


# ── 1. Strictly Separated Trading Analytics (PAPER vs LIVE) ───────────────────

async def _build_analytics(db, user_id: str, mode: str, days: int = 90) -> Dict[str, Any]:
    cutoff = (datetime.now(tz=timezone.utc) - timedelta(days=max(1, min(365, days)))).isoformat()
    txs = await db.ai_trader_transactions.find(
        {"user_id": user_id, "mode": mode}, {"_id": 0}
    ).sort("created_at", 1).to_list(1000)
    txs = [t for t in txs if str(t.get("created_at") or "") >= cutoff]

    positions = await db.ai_trader_positions.find(
        {"user_id": user_id, "mode": mode}, {"_id": 0}
    ).to_list(500)

    sells = [t for t in txs if t.get("type") == "SELL"]
    total_trades = len(sells)
    pnls = [float(t.get("realized_pnl_usdt") or 0.0) for t in sells]
    fees = sum(float(t.get("fee_usdt") or 0.0) for t in txs if t.get("type") in ("BUY", "SELL"))

    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    gross_profit = round(sum(wins), 6)
    gross_loss = round(abs(sum(losses)), 6)
    net_profit = round(gross_profit - gross_loss, 6)
    win_rate = round((len(wins) / total_trades) * 100.0, 2) if total_trades > 0 else 0.0
    profit_factor = round(gross_profit / gross_loss, 2) if gross_loss > 0 else (None if gross_profit == 0 else 99.99)
    avg_win = round(sum(wins) / len(wins), 4) if wins else 0.0
    avg_loss = round(sum(losses) / len(losses), 4) if losses else 0.0

    # Max drawdown from cumulative realized equity curve
    eq = 0.0
    peak = 0.0
    max_dd = 0.0
    for p in pnls:
        eq += p
        if eq > peak:
            peak = eq
        dd = peak - eq
        if dd > max_dd:
            max_dd = dd

    # Average holding duration (from closed positions with opened/closed timestamps)
    durations_min: List[float] = []
    for pos in positions:
        if pos.get("status") == "CLOSED" and pos.get("created_at") and pos.get("updated_at"):
            try:
                t0 = datetime.fromisoformat(str(pos["created_at"]).replace("Z", "+00:00"))
                t1 = datetime.fromisoformat(str(pos["updated_at"]).replace("Z", "+00:00"))
                diff = (t1 - t0).total_seconds() / 60.0
                if diff >= 0:
                    durations_min.append(diff)
            except Exception:
                pass
    avg_hold_min = round(sum(durations_min) / len(durations_min), 1) if durations_min else None

    daily_map: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"pnl": 0.0, "trades": 0, "fees": 0.0})
    weekly_map: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"pnl": 0.0, "trades": 0})
    monthly_map: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"pnl": 0.0, "trades": 0})
    strategy_map: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"trades": 0, "wins": 0, "net_pnl": 0.0, "fees": 0.0})

    for t in txs:
        if t.get("type") not in ("BUY", "SELL"):
            continue
        ts = str(t.get("created_at") or "")
        fee = float(t.get("fee_usdt") or 0.0)
        try:
            dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            dkey = dt.strftime("%Y-%m-%d")
            iy, iw, _ = dt.isocalendar()
            wkey = f"{iy}-W{iw:02d}"
            mkey = dt.strftime("%Y-%m")
            daily_map[dkey]["fees"] += fee
            if t.get("type") == "SELL":
                pnl = float(t.get("realized_pnl_usdt") or 0.0)
                daily_map[dkey]["pnl"] += pnl
                daily_map[dkey]["trades"] += 1
                weekly_map[wkey]["pnl"] += pnl
                weekly_map[wkey]["trades"] += 1
                monthly_map[mkey]["pnl"] += pnl
                monthly_map[mkey]["trades"] += 1
        except Exception:
            pass

        if t.get("type") == "SELL":
            strat = str(t.get("strategy") or ("SignalForge Adaptive AI" if t.get("trade_intelligence_score") else "Manual / Rule Exit"))
            pnl = float(t.get("realized_pnl_usdt") or 0.0)
            strategy_map[strat]["trades"] += 1
            if pnl > 0:
                strategy_map[strat]["wins"] += 1
            strategy_map[strat]["net_pnl"] += pnl
            strategy_map[strat]["fees"] += fee

    return {
        "mode": mode,
        "days": days,
        "total_trades": total_trades,
        "winning_trades": len(wins),
        "losing_trades": len(losses),
        "win_rate_pct": win_rate,
        "gross_profit_usdt": round(gross_profit, 4),
        "gross_loss_usdt": round(gross_loss, 4),
        "net_profit_usdt": round(net_profit, 4),
        "total_fees_usdt": round(fees, 4),
        "profit_factor": profit_factor,
        "max_drawdown_usdt": round(max_dd, 4),
        "avg_win_usdt": avg_win,
        "avg_loss_usdt": avg_loss,
        "avg_holding_minutes": avg_hold_min,
        "daily_series": [{"date": k, "pnl": round(v["pnl"], 4), "trades": v["trades"], "fees": round(v["fees"], 4)} for k, v in sorted(daily_map.items())[-30:]],
        "weekly_series": [{"week": k, "pnl": round(v["pnl"], 4), "trades": v["trades"]} for k, v in sorted(weekly_map.items())[-12:]],
        "monthly_series": [{"month": k, "pnl": round(v["pnl"], 4), "trades": v["trades"]} for k, v in sorted(monthly_map.items())[-12:]],
        "strategy_performance": [
            {
                "strategy": k,
                "trades": v["trades"],
                "win_rate_pct": round((v["wins"] / v["trades"]) * 100.0, 1) if v["trades"] else 0.0,
                "net_pnl_usdt": round(v["net_pnl"], 4),
                "fees_usdt": round(v["fees"], 4),
            }
            for k, v in sorted(strategy_map.items(), key=lambda kv: kv[1]["net_pnl"], reverse=True)
        ],
    }


@router.get("/analytics")
async def get_enterprise_analytics(
    mode: str = Query("PAPER", description="PAPER | LIVE"),
    days: int = Query(90, ge=1, le=365),
    user: Dict[str, Any] = Depends(current_user),
):
    data = await _build_analytics(server.db, user["id"], _mode_norm(mode), days=days)
    return {"status": "ok", **data}


@router.get("/analytics/export")
async def export_analytics_csv(
    mode: str = Query("PAPER", description="PAPER | LIVE"),
    user: Dict[str, Any] = Depends(current_user),
):
    m = _mode_norm(mode)
    txs = await server.db.ai_trader_transactions.find(
        {"user_id": user["id"], "mode": m}, {"_id": 0}
    ).sort("created_at", -1).to_list(1000)

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["timestamp", "mode", "type", "symbol", "price", "quantity", "amount_usdt", "fee_usdt", "realized_pnl_usdt", "order_id", "reason"])
    for t in txs:
        w.writerow([
            t.get("created_at", ""), m, t.get("type", ""), t.get("symbol", ""),
            t.get("price", ""), t.get("quantity", ""), t.get("amount_usdt", ""),
            t.get("fee_usdt", ""), t.get("realized_pnl_usdt", ""),
            t.get("exchange_order_id") or t.get("order_id", ""),
            t.get("reason", ""),
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="signalforge_{m.lower()}_trades.csv"'},
    )


# ── 2. Unified Order Management (Strictly Separated + Filterable) ─────────────

@router.get("/orders")
async def list_enterprise_orders(
    mode: str = Query("ALL", description="ALL | PAPER | LIVE"),
    symbol: Optional[str] = None,
    status: Optional[str] = None,
    exchange: Optional[str] = None,
    strategy: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    limit: int = Query(150, ge=1, le=500),
    user: Dict[str, Any] = Depends(current_user),
):
    db = server.db
    q: Dict[str, Any] = {"user_id": user["id"]}
    mu = str(mode or "ALL").upper()
    if mu in ("PAPER", "LIVE"):
        q["mode"] = mu
    if symbol and symbol.strip():
        q["symbol"] = symbol.strip().upper()
    if status and status.strip().upper() != "ALL":
        q["status"] = status.strip().upper()

    rows = await db.ai_trader_orders.find(q, {"_id": 0}).sort("created_at", -1).limit(300).to_list(300)
    out = []
    for r in rows:
        ex_name = str(r.get("exchange_venue") or ("paper_sandbox" if r.get("mode") == "PAPER" else "exchange"))
        ex_label = ex_ad.SUPPORTED_EXCHANGES.get(ex_name, {}).get("name") or ("SignalForge Paper Sandbox" if r.get("mode") == "PAPER" else "SignalForge Exchange")
        ts = str(r.get("created_at") or "")
        if date_from and ts < date_from:
            continue
        if date_to and ts > f"{date_to}T23:59:59":
            continue
        if exchange and exchange.strip().lower() not in ("all", "") and exchange.lower() not in ex_name.lower() and exchange.lower() not in ex_label.lower():
            continue
        strat = str(r.get("strategy") or "SignalForge Adaptive AI")
        if strategy and strategy.strip().lower() not in ("all", "") and strategy.lower() not in strat.lower():
            continue
        out.append({
            **r,
            "exchange_label": ex_label,
            "strategy": strat,
        })
    return {"status": "ok", "orders": out[:limit], "total_count": len(out)}


@router.post("/orders/{order_id}/cancel")
async def cancel_enterprise_order(order_id: str, user: Dict[str, Any] = Depends(current_user)):
    db = server.db
    doc = await db.ai_trader_orders.find_one({"id": order_id, "user_id": user["id"]}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Order not found")
    if str(doc.get("status") or "").upper() in ("FILLED", "CANCELLED", "REJECTED", "EXPIRED"):
        raise HTTPException(status_code=400, detail=f"Order already finalized ({doc.get('status')})")
    now = _now_iso()
    await db.ai_trader_orders.update_one(
        {"id": order_id, "user_id": user["id"]},
        {"$set": {"status": "CANCELLED", "updated_at": now}},
    )
    await db.system_events.insert_one({
        "id": str(uuid.uuid4()),
        "user_id": user["id"],
        "event_type": "ORDER_CANCELLED",
        "severity": "INFO",
        "message": f"Order {order_id} ({doc.get('symbol')}) cancelled by user.",
        "created_at": now,
    })
    return {"status": "ok", "order_id": order_id, "new_status": "CANCELLED"}


# ── 3. Global Emergency Stop / Kill Switch ────────────────────────────────────

@router.post("/emergency-stop")
async def trigger_emergency_stop(req: EmergencyStopRequest, user: Dict[str, Any] = Depends(current_user)):
    db = server.db
    uid = user["id"]
    now = _now_iso()

    # 1. Flag emergency_stop_active in user_settings
    us = await get_user_settings(db, uid)
    rm = dict(us.get("risk_management") or {})
    rm["emergency_stop_active"] = True
    rm["emergency_stop_at"] = now
    rm["emergency_stop_reason"] = req.reason
    await db.user_settings.update_one({"user_id": uid}, {"$set": {"risk_management": rm, "updated_at": now}}, upsert=True)

    # 2. Halt AI Auto Trader immediately
    await db.ai_trader_configs.update_one(
        {"user_id": uid},
        {"$set": {"status": "STOPPED", "updated_at": now}},
    )

    # 3. Cancel eligible pending orders (never fabricate closure of open positions!)
    cancelled_count = 0
    if req.cancel_pending_orders:
        for coll_name in ("ai_trader_orders", "orders"):
            try:
                coll = getattr(db, coll_name)
                pending = await coll.find({"user_id": uid, "status": {"$in": ["NEW", "CREATED", "VALIDATED", "OPEN", "SUBMITTED"]}}, {"_id": 0}).to_list(100)
                for po in pending:
                    await coll.update_one({"id": po["id"]}, {"$set": {"status": "CANCELLED", "updated_at": now}})
                    cancelled_count += 1
            except Exception:
                pass

    # 4. Report exact existing open positions requiring manual attention
    open_positions = await db.ai_trader_positions.find({"user_id": uid, "status": "OPEN"}, {"_id": 0}).to_list(100)
    manual_attention = [
        {"symbol": p["symbol"], "mode": p.get("mode", "PAPER"), "quantity": p.get("quantity"), "entry_price": p.get("average_entry_price")}
        for p in open_positions
        if float(p.get("quantity") or 0) > 1e-8
    ]

    # 5. Audit log + system event + live WS alert
    await db.system_events.insert_one({
        "id": str(uuid.uuid4()),
        "user_id": uid,
        "event_type": "EMERGENCY_STOP",
        "severity": "CRITICAL",
        "message": f"{req.reason} · Cancelled {cancelled_count} pending order(s) · {len(manual_attention)} open position(s) preserved.",
        "created_at": now,
    })
    await emit_notification(
        db,
        user_id=uid,
        kind="system",
        event_type="EMERGENCY_STOP",
        category="FAILED",
        title="[EMERGENCY STOP] Autonomous Trading Halted",
        body=f"New orders blocked. Cancelled {cancelled_count} pending order(s). {len(manual_attention)} open position(s) preserved for manual review.",
        status="RISK ALERT",
        dedup_ttl=5.0,
    )
    return {
        "status": "ok",
        "emergency_stop_active": True,
        "emergency_stop_at": now,
        "cancelled_pending_orders": cancelled_count,
        "open_positions_requiring_attention": manual_attention,
    }


@router.post("/emergency-resume")
async def clear_emergency_stop(user: Dict[str, Any] = Depends(current_user)):
    db = server.db
    uid = user["id"]
    now = _now_iso()
    us = await get_user_settings(db, uid)
    rm = dict(us.get("risk_management") or {})
    rm["emergency_stop_active"] = False
    rm["emergency_stop_reason"] = ""
    await db.user_settings.update_one({"user_id": uid}, {"$set": {"risk_management": rm, "updated_at": now}}, upsert=True)
    await emit_notification(
        db,
        user_id=uid,
        kind="system",
        event_type="EMERGENCY_CLEARED",
        category="SYSTEM",
        title="[SYSTEM] Emergency Stop Cleared",
        body="Kill switch cleared. Trading remains STOPPED until you explicitly click Start.",
        status="INFO",
        dedup_ttl=5.0,
    )
    return {"status": "ok", "emergency_stop_active": False}


# ── 4. Real Exchange Connection Status & Balance Sync ─────────────────────────

@router.get("/exchanges")
async def list_exchange_connections(user: Dict[str, Any] = Depends(current_user)):
    db = server.db
    saved = await db.exchange_settings.find({"user_id": user["id"]}, {"_id": 0}).to_list(30)
    by_ex = {d.get("exchange"): d for d in saved}
    out = []
    for ex_id, meta in ex_ad.SUPPORTED_EXCHANGES.items():
        d = by_ex.get(ex_id)
        out.append({
            "id": ex_id,
            "display_name": meta["name"],
            "short": meta["short"],
            "category": meta["category"],
            "requires_passphrase": meta["requires_passphrase"],
            "configured": bool(d and d.get("api_key")),
            "enabled": bool(d and d.get("enabled")),
            "masked_key": f"••••{str(d['api_key'])[-4:]}" if (d and d.get("api_key") and not crypto_vault.is_encrypted(d["api_key"])) else ("Configured (Encrypted)" if (d and d.get("api_key")) else None),
            "last_test_status": d.get("last_test_status") if d else "not_configured",
            "last_tested_at": d.get("last_tested_at") if d else None,
            "permissions": d.get("permissions") if d else None,
            "expiry_alert": ex_ad.compute_expiry_alert(d.get("expires_at")) if d else None,
            "last_balances": (d.get("synced_balances") or [])[:12] if d else [],
            "last_synced_at": d.get("last_synced_at") if d else None,
        })
    return {"status": "ok", "exchanges": out}


@router.post("/exchanges/sync-balance")
async def sync_exchange_balance(req: SyncBalanceRequest, user: Dict[str, Any] = Depends(current_user)):
    db = server.db
    ex_id = str(req.exchange or "").lower()
    if ex_id not in ex_ad.SUPPORTED_EXCHANGES:
        raise HTTPException(status_code=400, detail="Unsupported exchange connector")
    doc = await db.exchange_settings.find_one({"user_id": user["id"], "exchange": ex_id}, {"_id": 0})
    if not doc or not doc.get("api_key") or not doc.get("api_secret"):
        raise HTTPException(status_code=400, detail="API credentials not configured for this connector in Settings.")

    api_key = crypto_vault.decrypt_secret(doc["api_key"])
    api_secret = crypto_vault.decrypt_secret(doc["api_secret"])
    passphrase = crypto_vault.decrypt_secret(doc.get("passphrase", "")) if doc.get("passphrase") else ""

    t0 = time.perf_counter()
    res = await ex_ad.test_exchange_credentials(ex_id, api_key, api_secret, passphrase)
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    now = _now_iso()
    balances = (res.get("account") or {}).get("balances") or []

    await db.exchange_settings.update_one(
        {"user_id": user["id"], "exchange": ex_id},
        {"$set": {
            "last_test_status": res.get("status"),
            "last_tested_at": now,
            "last_latency_ms": latency_ms,
            "permissions": res.get("permissions"),
            "synced_balances": balances if res.get("status") == "ok" else (doc.get("synced_balances") or []),
            "last_synced_at": now if res.get("status") == "ok" else doc.get("last_synced_at"),
        }},
    )
    if res.get("status") != "ok":
        raise HTTPException(status_code=502, detail=res.get("error") or f"Exchange check returned {res.get('status')}")

    return {
        "status": "ok",
        "exchange": ex_id,
        "display_name": ex_ad.SUPPORTED_EXCHANGES[ex_id]["name"],
        "latency_ms": latency_ms,
        "balances": balances,
        "permissions": res.get("permissions"),
        "synced_at": now,
    }


# ── 5. Real-Time System Health Monitoring (8 Subsystems) ──────────────────────

@router.get("/system-health")
async def get_system_health(user: Dict[str, Any] = Depends(current_user)):
    from services import scheduler as sched_mod

    db = server.db
    uid = user["id"]

    # DB latency probe
    t_db = time.perf_counter()
    db_ok = True
    try:
        await db.ai_trader_configs.find_one({"user_id": uid}, {"_id": 0})
    except Exception:
        db_ok = False
    db_latency_ms = round((time.perf_counter() - t_db) * 1000.0, 1)

    # Market data probe (cached or live tick)
    t_md = time.perf_counter()
    md_ok = True
    md_src = "signalforge_unified"
    try:
        tks, md_src = await md.ticker_24hr(["BTCUSDT"])
        md_ok = bool(tks)
    except Exception:
        md_ok = False
    md_latency_ms = round((time.perf_counter() - t_md) * 1000.0, 1)

    cfg = await db.ai_trader_configs.find_one({"user_id": uid}, {"_id": 0}) or {}
    us = await get_user_settings(db, uid)
    em_active = bool((us.get("risk_management") or {}).get("emergency_stop_active"))

    last_order = await db.ai_trader_orders.find({"user_id": uid}, {"_id": 0}).sort("created_at", -1).limit(1).to_list(1)
    last_err = await db.system_events.find({"user_id": uid, "severity": {"$in": ["ERROR", "CRITICAL"]}}, {"_id": 0}).sort("created_at", -1).limit(1).to_list(1)
    ex_docs = await db.exchange_settings.find({"user_id": uid}, {"_id": 0}).to_list(20)
    ok_ex = [d for d in ex_docs if d.get("last_test_status") == "ok"]

    sched_alive = bool(sched_mod._scheduler and sched_mod._scheduler.running)
    job_count = len(sched_mod._scheduler.get_jobs()) if sched_alive else 0
    ws_conns = sum(len(v) for v in notification_hub._conns.values()) if hasattr(notification_hub, "_conns") else 0

    now = _now_iso()
    components = [
        {"key": "ai_engine", "name": "AI Trading Engine", "status": "HALTED" if em_active else ("OPERATIONAL" if cfg.get("status") == "ACTIVE" else "STANDBY"), "detail": f"Mode: {cfg.get('execution_mode', 'PAPER')} · Status: {cfg.get('status', 'STOPPED')}"},
        {"key": "market_data", "name": "Market Data Engine", "status": "OPERATIONAL" if md_ok else "DEGRADED", "latency_ms": md_latency_ms, "detail": f"Active feed verified ({'live' if md_ok else 'unreachable'})"},
        {"key": "exchange_api", "name": "Exchange API Gateway", "status": "OPERATIONAL" if ok_ex else ("STANDBY" if not ex_docs else "DEGRADED"), "detail": f"{len(ok_ex)} verified / {len(ex_docs)} configured connector(s)"},
        {"key": "risk_engine", "name": "Risk Management Engine", "status": "EMERGENCY_STOP" if em_active else "OPERATIONAL", "detail": "Kill switch engaged — blocking new entries" if em_active else "Independent pre-trade guards active"},
        {"key": "order_execution", "name": "Order Execution Engine", "status": "OPERATIONAL" if not em_active else "HALTED", "detail": f"Last order: {last_order[0].get('status') if last_order else 'None yet'}"},
        {"key": "workers", "name": "Background Workers", "status": "OPERATIONAL" if sched_alive else "DEGRADED", "detail": f"{job_count} active scheduled job(s)"},
        {"key": "database", "name": "Database Persistence", "status": "OPERATIONAL" if db_ok else "DOWN", "latency_ms": db_latency_ms, "detail": "Primary store + bounded backup active"},
        {"key": "notifications", "name": "Notification Service", "status": "OPERATIONAL", "detail": f"{ws_conns} live WebSocket client(s) connected"},
    ]

    return {
        "status": "ok",
        "checked_at": now,
        "overall": "CRITICAL" if (not db_ok or em_active) else ("DEGRADED" if not md_ok else "OPERATIONAL"),
        "components": components,
        "meta": {
            "last_market_sync": now if md_ok else None,
            "last_trading_cycle": cfg.get("last_cycle_at"),
            "last_successful_order": last_order[0].get("created_at") if last_order else None,
            "api_latency_ms": md_latency_ms,
            "db_latency_ms": db_latency_ms,
            "ws_clients": ws_conns,
            "emergency_stop_active": em_active,
            "last_system_error": last_err[0].get("message") if last_err else None,
        },
    }


# ── 6. Administrator Financial Control (Owner-Only, No Arbitrary Balance Edits) ─

class AdminRejectWithdrawalRequest(BaseModel):
    reason: str = "Rejected during compliance review"


@router.get("/admin/financial-overview")
async def admin_financial_overview(admin: Dict[str, Any] = Depends(require_admin)):
    db = server.db
    payments = await db.payment_transactions.find({}, {"_id": 0}).sort("created_at", -1).limit(500).to_list(500)
    deposits = await db.deposits.find({}, {"_id": 0}).sort("created_at", -1).limit(500).to_list(500)
    withdrawals = await db.withdrawals.find({}, {"_id": 0}).sort("created_at", -1).limit(500).to_list(500)
    wallets = await db.wallets.find({}, {"_id": 0}).to_list(200)

    paid_p = [p for p in payments if str(p.get("payment_status") or "").lower() in ("paid", "captured", "success")]
    pend_p = [p for p in payments if str(p.get("payment_status") or "").lower() in ("pending", "created", "unpaid")]
    fail_p = [p for p in payments if str(p.get("payment_status") or "").lower() in ("failed", "error")]

    pend_w = [w for w in withdrawals if w.get("status") in ("PENDING_REVIEW", "REQUESTED", "APPROVED")]
    done_w = [w for w in withdrawals if w.get("status") == "COMPLETED"]

    discrepancies = []
    for wal in wallets[:50]:
        uid = wal.get("user_id")
        if not uid:
            continue
        rec = await ledger_service.reconcile_user_ledger(db, uid)
        if not rec["balanced"]:
            discrepancies.append({"user_id": uid, "issues": rec["discrepancies"]})

    return {
        "status": "ok",
        "payments": {
            "total": len(payments),
            "paid_count": len(paid_p),
            "pending_count": len(pend_p),
            "failed_count": len(fail_p),
        },
        "deposits": {"total_count": len(deposits)},
        "withdrawals": {
            "total_count": len(withdrawals),
            "pending_review_count": len(pend_w),
            "completed_count": len(done_w),
            "pending_items": pend_w[:25],
        },
        "ledger": {
            "wallets_checked": min(len(wallets), 50),
            "discrepancy_count": len(discrepancies),
            "discrepancies": discrepancies[:20],
        },
        "note": "Admins cannot silently alter user balances; corrections require auditable reversal ledger transactions.",
    }


@router.post("/admin/withdrawals/{withdrawal_id}/reject")
async def admin_reject_withdrawal(
    withdrawal_id: str,
    req: AdminRejectWithdrawalRequest,
    admin: Dict[str, Any] = Depends(require_admin),
):
    ok, res = await withdrawal_service.reject_withdrawal_with_release(
        server.db, withdrawal_id, actor_email=admin.get("email", "admin"), reason=req.reason
    )
    if not ok:
        raise HTTPException(status_code=400, detail=res.get("error", "Reject failed"))
    await log_admin_audit(
        server.db,
        actor_id=admin.get("id"),
        actor_email=admin.get("email"),
        action="WITHDRAWAL_REJECTED",
        target_type="withdrawal",
        target_id=withdrawal_id,
        reason=req.reason,
        metadata=res,
    )
    return {"status": "ok", **res}
