"""Independent Paper Trading Environment API — /api/paper/*.

Strictly isolated from LIVE trading balances, orders, positions, history, and P&L:
- Simulated account balance (`starting_cash` + `total_deposited` tracked accurately so demo deposits NEVER inflate P&L)
- Live market feeds (with transparent feed source)
- Simulated order execution (`MARKET` / `LIMIT`)
- Simulated transaction fees (0.10% per side)
- Independent holdings & portfolio
- Independent trade history (strictly excludes `LIVE` and `TESTNET` rows)
- Independent realized, unrealized, net, and daily simulated P&L
"""
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from services import market_data as md
from services.auth import optional_user
from services.entitlements import enforce_testnet

router = APIRouter(prefix="/paper", tags=["paper"])

STARTING_CASH = 1_000_000.0  # Default simulated USD balance
FEE_RATE = 0.001  # 0.10% simulated taker fee

_NON_PAPER_SOURCES = {"binance_testnet", "AI_TRADER_LIVE", "live", "exchange_live"}
_NON_PAPER_ENVS = {"LIVE", "TESTNET"}


def _db():
    from server import db as _database
    return _database


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _is_paper_trade(t: Dict[str, Any]) -> bool:
    env = str(t.get("environment") or "").upper()
    if env in _NON_PAPER_ENVS:
        return False
    if env == "PAPER":
        return True
    src = str(t.get("source") or "").strip()
    if src in _NON_PAPER_SOURCES or src.upper().endswith("_LIVE"):
        return False
    return True


def _is_paper_position(pos: Dict[str, Any]) -> bool:
    env = str(pos.get("environment") or "").upper()
    return env not in _NON_PAPER_ENVS


class PlaceOrderRequest(BaseModel):
    symbol: str = Field(..., description="e.g. BTCUSDT")
    side: str = Field(..., description="BUY | SELL")
    order_type: str = Field("MARKET", description="MARKET | LIMIT")
    limit_price: Optional[float] = Field(None, gt=0)
    quantity: Optional[float] = None
    quote_amount: Optional[float] = None  # USD amount to spend
    use_testnet: bool = Field(False, description="If true, routes to isolated TESTNET environment (never mixes into PAPER ledger)")


class AddFundsRequest(BaseModel):
    amount: float = Field(1_000_000.0, gt=0, description="Simulated demo cash to add (tracked in total_deposited, never counted as profit)")


async def _ensure_portfolio(user_id: str) -> Dict[str, Any]:
    doc = await _db().portfolios.find_one({"user_id": user_id}, {"_id": 0})
    if doc:
        updates: Dict[str, Any] = {}
        if float(doc.get("cash", 0)) == 0.0:
            try:
                all_t = await _db().trades.find({"user_id": user_id}, {"_id": 0}).to_list(20)
                paper_t = [t for t in all_t if _is_paper_trade(t)]
                if len(paper_t) == 0:
                    doc["cash"] = STARTING_CASH
                    doc["total_deposited"] = STARTING_CASH
                    updates["cash"] = STARTING_CASH
                    updates["total_deposited"] = STARTING_CASH
            except Exception:
                pass
        if doc.get("total_deposited") is None:
            doc["total_deposited"] = float(doc.get("starting_cash") or STARTING_CASH)
            updates["total_deposited"] = doc["total_deposited"]
        if doc.get("environment") != "PAPER":
            doc["environment"] = "PAPER"
            updates["environment"] = "PAPER"
        if updates:
            await _db().portfolios.update_one({"user_id": user_id}, {"$set": updates})
        return doc

    doc = {
        "user_id": user_id,
        "environment": "PAPER",
        "cash": STARTING_CASH,
        "starting_cash": STARTING_CASH,
        "total_deposited": STARTING_CASH,
        "total_fees": 0.0,
        "realized_pnl": 0.0,
        "created_at": _now_iso(),
    }
    await _db().portfolios.insert_one(dict(doc))
    return doc


async def _current_price_with_source(symbol: str):
    df, src = await md.get_klines(symbol, "1m", 5)
    if df is None or df.empty:
        raise HTTPException(status_code=502, detail=f"Unable to price {symbol}")
    raw_price = float(df.iloc[-1]["close"])
    if str(symbol).upper().endswith("INR"):
        fx = await md.get_usdt_inr_rate()
        return raw_price / fx, src
    return raw_price, src


async def _current_price(symbol: str) -> float:
    px, _ = await _current_price_with_source(symbol)
    return px


