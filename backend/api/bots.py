"""AI auto-trading bot CRUD, analytics, risk controls, emergency stop & filtered history."""
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from services import market_data as md
from services import scheduler as sched
from services.auth import current_user
from services.bot_runner import compute_bot_status, resolve_trading_mode, run_bot_once
from services.entitlements import enforce_bot_quota, enforce_testnet
from services.notifications import emit_notification

router = APIRouter(prefix="/bots", tags=["bots"])


def _db():
    from server import db as _database
    return _database


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


class BotCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    symbol: str = Field("BTCUSDT", min_length=3, max_length=24)
    timeframe: str = Field("1h")
    model: str = Field("claude", description="claude | gemini")
    interval_minutes: int = Field(60, ge=1, le=1440, description="How often the bot runs")
    size_usd: float = Field(100.0, gt=0)
    min_confidence: float = Field(0.65, ge=0.0, le=1.0)
    allow_actions: List[str] = Field(default_factory=lambda: ["BUY", "SELL"])
    use_testnet: bool = False
    trading_mode: str = Field("paper", description="paper | testnet | live")
    live_authorized: bool = False
    max_daily_loss: float = Field(500.0, ge=0)
    max_trade_amount: Optional[float] = Field(None, gt=0)
    max_open_positions: int = Field(5, ge=1, le=50)
    stop_loss_pct: float = Field(2.0, ge=0.1, le=50.0)
    take_profit_pct: float = Field(4.0, ge=0.1, le=200.0)
    max_capital_allocation: float = Field(10_000.0, gt=0)
    max_consecutive_failures: int = Field(5, ge=1, le=50)
    active: bool = False


class BotUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=60)
    symbol: Optional[str] = None
    timeframe: Optional[str] = None
    model: Optional[str] = None
    interval_minutes: Optional[int] = Field(None, ge=1, le=1440)
    size_usd: Optional[float] = Field(None, gt=0)
    min_confidence: Optional[float] = Field(None, ge=0.0, le=1.0)
    allow_actions: Optional[List[str]] = None
    use_testnet: Optional[bool] = None
    trading_mode: Optional[str] = None
    live_authorized: Optional[bool] = None
    max_daily_loss: Optional[float] = Field(None, ge=0)
    max_trade_amount: Optional[float] = Field(None, gt=0)
    max_open_positions: Optional[int] = Field(None, ge=1, le=50)
    stop_loss_pct: Optional[float] = Field(None, ge=0.1, le=50.0)
    take_profit_pct: Optional[float] = Field(None, ge=0.1, le=200.0)
    max_capital_allocation: Optional[float] = Field(None, gt=0)
    max_consecutive_failures: Optional[int] = Field(None, ge=1, le=50)
    active: Optional[bool] = None


def _serialize(bot: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: v for k, v in bot.items() if k != "_id"}
    out["trading_mode"] = resolve_trading_mode(out)
    out["status"] = compute_bot_status(out)
    out["next_run_at"] = sched.get_job_next_run(out["id"]) if out.get("active") and not out.get("emergency_stopped") else None
    return out


async def _validate_live_mode(db, user_id: str, live_authorized: bool):
    from services.trading_account_service import check_live_trading_allowed
    ok, _st, reason = await check_live_trading_allowed(db, user_id)
    if not ok:
        raise HTTPException(status_code=403, detail=reason)
    if not live_authorized:
        raise HTTPException(
            status_code=400,
            detail="Explicit user authorization is required before enabling live trading.",
        )
    creds = await db.exchange_settings.find_one({"user_id": user_id, "exchange": "binance_spot"}, {"_id": 0})
    if not creds or creds.get("last_test_status") != "ok":
        raise HTTPException(
            status_code=400,
            detail="Verify your Spot exchange API credentials in Settings before switching a bot to Live mode.",
        )


