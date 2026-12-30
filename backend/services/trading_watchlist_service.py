"""
Unified Trading & Watchlist Dashboard Service.

Aggregates verified backend records strictly separated by trading mode
(PAPER | TESTNET | LIVE) and keeps historical Backtesting runs completely
isolated from live/paper P&L metrics.

Security & Integrity:
- Never exposes API keys, secrets, or decrypted exchange credentials.
- Never fabricates prices, fills, balances, or historical trades.
- Enforces user ownership on every read, edit, close, cancel, and reconcile operation.
- Protects against duplicate button clicks with short-TTL idempotency tracking.
- Requires explicit `user_confirmed=True` for LIVE sensitive operations.
"""
from __future__ import annotations

import csv
import io
import logging
import math
import time
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from services import ai_trading_engine, market_data as md, spot_service, wallet_service
from services.notifications import emit_notification
from services.payment_gateway import INR_PER_USDT
from services.trading_account_service import check_live_trading_allowed
from services.user_settings_service import _pdf_escape

logger = logging.getLogger(__name__)

VALID_MODES = {"PAPER", "TESTNET", "LIVE"}
VALID_ORIGINS = {"ALL", "AI", "MANUAL"}
VALID_CURRENCIES = {"USD", "INR"}

# Short-TTL idempotency guard for close/cancel/pause clicks (key -> (expires_ts, result))
_IDEMPOTENCY_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_IDEMPOTENCY_TTL_SEC = 45.0


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _norm_mode(mode: Optional[str]) -> str:
    m = str(mode or "PAPER").strip().upper()
    return m if m in VALID_MODES else "PAPER"


def _norm_currency(currency: Optional[str]) -> str:
    c = str(currency or "USD").strip().upper()
    return c if c in VALID_CURRENCIES else "USD"


def _norm_origin(origin: Optional[str]) -> str:
    o = str(origin or "ALL").strip().upper()
    return o if o in VALID_ORIGINS else "ALL"


def _rate_for(currency: str) -> float:
    return float(INR_PER_USDT) if currency == "INR" else 1.0


def _conv(amount_usdt: Optional[float], currency: str, decimals: int = 2) -> Optional[float]:
    if amount_usdt is None:
        return None
    val = float(amount_usdt)
    if not math.isfinite(val):
        return None
    return round(val * _rate_for(currency), decimals)


def _quote_is_inr(symbol: str) -> bool:
    return str(symbol or "").strip().upper().endswith("INR")


def _quote_to_usdt(amount_quote: float, symbol: str) -> float:
    if _quote_is_inr(symbol):
        return float(amount_quote) / float(INR_PER_USDT)
    return float(amount_quote)