@router.get("/portfolio")
async def portfolio(user: Optional[Dict[str, Any]] = Depends(optional_user)):
    user_id = user["id"] if user else "demo-user"
    p = await _ensure_portfolio(user_id)
    raw_positions = await _db().positions.find({"user_id": user_id}, {"_id": 0}).to_list(200)
    positions = [pos for pos in raw_positions if _is_paper_position(pos)]

    # Recompute exact independent simulated metrics from PAPER-only trades
    raw_trades = await _db().trades.find({"user_id": user_id}, {"_id": 0}).sort("created_at", -1).limit(500).to_list(500)
    paper_trades = [t for t in raw_trades if _is_paper_trade(t)]
    today_utc = datetime.now(tz=timezone.utc).strftime("%Y-%m-%d")

    total_fees = round(sum(float(t.get("fee") or 0.0) for t in paper_trades), 4)
    realized_pnl = round(sum(float(t.get("realized_pnl") or 0.0) for t in paper_trades if str(t.get("side") or "").upper() == "SELL"), 4)
    daily_realized = round(
        sum(
            float(t.get("realized_pnl") or 0.0)
            for t in paper_trades
            if str(t.get("side") or "").upper() == "SELL" and str(t.get("created_at") or "").startswith(today_utc)
        ),
        4,
    )

    holdings: List[Dict[str, Any]] = []
    total_position_value = 0.0
    unrealized = 0.0
    feed_source = "live_feed"
    for pos in positions:
        qty = float(pos.get("quantity", 0))
        if qty <= 0.000001:
            continue
        avg_p = float(pos.get("avg_price") or pos.get("average_entry_price") or pos.get("avg_buy_price") or pos.get("price") or 0.0)
        try:
            price, src = await _current_price_with_source(pos.get("symbol", "BTCUSDT"))
            feed_source = src
        except Exception:
            price = avg_p
        if price <= 0:
            price = avg_p

        value = round(qty * price, 4)
        pnl = round((price - avg_p) * qty, 4) if avg_p else 0.0
        pnl_pct = round(((price / avg_p - 1) * 100), 2) if avg_p > 0 else 0.0
        total_position_value += value
        unrealized += pnl
        holdings.append({
            "symbol": pos.get("symbol", "BTCUSDT"),
            "environment": "PAPER",
            "quantity": qty,
            "avg_price": avg_p,
            "average_entry_price": avg_p,
            "current_price": price,
            "market_value": value,
            "unrealized_pnl": pnl,
            "unrealized_pnl_pct": pnl_pct,
        })

    cash_val = float(p.get("cash", 0.0))
    total_deposited = float(p.get("total_deposited") or p.get("starting_cash") or STARTING_CASH)
    equity = round(cash_val + total_position_value, 2)
    # Simulated P&L relative to actual demo deposits (never inflated by +Add Demo Cash!)
    net_pnl = round(equity - total_deposited, 2)
    net_pnl_pct = round((net_pnl / total_deposited) * 100.0, 2) if total_deposited > 0 else 0.0
    daily_pnl = round(daily_realized + unrealized, 2)

    return {
        "user_id": user_id,
        "environment": "PAPER",
        "is_simulated": True,
        "fee_rate": FEE_RATE,
        "fee_rate_pct": round(FEE_RATE * 100.0, 2),
        "data_feed_source": feed_source,
        "cash": round(cash_val, 2),
        "starting_cash": float(p.get("starting_cash") or STARTING_CASH),
        "total_deposited": round(total_deposited, 2),
        "holdings": holdings,
        "positions_value": round(total_position_value, 2),
        "equity": equity,
        "realized_pnl": round(realized_pnl, 2),
        "unrealized_pnl": round(unrealized, 2),
        "total_fees": round(total_fees, 2),
        "daily_pnl": daily_pnl,
        "total_pnl": net_pnl,
        "total_pnl_pct": net_pnl_pct,
        "trade_count": len(paper_trades),
    }


