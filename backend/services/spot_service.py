"""
Manual Spot Trading Service — PAPER Sandbox, TESTNET, and Verified LIVE Exchange Spot.

Strict Rules:
- Never mixes PAPER simulated balances/orders with TESTNET or LIVE records.
- Never fabricates LIVE/TESTNET exchange fills when exchange execution fails or is unconfigured.
- Enforces KYC Trading Account compliance (`check_live_trading_allowed`), manual trading setting,
  Emergency STOP kill switch, and explicit `user_confirmed=True` before any real-money order.
- PAPER mode uses isolated `db.portfolios` + `db.positions` (supporting resting LIMIT / STOP_LIMIT orders
  with cash/qty reservation and automatic market-price matching).
"""
import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from services import crypto_vault, market_data as md, wallet_service
from services.binance_client import (
    BINANCE_SPOT_BASE,
    BINANCE_TESTNET_BASE,
    BinanceClient,
    BinanceError,
    GeoRestrictedError,
)
from services.notifications import emit_notification
from services.payment_gateway import INR_PER_USDT
from services.trading_account_service import check_live_trading_allowed
from services.user_settings_service import get_user_settings

logger = logging.getLogger(__name__)

PAPER_FEE_RATE = 0.001  # 0.10% simulated taker/maker fee
STARTING_CASH_PAPER = 1_000_000.0
_SPOT_LOCKS: Dict[str, asyncio.Lock] = {}


def _get_lock(user_id: str) -> asyncio.Lock:
    if user_id not in _SPOT_LOCKS:
        _SPOT_LOCKS[user_id] = asyncio.Lock()
    return _SPOT_LOCKS[user_id]


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _base_quote(symbol: str) -> Tuple[str, str]:
    s = str(symbol or "BTCUSDT").strip().upper().replace("/", "").replace("-", "")
    if s.endswith("INR") and len(s) > 3:
        return s[:-3], "INR"
    if s.endswith("USDT") and len(s) > 4:
        return s[:-4], "USDT"
    return s, "USDT"


def _quote_to_usdt(amount_in_quote: float, quote_asset: str) -> float:
    return round(amount_in_quote / INR_PER_USDT, 8) if quote_asset == "INR" else round(amount_in_quote, 8)


def _usdt_to_quote(amount_usdt: float, quote_asset: str) -> float:
    return round(amount_usdt * INR_PER_USDT, 8) if quote_asset == "INR" else round(amount_usdt, 8)


async def _ensure_paper_portfolio(db, user_id: str) -> Dict[str, Any]:
    doc = await db.portfolios.find_one({"user_id": user_id}, {"_id": 0})
    if doc:
        if doc.get("cash") is None:
            await db.portfolios.update_one(
                {"user_id": user_id},
                {"$set": {"cash": STARTING_CASH_PAPER, "environment": "PAPER"}},
            )
            doc["cash"] = STARTING_CASH_PAPER
        return doc
    created = {
        "user_id": user_id,
        "environment": "PAPER",
        "cash": STARTING_CASH_PAPER,
        "starting_cash": STARTING_CASH_PAPER,
        "total_deposited": STARTING_CASH_PAPER,
        "total_fees": 0.0,
        "realized_pnl": 0.0,
        "created_at": _now_iso(),
    }
    await db.portfolios.insert_one(dict(created))
    return created


async def _live_symbol_price(symbol: str) -> Tuple[float, str]:
    sym = str(symbol or "BTCUSDT").strip().upper().replace("/", "")
    try:
        rows, src = await md.ticker_24hr([sym])
        if rows:
            px = float(rows[0].get("lastPrice") or rows[0].get("price") or 0.0)
            if px > 0:
                return px, src
    except Exception:
        pass
    df, src = await md.get_klines(sym, "1m", 5)
    if df is not None and not df.empty:
        px = float(df.iloc[-1]["close"])
        if px > 0:
            return px, src
    raise ValueError(f"Unable to fetch live market price for {sym}")


async def _price_map_for_symbols(symbols: List[str]) -> Dict[str, float]:
    clean = sorted({str(s or "").upper() for s in symbols if s})
    out: Dict[str, float] = {}
    if not clean:
        return out
    try:
        rows, _ = await md.ticker_24hr(clean)
        for r in (rows or []):
            s = str(r.get("symbol") or "").upper()
            px = float(r.get("lastPrice") or r.get("price") or 0.0)
            if s and px > 0:
                out[s] = px
    except Exception:
        pass
    return out


async def _get_binance_client(db, user_id: str, exchange_id: str) -> Tuple[Optional[BinanceClient], Optional[str]]:
    doc = await db.exchange_settings.find_one({"user_id": user_id, "exchange": exchange_id}, {"_id": 0})
    if not doc or not doc.get("api_key") or not doc.get("api_secret"):
        return None, f"Exchange '{exchange_id}' API keys are not configured in Settings -> Exchanges."
    if not doc.get("enabled"):
        return None, f"Exchange '{exchange_id}' is disabled in Settings -> Exchanges."
    key = crypto_vault.decrypt_secret(doc["api_key"])
    sec = crypto_vault.decrypt_secret(doc["api_secret"])
    if not key or not sec:
        return None, f"Failed to decrypt '{exchange_id}' API credentials."
    base = BINANCE_SPOT_BASE if exchange_id == "binance_spot" else BINANCE_TESTNET_BASE
    return BinanceClient(key, sec, base_url=base), None