def _parse_iso(ts: Any) -> Optional[datetime]:
    if not ts:
        return None
    if isinstance(ts, datetime):
        return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
    s = str(ts).strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        try:
            return datetime.strptime(s[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except Exception:
            return None


def _in_date_range(ts: Any, date_from: Optional[str], date_to: Optional[str]) -> bool:
    if not date_from and not date_to:
        return True
    dt = _parse_iso(ts)
    if not dt:
        return False
    if date_from:
        fdt = _parse_iso(date_from)
        if fdt and dt < fdt:
            return False
    if date_to:
        tdt = _parse_iso(date_to)
        if tdt:
            # Inclusive end-of-day when YYYY-MM-DD is supplied
            if len(str(date_to).strip()) <= 10:
                tdt = tdt + timedelta(days=1) - timedelta(microseconds=1)
            if dt > tdt:
                return False
    return True


def _format_exchange_label(venue: Optional[str], mode: str) -> str:
    v = str(venue or "").strip().lower()
    mapping = {
        "paper_sandbox": "Paper Sandbox",
        "binance_spot": "Binance Spot",
        "binance_live": "Binance Live",
        "binance_testnet": "Binance Testnet",
        "bybit": "Bybit",
        "okx": "OKX",
        "kucoin": "KuCoin",
        "coindcx": "CoinDCX",
    }
    if v in mapping:
        return mapping[v]
    if mode == "PAPER":
        return "Paper Sandbox"
    if mode == "TESTNET":
        return "Binance Testnet"
    return v.replace("_", " ").title() if v else "Exchange"


def _account_label(mode: str, record_source: str, venue: Optional[str] = None) -> str:
    if record_source.startswith("ai_trader"):
        return f"AI Vault ({mode})"
    if mode == "PAPER":
        return "Paper Spot Sandbox"
    if mode == "TESTNET":
        return "Testnet Exchange"
    return f"Live ({_format_exchange_label(venue, mode)})"


def _classify_order_status(raw_status: Any) -> str:
    s = str(raw_status or "").strip().upper()
    if s in {"FILLED", "COMPLETED", "SUCCESS"}:
        return "FILLED"
    if s in {"PARTIALLY_FILLED", "PARTIAL"}:
        return "PARTIALLY_FILLED"
    if s in {"CANCELLED", "CANCELED"}:
        return "CANCELLED"
    if s in {"REJECTED", "FAILED", "ERROR"}:
        return "REJECTED"
    if s in {"EXPIRED"}:
        return "EXPIRED"
    return "PENDING"


def _classify_origin_from_trade(doc: Dict[str, Any]) -> str:
    explicit = str(doc.get("trade_origin") or "").strip().upper()
    if explicit in {"AI", "MANUAL"}:
        return explicit
    src = str(doc.get("source") or "").strip().lower()
    if doc.get("bot_id") or src in {"bot", "ai", "ai_auto", "auto_ai"} or src.startswith("ai_"):
        return "AI"
    return "MANUAL"


def _safe_csv_cell(val: Any) -> str:
    s = "" if val is None else str(val)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        # Keep numeric strings untouched so spreadsheets read numbers cleanly
        try:
            float(s)
            return s
        except Exception:
            return "'" + s
    return s


def _prune_idempotency() -> None:
    now = time.time()
    if len(_IDEMPOTENCY_CACHE) > 500:
        expired = [k for k, (exp, _) in _IDEMPOTENCY_CACHE.items() if exp <= now]
        for k in expired:
            _IDEMPOTENCY_CACHE.pop(k, None)


def _check_idempotency(cache_key: str) -> Optional[Dict[str, Any]]:
    _prune_idempotency()
    hit = _IDEMPOTENCY_CACHE.get(cache_key)
    if hit and hit[0] > time.time():
        return hit[1]
    return None


def _store_idempotency(cache_key: str, result: Dict[str, Any]) -> None:
    _IDEMPOTENCY_CACHE[cache_key] = (time.time() + _IDEMPOTENCY_TTL_SEC, result)


async def _load_bot_map(db, user_id: str) -> Dict[str, Dict[str, Any]]:
    try:
        rows = await db.bots.find({"user_id": user_id}, {"_id": 0}).to_list(200)
        return {str(r.get("id")): r for r in rows if r.get("id")}
    except Exception:
        return {}


async def _fetch_live_price_map(symbols: List[str]) -> Tuple[Dict[str, float], str, Optional[str]]:
    clean = sorted({str(s or "").strip().upper() for s in symbols if s})
    if not clean:
        return {}, "standby", None
    try:
        tickers, src = await md.ticker_24hr(clean)
        out: Dict[str, float] = {}
        for t in (tickers or []):
            s = str(t.get("symbol") or "").upper()
            p = float(t.get("lastPrice") or t.get("price") or 0.0)
            if s and p > 0:
                out[s] = p
        return out, (src or "live_feed"), None
    except Exception as e:
        return {}, "unavailable", str(e)


async def _load_exchange_status(db, user_id: str) -> Dict[str, Dict[str, Any]]:
    """Return strictly non-secret connection metadata for configured exchanges."""
    out: Dict[str, Dict[str, Any]] = {}
    try:
        docs = await db.exchange_settings.find({"user_id": user_id}, {"_id": 0}).to_list(30)
        for d in docs:
            ex = str(d.get("exchange") or "").strip().lower()
            if not ex:
                continue
            configured = bool(d.get("api_key") and d.get("api_secret"))
            enabled = bool(d.get("enabled"))
            last_test = str(d.get("last_test_status") or ("configured" if configured else "unconfigured"))
            out[ex] = {
                "exchange": ex,
                "label": _format_exchange_label(ex, "LIVE"),
                "configured": configured,
                "enabled": enabled,
                "withdrawals_enabled": bool(d.get("withdrawals_enabled")),
                "connection_state": "CONNECTED" if (configured and enabled) else ("DISABLED" if configured else "NOT_CONFIGURED"),
                "last_test_status": last_test,
                "last_tested_at": d.get("last_tested_at"),
            }
    except Exception:
        pass
    for base_ex in ("binance_spot", "binance_testnet"):
        if base_ex not in out:
            out[base_ex] = {
                "exchange": base_ex,
                "label": _format_exchange_label(base_ex, "LIVE"),
                "configured": False,
                "enabled": False,
                "withdrawals_enabled": False,
                "connection_state": "NOT_CONFIGURED",
                "last_test_status": "not_configured",
                "last_tested_at": None,
            }
    return out


async def _load_backtesting_summary(db, user_id: str) -> Dict[str, Any]:
    """Isolated read-only summary of historical backtests — never merged into Paper/Live P&L."""
    try:
        runs = await db.backtest_runs.find({"user_id": user_id}, {"_id": 0}).sort("created_at", -1).limit(50).to_list(50)
        latest = runs[0] if runs else None
        return {
            "runs_count": len(runs),
            "latest_run_id": latest.get("id") if latest else None,
            "latest_strategy": latest.get("strategy") if latest else None,
            "latest_symbol": latest.get("symbol") if latest else None,
            "latest_return_pct": (latest.get("metrics") or {}).get("total_return_pct") if latest else None,
            "latest_created_at": latest.get("created_at") if latest else None,
            "note": "Simulated historical backtests are strictly isolated from Paper and Live trading balances and P&L.",
        }
    except Exception:
        return {
            "runs_count": 0,
            "latest_run_id": None,
            "latest_strategy": None,
            "latest_symbol": None,
            "latest_return_pct": None,
            "latest_created_at": None,
            "note": "Simulated historical backtests are strictly isolated from Paper and Live trading balances and P&L.",
        }


async def _collect_active_positions(
    db,
    user_id: str,
    mode: str,
    currency: str,
    origin_filter: str = "ALL",
    exchange_filter: Optional[str] = None,
    account_filter: Optional[str] = None,
    search: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    bot_map = await _load_bot_map(db, user_id)
    raw_items: List[Dict[str, Any]] = []
    ai_cfg = None
    try:
        ai_cfg = await ai_trading_engine.get_or_create_config(db, user_id)
    except Exception:
        ai_cfg = None

    kyc_ok, _kyc_status, kyc_reason = await check_live_trading_allowed(db, user_id)
    ex_status = await _load_exchange_status(db, user_id)

    # 1. AI Auto Trader open positions (strictly PAPER or LIVE)
    if mode in {"PAPER", "LIVE"}:
        try:
            ai_rows = await db.ai_trader_positions.find(
                {"user_id": user_id, "mode": mode, "status": "OPEN"}, {"_id": 0}
            ).sort("updated_at", -1).to_list(200)
            for p in ai_rows:
                qty = float(p.get("quantity") or 0.0)
                if qty <= 1e-8:
                    continue
                venue = p.get("exchange_venue") or ("paper_sandbox" if mode == "PAPER" else "binance_spot")
                strat = (
                    f"{(ai_cfg or {}).get('selection_mode', 'AUTO')} · {p.get('entry_regime') or 'Adaptive AI'}"
                    if ai_cfg
                    else str(p.get("entry_regime") or "Adaptive AI")
                )
                raw_items.append({
                    "id": str(p.get("id") or f"ai_{mode}_{p.get('symbol')}"),
                    "record_source": "ai_trader_positions",
                    "symbol": str(p.get("symbol") or "").upper(),
                    "trade_origin": "AI",
                    "bot_id": "ai_auto_trader",
                    "bot_name": "AI Auto Trader",
                    "strategy": strat,
                    "direction": str(p.get("direction") or "LONG").upper(),
                    "entry_price": float(p.get("average_entry_price") or 0.0),
                    "quantity": qty,
                    "allocated_capital_usdt": float(p.get("total_invested_usdt") or 0.0),
                    "stop_loss": float(p["stop_loss"]) if p.get("stop_loss") not in (None, "") else None,
                    "take_profit": float(p["take_profit"]) if p.get("take_profit") not in (None, "") else None,
                    "opened_at": p.get("opened_at") or p.get("created_at") or p.get("updated_at"),
                    "exchange": venue,
                    "exchange_label": _format_exchange_label(venue, mode),
                    "account": _account_label(mode, "ai_trader_positions", venue),
                    "status": "OPEN",
                    "mode": mode,
                    "entry_score": p.get("entry_score"),
                    "entry_regime": p.get("entry_regime"),
                    "entry_reason": p.get("entry_reason") or "",
                    "entry_order_id": p.get("entry_order_id") or "",
                    "exchange_order_id": p.get("exchange_order_id") or "",
                    "buy_fee_usdt": float(p.get("buy_fee_usdt") or 0.0),
                })
        except Exception as e:
            logger.warning("Failed reading ai_trader_positions: %s", e)

    # 2. Manual & Bot Spot positions (`db.positions`) — strictly mode-matched
    if mode == "PAPER":
        try:
            pos_rows = await db.positions.find({"user_id": user_id}, {"_id": 0}).to_list(200)
            for p in pos_rows:
                env = str(p.get("environment") or "PAPER").upper()
                if env != "PAPER":
                    continue
                avail_q = float(p.get("quantity") or 0.0)
                locked_q = float(p.get("locked_quantity") or 0.0)
                tot_q = round(avail_q + locked_q, 8)
                if tot_q <= 1e-8:
                    continue
                sym = str(p.get("symbol") or "").upper()
                entry_p = float(p.get("avg_price") or p.get("average_entry_price") or 0.0)
                bot_id = p.get("bot_id")
                origin = str(p.get("trade_origin") or ("AI" if bot_id else "MANUAL")).upper()
                bot_doc = bot_map.get(str(bot_id)) if bot_id else None
                bot_name = bot_doc.get("name") if bot_doc else ("AI Bot" if bot_id else "")
                strategy = (
                    f"{bot_doc.get('timeframe', '1h')} · {str(bot_doc.get('model', 'ai')).upper()}"
                    if bot_doc
                    else ("Bot Strategy" if bot_id else "Manual Spot")
                )
                sl_pct = p.get("stop_loss_pct")
                tp_pct = p.get("take_profit_pct")
                sl_px = round(entry_p * (1.0 - float(sl_pct) / 100.0), 8) if sl_pct and entry_p > 0 else None
                tp_px = round(entry_p * (1.0 + float(tp_pct) / 100.0), 8) if tp_pct and entry_p > 0 else None
                cost_usdt = _quote_to_usdt(tot_q * entry_p, sym)
                raw_items.append({
                    "id": str(p.get("id") or f"spot_{mode}_{sym}"),
                    "record_source": "spot_positions",
                    "symbol": sym,
                    "trade_origin": origin,
                    "bot_id": str(bot_id) if bot_id else None,
                    "bot_name": bot_name,
                    "strategy": strategy,
                    "direction": "LONG",
                    "entry_price": entry_p,
                    "quantity": tot_q,
                    "available_quantity": avail_q,
                    "locked_quantity": locked_q,
                    "allocated_capital_usdt": cost_usdt,
                    "stop_loss": sl_px,
                    "take_profit": tp_px,
                    "opened_at": p.get("opened_at") or p.get("created_at") or p.get("updated_at"),
                    "exchange": "paper_sandbox",
                    "exchange_label": "Paper Sandbox",
                    "account": _account_label("PAPER", "spot_positions"),
                    "status": "OPEN" if locked_q <= 1e-8 else "OPEN (PARTIAL LOCKED)",
                    "mode": "PAPER",
                    "entry_score": None,
                    "entry_regime": None,
                    "entry_reason": "Resting limit order partially locks quantity." if locked_q > 1e-8 else "",
                    "entry_order_id": "",
                    "exchange_order_id": "",
                    "buy_fee_usdt": 0.0,
                })
        except Exception as e:
            logger.warning("Failed reading spot positions: %s", e)

    # Batch fetch live prices once
    syms = [r["symbol"] for r in raw_items if r.get("symbol")]
    pmap, feed_source, feed_error = await _fetch_live_price_map(syms)
    stale_count = 0

    enriched: List[Dict[str, Any]] = []
    for r in raw_items:
        sym = r["symbol"]
        entry_p = float(r["entry_price"] or 0.0)
        live_p = pmap.get(sym)
        is_stale = live_p is None or live_p <= 0
        if is_stale:
            stale_count += 1
            live_p = entry_p

        qty = float(r["quantity"] or 0.0)
        cost_usdt = float(r["allocated_capital_usdt"] or 0.0)
        if cost_usdt <= 0 and entry_p > 0:
            cost_usdt = _quote_to_usdt(qty * entry_p, sym)
        cur_val_usdt = _quote_to_usdt(qty * live_p, sym)
        if r["direction"] == "SHORT":
            unreal_usdt = cost_usdt - cur_val_usdt
        else:
            unreal_usdt = cur_val_usdt - cost_usdt
        unreal_pct = ((unreal_usdt / cost_usdt) * 100.0) if cost_usdt > 0 else 0.0

        can_edit_risk = r["record_source"] == "ai_trader_positions"
        edit_risk_disabled_reason = (
            ""
            if can_edit_risk
            else "Spot holdings do not store position-level SL/TP brackets. Use a STOP_LIMIT order on Spot Trading."
        )
        can_close = True
        close_disabled_reason = ""
        if r["record_source"] == "spot_positions" and float(r.get("available_quantity") if r.get("available_quantity") is not None else qty) <= 1e-8:
            can_close = False
            close_disabled_reason = "Entire quantity is locked in an open limit sell order. Cancel that open order first."
        elif mode == "LIVE":
            if not kyc_ok:
                can_close = False
                close_disabled_reason = f"Live close blocked: {kyc_reason}"
            elif not (ex_status.get("binance_spot", {}).get("configured") and ex_status.get("binance_spot", {}).get("enabled")):
                can_close = False
                close_disabled_reason = "Live exchange API is not configured/enabled in Settings -> Exchanges."

        item = {
            **r,
            "market": "IN INR" if _quote_is_inr(sym) else "GLOBAL USDT",
            "quote_currency": "INR" if _quote_is_inr(sym) else "USDT",
            "current_price": round(live_p, 8),
            "price_stale": is_stale,
            "price_source": feed_source if not is_stale else "entry_fallback_stale",
            "allocated_capital_usdt": round(cost_usdt, 6),
            "allocated_capital": _conv(cost_usdt, currency),
            "current_value_usdt": round(cur_val_usdt, 6),
            "current_value": _conv(cur_val_usdt, currency),
            "unrealized_pnl_usdt": round(unreal_usdt, 6),
            "unrealized_pnl": _conv(unreal_usdt, currency),
            "unrealized_pnl_pct": round(unreal_pct, 2),
            "currency": currency,
            "can_edit_risk": can_edit_risk,
            "edit_risk_disabled_reason": edit_risk_disabled_reason,
            "can_close": can_close,
            "close_disabled_reason": close_disabled_reason,
            "requires_confirmation": mode == "LIVE",
        }
        enriched.append(item)

    # Apply filters strictly
    filtered = []
    q = str(search or "").strip().upper()
    ex_f = str(exchange_filter or "").strip().lower()
    acc_f = str(account_filter or "").strip().lower()
    for it in enriched:
        if origin_filter != "ALL" and it["trade_origin"] != origin_filter:
            continue
        if ex_f and ex_f != "all" and str(it["exchange"]).lower() != ex_f:
            continue
        if acc_f and acc_f != "all" and str(it["account"]).lower() != acc_f:
            continue
        if q and q not in it["symbol"] and q not in str(it.get("bot_name") or "").upper() and q not in str(it.get("strategy") or "").upper():
            continue
        filtered.append(it)

    meta = {
        "feed_source": feed_source,
        "feed_error": feed_error,
        "data_stale": stale_count > 0 or bool(feed_error and syms),
        "stale_symbols_count": stale_count,
        "all_exchanges": sorted({it["exchange"] for it in enriched}),
        "all_accounts": sorted({it["account"] for it in enriched}),
    }
    return filtered, meta


async def _collect_transactions(
    db,
    user_id: str,
    mode: str,
    currency: str,
    *,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    symbol: Optional[str] = None,
    exchange: Optional[str] = None,
    account: Optional[str] = None,
    origin: str = "ALL",
    outcome: str = "ALL",
    status: Optional[str] = None,
    search: Optional[str] = None,
) -> List[Dict[str, Any]]:
    bot_map = await _load_bot_map(db, user_id)
    rows: List[Dict[str, Any]] = []

    # 1. AI Auto Trader executions (BUY/SELL)
    if mode in {"PAPER", "LIVE"}:
        try:
            ai_txs = await db.ai_trader_transactions.find(
                {"user_id": user_id, "mode": mode}, {"_id": 0}
            ).sort("created_at", -1).limit(500).to_list(500)
            for t in ai_txs:
                ttype = str(t.get("type") or "").upper()
                if ttype not in {"BUY", "SELL"}:
                    continue
                net_pnl_usdt = float(t["realized_pnl_usdt"]) if t.get("realized_pnl_usdt") is not None else None
                fee_usdt = float(t.get("fee_usdt") or 0.0)
                gross_pnl_usdt = (round(net_pnl_usdt + fee_usdt, 6) if net_pnl_usdt is not None else None)
                sym = str(t.get("symbol") or "").upper()
                venue = "paper_sandbox" if mode == "PAPER" else "binance_spot"
                px = float(t.get("price") or 0.0)
                entry_px = float(t.get("entry_price") or px) if ttype == "SELL" else px
                exit_px = px if ttype == "SELL" else None
                rows.append({
                    "id": str(t.get("id") or ""),
                    "record_source": "ai_trader_transactions",
                    "exchange_order_id": str(t.get("exchange_order_id") or ""),
                    "execution_ref": str(t.get("order_id") or t.get("id") or ""),
                    "symbol": sym,
                    "market": "IN INR" if _quote_is_inr(sym) else "GLOBAL USDT",
                    "trade_origin": "AI",
                    "bot_id": "ai_auto_trader",
                    "bot_name": "AI Auto Trader",
                    "strategy": "AI Auto Trader",
                    "entry_timestamp": t.get("created_at") if ttype == "BUY" else None,
                    "exit_timestamp": t.get("created_at") if ttype == "SELL" else None,
                    "created_at": t.get("created_at"),
                    "direction": ttype,
                    "entry_price": entry_px,
                    "exit_price": exit_px,
                    "quantity": float(t.get("quantity") or 0.0),
                    "amount_usdt": float(t.get("amount_usdt") or 0.0),
                    "amount": _conv(float(t.get("amount_usdt") or 0.0), currency),
                    "gross_pnl_usdt": gross_pnl_usdt,
                    "gross_pnl": _conv(gross_pnl_usdt, currency),
                    "fees_usdt": round(fee_usdt, 6),
                    "fees": _conv(fee_usdt, currency, decimals=4),
                    "net_pnl_usdt": round(net_pnl_usdt, 6) if net_pnl_usdt is not None else None,
                    "net_pnl": _conv(net_pnl_usdt, currency),
                    "status": "FILLED",
                    "exchange": venue,
                    "exchange_label": _format_exchange_label(venue, mode),
                    "account": _account_label(mode, "ai_trader_transactions", venue),
                    "mode": mode,
                    "currency": currency,
                    "reason": str(t.get("reason") or ""),
                    "is_closed_trade": ttype == "SELL" and net_pnl_usdt is not None,
                })
        except Exception as e:
            logger.warning("Failed reading ai_trader_transactions: %s", e)

    # 2. Manual & Bot trades (`db.trades`) — strictly mode-matched
    try:
        raw_trades = await db.trades.find(
            {"user_id": user_id}, {"_id": 0}
        ).sort("created_at", -1).limit(500).to_list(500)
        for t in raw_trades:
            env = str(t.get("environment") or "PAPER").upper()
            if env != mode:
                continue
            sym = str(t.get("symbol") or "").upper()
            side = str(t.get("side") or "BUY").upper()
            origin_t = _classify_origin_from_trade(t)
            bot_id = t.get("bot_id")
            bot_doc = bot_map.get(str(bot_id)) if bot_id else None
            bot_name = bot_doc.get("name") if bot_doc else ("AI Bot" if origin_t == "AI" else "")
            strategy = (
                f"{bot_doc.get('timeframe', '1h')} · {str(bot_doc.get('model', 'ai')).upper()}"
                if bot_doc
                else ("Bot Strategy" if origin_t == "AI" else "Manual Spot")
            )
            qty = float(t.get("quantity") or 0.0)
            px = float(t.get("price") or 0.0)
            fee_usdt = float(t.get("fee") or 0.0)
            has_realized = side == "SELL" and t.get("realized_pnl") is not None
            net_pnl_usdt = float(t.get("realized_pnl")) if has_realized else None
            gross_pnl_usdt = (round(net_pnl_usdt + fee_usdt, 6) if net_pnl_usdt is not None else None)
            amt_usdt = float(t.get("quote_amount") or _quote_to_usdt(qty * px, sym))
            venue = "paper_sandbox" if mode == "PAPER" else ("binance_testnet" if mode == "TESTNET" else "binance_spot")
            rows.append({
                "id": str(t.get("id") or ""),
                "record_source": "trades",
                "exchange_order_id": str(t.get("exchange_order_id") or ""),
                "execution_ref": str(t.get("spot_order_id") or t.get("order_id") or t.get("id") or ""),
                "symbol": sym,
                "market": "IN INR" if _quote_is_inr(sym) else "GLOBAL USDT",
                "trade_origin": origin_t,
                "bot_id": str(bot_id) if bot_id else None,
                "bot_name": bot_name,
                "strategy": strategy,
                "entry_timestamp": t.get("created_at") if side == "BUY" else None,
                "exit_timestamp": t.get("created_at") if side == "SELL" else None,
                "created_at": t.get("created_at"),
                "direction": side,
                "entry_price": px if side == "BUY" else None,
                "exit_price": px if side == "SELL" else None,
                "quantity": qty,
                "amount_usdt": round(amt_usdt, 6),
                "amount": _conv(amt_usdt, currency),
                "gross_pnl_usdt": gross_pnl_usdt,
                "gross_pnl": _conv(gross_pnl_usdt, currency),
                "fees_usdt": round(fee_usdt, 6),
                "fees": _conv(fee_usdt, currency, decimals=4),
                "net_pnl_usdt": round(net_pnl_usdt, 6) if net_pnl_usdt is not None else None,
                "net_pnl": _conv(net_pnl_usdt, currency),
                "status": "FILLED",
                "exchange": venue,
                "exchange_label": _format_exchange_label(venue, mode),
                "account": _account_label(mode, "trades", venue),
                "mode": mode,
                "currency": currency,
                "reason": str(t.get("source") or ""),
                "is_closed_trade": has_realized,
            })
    except Exception as e:
        logger.warning("Failed reading trades: %s", e)

    # Apply filters strictly
    sym_f = str(symbol or "").strip().upper()
    ex_f = str(exchange or "").strip().lower()
    acc_f = str(account or "").strip().lower()
    st_f = str(status or "").strip().upper()
    out_f = str(outcome or "ALL").strip().upper()
    q = str(search or "").strip().upper()

    filtered: List[Dict[str, Any]] = []
    for r in rows:
        if not _in_date_range(r.get("created_at"), date_from, date_to):
            continue
        if origin != "ALL" and r["trade_origin"] != origin:
            continue
        if sym_f and sym_f != "ALL" and sym_f not in r["symbol"]:
            continue
        if ex_f and ex_f != "all" and str(r["exchange"]).lower() != ex_f:
            continue
        if acc_f and acc_f != "all" and str(r["account"]).lower() != acc_f:
            continue
        if st_f and st_f != "ALL" and r["status"] != st_f:
            continue
        if out_f == "PROFIT":
            if r["net_pnl_usdt"] is None or r["net_pnl_usdt"] <= 0:
                continue
        elif out_f == "LOSS":
            if r["net_pnl_usdt"] is None or r["net_pnl_usdt"] >= 0:
                continue
        if q:
            hay = " ".join([
                str(r.get("id") or ""),
                str(r.get("exchange_order_id") or ""),
                str(r.get("execution_ref") or ""),
                str(r.get("symbol") or ""),
                str(r.get("bot_name") or ""),
                str(r.get("strategy") or ""),
                str(r.get("reason") or ""),
            ]).upper()
            if q not in hay:
                continue
        filtered.append(r)

    filtered.sort(key=lambda x: str(x.get("created_at") or ""), reverse=True)
    return filtered


async def _collect_orders(
    db,
    user_id: str,
    mode: str,
    currency: str,
    *,
    status_filter: Optional[str] = None,
    origin: str = "ALL",
    exchange: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    search: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    rows: List[Dict[str, Any]] = []

    # 1. AI Auto Trader orders
    if mode in {"PAPER", "LIVE"}:
        try:
            ai_orders = await db.ai_trader_orders.find(
                {"user_id": user_id, "mode": mode}, {"_id": 0}
            ).sort("created_at", -1).limit(300).to_list(300)
            for o in ai_orders:
                norm_st = _classify_order_status(o.get("status"))
                sym = str(o.get("symbol") or "").upper()
                venue = "paper_sandbox" if mode == "PAPER" else "binance_spot"
                rows.append({
                    "id": str(o.get("id") or ""),
                    "record_source": "ai_trader_orders",
                    "exchange_order_id": str(o.get("exchange_order_id") or ""),
                    "client_order_id": str(o.get("client_order_id") or ""),
                    "symbol": sym,
                    "side": str(o.get("side") or "").upper(),
                    "order_type": str(o.get("order_type") or "MARKET").upper(),
                    "trade_origin": "AI",
                    "quantity": float(o.get("requested_quantity") or o.get("filled_quantity") or 0.0),
                    "filled_quantity": float(o.get("filled_quantity") or 0.0),
                    "price": float(o.get("filled_price") or 0.0) or None,
                    "quote_amount_usdt": float(o.get("filled_quote_usdt") or o.get("requested_quote_usdt") or 0.0),
                    "quote_amount": _conv(float(o.get("filled_quote_usdt") or o.get("requested_quote_usdt") or 0.0), currency),
                    "fee_usdt": float(o.get("fee_usdt") or 0.0),
                    "fee": _conv(float(o.get("fee_usdt") or 0.0), currency, decimals=4),
                    "status": norm_st,
                    "raw_status": str(o.get("status") or ""),
                    "rejection_reason": str(o.get("error") or o.get("rejection_reason") or ""),
                    "exchange": venue,
                    "exchange_label": _format_exchange_label(venue, mode),
                    "account": _account_label(mode, "ai_trader_orders", venue),
                    "mode": mode,
                    "currency": currency,
                    "can_cancel": False,
                    "created_at": o.get("created_at"),
                    "updated_at": o.get("updated_at"),
                })
        except Exception as e:
            logger.warning("Failed reading ai_trader_orders: %s", e)

    # 2. Manual Spot orders
    try:
        sp_orders = await db.spot_orders.find(
            {"user_id": user_id, "mode": mode}, {"_id": 0}
        ).sort("created_at", -1).limit(300).to_list(300)
        for o in sp_orders:
            raw_st = str(o.get("status") or "").upper()
            norm_st = _classify_order_status(raw_st)
            sym = str(o.get("symbol") or "").upper()
            venue = str(o.get("exchange_venue") or ("paper_sandbox" if mode == "PAPER" else "binance_spot"))
            rows.append({
                "id": str(o.get("id") or ""),
                "record_source": "spot_orders",
                "exchange_order_id": str(o.get("exchange_order_id") or ""),
                "client_order_id": str(o.get("client_order_id") or ""),
                "symbol": sym,
                "side": str(o.get("side") or "").upper(),
                "order_type": str(o.get("order_type") or "MARKET").upper(),
                "trade_origin": "MANUAL",
                "quantity": float(o.get("quantity") or 0.0),
                "filled_quantity": float(o.get("filled_quantity") or 0.0),
                "price": float(o.get("average_fill_price") or o.get("limit_price") or 0.0) or None,
                "quote_amount_usdt": float(o.get("quote_amount") or 0.0),
                "quote_amount": _conv(float(o.get("quote_amount") or 0.0), currency),
                "fee_usdt": float(o.get("fee_usdt") or 0.0),
                "fee": _conv(float(o.get("fee_usdt") or 0.0), currency, decimals=4),
                "status": norm_st,
                "raw_status": raw_st,
                "rejection_reason": str(o.get("rejection_reason") or o.get("error") or ""),
                "exchange": venue,
                "exchange_label": _format_exchange_label(venue, mode),
                "account": _account_label(mode, "spot_orders", venue),
                "mode": mode,
                "currency": currency,
                "can_cancel": raw_st == "OPEN",
                "created_at": o.get("created_at"),
                "updated_at": o.get("updated_at"),
            })
    except Exception as e:
        logger.warning("Failed reading spot_orders: %s", e)

    # 3. Generic orders (`db.orders`) if tagged with matching environment (default PAPER only if explicit)
    try:
        gen_orders = await db.orders.find(
            {"user_id": user_id}, {"_id": 0}
        ).sort("created_at", -1).limit(200).to_list(200)
        for o in gen_orders:
            env = str(o.get("environment") or o.get("mode") or "PAPER").upper()
            if env != mode:
                continue
            raw_st = str(o.get("status") or "").upper()
            norm_st = _classify_order_status(raw_st)
            src = str(o.get("source") or "").upper()
            org = "AI" if ("AI" in src or "BOT" in src) else "MANUAL"
            venue = str(o.get("exchange_venue") or ("paper_sandbox" if mode == "PAPER" else "binance_spot"))
            rows.append({
                "id": str(o.get("id") or ""),
                "record_source": "orders",
                "exchange_order_id": str(o.get("exchange_order_id") or ""),
                "client_order_id": str(o.get("client_order_id") or ""),
                "symbol": str(o.get("symbol") or "").upper(),
                "side": str(o.get("side") or "").upper(),
                "order_type": str(o.get("order_type") or "MARKET").upper(),
                "trade_origin": org,
                "quantity": float(o.get("quantity") or o.get("filled_quantity") or 0.0),
                "filled_quantity": float(o.get("filled_quantity") or 0.0),
                "price": float(o.get("average_fill_price") or o.get("price") or 0.0) or None,
                "quote_amount_usdt": float(o.get("filled_quote") or o.get("quote_amount") or 0.0),
                "quote_amount": _conv(float(o.get("filled_quote") or o.get("quote_amount") or 0.0), currency),
                "fee_usdt": float(o.get("fee") or 0.0),
                "fee": _conv(float(o.get("fee") or 0.0), currency, decimals=4),
                "status": norm_st,
                "raw_status": raw_st,
                "rejection_reason": str(o.get("rejection_reason") or o.get("error") or ""),
                "exchange": venue,
                "exchange_label": _format_exchange_label(venue, mode),
                "account": _account_label(mode, "orders", venue),
                "mode": mode,
                "currency": currency,
                "can_cancel": False,
                "created_at": o.get("created_at"),
                "updated_at": o.get("updated_at"),
            })
    except Exception as e:
        logger.warning("Failed reading orders: %s", e)

    # Filter before status tab counts? Count across all mode/date/origin matches first so tabs stay accurate!
    ex_f = str(exchange or "").strip().lower()
    q = str(search or "").strip().upper()
    base_filtered: List[Dict[str, Any]] = []
    for r in rows:
        if not _in_date_range(r.get("created_at"), date_from, date_to):
            continue
        if origin != "ALL" and r["trade_origin"] != origin:
            continue
        if ex_f and ex_f != "all" and str(r["exchange"]).lower() != ex_f:
            continue
        if q:
            hay = f"{r['id']} {r['exchange_order_id']} {r['symbol']} {r['rejection_reason']}".upper()
            if q not in hay:
                continue
        base_filtered.append(r)

    counts = {
        "ALL": len(base_filtered),
        "PENDING": 0,
        "PARTIALLY_FILLED": 0,
        "FILLED": 0,
        "CANCELLED": 0,
        "REJECTED": 0,
        "EXPIRED": 0,
    }
    for r in base_filtered:
        if r["status"] in counts:
            counts[r["status"]] += 1

    st_f = str(status_filter or "ALL").strip().upper()
    final_rows = base_filtered if st_f in {"", "ALL"} else [r for r in base_filtered if r["status"] == st_f]
    final_rows.sort(key=lambda x: str(x.get("created_at") or ""), reverse=True)
    return final_rows, counts


async def get_overview(
    db,
    user_id: str,
    *,
    mode: str = "PAPER",
    exchange: Optional[str] = None,
    account: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    currency: str = "USD",
) -> Dict[str, Any]:
    mode_u = _norm_mode(mode)
    cur_u = _norm_currency(currency)
    now_iso = _now_iso()

    active_rows, active_meta = await _collect_active_positions(
        db, user_id, mode_u, cur_u, exchange_filter=exchange, account_filter=account
    )
    tx_rows = await _collect_transactions(
        db,
        user_id,
        mode_u,
        cur_u,
        date_from=date_from,
        date_to=date_to,
        exchange=exchange,
        account=account,
    )
    order_rows, order_counts = await _collect_orders(
        db, user_id, mode_u, cur_u, exchange=exchange, date_from=date_from, date_to=date_to
    )

    active_ai = sum(1 for r in active_rows if r["trade_origin"] == "AI")
    active_manual = sum(1 for r in active_rows if r["trade_origin"] == "MANUAL")
    unrealized_usdt = round(sum(float(r["unrealized_pnl_usdt"] or 0.0) for r in active_rows), 6)

    closed_txs = [r for r in tx_rows if r["is_closed_trade"] and r["net_pnl_usdt"] is not None]
    realized_usdt = round(sum(float(r["net_pnl_usdt"] or 0.0) for r in closed_txs), 6)
    total_fees_usdt = round(sum(float(r["fees_usdt"] or 0.0) for r in tx_rows), 6)
    wins = sum(1 for r in closed_txs if float(r["net_pnl_usdt"]) > 0)
    losses = sum(1 for r in closed_txs if float(r["net_pnl_usdt"]) < 0)
    decided = wins + losses
    win_rate = round((wins / decided) * 100.0, 2) if decided > 0 else None

    # Available buying power — strictly mode-isolated!
    ai_vault_avail_usdt: Optional[float] = None
    spot_paper_cash_usdt: Optional[float] = None
    buying_power_usdt: Optional[float] = None
    buying_power_note = ""
    ai_trader_status = "STOPPED"

    try:
        ai_cfg = await ai_trading_engine.get_or_create_config(db, user_id)
        if str(ai_cfg.get("execution_mode") or "PAPER").upper() == mode_u:
            ai_trader_status = str(ai_cfg.get("status") or "STOPPED").upper()
    except Exception:
        pass

    if mode_u == "PAPER":
        try:
            vault = await ai_trading_engine.get_or_create_vault(db, user_id, "PAPER")
            ai_vault_avail_usdt = float(vault.get("available_balance_usdt") or 0.0)
        except Exception:
            ai_vault_avail_usdt = 0.0
        try:
            p = await db.portfolios.find_one({"user_id": user_id}, {"_id": 0})
            spot_paper_cash_usdt = float((p or {}).get("cash") or 0.0)
        except Exception:
            spot_paper_cash_usdt = 0.0
        buying_power_usdt = round((ai_vault_avail_usdt or 0.0) + (spot_paper_cash_usdt or 0.0), 6)
        buying_power_note = (
            f"Isolated Paper Sandbox: AI Vault {_conv(ai_vault_avail_usdt, cur_u):,.2f} "
            f"+ Spot Paper Cash {_conv(spot_paper_cash_usdt, cur_u):,.2f} {cur_u}"
        )
    else:
        ex_id = "binance_spot" if mode_u == "LIVE" else "binance_testnet"
        client, err = await spot_service._get_binance_client(db, user_id, ex_id)
        if client:
            try:
                bal = await client.get_asset_balance("USDT")
                buying_power_usdt = float(bal.get("free") or 0.0)
                buying_power_note = f"Verified free USDT on {_format_exchange_label(ex_id, mode_u)}."
            except Exception as e:
                buying_power_note = f"Exchange balance check unavailable: {e}"
        else:
            buying_power_note = err or f"{_format_exchange_label(ex_id, mode_u)} not connected."

    ex_status = await _load_exchange_status(db, user_id)
    backtesting_summary = await _load_backtesting_summary(db, user_id)

    all_exchanges = sorted(set(active_meta["all_exchanges"]) | {r["exchange"] for r in tx_rows} | {r["exchange"] for r in order_rows})
    all_accounts = sorted(set(active_meta["all_accounts"]) | {r["account"] for r in tx_rows} | {r["account"] for r in order_rows})

    if date_from or date_to:
        calc_period = f"{date_from or 'Inception'} to {date_to or 'Today'} (UTC)"
    else:
        calc_period = "All time (UTC)"

    # Count active legacy bots too
    active_bots_count = 0
    try:
        active_bots_count = await db.bots.count_documents({"user_id": user_id, "active": True})
    except Exception:
        active_bots_count = 0

    return {
        "mode": mode_u,
        "currency": cur_u,
        "inr_per_usdt": INR_PER_USDT,
        "calculation_period": calc_period,
        "last_updated": now_iso,
        "data_stale": active_meta["data_stale"],
        "market_source": active_meta["feed_source"],
        "market_error": active_meta["feed_error"],
        "total_active_positions": len(active_rows),
        "active_ai_trades": active_ai,
        "active_manual_trades": active_manual,
        "unrealized_pnl_usdt": unrealized_usdt,
        "unrealized_pnl": _conv(unrealized_usdt, cur_u),
        "realized_pnl_usdt": realized_usdt,
        "realized_pnl": _conv(realized_usdt, cur_u),
        "available_buying_power_usdt": round(buying_power_usdt, 6) if buying_power_usdt is not None else None,
        "available_buying_power": _conv(buying_power_usdt, cur_u),
        "ai_vault_available_usdt": round(ai_vault_avail_usdt, 6) if ai_vault_avail_usdt is not None else None,
        "ai_vault_available": _conv(ai_vault_avail_usdt, cur_u),
        "spot_paper_cash_usdt": round(spot_paper_cash_usdt, 6) if spot_paper_cash_usdt is not None else None,
        "spot_paper_cash": _conv(spot_paper_cash_usdt, cur_u),
        "buying_power_note": buying_power_note,
        "total_trading_fees_usdt": total_fees_usdt,
        "total_trading_fees": _conv(total_fees_usdt, cur_u, decimals=4),
        "win_rate_pct": win_rate,
        "winning_trades": wins,
        "losing_trades": losses,
        "closed_trades_count": len(closed_txs),
        "open_orders_count": order_counts.get("PENDING", 0) + order_counts.get("PARTIALLY_FILLED", 0),
        "ai_trader_status": ai_trader_status,
        "active_bots_count": active_bots_count,
        "exchange_status": ex_status,
        "available_exchanges": all_exchanges,
        "available_accounts": all_accounts,
        "backtesting_summary": backtesting_summary,
    }


async def get_active_trades(
    db,
    user_id: str,
    *,
    mode: str = "PAPER",
    origin: str = "ALL",
    exchange: Optional[str] = None,
    account: Optional[str] = None,
    currency: str = "USD",
    search: Optional[str] = None,
) -> Dict[str, Any]:
    mode_u = _norm_mode(mode)
    cur_u = _norm_currency(currency)
    org_u = _norm_origin(origin)
    items, meta = await _collect_active_positions(
        db,
        user_id,
        mode_u,
        cur_u,
        origin_filter=org_u,
        exchange_filter=exchange,
        account_filter=account,
        search=search,
    )
    return {
        "mode": mode_u,
        "origin": org_u,
        "currency": cur_u,
        "items": items,
        "count": len(items),
        "last_updated": _now_iso(),
        **meta,
    }


async def update_position_risk(
    db,
    user_id: str,
    position_id: str,
    *,
    mode: str = "PAPER",
    stop_loss: Optional[float] = None,
    take_profit: Optional[float] = None,
) -> Dict[str, Any]:
    mode_u = _norm_mode(mode)
    if stop_loss is None and take_profit is None:
        raise ValueError("Provide stop_loss and/or take_profit to update.")

    # Ownership-verified lookup in AI Auto Trader positions
    pos = await db.ai_trader_positions.find_one(
        {"id": position_id, "user_id": user_id, "mode": mode_u, "status": "OPEN"}, {"_id": 0}
    )
    if not pos:
        # Check whether it belongs to manual/spot positions so we return an explicit explanation
        if str(position_id).startswith("spot_") or await db.positions.find_one({"id": position_id, "user_id": user_id}, {"_id": 0}):
            raise ValueError(
                "Spot holdings do not support position-level SL/TP brackets. Place or modify a STOP_LIMIT order on Spot Trading instead."
            )
        raise LookupError("Open AI position not found for this account and trading mode.")

    entry = float(pos.get("average_entry_price") or 0.0)
    direction = str(pos.get("direction") or "LONG").upper()
    updates: Dict[str, Any] = {"updated_at": _now_iso()}

    if stop_loss is not None:
        sl_v = float(stop_loss)
        if not math.isfinite(sl_v) or sl_v <= 0:
            raise ValueError("Stop-loss price must be a positive number.")
        if direction == "LONG" and entry > 0 and sl_v >= entry:
            raise ValueError(f"Stop-loss ({sl_v}) must be below entry price ({entry}) for a LONG position.")
        if direction == "SHORT" and entry > 0 and sl_v <= entry:
            raise ValueError(f"Stop-loss ({sl_v}) must be above entry price ({entry}) for a SHORT position.")
        updates["stop_loss"] = round(sl_v, 8)

    if take_profit is not None:
        tp_v = float(take_profit)
        if not math.isfinite(tp_v) or tp_v <= 0:
            raise ValueError("Take-profit price must be a positive number.")
        if direction == "LONG" and entry > 0 and tp_v <= entry:
            raise ValueError(f"Take-profit ({tp_v}) must be above entry price ({entry}) for a LONG position.")
        if direction == "SHORT" and entry > 0 and tp_v >= entry:
            raise ValueError(f"Take-profit ({tp_v}) must be below entry price ({entry}) for a SHORT position.")
        updates["take_profit"] = round(tp_v, 8)

    await db.ai_trader_positions.update_one(
        {"id": pos["id"], "user_id": user_id, "mode": mode_u},
        {"$set": updates},
    )
    updated = await db.ai_trader_positions.find_one(
        {"id": pos["id"], "user_id": user_id, "mode": mode_u}, {"_id": 0}
    )
    try:
        await emit_notification(
            db,
            user_id=user_id,
            kind="system",
            event_type="RISK_SETTINGS_UPDATED",
            category="SYSTEM",
            title=f"[RISK UPDATED] {pos['symbol']} ({mode_u})",
            body=f"SL: {updated.get('stop_loss')} · TP: {updated.get('take_profit')}",
            symbol=pos["symbol"],
            status="INFO",
            dedup_ttl=1.0,
        )
    except Exception:
        pass
    return {"status": "ok", "position": updated}


async def close_active_position(
    db,
    user_id: str,
    position_id: str,
    *,
    mode: str = "PAPER",
    record_source: Optional[str] = None,
    user_confirmed: bool = False,
    idempotency_key: Optional[str] = None,
) -> Dict[str, Any]:
    mode_u = _norm_mode(mode)
    if mode_u == "LIVE" and not user_confirmed:
        raise PermissionError("Explicit confirmation is required before closing any LIVE position.")

    idem = f"close:{user_id}:{mode_u}:{position_id}:{idempotency_key or ''}"
    if idempotency_key:
        cached = _check_idempotency(idem)
        if cached is not None:
            return {**cached, "idempotent_replay": True}

    src = str(record_source or "").strip().lower()
    if src == "ai_trader_positions" or not src:
        pos = await db.ai_trader_positions.find_one(
            {"id": position_id, "user_id": user_id, "mode": mode_u, "status": "OPEN"}, {"_id": 0}
        )
        if pos:
            result = await ai_trading_engine.close_position_manual(db, user_id, pos["symbol"], mode=mode_u)
            payload = {"status": "ok", "record_source": "ai_trader_positions", "symbol": pos["symbol"], "result": result}
            if idempotency_key:
                _store_idempotency(idem, payload)
            return payload

    # Manual/bot spot position in `db.positions` (currently PAPER supported via spot_service)
    if mode_u == "PAPER":
        spot_pos = None
        if str(position_id).startswith(f"spot_{mode_u}_"):
            sym_guess = str(position_id).split(f"spot_{mode_u}_", 1)[1].upper()
            spot_pos = await db.positions.find_one({"user_id": user_id, "symbol": sym_guess}, {"_id": 0})
        if not spot_pos:
            spot_pos = await db.positions.find_one({"id": position_id, "user_id": user_id}, {"_id": 0})
        if spot_pos and str(spot_pos.get("environment") or "PAPER").upper() == "PAPER":
            avail_q = float(spot_pos.get("quantity") or 0.0)
            if avail_q <= 1e-8:
                raise ValueError("Available quantity is locked in an open limit sell order. Cancel that open order first.")
            result = await spot_service.place_manual_spot_order(
                db,
                user_id,
                symbol=spot_pos["symbol"],
                side="SELL",
                order_type="MARKET",
                mode="PAPER",
                quantity=avail_q,
                user_confirmed=True,
            )
            payload = {"status": "ok", "record_source": "spot_positions", "symbol": spot_pos["symbol"], "result": result}
            if idempotency_key:
                _store_idempotency(idem, payload)
            return payload

    raise LookupError("Open position not found or unsupported for close in the selected mode.")


async def get_transactions(
    db,
    user_id: str,
    *,
    mode: str = "PAPER",
    currency: str = "USD",
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    symbol: Optional[str] = None,
    exchange: Optional[str] = None,
    account: Optional[str] = None,
    origin: str = "ALL",
    outcome: str = "ALL",
    status: Optional[str] = None,
    search: Optional[str] = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 20,
) -> Dict[str, Any]:
    mode_u = _norm_mode(mode)
    cur_u = _norm_currency(currency)
    rows = await _collect_transactions(
        db,
        user_id,
        mode_u,
        cur_u,
        date_from=date_from,
        date_to=date_to,
        symbol=symbol,
        exchange=exchange,
        account=account,
        origin=_norm_origin(origin),
        outcome=outcome,
        status=status,
        search=search,
    )

    sort_key_map = {
        "created_at": lambda r: str(r.get("created_at") or ""),
        "symbol": lambda r: str(r.get("symbol") or ""),
        "net_pnl": lambda r: float(r["net_pnl_usdt"]) if r["net_pnl_usdt"] is not None else -1e18,
        "fees": lambda r: float(r["fees_usdt"] or 0.0),
        "quantity": lambda r: float(r["quantity"] or 0.0),
        "price": lambda r: float(r.get("exit_price") or r.get("entry_price") or 0.0),
        "amount": lambda r: float(r.get("amount_usdt") or 0.0),
    }
    key_fn = sort_key_map.get(str(sort_by or "created_at").lower(), sort_key_map["created_at"])
    reverse = str(sort_dir or "desc").lower() != "asc"
    rows.sort(key=key_fn, reverse=reverse)

    total = len(rows)
    ps = max(5, min(int(page_size or 20), 100))
    pg = max(1, int(page or 1))
    total_pages = max(1, math.ceil(total / ps))
    pg = min(pg, total_pages)
    start = (pg - 1) * ps

    return {
        "mode": mode_u,
        "currency": cur_u,
        "items": rows[start : start + ps],
        "total": total,
        "page": pg,
        "page_size": ps,
        "total_pages": total_pages,
        "last_updated": _now_iso(),
    }


def render_transactions_csv(rows: List[Dict[str, Any]], mode: str, currency: str) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Transaction ID", "Exchange Order ID", "Execution Ref", "Mode", "Symbol", "Origin",
        "Bot Name", "Strategy", "Timestamp (UTC)", "Direction", "Entry Price", "Exit Price",
        "Quantity", f"Gross P&L ({currency})", f"Fees ({currency})", f"Net Realized P&L ({currency})",
        "Status", "Exchange", "Account",
    ])
    for r in rows:
        writer.writerow([
            _safe_csv_cell(r.get("id")),
            _safe_csv_cell(r.get("exchange_order_id")),
            _safe_csv_cell(r.get("execution_ref")),
            _safe_csv_cell(mode),
            _safe_csv_cell(r.get("symbol")),
            _safe_csv_cell(r.get("trade_origin")),
            _safe_csv_cell(r.get("bot_name")),
            _safe_csv_cell(r.get("strategy")),
            _safe_csv_cell(r.get("created_at")),
            _safe_csv_cell(r.get("direction")),
            _safe_csv_cell(r.get("entry_price")),
            _safe_csv_cell(r.get("exit_price")),
            _safe_csv_cell(r.get("quantity")),
            _safe_csv_cell(r.get("gross_pnl")),
            _safe_csv_cell(r.get("fees")),
            _safe_csv_cell(r.get("net_pnl")),
            _safe_csv_cell(r.get("status")),
            _safe_csv_cell(r.get("exchange_label")),
            _safe_csv_cell(r.get("account")),
        ])
    return buf.getvalue()


def render_transactions_pdf(rows: List[Dict[str, Any]], mode: str, currency: str, user_email: str = "") -> bytes:
    """Minimal dependency-free valid multi-line PDF report reusing `_pdf_escape`."""
    lines: List[str] = [
        f"SignalForge Transaction History Report ({mode} Mode)",
        f"Account: {user_email or 'Authenticated User'}  |  Currency: {currency}",
        f"Generated: {_now_iso()[:19]} UTC  |  Total Records: {len(rows)}",
        "-" * 92,
        "Date (UTC)       Symbol      Side   Origin  Qty          Net P&L          Fee        Status",
        "-" * 92,
    ]
    for r in rows[:120]:
        dt_s = str(r.get("created_at") or "")[:16].replace("T", " ")
        sym = str(r.get("symbol") or "")[:10].ljust(10)
        side = str(r.get("direction") or "")[:5].ljust(5)
        org = str(r.get("trade_origin") or "")[:6].ljust(6)
        qty_s = f"{float(r.get('quantity') or 0.0):.6f}"[:11].ljust(11)
        pnl_s = ("—" if r.get("net_pnl") is None else f"{float(r['net_pnl']):+,.2f}")[:15].ljust(15)
        fee_s = f"{float(r.get('fees') or 0.0):.4f}"[:10].ljust(10)
        st_s = str(r.get("status") or "")[:8]
        lines.append(f"{dt_s}  {sym}  {side}  {org}  {qty_s}  {pnl_s}  {fee_s}  {st_s}")

    if len(rows) > 120:
        lines.append(f"... {len(rows) - 120} additional rows omitted from PDF preview; use CSV export for complete dataset.")
    lines.append("-" * 92)
    lines.append("Note: Paper and Live modes are strictly isolated. Past performance does not guarantee future results.")

    # Paginate into 46 lines per US Letter page
    per_page = 46
    pages = [lines[i : i + per_page] for i in range(0, len(lines), per_page)] or [lines]

    objects: List[bytes] = []
    # 1: Catalog, 2: Pages placeholder, 3: Font
    objects.append(b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n")
    page_ids = []
    next_id = 4
    page_objs: List[bytes] = []
    for chunk in pages:
        content_lines = ["BT", "/F1 8.5 Tf", "36 756 Td", "13 TL"]
        for i, ln in enumerate(chunk):
            esc = _pdf_escape(ln)
            content_lines.append(f"({esc}) Tj" if i == 0 else f"T* ({esc}) Tj")
        content_lines.append("ET")
        stream_bytes = "\n".join(content_lines).encode("latin-1", "replace")
        p_id = next_id
        c_id = next_id + 1
        next_id += 2
        page_ids.append(f"{p_id} 0 R")
        page_objs.append(
            f"{p_id} 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {c_id} 0 R >> endobj\n".encode("ascii")
        )
        page_objs.append(
            f"{c_id} 0 obj << /Length {len(stream_bytes)} >> stream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream endobj\n"
        )

    objects.append(f"2 0 obj << /Type /Pages /Kids [{' '.join(page_ids)}] /Count {len(page_ids)} >> endobj\n".encode("ascii"))
    objects.append(b"3 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Courier >> endobj\n")
    objects.extend(page_objs)

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)
    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(pdf)


async def get_orders(
    db,
    user_id: str,
    *,
    mode: str = "PAPER",
    currency: str = "USD",
    status: str = "ALL",
    origin: str = "ALL",
    exchange: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    search: Optional[str] = None,
) -> Dict[str, Any]:
    mode_u = _norm_mode(mode)
    cur_u = _norm_currency(currency)
    items, counts = await _collect_orders(
        db,
        user_id,
        mode_u,
        cur_u,
        status_filter=status,
        origin=_norm_origin(origin),
        exchange=exchange,
        date_from=date_from,
        date_to=date_to,
        search=search,
    )
    return {
        "mode": mode_u,
        "currency": cur_u,
        "items": items,
        "status_counts": counts,
        "count": len(items),
        "last_updated": _now_iso(),
    }


async def cancel_order_single(
    db,
    user_id: str,
    order_id: str,
    *,
    mode: str = "PAPER",
    user_confirmed: bool = False,
) -> Dict[str, Any]:
    mode_u = _norm_mode(mode)
    if mode_u == "LIVE" and not user_confirmed:
        raise PermissionError("Explicit confirmation is required before cancelling LIVE orders.")
    res = await spot_service.cancel_manual_spot_order(db, user_id, order_id)
    return {"status": "ok", "order": res}


async def cancel_all_open_orders(
    db,
    user_id: str,
    *,
    mode: str = "PAPER",
    user_confirmed: bool = False,
) -> Dict[str, Any]:
    mode_u = _norm_mode(mode)
    if mode_u == "LIVE" and not user_confirmed:
        raise PermissionError("Explicit confirmation is required before cancelling LIVE open orders.")
    open_spot = await db.spot_orders.find(
        {"user_id": user_id, "mode": mode_u, "status": "OPEN"}, {"_id": 0}
    ).to_list(100)
    cancelled: List[str] = []
    errors: List[Dict[str, str]] = []
    for o in open_spot:
        oid = str(o.get("id") or "")
        try:
            await spot_service.cancel_manual_spot_order(db, user_id, oid)
            cancelled.append(oid)
        except Exception as e:
            errors.append({"order_id": oid, "error": str(e)})
    return {
        "status": "ok",
        "mode": mode_u,
        "cancelled_count": len(cancelled),
        "cancelled_ids": cancelled,
        "errors": errors,
        "note": (
            "No open cancellable spot orders found."
            if not open_spot
            else f"Cancelled {len(cancelled)}/{len(open_spot)} open order(s)."
        ),
    }


async def pause_ai_trading(
    db,
    user_id: str,
    *,
    mode: str = "PAPER",
    user_confirmed: bool = False,
) -> Dict[str, Any]:
    mode_u = _norm_mode(mode)
    if mode_u == "LIVE" and not user_confirmed:
        raise PermissionError("Explicit confirmation is required before pausing LIVE AI trading.")
    res = await ai_trading_engine.control_trader(db, user_id, "PAUSE")
    active_bots = 0
    try:
        active_bots = await db.bots.count_documents({"user_id": user_id, "active": True})
    except Exception:
        pass
    return {
        "status": "ok",
        "ai_trader_status": (res.get("config") or {}).get("status", "PAUSED"),
        "active_legacy_bots": active_bots,
        "note": (
            f"AI Auto Trader paused. Note: {active_bots} separate bot(s) remain active under AI Bots."
            if active_bots > 0
            else "AI Auto Trader paused. Open positions remain governed by your SL/TP exit policy."
        ),
    }


async def reconcile_user_trading(
    db,
    user_id: str,
    *,
    mode: str = "PAPER",
) -> Dict[str, Any]:
    mode_u = _norm_mode(mode)
    now_iso = _now_iso()
    spot_sync = {"checked": 0, "filled": 0}
    spot_error: Optional[str] = None
    try:
        spot_sync = await spot_service.sync_open_orders(db, user_id, mode_u)
    except Exception as e:
        spot_error = str(e)

    vault_ok = False
    vault_error: Optional[str] = None
    if mode_u in {"PAPER", "LIVE"}:
        try:
            v = await ai_trading_engine.get_or_create_vault(db, user_id, mode_u)
            await ai_trading_engine._reconcile_vault_positions(db, user_id, mode_u, v)
            vault_ok = True
        except Exception as e:
            vault_error = str(e)

    open_breaks = []
    try:
        open_breaks = await db.reconciliation_breaks.find(
            {"user_id": user_id, "status": "OPEN"}, {"_id": 0}
        ).sort("created_at", -1).limit(20).to_list(20)
    except Exception:
        pass

    return {
        "status": "ok" if not (spot_error or vault_error) else "partial",
        "mode": mode_u,
        "spot_sync": spot_sync,
        "spot_error": spot_error,
        "ai_vault_reconciled": vault_ok,
        "ai_vault_error": vault_error,
        "open_breaks_count": len(open_breaks),
        "open_breaks": open_breaks,
        "reconciled_at": now_iso,
    }


def _group_realized_series(closed_txs: List[Dict[str, Any]], currency: str, granularity: str) -> List[Dict[str, Any]]:
    buckets: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"pnl_usdt": 0.0, "fees_usdt": 0.0, "trades": 0, "wins": 0, "losses": 0})
    for t in closed_txs:
        dt = _parse_iso(t.get("created_at"))
        if not dt:
            continue
        if granularity == "weekly":
            iso = dt.isocalendar()
            key = f"{iso.year}-W{iso.week:02d}"
        elif granularity == "monthly":
            key = dt.strftime("%Y-%m")
        else:
            key = dt.strftime("%Y-%m-%d")
        pnl = float(t.get("net_pnl_usdt") or 0.0)
        fee = float(t.get("fees_usdt") or 0.0)
        b = buckets[key]
        b["pnl_usdt"] += pnl
        b["fees_usdt"] += fee
        b["trades"] += 1
        if pnl > 0:
            b["wins"] += 1
        elif pnl < 0:
            b["losses"] += 1

    cum = 0.0
    out: List[Dict[str, Any]] = []
    for k in sorted(buckets.keys()):
        b = buckets[k]
        cum += b["pnl_usdt"]
        out.append({
            "period": k,
            "realized_pnl_usdt": round(b["pnl_usdt"], 6),
            "realized_pnl": _conv(b["pnl_usdt"], currency),
            "cumulative_pnl_usdt": round(cum, 6),
            "cumulative_pnl": _conv(cum, currency),
            "fees_usdt": round(b["fees_usdt"], 6),
            "fees": _conv(b["fees_usdt"], currency, decimals=4),
            "trades": b["trades"],
            "wins": b["wins"],
            "losses": b["losses"],
        })
    return out