@router.post("/order")
async def place_order(req: PlaceOrderRequest, user: Optional[Dict[str, Any]] = Depends(optional_user)):
    user_id = user["id"] if user else "demo-user"
    side = req.side.upper()
    if side not in {"BUY", "SELL"}:
        raise HTTPException(status_code=400, detail="side must be BUY or SELL")
    order_type = str(req.order_type or "MARKET").upper()
    if order_type not in {"MARKET", "LIMIT"}:
        raise HTTPException(status_code=400, detail="order_type must be MARKET or LIMIT")
    if not req.quantity and not req.quote_amount:
        raise HTTPException(status_code=400, detail="Provide quantity or quote_amount")

    # ─── Isolated Testnet Sandbox route (NEVER mixed into PAPER history/P&L) ─
    if req.use_testnet:
        if not user:
            raise HTTPException(status_code=401, detail="Sign in required for Testnet Sandbox execution")
        await enforce_testnet(_db(), user_id)
        from services.binance_client import BinanceTestnetClient, BinanceError, GeoRestrictedError
        creds = await _db().exchange_settings.find_one(
            {"user_id": user_id, "exchange": "binance_testnet"}, {"_id": 0}
        )
        if not creds or not creds.get("enabled"):
            raise HTTPException(status_code=400, detail="Enable SignalForge Testnet Sandbox in Settings first")
        client = BinanceTestnetClient(creds["api_key"], creds["api_secret"])
        try:
            order = await client.market_order(
                req.symbol, side,
                quantity=req.quantity, quote_amount=req.quote_amount,
            )
            trade = {
                "id": str(uuid.uuid4()),
                "user_id": user_id,
                "environment": "TESTNET",
                "is_simulated": True,
                "symbol": req.symbol,
                "side": side,
                "order_type": "MARKET",
                "quantity": float(order.get("executedQty", 0) or 0),
                "price": float((order.get("fills") or [{}])[0].get("price", 0) or 0),
                "fee": 0.0,
                "realized_pnl": 0.0,
                "cash_after": None,
                "created_at": _now_iso(),
                "source": "binance_testnet",
                "testnet_order": order,
            }
            await _db().trades.insert_one(dict(trade))
            return trade
        except GeoRestrictedError as e:
            raise HTTPException(status_code=503, detail=f"Testnet unavailable from this region: {e}")
        except BinanceError as e:
            raise HTTPException(status_code=502, detail=f"Testnet error: {e}")

    # ─── Strictly Isolated PAPER Broker (Live market feeds, simulated fills) ──
    p = await _ensure_portfolio(user_id)
    live_price, feed_source = await _current_price_with_source(req.symbol)
    exec_price = live_price

    if order_type == "LIMIT":
        if not req.limit_price or req.limit_price <= 0:
            raise HTTPException(status_code=400, detail="Provide a valid limit_price for LIMIT orders")
        if side == "BUY" and req.limit_price < live_price:
            raise HTTPException(
                status_code=400,
                detail=f"Simulated LIMIT BUY ${req.limit_price:,.4f} is below live market ${live_price:,.4f}; adjust limit >= market price for immediate fill.",
            )
        if side == "SELL" and req.limit_price > live_price:
            raise HTTPException(
                status_code=400,
                detail=f"Simulated LIMIT SELL ${req.limit_price:,.4f} is above live market ${live_price:,.4f}; adjust limit <= market price for immediate fill.",
            )
        exec_price = live_price  # Price-improved marketable fill

    qty = float(req.quantity) if req.quantity else (float(req.quote_amount) / exec_price)
    cost = qty * exec_price
    fee = round(cost * FEE_RATE, 6)

    pos = await _db().positions.find_one({"user_id": user_id, "symbol": req.symbol}, {"_id": 0})

    if side == "BUY":
        needed = cost + fee
        if needed > p["cash"] + 1e-9:
            raise HTTPException(status_code=400, detail=f"Insufficient simulated cash. Need ${needed:,.2f} (incl. ${fee:,.2f} sim fee), have ${p['cash']:,.2f}")
        new_cash = p["cash"] - needed
        if pos and _is_paper_position(pos):
            old_qty = float(pos.get("quantity") or 0.0)
            old_avg = float(pos.get("avg_price") or pos.get("average_entry_price") or pos.get("avg_buy_price") or exec_price)
            new_qty = old_qty + qty
            new_avg = ((old_avg * old_qty) + (exec_price * qty)) / new_qty if new_qty > 0 else exec_price
            await _db().positions.update_one(
                {"user_id": user_id, "symbol": req.symbol},
                {"$set": {"environment": "PAPER", "quantity": new_qty, "avg_price": new_avg, "average_entry_price": new_avg}},
            )
        else:
            await _db().positions.insert_one({
                "user_id": user_id,
                "environment": "PAPER",
                "symbol": req.symbol,
                "quantity": qty,
                "avg_price": exec_price,
                "average_entry_price": exec_price,
            })
        realized = 0.0
    else:  # SELL
        if not pos or not _is_paper_position(pos) or float(pos.get("quantity", 0)) <= 0:
            raise HTTPException(status_code=400, detail=f"No open PAPER position for {req.symbol} to sell")

        available_qty = float(pos.get("quantity", 0))
        if qty > available_qty:
            if (qty - available_qty) / available_qty < 0.02 or (qty - available_qty) < 0.001:
                qty = available_qty
                cost = qty * exec_price
                fee = round(cost * FEE_RATE, 6)
            else:
                base_coin = req.symbol.replace("USDT", "").replace("INR", "")
                raise HTTPException(
                    status_code=400,
                    detail=f"Insufficient PAPER position. You hold {available_qty:.6f} {base_coin}, tried to sell {qty:.6f}",
                )

        proceeds = cost - fee
        avg_entry = float(pos.get("avg_price") or pos.get("average_entry_price") or exec_price)
        # Realized P&L net of simulated sell fee
        realized = round((exec_price - avg_entry) * qty - fee, 6)
        new_cash = p["cash"] + proceeds
        remaining = max(0.0, available_qty - qty)
        if remaining < 1e-6:
            await _db().positions.delete_one({"user_id": user_id, "symbol": req.symbol})
        else:
            await _db().positions.update_one(
                {"user_id": user_id, "symbol": req.symbol},
                {"$set": {"environment": "PAPER", "quantity": remaining}},
            )

    await _db().portfolios.update_one(
        {"user_id": user_id},
        {"$set": {"cash": new_cash, "environment": "PAPER"}},
    )

    trade = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "environment": "PAPER",
        "is_simulated": True,
        "symbol": req.symbol,
        "side": side,
        "order_type": order_type,
        "quantity": qty,
        "price": exec_price,
        "fee": fee,
        "fee_rate": FEE_RATE,
        "realized_pnl": realized,
        "cash_after": round(new_cash, 2),
        "data_feed_source": feed_source,
        "created_at": _now_iso(),
        "source": "paper",
    }
    await _db().trades.insert_one(dict(trade))
    return trade