def _compute_metrics_from_trades(trades: List[Dict[str, Any]], unrealized_pnl: float = 0.0) -> Dict[str, Any]:
    sells = [t for t in trades if str(t.get("side") or "").upper() == "SELL"]
    pnls = [float(t.get("realized_pnl") or 0.0) for t in sells]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    realized = round(sum(pnls), 2)
    win_rate = round((len(wins) / len(sells)) * 100.0, 1) if sells else 0.0
    avg_ret = round(sum(pnls) / len(sells), 2) if sells else 0.0

    # Equity curve & max drawdown strictly from chronological realized trades
    sorted_sells = sorted(sells, key=lambda t: str(t.get("created_at") or ""))
    cum = 0.0
    peak = 0.0
    max_dd = 0.0
    pnl_series = []
    for t in sorted_sells:
        cum = round(cum + float(t.get("realized_pnl") or 0.0), 4)
        peak = max(peak, cum)
        dd = peak - cum
        max_dd = max(max_dd, dd)
        pnl_series.append({
            "at": t.get("created_at"),
            "label": str(t.get("created_at") or "")[5:16].replace("T", " "),
            "pnl": round(cum, 2),
            "trade_pnl": round(float(t.get("realized_pnl") or 0.0), 2),
        })

    return {
        "total_trades": len(trades),
        "closed_trades": len(sells),
        "winning_trades": len(wins),
        "losing_trades": len(losses),
        "win_rate": win_rate,
        "realized_pnl": realized,
        "unrealized_pnl": round(unrealized_pnl, 2),
        "max_drawdown": round(max_dd, 2),
        "avg_trade_return": avg_ret,
        "pnl_series": pnl_series,
    }