def _origin_stats(closed_txs: List[Dict[str, Any]], all_txs: List[Dict[str, Any]], origin: str, currency: str) -> Dict[str, Any]:
    c_sub = [t for t in closed_txs if t["trade_origin"] == origin]
    a_sub = [t for t in all_txs if t["trade_origin"] == origin]
    pnls = [float(t["net_pnl_usdt"] or 0.0) for t in c_sub]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    fees_usdt = sum(float(t.get("fees_usdt") or 0.0) for t in a_sub)
    net_usdt = sum(pnls)
    decided = len(wins) + len(losses)
    return {
        "origin": origin,
        "total_trades": len(c_sub),
        "winning_trades": len(wins),
        "losing_trades": len(losses),
        "win_rate_pct": round((len(wins) / decided) * 100.0, 2) if decided > 0 else None,
        "realized_pnl_usdt": round(net_usdt, 6),
        "realized_pnl": _conv(net_usdt, currency),
        "avg_pnl_usdt": round(net_usdt / len(c_sub), 6) if c_sub else None,
        "avg_pnl": _conv(net_usdt / len(c_sub), currency) if c_sub else None,
        "total_fees_usdt": round(fees_usdt, 6),
        "total_fees": _conv(fees_usdt, currency, decimals=4),
    }


async def get_analytics(
    db,
    user_id: str,
    *,
    mode: str = "PAPER",
    currency: str = "USD",
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    exchange: Optional[str] = None,
    account: Optional[str] = None,
) -> Dict[str, Any]:
    mode_u = _norm_mode(mode)
    cur_u = _norm_currency(currency)

    all_txs = await _collect_transactions(
        db, user_id, mode_u, cur_u,
        date_from=date_from, date_to=date_to, exchange=exchange, account=account,
    )
    active_rows, active_meta = await _collect_active_positions(
        db, user_id, mode_u, cur_u, exchange_filter=exchange, account_filter=account
    )

    closed_txs = [t for t in all_txs if t["is_closed_trade"] and t["net_pnl_usdt"] is not None]
    closed_txs.sort(key=lambda x: str(x.get("created_at") or ""))

    pnls = [float(t["net_pnl_usdt"] or 0.0) for t in closed_txs]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    breakeven = len(pnls) - len(wins) - len(losses)
    total_fees_usdt = sum(float(t.get("fees_usdt") or 0.0) for t in all_txs)
    net_realized_usdt = sum(pnls)
    gross_profit_usdt = sum(wins)
    gross_loss_usdt = sum(losses)
    unrealized_usdt = sum(float(r["unrealized_pnl_usdt"] or 0.0) for r in active_rows)
    decided = len(wins) + len(losses)

    # Cumulative realized trade-by-trade series
    cumulative = []
    running = 0.0
    for idx, t in enumerate(closed_txs, start=1):
        p = float(t["net_pnl_usdt"] or 0.0)
        running += p
        cumulative.append({
            "index": idx,
            "date": str(t.get("created_at") or "")[:10],
            "symbol": t["symbol"],
            "origin": t["trade_origin"],
            "trade_pnl": _conv(p, cur_u),
            "cumulative_pnl": _conv(running, cur_u),
        })

    return {
        "mode": mode_u,
        "currency": cur_u,
        "daily": _group_realized_series(closed_txs, cur_u, "daily"),
        "weekly": _group_realized_series(closed_txs, cur_u, "weekly"),
        "monthly": _group_realized_series(closed_txs, cur_u, "monthly"),
        "cumulative": cumulative,
        "comparison": {
            "ai": _origin_stats(closed_txs, all_txs, "AI", cur_u),
            "manual": _origin_stats(closed_txs, all_txs, "MANUAL", cur_u),
        },
        "stats": {
            "total_closed_trades": len(closed_txs),
            "winning_trades": len(wins),
            "losing_trades": len(losses),
            "breakeven_trades": breakeven,
            "win_rate_pct": round((len(wins) / decided) * 100.0, 2) if decided > 0 else None,
            "gross_profit": _conv(gross_profit_usdt, cur_u),
            "gross_loss": _conv(gross_loss_usdt, cur_u),
            "net_realized_pnl": _conv(net_realized_usdt, cur_u),
            "net_realized_pnl_usdt": round(net_realized_usdt, 6),
            "unrealized_pnl": _conv(unrealized_usdt, cur_u),
            "unrealized_pnl_usdt": round(unrealized_usdt, 6),
            "avg_profit_per_win": _conv(sum(wins) / len(wins), cur_u) if wins else None,
            "avg_loss_per_loss": _conv(sum(losses) / len(losses), cur_u) if losses else None,
            "avg_trade_pnl": _conv(net_realized_usdt / len(pnls), cur_u) if pnls else None,
            "total_fees": _conv(total_fees_usdt, cur_u, decimals=4),
            "total_fees_usdt": round(total_fees_usdt, 6),
        },
        "data_stale": active_meta["data_stale"],
        "methodology": (
            f"Realized P&L includes only closed SELL executions recorded in {mode_u} mode after trading fees. "
            "Unrealized P&L reflects live mark-to-market value of currently open positions minus cost basis and is "
            "reported separately from realized charts. Win Rate = Winning Closed Trades / (Winning + Losing Closed Trades). "
            "Backtesting simulations are strictly excluded."
        ),
        "last_updated": _now_iso(),
    }