@router.get("/trades")
async def trade_history(
    user: Optional[Dict[str, Any]] = Depends(optional_user),
    limit: int = Query(100, ge=1, le=500),
):
    """Return STRICTLY PAPER-only trade history (excludes LIVE & TESTNET fills)."""
    user_id = user["id"] if user else "demo-user"
    docs = await _db().trades.find({"user_id": user_id}, {"_id": 0}).sort("created_at", -1).limit(500).to_list(500)
    paper_only = [d for d in docs if _is_paper_trade(d)]
    return {"environment": "PAPER", "trades": paper_only[:limit], "total_count": len(paper_only)}


@router.post("/reset")
async def reset_portfolio(user: Optional[Dict[str, Any]] = Depends(optional_user)):
    """Reset ONLY the independent PAPER environment — NEVER touches LIVE or TESTNET trades."""
    user_id = user["id"] if user else "demo-user"
    await _db().portfolios.update_one(
        {"user_id": user_id},
        {"$set": {
            "environment": "PAPER",
            "cash": STARTING_CASH,
            "starting_cash": STARTING_CASH,
            "total_deposited": STARTING_CASH,
            "total_fees": 0.0,
            "realized_pnl": 0.0,
        }},
        upsert=True,
    )
    # Delete ONLY PAPER positions & PAPER trades (preserve LIVE / TESTNET records!)
    raw_pos = await _db().positions.find({"user_id": user_id}, {"_id": 0}).to_list(500)
    for pos in raw_pos:
        if _is_paper_position(pos):
            await _db().positions.delete_one({"user_id": user_id, "symbol": pos.get("symbol")})
    raw_tr = await _db().trades.find({"user_id": user_id}, {"_id": 0}).to_list(1000)
    deleted_trades = 0
    for tr in raw_tr:
        if _is_paper_trade(tr):
            await _db().trades.delete_one({"id": tr.get("id"), "user_id": user_id})
            deleted_trades += 1
    return {"status": "ok", "environment": "PAPER", "cash": STARTING_CASH, "deleted_paper_trades": deleted_trades}


@router.post("/add-funds")
async def add_funds(req: Optional[AddFundsRequest] = None, user: Optional[Dict[str, Any]] = Depends(optional_user)):
    """Add simulated demo cash — increments `total_deposited` so P&L is NEVER artificially inflated."""
    user_id = user["id"] if user else "demo-user"
    add_amount = float((req.amount if req else 1_000_000.0) or 1_000_000.0)
    p = await _ensure_portfolio(user_id)
    new_cash = float(p["cash"]) + add_amount
    new_deposited = float(p.get("total_deposited") or p.get("starting_cash") or STARTING_CASH) + add_amount
    await _db().portfolios.update_one(
        {"user_id": user_id},
        {"$set": {"cash": new_cash, "total_deposited": new_deposited, "environment": "PAPER"}},
    )
    return {
        "status": "ok",
        "environment": "PAPER",
        "cash": round(new_cash, 2),
        "total_deposited": round(new_deposited, 2),
        "added": add_amount,
    }