async def _apply_paper_buy_fill(
    db, user_id: str, symbol: str, qty: float, exec_price: float, cost_quote: float, fee_quote: float, pre_reserved_usdt: float = 0.0
) -> Tuple[float, float]:
    _, quote_asset = _base_quote(symbol)
    cost_usdt = _quote_to_usdt(cost_quote, quote_asset)
    fee_usdt = _quote_to_usdt(fee_quote, quote_asset)
    total_usdt = round(cost_usdt + fee_usdt, 6)

    p = await _ensure_paper_portfolio(db, user_id)
    cash = float(p.get("cash") or 0.0)
    extra_needed = round(total_usdt - pre_reserved_usdt, 6)
    if extra_needed > cash + 1e-9:
        raise ValueError(
            f"Insufficient isolated Paper Sandbox cash (${cash:,.2f} USDT avail; need ${extra_needed:,.2f} more incl. fee)."
        )
    new_cash = round(cash - extra_needed, 6)

    pos = await db.positions.find_one({"user_id": user_id, "symbol": symbol}, {"_id": 0})
    is_paper_pos = bool(pos and str(pos.get("environment") or "PAPER").upper() == "PAPER")
    if is_paper_pos and float(pos.get("quantity") or 0.0) > 0:
        old_qty = float(pos.get("quantity") or 0.0)
        old_avg = float(pos.get("avg_price") or pos.get("average_entry_price") or exec_price)
        new_qty = round(old_qty + qty, 8)
        new_avg = ((old_avg * old_qty) + (exec_price * qty)) / new_qty if new_qty > 0 else exec_price
        await db.positions.update_one(
            {"user_id": user_id, "symbol": symbol},
            {"$set": {
                "environment": "PAPER",
                "status": "OPEN",
                "quantity": new_qty,
                "avg_price": round(new_avg, 8),
                "average_entry_price": round(new_avg, 8),
            }},
        )
    else:
        await db.positions.update_one(
            {"user_id": user_id, "symbol": symbol},
            {"$set": {
                "user_id": user_id,
                "environment": "PAPER",
                "status": "OPEN",
                "symbol": symbol,
                "quantity": round(qty, 8),
                "avg_price": round(exec_price, 8),
                "average_entry_price": round(exec_price, 8),
                "trade_origin": "MANUAL",
                "opened_at": _now_iso(),
            }},
            upsert=True,
        )

    await db.portfolios.update_one(
        {"user_id": user_id},
        {"$set": {
            "cash": max(0.0, new_cash),
            "environment": "PAPER",
            "total_fees": round(float(p.get("total_fees") or 0.0) + fee_usdt, 6),
        }},
    )
    return new_cash, fee_usdt


async def _apply_paper_sell_fill(
    db, user_id: str, symbol: str, qty: float, exec_price: float, proceeds_quote: float, fee_quote: float, qty_already_locked: bool = False
) -> Tuple[float, float, float]:
    _, quote_asset = _base_quote(symbol)
    gross_usdt = _quote_to_usdt(proceeds_quote, quote_asset)
    fee_usdt = _quote_to_usdt(fee_quote, quote_asset)
    net_usdt = max(0.0, round(gross_usdt - fee_usdt, 6))

    pos = await db.positions.find_one({"user_id": user_id, "symbol": symbol}, {"_id": 0})
    if not pos or str(pos.get("environment") or "PAPER").upper() != "PAPER":
        raise ValueError(f"No open PAPER position for {symbol} to sell")

    avail_qty = float(pos.get("quantity") or 0.0)
    locked_qty = float(pos.get("locked_quantity") or 0.0)
    avg_entry = float(pos.get("avg_price") or pos.get("average_entry_price") or exec_price)

    if qty_already_locked:
        if qty > locked_qty + 1e-6:
            qty = locked_qty
        new_locked = max(0.0, round(locked_qty - qty, 8))
        new_avail = avail_qty
    else:
        if qty > avail_qty + 1e-6:
            raise ValueError(f"Insufficient available PAPER quantity ({avail_qty:.6f} avail; tried {qty:.6f})")
        new_avail = max(0.0, round(avail_qty - qty, 8))
        new_locked = locked_qty

    realized_quote = (exec_price - avg_entry) * qty - fee_quote
    realized_usdt = round(_quote_to_usdt(realized_quote, quote_asset), 6)

    if new_avail <= 1e-7 and new_locked <= 1e-7:
        await db.positions.delete_one({"user_id": user_id, "symbol": symbol})
    else:
        await db.positions.update_one(
            {"user_id": user_id, "symbol": symbol},
            {"$set": {
                "environment": "PAPER",
                "quantity": new_avail,
                "locked_quantity": new_locked,
            }},
        )

    p = await _ensure_paper_portfolio(db, user_id)
    new_cash = round(float(p.get("cash") or 0.0) + net_usdt, 6)
    await db.portfolios.update_one(
        {"user_id": user_id},
        {"$set": {
            "cash": new_cash,
            "environment": "PAPER",
            "total_fees": round(float(p.get("total_fees") or 0.0) + fee_usdt, 6),
            "realized_pnl": round(float(p.get("realized_pnl") or 0.0) + realized_usdt, 6),
        }},
    )
    return new_cash, fee_usdt, realized_usdt