async def get_safety_alerts(db, user_id: str, mode: str = "PAPER", limit: int = 20) -> Dict[str, Any]:
    mode_u = _norm_mode(mode)
    ex_status = await _load_exchange_status(db, user_id)
    alerts_out: List[Dict[str, Any]] = []
    relevant_types = {
        "ORDER_EXECUTED", "ORDER_FILLED", "ORDER_CANCELLED", "ORDER_REJECTED",
        "ORDER_FAILED", "STOP_LOSS", "TAKE_PROFIT", "POSITION_OPENED", "POSITION_CLOSED",
        "RISK_ALERT", "RISK_LIMIT", "PRICE_ALERT", "RISK_SETTINGS_UPDATED",
    }
    try:
        notifs = await db.notifications.find(
            {"user_id": user_id}, {"_id": 0}
        ).sort("created_at", -1).limit(80).to_list(80)
        for n in notifs:
            et = str(n.get("event_type") or "").upper()
            cat = str(n.get("category") or "").upper()
            title_u = str(n.get("title") or "").upper()
            if (
                et in relevant_types
                or cat in {"EXECUTED", "FAILED", "PROFIT", "LOSS", "SKIPPED"}
                or any(k in title_u for k in ("STOP-LOSS", "STOP LOSS", "TAKE-PROFIT", "TAKE PROFIT", "REJECTED", "FAILED", "ORDER", "ALERT"))
            ):
                alerts_out.append({
                    "id": str(n.get("id") or ""),
                    "title": n.get("title") or "Alert",
                    "message": n.get("message") or n.get("body") or "",
                    "symbol": n.get("symbol"),
                    "category": cat or "SYSTEM",
                    "event_type": et or "SYSTEM",
                    "status": n.get("status") or "INFO",
                    "created_at": n.get("created_at"),
                    "is_read": bool(n.get("is_read") or n.get("read")),
                })
            if len(alerts_out) >= limit:
                break
    except Exception as e:
        logger.warning("Failed reading safety alerts: %s", e)

    # Check open reconciliation breaks scoped to user
    open_breaks_count = 0
    try:
        open_breaks_count = await db.reconciliation_breaks.count_documents({"user_id": user_id, "status": "OPEN"})
    except Exception:
        pass

    return {
        "mode": mode_u,
        "alerts": alerts_out,
        "exchange_status": ex_status,
        "open_reconciliation_breaks": open_breaks_count,
        "last_updated": _now_iso(),
    }