@router.get("")
async def list_bots(user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    docs = await db.bots.find({"user_id": user["id"]}, {"_id": 0}).sort("created_at", -1).to_list(200)
    trades = await db.trades.find({"user_id": user["id"], "source": "bot"}, {"_id": 0}).to_list(1000)

    enriched = []
    for d in docs:
        item = _serialize(d)
        bid = item["id"]
        b_trades = [t for t in trades if t.get("bot_id") == bid]
        sells = [t for t in b_trades if str(t.get("side") or "").upper() == "SELL"]
        item["total_trades"] = len(b_trades)
        item["realized_pnl"] = round(sum(float(t.get("realized_pnl") or 0.0) for t in sells), 2)
        enriched.append(item)
    return {"bots": enriched}


@router.post("")
async def create_bot(req: BotCreate, user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    if req.model not in {"claude", "gemini"}:
        raise HTTPException(status_code=400, detail="model must be 'claude' or 'gemini'")
    if req.timeframe not in {"1m", "5m", "15m", "30m", "1h", "4h", "1d"}:
        raise HTTPException(status_code=400, detail="Unsupported timeframe")
    if not req.allow_actions:
        raise HTTPException(status_code=400, detail="Allow at least BUY or SELL")

    mode = str(req.trading_mode or ("testnet" if req.use_testnet else "paper")).lower()
    if mode not in {"paper", "testnet", "live"}:
        raise HTTPException(status_code=400, detail="trading_mode must be paper, testnet, or live")
    if mode == "testnet" or req.use_testnet:
        mode = "testnet"
        await enforce_testnet(db, user["id"])
    elif mode == "live":
        await _validate_live_mode(db, user["id"], req.live_authorized)

    await enforce_bot_quota(db, user["id"])
    data = req.model_dump()
    data["symbol"] = req.symbol.strip().upper()
    data["trading_mode"] = mode
    data["use_testnet"] = mode == "testnet"
    if data.get("max_trade_amount") is None:
        data["max_trade_amount"] = max(data["size_usd"], 500.0)

    now = _now_iso()
    doc = {
        "id": str(uuid.uuid4()),
        "user_id": user["id"],
        **data,
        "consecutive_failures": 0,
        "emergency_stopped": False,
        "created_at": now,
        "updated_at": now,
    }
    await db.bots.insert_one(dict(doc))
    if doc["active"]:
        sched.schedule_bot(doc)
    return _serialize(doc)


@router.patch("/{bot_id}")
async def update_bot(bot_id: str, req: BotUpdate, user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    existing = await db.bots.find_one({"id": bot_id, "user_id": user["id"]}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Bot not found")

    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update")
    if "model" in updates and updates["model"] not in {"claude", "gemini"}:
        raise HTTPException(status_code=400, detail="model must be 'claude' or 'gemini'")
    if "symbol" in updates:
        updates["symbol"] = str(updates["symbol"]).strip().upper()
    if "trading_mode" in updates:
        mode = str(updates["trading_mode"]).lower()
        if mode not in {"paper", "testnet", "live"}:
            raise HTTPException(status_code=400, detail="trading_mode must be paper, testnet, or live")
        if mode == "testnet":
            await enforce_testnet(db, user["id"])
        elif mode == "live":
            await _validate_live_mode(db, user["id"], bool(updates.get("live_authorized") or existing.get("live_authorized")))
        updates["trading_mode"] = mode
        updates["use_testnet"] = mode == "testnet"
    elif updates.get("use_testnet") is True:
        await enforce_testnet(db, user["id"])
        updates["trading_mode"] = "testnet"
    elif updates.get("use_testnet") is False and resolve_trading_mode(existing) == "testnet":
        updates["trading_mode"] = "paper"

    if updates.get("active") is True:
        # Explicit user resume clears emergency stop & failure counter
        updates["emergency_stopped"] = False
        updates["consecutive_failures"] = 0

    updates["updated_at"] = _now_iso()
    await db.bots.update_one({"id": bot_id, "user_id": user["id"]}, {"$set": updates})
    bot = await db.bots.find_one({"id": bot_id}, {"_id": 0})

    if bot.get("active") and not bot.get("emergency_stopped"):
        sched.schedule_bot(bot)
    else:
        sched.unschedule_bot(bot_id)

    if "active" in updates:
        try:
            is_on = bool(bot.get("active"))
            await emit_notification(
                db,
                user_id=user["id"],
                kind="system",
                event_type="BOT_STARTED" if is_on else "BOT_STOPPED",
                category="SYSTEM",
                symbol=bot.get("symbol"),
                title=f"[BOT {'RESUMED' if is_on else 'PAUSED'}] {bot.get('name')}",
                body=f"Scheduled trading bot for {bot.get('symbol')} ({bot.get('timeframe')}) is now {'RUNNING' if is_on else 'PAUSED'}.",
                status="INFO",
                payload={"bot_id": bot_id, "active": is_on},
            )
        except Exception:
            pass
    return _serialize(bot)


@router.post("/emergency-stop")
async def emergency_stop_all_bots(user: Dict[str, Any] = Depends(current_user)):
    """Immediately stop & unschedule all user bots and cancel eligible pending bot orders."""
    db = _db()
    uid = user["id"]
    bots = await db.bots.find({"user_id": uid}, {"_id": 0}).to_list(200)
    now = _now_iso()
    for b in bots:
        sched.unschedule_bot(b["id"])
    await db.bots.update_many(
        {"user_id": uid},
        {"$set": {"active": False, "emergency_stopped": True, "updated_at": now}},
    )
    cancelled_orders = 0
    try:
        r = await db.ai_trader_orders.update_many(
            {"user_id": uid, "status": "PENDING"},
            {"$set": {"status": "CANCELLED", "error": "Cancelled by Bots Emergency Stop", "updated_at": now}},
        )
        cancelled_orders = int(getattr(r, "modified_count", 0) or 0)
    except Exception:
        pass
    await emit_notification(
        db,
        user_id=uid,
        kind="system",
        event_type="EMERGENCY_STOP",
        category="FAILED",
        title="[EMERGENCY STOP] All AI Trading Bots Halted",
        body=f"Stopped {len(bots)} bot(s) and cancelled {cancelled_orders} pending order(s). Open positions remain unchanged for manual review.",
        status="RISK ALERT",
        dedup_ttl=2.0,
    )
    return {"status": "ok", "bots_stopped": len(bots), "pending_orders_cancelled": cancelled_orders}


@router.post("/{bot_id}/emergency-stop")
async def emergency_stop_single_bot(bot_id: str, user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    bot = await db.bots.find_one({"id": bot_id, "user_id": user["id"]}, {"_id": 0})
    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")
    sched.unschedule_bot(bot_id)
    now = _now_iso()
    await db.bots.update_one(
        {"id": bot_id, "user_id": user["id"]},
        {"$set": {"active": False, "emergency_stopped": True, "updated_at": now}},
    )
    updated = await db.bots.find_one({"id": bot_id}, {"_id": 0})
    await emit_notification(
        db,
        user_id=user["id"],
        kind="system",
        event_type="BOT_EMERGENCY_STOP",
        category="FAILED",
        symbol=bot.get("symbol"),
        title=f"[EMERGENCY STOP] {bot.get('name')} Halted",
        body="New scheduled and manual orders blocked. Existing open positions remain open for review.",
        status="RISK ALERT",
        dedup_ttl=2.0,
    )
    return {"status": "ok", "bot": _serialize(updated)}


@router.delete("/{bot_id}")
async def delete_bot(bot_id: str, user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    bot = await db.bots.find_one({"id": bot_id, "user_id": user["id"]}, {"_id": 0})
    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")
    # Safely deactivate & unschedule first before removing bot config (trades history preserved)
    sched.unschedule_bot(bot_id)
    await db.bots.delete_one({"id": bot_id, "user_id": user["id"]})
    try:
        await emit_notification(
            db,
            user_id=user["id"],
            kind="system",
            event_type="BOT_DELETED",
            category="SYSTEM",
            symbol=bot.get("symbol"),
            title=f"[BOT DELETED] {bot.get('name')}",
            body="Bot deactivated and removed. Historical trade records remain preserved.",
            status="INFO",
        )
    except Exception:
        pass
    return {"status": "ok"}


@router.post("/{bot_id}/run")
async def run_bot_now(bot_id: str, user: Dict[str, Any] = Depends(current_user)):
    db = _db()
    bot = await db.bots.find_one({"id": bot_id, "user_id": user["id"]}, {"_id": 0})
    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")
    result = await run_bot_once(db, bot, manual=True)
    return {k: v for k, v in result.items() if k != "_id"}


@router.get("/{bot_id}/analytics")
async def bot_analytics(bot_id: str, user: Dict[str, Any] = Depends(current_user)):
    """Real computed performance analytics, open positions & latest 5-Agent breakdown (Paper vs Live separated)."""
    db = _db()
    bot = await db.bots.find_one({"id": bot_id, "user_id": user["id"]}, {"_id": 0})
    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")

    runs = await db.bot_runs.find({"bot_id": bot_id}, {"_id": 0}).sort("created_at", -1).limit(200).to_list(200)
    all_trades = await db.trades.find({"user_id": user["id"], "source": "bot", "bot_id": bot_id}, {"_id": 0}).sort("created_at", -1).to_list(500)
    paper_trades = [t for t in all_trades if str(t.get("environment") or "PAPER").upper() == "PAPER"]
    live_trades = [t for t in all_trades if str(t.get("environment") or "").upper() in ("LIVE", "TESTNET")]

    # Open positions (live price lookup for accurate unrealized P&L)
    raw_pos = await db.positions.find({"user_id": user["id"]}, {"_id": 0}).to_list(50)
    bot_positions = [p for p in raw_pos if float(p.get("quantity") or 0.0) > 0 and (p.get("bot_id") == bot_id or p.get("symbol") == bot.get("symbol"))]
    unrealized_total = 0.0
    enriched_pos = []
    for p in bot_positions:
        sym = str(p.get("symbol") or "").upper()
        qty = float(p.get("quantity") or 0.0)
        avg = float(p.get("avg_price") or 0.0)
        cur_px = avg
        try:
            tks, _ = await md.ticker_24hr([sym])
            if tks and float(tks[0].get("lastPrice") or 0.0) > 0:
                cur_px = float(tks[0]["lastPrice"])
        except Exception:
            pass
        upnl = (cur_px - avg) * qty
        unrealized_total += upnl
        enriched_pos.append({
            "symbol": sym,
            "quantity": qty,
            "avg_price": avg,
            "current_price": cur_px,
            "unrealized_pnl": round(upnl, 2),
            "environment": p.get("environment", "PAPER"),
            "belongs_to_bot": p.get("bot_id") == bot_id,
        })

    # Daily activity buckets strictly from real stored bot_runs
    by_day: Dict[str, Dict[str, Any]] = {}
    for r in runs:
        day = str(r.get("created_at") or "")[:10]
        if not day:
            continue
        bucket = by_day.setdefault(day, {"day": day, "executed": 0, "skipped": 0, "error": 0})
        st = r.get("status")
        if st in ("executed", "skipped", "error"):
            bucket[st] += 1
    activity_series = [by_day[k] for k in sorted(by_day.keys())[-14:]]

    return {
        "bot": _serialize(bot),
        "paper": _compute_metrics_from_trades(paper_trades, unrealized_pnl=unrealized_total),
        "live": _compute_metrics_from_trades(live_trades, unrealized_pnl=0.0),
        "open_positions": enriched_pos,
        "activity_series": activity_series,
        "total_runs": len(runs),
        "latest_run": runs[0] if runs else None,
    }


@router.get("/{bot_id}/runs")
async def bot_run_history(
    bot_id: str,
    user: Dict[str, Any] = Depends(current_user),
    limit: int = Query(50, ge=1, le=200),
    page: int = Query(1, ge=1),
    page_size: int = Query(15, ge=1, le=100),
    action: Optional[str] = Query(None, description="BUY | SELL | HOLD | NO_TRADE"),
    status: Optional[str] = Query(None, description="executed | skipped | error"),
    mode: Optional[str] = Query(None, description="paper | testnet | live"),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    sort: str = Query("desc", description="asc | desc"),
):
    db = _db()
    bot = await db.bots.find_one({"id": bot_id, "user_id": user["id"]}, {"_id": 0})
    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")

    all_runs = await db.bot_runs.find({"bot_id": bot_id}, {"_id": 0}).sort("created_at", -1).limit(500).to_list(500)
    filtered = all_runs

    if status and status.lower() != "all":
        filtered = [r for r in filtered if str(r.get("status") or "").lower() == status.lower()]
    if mode and mode.lower() != "all":
        m = mode.lower()
        filtered = [
            r for r in filtered
            if (
                str(r.get("execution_mode") or ("TESTNET" if bot.get("use_testnet") else "PAPER")).lower() == m
                or (m == "live" and str(r.get("execution_mode") or "").lower() in ("live", "testnet"))
            )
        ]
    if action and action.upper() != "ALL":
        a_u = action.upper()
        if a_u in ("NO_TRADE", "NO TRADE"):
            filtered = [r for r in filtered if str((r.get("decision_engine") or {}).get("verdict") or "").upper() == "NO TRADE" or str((r.get("signal") or {}).get("action") or "").upper() == "HOLD"]
        else:
            filtered = [r for r in filtered if str((r.get("signal") or {}).get("action") or "").upper() == a_u]
    if date_from:
        filtered = [r for r in filtered if str(r.get("created_at") or "")[:10] >= date_from]
    if date_to:
        filtered = [r for r in filtered if str(r.get("created_at") or "")[:10] <= date_to]

    if sort.lower() == "asc":
        filtered.sort(key=lambda r: str(r.get("created_at") or ""))
    else:
        filtered.sort(key=lambda r: str(r.get("created_at") or ""), reverse=True)

    total = len(filtered)
    start = (page - 1) * page_size
    page_items = filtered[start : start + page_size] if limit == 50 else filtered[:limit]
    trades_count = await db.trades.count_documents({"user_id": user["id"], "source": "bot", "bot_id": bot_id})
    return {
        "bot": _serialize(bot),
        "runs": page_items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_bot_trades": trades_count,
    }