async def sync_open_orders(db, user_id: str, mode: str = "PAPER") -> Dict[str, Any]:
    """
    Reconcile OPEN manual spot orders:
    - PAPER: match resting LIMIT / triggered STOP_LIMIT orders against real-time market feed
    - TESTNET / LIVE: query exchange API for actual order status (never assumes fills)
    """
    mode_u = str(mode or "PAPER").upper()
    open_orders = await db.spot_orders.find(
        {"user_id": user_id, "mode": mode_u, "status": "OPEN"}, {"_id": 0}
    ).to_list(100)
    if not open_orders:
        return {"checked": 0, "filled": 0}

    filled_count = 0
    if mode_u == "PAPER":
        price_map = await _price_map_for_symbols([o["symbol"] for o in open_orders])
        for o in open_orders:
            sym = o["symbol"]
            live_px = price_map.get(sym)
            if not live_px:
                try:
                    live_px, _ = await _live_symbol_price(sym)
                except Exception:
                    continue
            otype = str(o.get("order_type") or "LIMIT").upper()
            side = str(o.get("side") or "BUY").upper()
            limit_px = float(o.get("limit_price") or 0.0)
            stop_px = float(o.get("stop_price") or 0.0)

            triggered = bool(o.get("stop_triggered", True))
            if otype == "STOP_LIMIT" and not triggered:
                if (side == "BUY" and live_px >= stop_px) or (side == "SELL" and live_px <= stop_px):
                    triggered = True
                    await db.spot_orders.update_one(
                        {"id": o["id"]}, {"$set": {"stop_triggered": True, "updated_at": _now_iso()}}
                    )
            if not triggered:
                continue

            should_fill = (side == "BUY" and live_px <= limit_px) or (side == "SELL" and live_px >= limit_px)
            if not should_fill:
                continue

            async with _get_lock(user_id):
                fresh = await db.spot_orders.find_one({"id": o["id"]}, {"_id": 0})
                if not fresh or fresh.get("status") != "OPEN":
                    continue
                qty = float(fresh.get("quantity") or 0.0)
                exec_px = live_px
                cost_quote = qty * exec_px
                fee_quote = round(cost_quote * PAPER_FEE_RATE, 6)
                _, quote_asset = _base_quote(sym)
                try:
                    if side == "BUY":
                        res_usdt = float(fresh.get("reserved_usdt") or 0.0)
                        new_cash, fee_usdt = await _apply_paper_buy_fill(
                            db, user_id, sym, qty, exec_px, cost_quote, fee_quote, pre_reserved_usdt=res_usdt
                        )
                        realized_usdt = 0.0
                    else:
                        new_cash, fee_usdt, realized_usdt = await _apply_paper_sell_fill(
                            db, user_id, sym, qty, exec_px, cost_quote, fee_quote, qty_already_locked=True
                        )
                except ValueError as err:
                    logger.debug("Paper limit fill skipped %s: %s", o["id"], err)
                    continue

                now = _now_iso()
                await db.spot_orders.update_one(
                    {"id": o["id"]},
                    {"$set": {
                        "status": "FILLED",
                        "filled_quantity": round(qty, 8),
                        "average_fill_price": round(exec_px, 8),
                        "fee_usdt": round(fee_usdt, 6),
                        "realized_pnl_usdt": realized_usdt,
                        "updated_at": now,
                        "filled_at": now,
                    }},
                )
                await db.trades.insert_one({
                    "id": str(uuid.uuid4()),
                    "user_id": user_id,
                    "environment": "PAPER",
                    "is_simulated": True,
                    "symbol": sym,
                    "side": side,
                    "order_type": otype,
                    "quantity": round(qty, 8),
                    "price": round(exec_px, 8),
                    "fee": round(fee_usdt, 6),
                    "realized_pnl": realized_usdt,
                    "cash_after": round(new_cash, 2),
                    "source": "manual_spot_paper",
                    "spot_order_id": o["id"],
                    "created_at": now,
                })
                filled_count += 1
        return {"checked": len(open_orders), "filled": filled_count}

    # TESTNET or LIVE exchange reconciliation
    ex_id = "binance_spot" if mode_u == "LIVE" else "binance_testnet"
    client, err = await _get_binance_client(db, user_id, ex_id)
    if not client:
        return {"checked": len(open_orders), "filled": 0, "error": err}

    for o in open_orders:
        ex_oid = o.get("exchange_order_id")
        if not ex_oid:
            continue
        try:
            ver = await client.verify_order_execution(o["symbol"], {"orderId": int(ex_oid), "status": "NEW"})
            st = str(ver.get("status") or "NEW").upper()
            now = _now_iso()
            if st in ("FILLED", "PARTIALLY_FILLED") and ver.get("executed_qty", 0) > 0:
                await db.spot_orders.update_one(
                    {"id": o["id"]},
                    {"$set": {
                        "status": st,
                        "filled_quantity": ver["executed_qty"],
                        "average_fill_price": ver["avg_price"],
                        "fee_usdt": ver["fee_usdt"],
                        "updated_at": now,
                        "filled_at": now if st == "FILLED" else None,
                    }},
                )
                if st == "FILLED":
                    filled_count += 1
                    await db.trades.insert_one({
                        "id": str(uuid.uuid4()),
                        "user_id": user_id,
                        "environment": mode_u,
                        "is_simulated": mode_u != "LIVE",
                        "symbol": o["symbol"],
                        "side": o["side"],
                        "order_type": o["order_type"],
                        "quantity": ver["executed_qty"],
                        "price": ver["avg_price"],
                        "fee": ver["fee_usdt"],
                        "realized_pnl": 0.0,
                        "exchange_order_id": str(ex_oid),
                        "source": f"manual_spot_{mode_u.lower()}",
                        "spot_order_id": o["id"],
                        "created_at": now,
                    })
            elif st in ("CANCELED", "CANCELLED", "EXPIRED", "REJECTED"):
                await db.spot_orders.update_one(
                    {"id": o["id"]},
                    {"$set": {"status": "CANCELLED" if "CANCEL" in st else st, "updated_at": now}},
                )
        except Exception as e:
            logger.debug("Spot sync order %s failed: %s", o["id"], e)

    return {"checked": len(open_orders), "filled": filled_count}


async def place_manual_spot_order(
    db,
    user_id: str,
    *,
    symbol: str,
    side: str,
    order_type: str = "MARKET",
    mode: str = "PAPER",
    quantity: Optional[float] = None,
    quote_amount: Optional[float] = None,
    limit_price: Optional[float] = None,
    stop_price: Optional[float] = None,
    user_confirmed: bool = False,
) -> Dict[str, Any]:
    """Execute a manual BUY/SELL Spot order across PAPER, TESTNET, or LIVE exchange."""
    sym = str(symbol or "BTCUSDT").strip().upper().replace("/", "").replace("-", "")
    side_u = str(side or "").strip().upper()
    otype_u = str(order_type or "MARKET").strip().upper()
    mode_u = str(mode or "PAPER").strip().upper()

    if side_u not in {"BUY", "SELL"}:
        raise ValueError("side must be BUY or SELL")
    if otype_u not in {"MARKET", "LIMIT", "STOP_LIMIT"}:
        raise ValueError("order_type must be MARKET, LIMIT, or STOP_LIMIT")
    if mode_u not in {"PAPER", "TESTNET", "LIVE"}:
        raise ValueError("mode must be PAPER, TESTNET, or LIVE")
    if not quantity and not quote_amount:
        raise ValueError("Provide either quantity or quote_amount")

    # Respect user security settings (Emergency Stop + Manual Trading toggle)
    settings = await get_user_settings(db, user_id)
    if settings.get("risk_management", {}).get("emergency_stop_active"):
        raise ValueError("Global Emergency STOP is active. Clear Kill Switch before placing manual orders.")
    if settings.get("trading_mode", {}).get("manual_trading_enabled") is False:
        raise ValueError("Manual Trading is disabled in Settings -> Trading Mode.")

    base_asset, quote_asset = _base_quote(sym)
    now = _now_iso()
    order_id = str(uuid.uuid4())

    # ── LIVE / TESTNET REAL EXCHANGE EXECUTION ────────────────────────────────
    if mode_u in {"LIVE", "TESTNET"}:
        if mode_u == "LIVE":
            if not user_confirmed:
                raise PermissionError("Explicit live-order confirmation is required for real-money Spot trades.")
            ok, _st, reason = await check_live_trading_allowed(db, user_id)
            if not ok:
                raise PermissionError(reason)

        if quote_asset == "INR":
            raise ValueError(
                f"{sym} settles in INR. Connected Binance Spot/Testnet supports USDT pairs; switch to PAPER Spot or pick a *USDT pair."
            )
        if otype_u == "STOP_LIMIT":
            raise ValueError("Use MARKET or LIMIT orders on Live/Testnet Exchange Spot.")

        ex_id = "binance_spot" if mode_u == "LIVE" else "binance_testnet"
        client, err = await _get_binance_client(db, user_id, ex_id)
        if not client:
            raise ValueError(err)

        try:
            if otype_u == "MARKET":
                raw = await client.market_order(
                    sym,
                    side_u,
                    quantity=float(quantity) if quantity else None,
                    quote_amount=float(quote_amount) if (not quantity and quote_amount) else None,
                    new_client_order_id=f"sfsp_{order_id[:24]}",
                )
                ver = await client.verify_order_execution(sym, raw)
                if not ver.get("verified"):
                    raise ValueError(f"Exchange did not confirm execution (status: {ver.get('status')}). Never simulated.")
                doc = {
                    "id": order_id,
                    "user_id": user_id,
                    "mode": mode_u,
                    "is_simulated": mode_u != "LIVE",
                    "exchange_venue": ex_id,
                    "symbol": sym,
                    "side": side_u,
                    "order_type": "MARKET",
                    "limit_price": None,
                    "stop_price": None,
                    "quantity": ver["executed_qty"],
                    "quote_amount": ver["cummulative_quote_qty"],
                    "filled_quantity": ver["executed_qty"],
                    "average_fill_price": ver["avg_price"],
                    "fee_usdt": ver["fee_usdt"],
                    "realized_pnl_usdt": 0.0,
                    "status": ver["status"],
                    "exchange_order_id": ver["exchange_order_id"],
                    "client_order_id": ver["client_order_id"],
                    "created_at": now,
                    "updated_at": now,
                    "filled_at": now,
                }
            else:
                if not limit_price or float(limit_price) <= 0:
                    raise ValueError("Provide a positive limit_price for LIMIT orders")
                qty_val = float(quantity) if quantity else round(float(quote_amount) / float(limit_price), 6)
                raw = await client.limit_order(
                    sym,
                    side_u,
                    quantity=qty_val,
                    price=float(limit_price),
                    new_client_order_id=f"sfsp_{order_id[:24]}",
                )
                ver = await client.verify_order_execution(sym, raw)
                raw_status = str(raw.get("status") or ver.get("status") or "NEW").upper()
                norm_status = "OPEN" if raw_status in ("NEW", "PENDING_NEW") else raw_status
                doc = {
                    "id": order_id,
                    "user_id": user_id,
                    "mode": mode_u,
                    "is_simulated": mode_u != "LIVE",
                    "exchange_venue": ex_id,
                    "symbol": sym,
                    "side": side_u,
                    "order_type": "LIMIT",
                    "limit_price": round(float(limit_price), 8),
                    "stop_price": None,
                    "quantity": round(qty_val, 8),
                    "quote_amount": round(qty_val * float(limit_price), 4),
                    "filled_quantity": ver.get("executed_qty", 0.0),
                    "average_fill_price": ver.get("avg_price") or float(limit_price),
                    "fee_usdt": ver.get("fee_usdt", 0.0),
                    "realized_pnl_usdt": 0.0,
                    "status": norm_status,
                    "exchange_order_id": str(raw.get("orderId") or ver.get("exchange_order_id") or ""),
                    "client_order_id": str(raw.get("clientOrderId") or ver.get("client_order_id") or ""),
                    "created_at": now,
                    "updated_at": now,
                    "filled_at": now if norm_status == "FILLED" else None,
                }
        except GeoRestrictedError as e:
            raise RuntimeError(f"{ex_id} unavailable from current server region: {e}")
        except BinanceError as e:
            raise RuntimeError(f"{ex_id} rejected order: {e}")

        await db.spot_orders.insert_one(dict(doc))
        if doc["status"] in ("FILLED", "PARTIALLY_FILLED") and doc["filled_quantity"] > 0:
            await db.trades.insert_one({
                "id": str(uuid.uuid4()),
                "user_id": user_id,
                "environment": mode_u,
                "is_simulated": mode_u != "LIVE",
                "symbol": sym,
                "side": side_u,
                "order_type": doc["order_type"],
                "quantity": doc["filled_quantity"],
                "price": doc["average_fill_price"],
                "fee": doc["fee_usdt"],
                "realized_pnl": 0.0,
                "exchange_order_id": doc["exchange_order_id"],
                "source": f"manual_spot_{mode_u.lower()}",
                "trade_origin": "MANUAL",
                "spot_order_id": order_id,
                "created_at": now,
            })
        await emit_notification(
            db,
            user_id=user_id,
            kind="trade",
            event_type="ORDER_EXECUTED" if doc["status"] == "FILLED" else "ORDER_SUBMITTED",
            category="EXECUTION",
            title=f"[SPOT {mode_u}] {side_u} {sym} ({doc['status']})",
            body=f"{doc['order_type']} qty {doc['quantity']} @ ${doc['average_fill_price']} · Exchange ID {doc['exchange_order_id'] or 'pending'}",
            symbol=sym,
            status="SUCCESS" if doc["status"] == "FILLED" else "INFO",
            dedup_ttl=2.0,
        )
        return {"order": doc}

    # ── ISOLATED PAPER SANDBOX SPOT BROKER ────────────────────────────────────
    live_px, feed_source = await _live_symbol_price(sym)
    async with _get_lock(user_id):
        if otype_u == "MARKET":
            qty = float(quantity) if quantity else round(float(quote_amount) / live_px, 8)
            cost_quote = round(qty * live_px, 6)
            fee_quote = round(cost_quote * PAPER_FEE_RATE, 6)
            if qty <= 0:
                raise ValueError("Computed quantity must be positive")
            if side_u == "BUY":
                new_cash, fee_usdt = await _apply_paper_buy_fill(db, user_id, sym, qty, live_px, cost_quote, fee_quote)
                realized_usdt = 0.0
            else:
                new_cash, fee_usdt, realized_usdt = await _apply_paper_sell_fill(db, user_id, sym, qty, live_px, cost_quote, fee_quote)
            doc = {
                "id": order_id,
                "user_id": user_id,
                "mode": "PAPER",
                "is_simulated": True,
                "exchange_venue": "paper_sandbox",
                "symbol": sym,
                "side": side_u,
                "order_type": "MARKET",
                "limit_price": None,
                "stop_price": None,
                "quantity": round(qty, 8),
                "quote_amount": round(_quote_to_usdt(cost_quote, quote_asset), 4),
                "filled_quantity": round(qty, 8),
                "average_fill_price": round(live_px, 8),
                "fee_usdt": round(fee_usdt, 6),
                "realized_pnl_usdt": realized_usdt,
                "status": "FILLED",
                "feed_source": feed_source,
                "created_at": now,
                "updated_at": now,
                "filled_at": now,
            }
            await db.spot_orders.insert_one(dict(doc))
            await db.trades.insert_one({
                "id": str(uuid.uuid4()),
                "user_id": user_id,
                "environment": "PAPER",
                "is_simulated": True,
                "symbol": sym,
                "side": side_u,
                "order_type": "MARKET",
                "quantity": round(qty, 8),
                "price": round(live_px, 8),
                "fee": round(fee_usdt, 6),
                "realized_pnl": realized_usdt,
                "cash_after": round(new_cash, 2),
                "source": "manual_spot_paper",
                "trade_origin": "MANUAL",
                "spot_order_id": order_id,
                "created_at": now,
            })
            return {"order": doc}

        # LIMIT or STOP_LIMIT in PAPER
        if not limit_price or float(limit_price) <= 0:
            raise ValueError("Provide a valid positive limit_price")
        lim_px = float(limit_price)
        stop_px = float(stop_price) if stop_price else None
        if otype_u == "STOP_LIMIT" and (not stop_px or stop_px <= 0):
            raise ValueError("Provide a valid positive stop_price for STOP_LIMIT order")

        qty = float(quantity) if quantity else round(float(quote_amount) / lim_px, 8)
        if qty <= 0:
            raise ValueError("Computed quantity must be positive")

        stop_triggered = otype_u == "LIMIT" or (
            (side_u == "BUY" and live_px >= stop_px) or (side_u == "SELL" and live_px <= stop_px)
        )
        immediate_fill = stop_triggered and (
            (side_u == "BUY" and lim_px >= live_px) or (side_u == "SELL" and lim_px <= live_px)
        )

        if immediate_fill:
            exec_px = live_px
            cost_quote = round(qty * exec_px, 6)
            fee_quote = round(cost_quote * PAPER_FEE_RATE, 6)
            if side_u == "BUY":
                new_cash, fee_usdt = await _apply_paper_buy_fill(db, user_id, sym, qty, exec_px, cost_quote, fee_quote)
                realized_usdt = 0.0
            else:
                new_cash, fee_usdt, realized_usdt = await _apply_paper_sell_fill(db, user_id, sym, qty, exec_px, cost_quote, fee_quote)
            doc = {
                "id": order_id,
                "user_id": user_id,
                "mode": "PAPER",
                "is_simulated": True,
                "exchange_venue": "paper_sandbox",
                "symbol": sym,
                "side": side_u,
                "order_type": otype_u,
                "limit_price": round(lim_px, 8),
                "stop_price": round(stop_px, 8) if stop_px else None,
                "stop_triggered": True,
                "quantity": round(qty, 8),
                "quote_amount": round(_quote_to_usdt(cost_quote, quote_asset), 4),
                "filled_quantity": round(qty, 8),
                "average_fill_price": round(exec_px, 8),
                "fee_usdt": round(fee_usdt, 6),
                "realized_pnl_usdt": realized_usdt,
                "status": "FILLED",
                "feed_source": feed_source,
                "created_at": now,
                "updated_at": now,
                "filled_at": now,
            }
            await db.spot_orders.insert_one(dict(doc))
            await db.trades.insert_one({
                "id": str(uuid.uuid4()),
                "user_id": user_id,
                "environment": "PAPER",
                "is_simulated": True,
                "symbol": sym,
                "side": side_u,
                "order_type": otype_u,
                "quantity": round(qty, 8),
                "price": round(exec_px, 8),
                "fee": round(fee_usdt, 6),
                "realized_pnl": realized_usdt,
                "cash_after": round(new_cash, 2),
                "source": "manual_spot_paper",
                "trade_origin": "MANUAL",
                "spot_order_id": order_id,
                "created_at": now,
            })
            return {"order": doc}

        # Rest on PAPER Open Orders book — reserve isolated Paper cash (BUY) or Paper qty (SELL)
        cost_quote = round(qty * lim_px, 6)
        fee_quote = round(cost_quote * PAPER_FEE_RATE, 6)
        reserved_usdt = round(_quote_to_usdt(cost_quote + fee_quote, quote_asset), 6)
        if side_u == "BUY":
            p = await _ensure_paper_portfolio(db, user_id)
            cash = float(p.get("cash") or 0.0)
            if reserved_usdt > cash + 1e-9:
                raise ValueError(f"Insufficient isolated Paper Sandbox cash (${cash:,.2f} avail; need ${reserved_usdt:,.2f} to reserve limit order).")
            await db.portfolios.update_one(
                {"user_id": user_id},
                {"$set": {"cash": round(cash - reserved_usdt, 6), "environment": "PAPER"}},
            )
        else:
            pos = await db.positions.find_one({"user_id": user_id, "symbol": sym}, {"_id": 0})
            avail_qty = float((pos or {}).get("quantity") or 0.0)
            if not pos or str(pos.get("environment") or "PAPER").upper() != "PAPER" or avail_qty + 1e-7 < qty:
                raise ValueError(f"Insufficient {base_asset} in Paper Sandbox holdings ({avail_qty:.6f} avail)")
            new_avail = max(0.0, round(avail_qty - qty, 8))
            new_locked = round(float(pos.get("locked_quantity") or 0.0) + qty, 8)
            await db.positions.update_one(
                {"user_id": user_id, "symbol": sym},
                {"$set": {"quantity": new_avail, "locked_quantity": new_locked}},
            )

        doc = {
            "id": order_id,
            "user_id": user_id,
            "mode": "PAPER",
            "is_simulated": True,
            "exchange_venue": "paper_sandbox",
            "symbol": sym,
            "side": side_u,
            "order_type": otype_u,
            "limit_price": round(lim_px, 8),
            "stop_price": round(stop_px, 8) if stop_px else None,
            "stop_triggered": stop_triggered,
            "quantity": round(qty, 8),
            "quote_amount": round(_quote_to_usdt(cost_quote, quote_asset), 4),
            "reserved_usdt": reserved_usdt if side_u == "BUY" else 0.0,
            "filled_quantity": 0.0,
            "average_fill_price": round(lim_px, 8),
            "fee_usdt": round(_quote_to_usdt(fee_quote, quote_asset), 6),
            "realized_pnl_usdt": 0.0,
            "status": "OPEN",
            "feed_source": feed_source,
            "created_at": now,
            "updated_at": now,
        }
        await db.spot_orders.insert_one(dict(doc))
        return {"order": doc}


async def cancel_manual_spot_order(db, user_id: str, order_id: str) -> Dict[str, Any]:
    """Cancel an OPEN manual spot order cleanly and release Paper reservations / call Exchange cancel."""
    doc = await db.spot_orders.find_one({"id": order_id, "user_id": user_id}, {"_id": 0})
    if not doc:
        raise ValueError("Spot order not found")
    if str(doc.get("status") or "").upper() != "OPEN":
        raise ValueError(f"Cannot cancel order in status '{doc.get('status')}'")

    mode_u = str(doc.get("mode") or "PAPER").upper()
    now = _now_iso()

    if mode_u in {"LIVE", "TESTNET"}:
        ex_id = doc.get("exchange_venue") or ("binance_spot" if mode_u == "LIVE" else "binance_testnet")
        client, err = await _get_binance_client(db, user_id, ex_id)
        if not client:
            raise ValueError(err)
        try:
            ex_oid = int(doc["exchange_order_id"]) if doc.get("exchange_order_id") else None
            await client.cancel_order(
                doc["symbol"],
                order_id=ex_oid,
                orig_client_order_id=doc.get("client_order_id") if ex_oid is None else None,
            )
        except GeoRestrictedError as e:
            raise RuntimeError(f"{ex_id} geo-restricted: {e}")
        except BinanceError as e:
            raise RuntimeError(f"Exchange cancel rejected: {e}")
        await db.spot_orders.update_one(
            {"id": order_id, "user_id": user_id},
            {"$set": {"status": "CANCELLED", "updated_at": now}},
        )
        return {**doc, "status": "CANCELLED", "updated_at": now}

    # PAPER cancel — unlock reserved cash or reserved position quantity
    async with _get_lock(user_id):
        fresh = await db.spot_orders.find_one({"id": order_id, "user_id": user_id}, {"_id": 0})
        if not fresh or fresh.get("status") != "OPEN":
            raise ValueError("Order is no longer open")
        if fresh.get("side") == "BUY":
            res_usdt = float(fresh.get("reserved_usdt") or 0.0)
            if res_usdt > 0:
                p = await _ensure_paper_portfolio(db, user_id)
                await db.portfolios.update_one(
                    {"user_id": user_id},
                    {"$set": {"cash": round(float(p.get("cash") or 0.0) + res_usdt, 6)}},
                )
        else:
            qty = float(fresh.get("quantity") or 0.0)
            pos = await db.positions.find_one({"user_id": user_id, "symbol": fresh["symbol"]}, {"_id": 0})
            if pos and qty > 0:
                new_avail = round(float(pos.get("quantity") or 0.0) + qty, 8)
                new_locked = max(0.0, round(float(pos.get("locked_quantity") or 0.0) - qty, 8))
                await db.positions.update_one(
                    {"user_id": user_id, "symbol": fresh["symbol"]},
                    {"$set": {"quantity": new_avail, "locked_quantity": new_locked}},
                )
        await db.spot_orders.update_one(
            {"id": order_id, "user_id": user_id},
            {"$set": {"status": "CANCELLED", "updated_at": now}},
        )
        return {**fresh, "status": "CANCELLED", "updated_at": now}


async def get_spot_dashboard(db, user_id: str, symbol: str = "BTCUSDT", mode: str = "PAPER") -> Dict[str, Any]:
    """Return isolated balance, holdings, open orders, order history, and exchange readiness for Manual Spot Desk."""
    sym = str(symbol or "BTCUSDT").strip().upper().replace("/", "").replace("-", "")
    mode_u = str(mode or "PAPER").upper()
    if mode_u not in {"PAPER", "TESTNET", "LIVE"}:
        mode_u = "PAPER"

    # Match open PAPER orders first when browsing PAPER mode
    if mode_u == "PAPER":
        try:
            await sync_open_orders(db, user_id, "PAPER")
        except Exception:
            pass

    kyc_ok, kyc_status, kyc_reason = await check_live_trading_allowed(db, user_id)
    settings = await get_user_settings(db, user_id)
    emergency_active = bool(settings.get("risk_management", {}).get("emergency_stop_active"))
    manual_enabled = settings.get("trading_mode", {}).get("manual_trading_enabled", True) is not False

    ex_docs = await db.exchange_settings.find({"user_id": user_id}, {"_id": 0}).to_list(20)
    ex_map = {d.get("exchange"): d for d in ex_docs}
    exchange_status = {
        "binance_spot": {
            "configured": bool((ex_map.get("binance_spot") or {}).get("api_key")),
            "enabled": bool((ex_map.get("binance_spot") or {}).get("enabled")),
        },
        "binance_testnet": {
            "configured": bool((ex_map.get("binance_testnet") or {}).get("api_key")),
            "enabled": bool((ex_map.get("binance_testnet") or {}).get("enabled")),
        },
    }

    p = await _ensure_paper_portfolio(db, user_id)
    all_orders = await db.spot_orders.find({"user_id": user_id, "mode": mode_u}, {"_id": 0}).sort("created_at", -1).limit(80).to_list(80)
    open_orders = [o for o in all_orders if o.get("status") == "OPEN"]
    order_history = [o for o in all_orders if o.get("status") != "OPEN"][:50]

    # Separate trades cleanly by environment
    raw_trades = await db.trades.find({"user_id": user_id}, {"_id": 0}).sort("created_at", -1).limit(100).to_list(100)
    trades = [t for t in raw_trades if str(t.get("environment") or "PAPER").upper() == mode_u][:50]

    spot_wallet = await wallet_service.get_balances(db, user_id)
    holdings: List[Dict[str, Any]] = []
    paper_summary: Dict[str, Any] = {
        "is_simulated": True,
        "cash_usdt": round(float(p.get("cash") or 0.0), 2),
        "reserved_in_orders_usdt": round(sum(float(o.get("reserved_usdt") or 0.0) for o in open_orders if o.get("side") == "BUY"), 2)
        if mode_u == "PAPER" else 0.0,
        "realized_pnl": round(float(p.get("realized_pnl") or 0.0), 4),
        "total_fees": round(float(p.get("total_fees") or 0.0), 4),
        "unrealized_pnl": 0.0,
        "equity_usdt": round(float(p.get("cash") or 0.0), 2),
    }

    exchange_balances: List[Dict[str, Any]] = []
    exchange_error: Optional[str] = None

    if mode_u == "PAPER":
        pos_rows = await db.positions.find({"user_id": user_id}, {"_id": 0}).to_list(100)
        paper_pos = [
            row for row in pos_rows
            if str(row.get("environment") or "PAPER").upper() == "PAPER"
            and (float(row.get("quantity") or 0.0) > 1e-7 or float(row.get("locked_quantity") or 0.0) > 1e-7)
        ]
        pmap = await _price_map_for_symbols([sym] + [r["symbol"] for r in paper_pos])
        total_pos_val = 0.0
        total_unreal = 0.0
        for row in paper_pos:
            rsym = row["symbol"]
            b_asset, q_asset = _base_quote(rsym)
            avail_q = float(row.get("quantity") or 0.0)
            locked_q = float(row.get("locked_quantity") or 0.0)
            tot_q = avail_q + locked_q
            avg_p = float(row.get("avg_price") or row.get("average_entry_price") or 0.0)
            cur_p = float(pmap.get(rsym) or avg_p or 0.0)
            val_usdt = _quote_to_usdt(tot_q * cur_p, q_asset)
            unreal_usdt = _quote_to_usdt((cur_p - avg_p) * tot_q, q_asset) if avg_p > 0 else 0.0
            pnl_pct = round(((cur_p / avg_p) - 1.0) * 100.0, 2) if avg_p > 0 else 0.0
            total_pos_val += val_usdt
            total_unreal += unreal_usdt
            holdings.append({
                "symbol": rsym,
                "asset": b_asset,
                "quote": q_asset,
                "available": round(avail_q, 8),
                "locked": round(locked_q, 8),
                "total": round(tot_q, 8),
                "avg_price": avg_p,
                "current_price": cur_p,
                "value_usdt": round(val_usdt, 2),
                "unrealized_pnl_usdt": round(unreal_usdt, 4),
                "unrealized_pnl_pct": pnl_pct,
                "is_simulated": True,
            })
        paper_summary["unrealized_pnl"] = round(total_unreal, 4)
        paper_summary["equity_usdt"] = round(paper_summary["cash_usdt"] + paper_summary["reserved_in_orders_usdt"] + total_pos_val, 2)
    else:
        ex_id = "binance_spot" if mode_u == "LIVE" else "binance_testnet"
        client, err = await _get_binance_client(db, user_id, ex_id)
        if not client:
            exchange_error = err
        elif mode_u == "LIVE" and not kyc_ok:
            exchange_error = kyc_reason
        else:
            try:
                acc = await client.account()
                nonzero = [
                    {
                        "asset": b["asset"],
                        "available": float(b.get("free") or 0.0),
                        "locked": float(b.get("locked") or 0.0),
                        "total": round(float(b.get("free") or 0.0) + float(b.get("locked") or 0.0), 8),
                    }
                    for b in (acc.get("balances") or [])
                    if float(b.get("free") or 0.0) > 0 or float(b.get("locked") or 0.0) > 0
                ]
                exchange_balances = nonzero[:30]
                pmap = await _price_map_for_symbols([f"{b['asset']}USDT" for b in exchange_balances if b["asset"] != "USDT"])
                for b in exchange_balances:
                    px = 1.0 if b["asset"] == "USDT" else float(pmap.get(f"{b['asset']}USDT") or 0.0)
                    holdings.append({
                        "symbol": f"{b['asset']}USDT" if b["asset"] != "USDT" else "USDT",
                        "asset": b["asset"],
                        "quote": "USDT",
                        "available": b["available"],
                        "locked": b["locked"],
                        "total": b["total"],
                        "avg_price": None,
                        "current_price": px,
                        "value_usdt": round(b["total"] * px, 2),
                        "unrealized_pnl_usdt": None,
                        "is_simulated": mode_u != "LIVE",
                    })
            except Exception as e:
                exchange_error = str(e)

    return {
        "status": "ok",
        "mode": mode_u,
        "symbol": sym,
        "inr_per_usdt": INR_PER_USDT,
        "fee_rate": PAPER_FEE_RATE,
        "kyc_status": kyc_status,
        "live_trading_eligible": kyc_ok,
        "kyc_reason": kyc_reason,
        "emergency_stop_active": emergency_active,
        "manual_trading_enabled": manual_enabled,
        "exchange_status": exchange_status,
        "exchange_error": exchange_error,
        "exchange_balances": exchange_balances,
        "paper_summary": paper_summary,
        "spot_wallet": spot_wallet,
        "holdings": holdings,
        "open_orders": open_orders,
        "order_history": order_history,
        "trades": trades,
        "updated_at": _now_iso(),
    }
