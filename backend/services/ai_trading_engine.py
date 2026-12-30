"""
AI-Powered Automated Cryptocurrency Trading Engine.

Implements:
1. Strict per-user, per-mode (PAPER / LIVE) isolated capital vaults with INR + USDT accounting.
   - AI NEVER exceeds allocated_capital_usdt and NEVER accesses remaining main wallet balance.
   - Realized profits are tracked in a separate profit_vault_usdt away from allocated principal.
2. Dual Crypto Selection:
   - Option A (MANUAL): trade only user-selected coins (BTC, ETH, BNB, LTC, ADA, etc.).
   - Option B (AUTO): rank & select top crypto opportunities using Trend, Momentum,
     Volume, Volatility, Technical Indicators, Risk/Reward, and Trade AI Intelligence.
3. Trade AI Intelligence Integration:
   - Combines quantitative indicators (RSI, MACD, EMA, SMA, Bollinger, ATR, Volume Surge)
     with the 8-module Trade Intelligence Engine (5 Agents, Market Regime, Circuit Breaker,
     Uncertainty Gauge) AND recent / optional live `/api/ai/signal` Trade Intelligence signals.
4. Automated Buy/Sell Execution & Risk Guardrails:
   - Stop-Loss, Take-Profit, Trailing Stop, and Bearish Trade Intelligence exit rules.
   - Full Active / Paused / Stopped state machine with configurable pause/stop handling.
   - Order idempotency keys (`newClientOrderId`) and verified exchange fills (never faking
     a live trade when an exchange API call fails or keys are missing).
"""
import asyncio
import logging
import os
import socket
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from services import ai_signals, crypto_vault, exchange_adapters, ledger_service, market_data as md, user_settings_service, wallet_service
from services.binance_client import (
    BINANCE_SPOT_BASE,
    BINANCE_TESTNET_BASE,
    BinanceClient,
    BinanceError,
    GeoRestrictedError,
)
from services.indicators import compute_indicators
from services.payment_gateway import INR_PER_USDT
from services.trade_intelligence import build_full_trade_intelligence

logger = logging.getLogger(__name__)

FEE_RATE = 0.001  # 0.1% spot fee in PAPER mode
MIN_PAPER_TRADE_USDT = 1.0  # Allows diversification even with ₹2,000 (~$22.73) allocation
MIN_LIVE_TRADE_USDT = 5.0
DUPLICATE_BUY_COOLDOWN_SECS = 90
REJECTION_LOG_COOLDOWN_SECS = 300
SIGNAL_CACHE_MAX_AGE_SECS = 900  # 15 minutes

SUPPORTED_COINS: List[str] = [
    "BTCUSDT",
    "ETHUSDT",
    "BNBUSDT",
    "SOLUSDT",
    "XRPUSDT",
    "ADAUSDT",
    "DOGEUSDT",
    "LTCUSDT",
    "POLUSDT",
    "TRXUSDT",
    "TONUSDT",
    "SUIUSDT",
    "PEPEUSDT",
    "SHIBUSDT",
    "AVAXUSDT",
    "LINKUSDT",
    "DOTUSDT",
    "UNIUSDT",
    "NEARUSDT",
    "APTUSDT",
    "BTCINR",
    "ETHINR",
    "POLINR",
    "SOLINR",
]

DEFAULT_MANUAL_COINS: List[str] = [
    "BTCUSDT",
    "ETHUSDT",
    "BNBUSDT",
    "LTCUSDT",
    "ADAUSDT",
]

_USER_LOCKS: Dict[Tuple[int, str], asyncio.Lock] = {}
_RECENT_TRADE_TS: Dict[str, float] = {}
_REJECTION_COOLDOWN: Dict[str, float] = {}
_MARKET_META_CACHE: Dict[str, Any] = {"ts": 0.0, "data": {}}


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _today_utc() -> str:
    return datetime.now(tz=timezone.utc).strftime("%Y-%m-%d")


def _get_user_lock(user_id: str) -> asyncio.Lock:
    loop_id = id(asyncio.get_running_loop())
    key = (loop_id, user_id)
    if key not in _USER_LOCKS:
        if len(_USER_LOCKS) > 500:
            _USER_LOCKS.clear()
        _USER_LOCKS[key] = asyncio.Lock()
    return _USER_LOCKS[key]


def normalize_symbol(sym: str) -> str:
    s = str(sym or "").strip().upper().replace("/", "").replace("-", "")
    if s and not (s.endswith("USDT") or s.endswith("INR")):
        s += "USDT"
    return s


def _quote_price_to_usdt(price: float, symbol: str) -> float:
    if str(symbol or "").upper().endswith("INR"):
        return round(float(price) / INR_PER_USDT, 8)
    return float(price)


def _quote_price_to_inr(price: float, symbol: str) -> float:
    if str(symbol or "").upper().endswith("INR"):
        return round(float(price), 2)
    return to_inr(price)


def to_inr(usdt: float) -> float:
    return round(float(usdt or 0.0) * INR_PER_USDT, 2)


def to_usdt(amount: float, currency: str = "INR") -> float:
    if str(currency or "INR").upper() == "INR":
        return round(float(amount) / INR_PER_USDT, 8)
    return round(float(amount), 8)


def _dual_amount(usdt: float) -> Dict[str, float]:
    val = round(float(usdt or 0.0), 6)
    return {"usdt": round(val, 4), "inr": to_inr(val)}


# ── Configuration & Vault State ───────────────────────────────────────────────

def _default_config(user_id: str) -> Dict[str, Any]:
    now = _now_iso()
    return {
        "user_id": user_id,
        "status": "STOPPED",  # ACTIVE | PAUSED | STOPPED
        "execution_mode": "PAPER",  # PAPER | LIVE
        "exchange_venue": "binance_testnet",  # binance_testnet | binance_live
        "selection_mode": "MANUAL",  # MANUAL | AUTO
        "manual_coins": list(DEFAULT_MANUAL_COINS),
        "ai_selected_coins": [],
        "ai_scanner_snapshot": [],
        "use_trade_intelligence": True,
        "use_llm_signals": False,
        "ai_bearish_exit_enabled": False,
        "display_currency": "INR",
        "scan_interval_seconds": 60,
        "stop_loss_pct": 2.5,
        "take_profit_pct": 5.0,
        "trailing_stop_pct": 1.5,
        "max_drawdown_pct": 15.0,
        "min_entry_score": 65,
        "max_position_pct": 40.0,
        "max_open_positions": 4,
        "pause_exit_monitoring": True,
        "stop_exit_monitoring": False,
        "last_cycle_at": None,
        "last_cycle_summary": None,
        "created_at": now,
        "updated_at": now,
    }


def _default_vault(user_id: str, mode: str) -> Dict[str, Any]:
    now = _now_iso()
    return {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "mode": mode,
        "allocated_capital_usdt": 0.0,
        "invested_capital_usdt": 0.0,
        "available_balance_usdt": 0.0,
        "profit_vault_usdt": 0.0,
        "realized_pnl_usdt": 0.0,
        "total_fees_usdt": 0.0,
        "funding_fees_usdt": 0.0,
        "peak_equity_usdt": 0.0,
        "total_allocated_deposits_usdt": 0.0,
        "total_withdrawn_usdt": 0.0,
        "total_profit_withdrawn_usdt": 0.0,
        "created_at": now,
        "updated_at": now,
    }


async def get_or_create_config(db, user_id: str) -> Dict[str, Any]:
    doc = await db.ai_trader_configs.find_one({"user_id": user_id}, {"_id": 0})
    if doc:
        merged = {**_default_config(user_id), **doc}
        return merged
    cfg = _default_config(user_id)
    try:
        await db.ai_trader_configs.insert_one(dict(cfg))
    except Exception as e:
        logger.warning("Failed to persist default ai_trader_config: %s", e)
    return cfg


async def update_config(db, user_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
    cfg = await get_or_create_config(db, user_id)
    allowed = {
        "execution_mode",
        "exchange_venue",
        "selection_mode",
        "manual_coins",
        "use_trade_intelligence",
        "use_llm_signals",
        "ai_bearish_exit_enabled",
        "display_currency",
        "scan_interval_seconds",
        "stop_loss_pct",
        "take_profit_pct",
        "trailing_stop_pct",
        "max_drawdown_pct",
        "min_entry_score",
        "max_position_pct",
        "max_open_positions",
        "pause_exit_monitoring",
        "stop_exit_monitoring",
    }
    patch: Dict[str, Any] = {"updated_at": _now_iso()}
    for k, v in updates.items():
        if k not in allowed or v is None:
            continue
        if k == "execution_mode":
            mode = str(v).upper()
            if mode not in {"PAPER", "LIVE"}:
                raise ValueError("execution_mode must be PAPER or LIVE")
            patch[k] = mode
        elif k == "exchange_venue":
            venue = str(v).lower()
            if venue not in {"binance_testnet", "binance_live"}:
                raise ValueError("exchange_venue must be binance_testnet or binance_live")
            patch[k] = venue
        elif k == "selection_mode":
            sm = str(v).upper()
            if sm not in {"MANUAL", "AUTO"}:
                raise ValueError("selection_mode must be MANUAL or AUTO")
            patch[k] = sm
        elif k == "manual_coins":
            cleaned = []
            for sym in v:
                ns = normalize_symbol(sym)
                if ns and ns not in cleaned:
                    cleaned.append(ns)
            if not cleaned:
                raise ValueError("Select at least 1 cryptocurrency in Manual mode")
            patch[k] = cleaned
        elif k == "display_currency":
            dc = str(v).upper()
            patch[k] = dc if dc in {"INR", "USD"} else "INR"
        elif k == "stop_loss_pct":
            patch[k] = round(max(0.5, min(25.0, float(v))), 2)
        elif k == "take_profit_pct":
            patch[k] = round(max(0.5, min(100.0, float(v))), 2)
        elif k == "trailing_stop_pct":
            patch[k] = round(max(0.0, min(20.0, float(v))), 2)
        elif k == "min_entry_score":
            patch[k] = max(40, min(95, int(v)))
        elif k == "max_position_pct":
            patch[k] = round(max(5.0, min(100.0, float(v))), 1)
        elif k == "max_open_positions":
            patch[k] = max(1, min(15, int(v)))
        elif k == "scan_interval_seconds":
            patch[k] = max(15, min(3600, int(v)))
        else:
            patch[k] = v

    await db.ai_trader_configs.update_one(
        {"user_id": user_id}, {"$set": patch}, upsert=True
    )
    # Immediately sync new Stop-Loss % and Take-Profit % onto any open positions so saved rules take effect right away
    if "stop_loss_pct" in patch or "take_profit_pct" in patch:
        try:
            eff_sl = float(patch.get("stop_loss_pct", cfg.get("stop_loss_pct", 2.5)))
            eff_tp = float(patch.get("take_profit_pct", cfg.get("take_profit_pct", 5.0)))
            active_mode = str(patch.get("execution_mode", cfg.get("execution_mode", "PAPER"))).upper()
            open_pos = await db.ai_trader_positions.find(
                {"user_id": user_id, "mode": active_mode, "status": "OPEN"}, {"_id": 0}
            ).to_list(100)
            for p in open_pos:
                ep = float(p.get("average_entry_price") or 0.0)
                if ep > 0 and p.get("symbol"):
                    new_sl = round(ep * (1.0 - eff_sl / 100.0), 8)
                    new_tp = round(ep * (1.0 + eff_tp / 100.0), 8)
                    await db.ai_trader_positions.update_one(
                        {"user_id": user_id, "mode": active_mode, "symbol": p["symbol"]},
                        {"$set": {"stop_loss": new_sl, "take_profit": new_tp, "updated_at": _now_iso()}},
                    )
        except Exception as e:
            logger.warning("Failed to sync SL/TP on open positions: %s", e)

    if "max_open_positions" in patch:
        try:
            u_s = await user_settings_service.get_user_settings(db, user_id)
            rm = dict(u_s.get("risk_management") or {})
            if not rm.get("risk_customized"):
                rm["max_open_positions"] = int(patch["max_open_positions"])
                await user_settings_service.save_settings_section(db, user_id, "risk_management", {**rm, "risk_customized": False})
        except Exception:
            pass
    return {**cfg, **patch}


async def get_or_create_vault(db, user_id: str, mode: str) -> Dict[str, Any]:
    mode = mode.upper()
    doc = await db.ai_trader_vaults.find_one({"user_id": user_id, "mode": mode}, {"_id": 0})
    if doc:
        return {**_default_vault(user_id, mode), **doc}
    vault = _default_vault(user_id, mode)
    try:
        await db.ai_trader_vaults.insert_one(dict(vault))
    except Exception as e:
        logger.warning("Failed to create ai_trader_vault: %s", e)
    return vault


async def _record_vault_tx(
    db,
    user_id: str,
    mode: str,
    tx_type: str,
    amount_usdt: float,
    symbol: str = "USDT",
    price: Optional[float] = None,
    quantity: Optional[float] = None,
    fee_usdt: float = 0.0,
    realized_pnl_usdt: Optional[float] = None,
    cost_basis_usdt: Optional[float] = None,
    principal_returned_usdt: Optional[float] = None,
    profit_to_vault_usdt: Optional[float] = None,
    order_id: str = "",
    exchange_order_id: str = "",
    reason: str = "",
    trade_intelligence_score: Optional[int] = None,
    entry_price: Optional[float] = None,
) -> Dict[str, Any]:
    rec = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "mode": mode,
        "type": tx_type,  # ALLOCATE | WITHDRAW_CAPITAL | WITHDRAW_PROFIT | BUY | SELL
        "symbol": symbol,
        "amount_usdt": round(float(amount_usdt or 0.0), 6),
        "amount_inr": to_inr(amount_usdt or 0.0),
        "price": round(float(price), 8) if price is not None else None,
        "entry_price": round(float(entry_price), 8) if entry_price is not None else None,
        "quantity": round(float(quantity), 8) if quantity is not None else None,
        "fee_usdt": round(float(fee_usdt or 0.0), 6),
        "fee_inr": to_inr(fee_usdt or 0.0),
        "realized_pnl_usdt": round(float(realized_pnl_usdt), 6) if realized_pnl_usdt is not None else None,
        "realized_pnl_inr": to_inr(realized_pnl_usdt) if realized_pnl_usdt is not None else None,
        "cost_basis_usdt": round(float(cost_basis_usdt), 6) if cost_basis_usdt is not None else None,
        "principal_returned_usdt": round(float(principal_returned_usdt), 6) if principal_returned_usdt is not None else None,
        "principal_returned_inr": to_inr(principal_returned_usdt) if principal_returned_usdt is not None else None,
        "profit_to_vault_usdt": round(float(profit_to_vault_usdt), 6) if profit_to_vault_usdt is not None else None,
        "profit_to_vault_inr": to_inr(profit_to_vault_usdt) if profit_to_vault_usdt is not None else None,
        "order_id": order_id,
        "exchange_order_id": exchange_order_id,
        "trade_intelligence_score": trade_intelligence_score,
        "reason": reason,
        "created_at": _now_iso(),
    }
    try:
        await db.ai_trader_transactions.insert_one(dict(rec))
    except Exception as e:
        logger.warning("Failed to insert ai_trader_transactions: %s", e)
    return rec


async def _reconcile_vault_positions(db, user_id: str, mode: str, vault: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure invested_capital_usdt matches open positions and available_balance_usdt matches vault ledger within strict cap."""
    open_pos = await db.ai_trader_positions.find(
        {"user_id": user_id, "mode": mode, "status": "OPEN"}, {"_id": 0}
    ).to_list(100)
    invested = round(sum(float(p.get("total_invested_usdt", 0.0)) for p in open_pos if float(p.get("quantity", 0)) > 1e-8), 6)
    allocated = round(float(vault.get("allocated_capital_usdt", 0.0)), 6)
    avail = round(float(vault.get("available_balance_usdt", 0.0)), 6)
    max_allowed_avail = max(0.0, round(allocated - invested, 6))
    clamped_avail = max(0.0, min(avail, max_allowed_avail))

    # Reconcile available balance against immutable vault transaction ledger so SELL recoveries are never lost
    txs = await db.ai_trader_transactions.find(
        {"user_id": user_id, "mode": mode}, {"_id": 0}
    ).to_list(1000)
    if txs:
        ledger_avail = 0.0
        for t in txs:
            tt = t.get("type")
            amt = float(t.get("amount_usdt") or 0.0)
            if tt == "ALLOCATE":
                ledger_avail += amt
            elif tt == "BUY":
                ledger_avail -= amt
            elif tt == "WITHDRAW_CAPITAL":
                ledger_avail -= amt
            elif tt == "SELL":
                cost_b = float(t.get("cost_basis_usdt") or 0.0)
                returned = min(cost_b, max(0.0, amt)) if cost_b > 0 else max(0.0, amt)
                ledger_avail += returned
        ledger_avail = max(0.0, min(max_allowed_avail, round(ledger_avail, 6)))
        if abs(ledger_avail - clamped_avail) > 1e-4:
            clamped_avail = ledger_avail

    if abs(invested - float(vault.get("invested_capital_usdt", 0.0))) > 1e-5 or abs(clamped_avail - avail) > 1e-5:
        vault["invested_capital_usdt"] = invested
        vault["available_balance_usdt"] = clamped_avail
        await db.ai_trader_vaults.update_one(
            {"user_id": user_id, "mode": mode},
            {"$set": {
                "invested_capital_usdt": invested,
                "available_balance_usdt": clamped_avail,
                "updated_at": _now_iso(),
            }},
            upsert=True,
        )
    return vault


# ── Strict Capital Allocation & Withdrawals ──────────────────────────────────

_PAPER_STARTING_CASH_USDT = 1_000_000.0


async def _ensure_paper_portfolio(db, user_id: str) -> Dict[str, Any]:
    """Ensure an isolated PAPER portfolio cash document exists for sandbox allocations."""
    p_doc = await db.portfolios.find_one({"user_id": user_id}, {"_id": 0})
    if p_doc:
        if p_doc.get("cash") is None:
            await db.portfolios.update_one(
                {"user_id": user_id},
                {"$set": {"cash": _PAPER_STARTING_CASH_USDT, "environment": "PAPER"}},
            )
            p_doc["cash"] = _PAPER_STARTING_CASH_USDT
        return p_doc
    doc = {
        "user_id": user_id,
        "environment": "PAPER",
        "cash": _PAPER_STARTING_CASH_USDT,
        "starting_cash": _PAPER_STARTING_CASH_USDT,
        "total_deposited": _PAPER_STARTING_CASH_USDT,
        "total_fees": 0.0,
        "realized_pnl": 0.0,
        "created_at": _now_iso(),
    }
    await db.portfolios.insert_one(dict(doc))
    return doc


def sum_positions_unrealized_usdt(positions: List[Dict[str, Any]], price_map: Dict[str, float]) -> float:
    """Shared unrealized P&L calculator normalized to USDT across USDT and INR pairs."""
    total_unreal = 0.0
    for pos in positions or []:
        sym = str(pos.get("symbol") or "").upper()
        qty = float(pos.get("quantity") or 0.0)
        entry_p = float(pos.get("average_entry_price") or pos.get("avg_price") or pos.get("avg_buy_price") or 0.0)
        live_p = float(price_map.get(sym) or entry_p or 0.0)
        if not sym or qty <= 0 or live_p <= 0:
            continue
        live_p_usdt = _quote_price_to_usdt(live_p, sym)
        cost = float(pos.get("total_invested_usdt") or (qty * _quote_price_to_usdt(entry_p, sym)))
        total_unreal += round((qty * live_p_usdt) - cost, 6)
    return round(total_unreal, 6)


async def allocate_capital(
    db,
    user_id: str,
    amount: float,
    currency: str = "INR",
    mode: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Lock fixed trading capital into the AI Trading Vault.
    In LIVE mode, strictly locks USDT from Payment-Gateway-funded SignalForge Main Wallet.
    In PAPER mode, strictly deducts from isolated Paper Sandbox cash (never creates unbacked funds).
    """
    if amount <= 0:
        raise ValueError("Allocation amount must be greater than zero")

    async with _get_user_lock(user_id):
        cfg = await get_or_create_config(db, user_id)
        active_mode = (mode or cfg.get("execution_mode", "PAPER")).upper()
        if active_mode not in {"PAPER", "LIVE"}:
            raise ValueError("Invalid mode; expected PAPER or LIVE")

        amount_usdt = to_usdt(amount, currency)
        min_usdt = to_usdt(100.0, "INR") if active_mode == "PAPER" else to_usdt(500.0, "INR")
        if amount_usdt + 1e-9 < min_usdt:
            min_inr = 100 if active_mode == "PAPER" else 500
            raise ValueError(f"Minimum allocation in {active_mode} mode is ₹{min_inr} (~${min_usdt:.2f} USDT)")

        avail_before_source = 0.0
        if active_mode == "LIVE":
            bal_before = await wallet_service.get_balance(db, user_id, "USDT")
            avail_before_source = float(bal_before.get("available") or 0.0)
            if avail_before_source <= 1e-6:
                raise ValueError(
                    "Your SignalForge Main Wallet has ₹0 ($0.00 USDT) available. "
                    "Deposit funds via Payment Gateway (Razorpay / Cashfree / Stripe) in Wallet before allocating capital to LIVE AI Trading."
                )
            reserved = await wallet_service.reserve_funds(db, user_id, "USDT", amount_usdt)
            if not reserved:
                bal = await wallet_service.get_balance(db, user_id, "USDT")
                raise ValueError(
                    f"Insufficient SignalForge wallet balance to lock ₹{to_inr(amount_usdt):,.2f} "
                    f"(${amount_usdt:,.2f} USDT). Wallet available: ₹{to_inr(bal['available']):,.2f} "
                    f"(${bal['available']:,.2f} USDT). Deposit funds via Payment Gateway in Wallet or reduce the amount."
                )
        else:
            p_doc = await _ensure_paper_portfolio(db, user_id)
            avail_before_source = float(p_doc.get("cash") or 0.0)
            if avail_before_source + 1e-9 < amount_usdt:
                raise ValueError(
                    f"Insufficient isolated Paper Sandbox balance (${avail_before_source:,.2f} USDT available). "
                    "Paper AI Trading cannot exceed your Paper Sandbox balance — reset sandbox or add demo cash in Paper Trading."
                )
            await db.portfolios.update_one(
                {"user_id": user_id},
                {"$set": {"cash": round(avail_before_source - amount_usdt, 6), "environment": "PAPER"}},
            )

        vault = await get_or_create_vault(db, user_id, active_mode)
        vault = await _reconcile_vault_positions(db, user_id, active_mode, vault)

        avail_before_wallet = round(avail_before_source, 6) if active_mode == "LIVE" else 0.0

        new_alloc = round(float(vault["allocated_capital_usdt"]) + amount_usdt, 6)
        new_avail = round(float(vault["available_balance_usdt"]) + amount_usdt, 6)
        new_dep_total = round(float(vault.get("total_allocated_deposits_usdt", 0.0)) + amount_usdt, 6)
        peak_eq = max(float(vault.get("peak_equity_usdt", 0.0)), new_alloc + float(vault.get("realized_pnl_usdt", 0.0)))
        paper_reserved_next = (
            round(float(vault.get("paper_cash_reserved_usdt", 0.0)) + amount_usdt, 6)
            if active_mode == "PAPER"
            else float(vault.get("paper_cash_reserved_usdt", 0.0))
        )

        await db.ai_trader_vaults.update_one(
            {"user_id": user_id, "mode": active_mode},
            {"$set": {
                "allocated_capital_usdt": new_alloc,
                "available_balance_usdt": new_avail,
                "total_allocated_deposits_usdt": new_dep_total,
                "peak_equity_usdt": peak_eq,
                "paper_cash_reserved_usdt": paper_reserved_next,
                "updated_at": _now_iso(),
            }},
            upsert=True,
        )

        auth_id = str(uuid.uuid4())
        try:
            await db.allocation_authorizations.insert_one({
                "id": auth_id,
                "user_id": user_id,
                "mode": active_mode,
                "source_wallet": "SIGNALFORGE_MAIN_WALLET_GATEWAY" if active_mode == "LIVE" else "ISOLATED_PAPER_SANDBOX",
                "currency": str(currency).upper(),
                "amount_input": float(amount),
                "amount_usdt": round(amount_usdt, 6),
                "amount_inr": to_inr(amount_usdt),
                "wallet_available_before_usdt": avail_before_wallet if active_mode == "LIVE" else None,
                "paper_cash_before_usdt": round(avail_before_source, 6) if active_mode == "PAPER" else None,
                "new_authorized_ceiling_usdt": new_alloc,
                "authorized_by": "USER_EXPLICIT",
                "authorized_at": _now_iso(),
            })
        except Exception:
            pass

        if active_mode == "LIVE":
            try:
                await ledger_service.post_ai_allocation(db, user_id, "USDT", amount_usdt, auth_id, mode="LIVE")
            except Exception as e:
                logger.warning("Failed to post AI_ALLOCATION ledger entry: %s", e)

        tx = await _record_vault_tx(
            db,
            user_id=user_id,
            mode=active_mode,
            tx_type="ALLOCATE",
            amount_usdt=amount_usdt,
            reason=f"User-authorized lock of ₹{to_inr(amount_usdt):,.2f} (${amount_usdt:,.2f} USDT) into {active_mode} AI Allocation Ledger",
        )
        updated_vault = await get_or_create_vault(db, user_id, active_mode)
        return {"vault": updated_vault, "transaction": tx, "authorization_id": auth_id}


async def withdraw_from_vault(
    db,
    user_id: str,
    target: str = "CAPITAL",  # CAPITAL | PROFIT | ALL_AVAILABLE
    amount: Optional[float] = None,
    currency: str = "INR",
    mode: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Withdraw uninvested available capital and/or separated realized profits from the AI vault.
    Never allows withdrawing capital locked inside OPEN positions.
    """
    target = str(target or "CAPITAL").upper()
    if target not in {"CAPITAL", "PROFIT", "ALL_AVAILABLE"}:
        raise ValueError("target must be CAPITAL, PROFIT, or ALL_AVAILABLE")

    async with _get_user_lock(user_id):
        cfg = await get_or_create_config(db, user_id)
        active_mode = (mode or cfg.get("execution_mode", "PAPER")).upper()
        vault = await get_or_create_vault(db, user_id, active_mode)
        vault = await _reconcile_vault_positions(db, user_id, active_mode, vault)

        avail_cap = round(float(vault.get("available_balance_usdt", 0.0)), 6)
        profit_bal = round(float(vault.get("profit_vault_usdt", 0.0)), 6)
        req_usdt = to_usdt(amount, currency) if amount is not None and amount > 0 else None

        cap_withdraw = 0.0
        profit_withdraw = 0.0

        if target == "CAPITAL":
            if avail_cap <= 1e-6:
                raise ValueError("No uninvested available capital to withdraw (close open positions first)")
            cap_withdraw = avail_cap if req_usdt is None else min(req_usdt, avail_cap)
            if req_usdt is not None and req_usdt > avail_cap + 1e-6:
                raise ValueError(
                    f"Requested ₹{to_inr(req_usdt):,.2f} exceeds available uninvested balance ₹{to_inr(avail_cap):,.2f}"
                )
        elif target == "PROFIT":
            if profit_bal <= 1e-6:
                raise ValueError("No separated realized profit balance available to withdraw yet")
            profit_withdraw = profit_bal if req_usdt is None else min(req_usdt, profit_bal)
            if req_usdt is not None and req_usdt > profit_bal + 1e-6:
                raise ValueError(
                    f"Requested ₹{to_inr(req_usdt):,.2f} exceeds separated profit vault ₹{to_inr(profit_bal):,.2f}"
                )
        else:  # ALL_AVAILABLE
            total_out = avail_cap + profit_bal
            if total_out <= 1e-6:
                raise ValueError("No uninvested capital or profit available to withdraw")
            if req_usdt is None or req_usdt >= total_out:
                profit_withdraw = profit_bal
                cap_withdraw = avail_cap
            else:
                profit_withdraw = min(req_usdt, profit_bal)
                rem = round(req_usdt - profit_withdraw, 6)
                cap_withdraw = min(rem, avail_cap)

        total_withdrawn_now = round(cap_withdraw + profit_withdraw, 6)
        if total_withdrawn_now <= 1e-6:
            raise ValueError("Withdrawal amount must be positive")

        new_avail = max(0.0, round(avail_cap - cap_withdraw, 6))
        invested_now = round(float(vault.get("invested_capital_usdt", 0.0)), 6)
        if new_avail <= 1e-6 and invested_now <= 1e-6:
            new_alloc = 0.0
        else:
            new_alloc = max(
                invested_now,
                round(float(vault.get("allocated_capital_usdt", 0.0)) - cap_withdraw, 6),
            )
        new_profit = max(0.0, round(profit_bal - profit_withdraw, 6))

        rel_ref = str(uuid.uuid4())
        if active_mode == "LIVE" and cap_withdraw > 0:
            await wallet_service.release_reservation(db, user_id, "USDT", cap_withdraw)
            try:
                await ledger_service.post_ai_release(db, user_id, "USDT", cap_withdraw, rel_ref, mode="LIVE")
            except Exception as e:
                logger.warning("Failed to post AI_RELEASE ledger entry: %s", e)

        if active_mode == "LIVE" and profit_withdraw > 0:
            try:
                await ledger_service.post_ai_profit_return(db, user_id, "USDT", profit_withdraw, f"pnl:{rel_ref}", mode="LIVE")
            except Exception as e:
                logger.warning("Failed to post AI_PROFIT_RETURN ledger entry: %s", e)

        paper_reserved_cur = float(vault.get("paper_cash_reserved_usdt", 0.0))
        if active_mode == "PAPER" and total_withdrawn_now > 0:
            p_doc = await _ensure_paper_portfolio(db, user_id)
            p_cash = float(p_doc.get("cash") or 0.0)
            await db.portfolios.update_one(
                {"user_id": user_id},
                {"$set": {"cash": round(p_cash + total_withdrawn_now, 6), "environment": "PAPER"}},
            )
            paper_reserved_cur = max(0.0, round(paper_reserved_cur - min(cap_withdraw, paper_reserved_cur), 6))

        await db.ai_trader_vaults.update_one(
            {"user_id": user_id, "mode": active_mode},
            {"$set": {
                "allocated_capital_usdt": new_alloc,
                "available_balance_usdt": new_avail,
                "profit_vault_usdt": new_profit,
                "paper_cash_reserved_usdt": paper_reserved_cur,
                "total_withdrawn_usdt": round(float(vault.get("total_withdrawn_usdt", 0.0)) + cap_withdraw, 6),
                "total_profit_withdrawn_usdt": round(float(vault.get("total_profit_withdrawn_usdt", 0.0)) + profit_withdraw, 6),
                "updated_at": _now_iso(),
            }},
            upsert=True,
        )

        txs = []
        if cap_withdraw > 0:
            txs.append(await _record_vault_tx(
                db, user_id, active_mode, "WITHDRAW_CAPITAL", cap_withdraw,
                reason=f"Withdrew ₹{to_inr(cap_withdraw):,.2f} (${cap_withdraw:,.2f} USDT) uninvested capital from {active_mode} vault",
            ))
        if profit_withdraw > 0:
            txs.append(await _record_vault_tx(
                db, user_id, active_mode, "WITHDRAW_PROFIT", profit_withdraw,
                reason=f"Withdrew ₹{to_inr(profit_withdraw):,.2f} (${profit_withdraw:,.2f} USDT) realized profit from Profit Vault",
            ))

        updated_vault = await get_or_create_vault(db, user_id, active_mode)
        return {
            "withdrawn_capital_usdt": cap_withdraw,
            "withdrawn_profit_usdt": profit_withdraw,
            "total_withdrawn_usdt": total_withdrawn_now,
            "vault": updated_vault,
            "transactions": txs,
        }


# ── Market Analysis + Website Trade AI Intelligence Signals ───────────────────

async def _get_market_meta_map() -> Dict[str, Dict[str, Any]]:
    now = time.time()
    if now - float(_MARKET_META_CACHE.get("ts", 0.0)) < 30.0 and _MARKET_META_CACHE.get("data"):
        return _MARKET_META_CACHE["data"]
    meta_map: Dict[str, Dict[str, Any]] = {}
    try:
        rows = await md.coingecko_markets(per_page=100)
        id_to_sym = md.DEFAULT_SYMBOLS
        for r in rows:
            cid = r.get("id")
            sym = id_to_sym.get(cid)
            if not sym and r.get("symbol"):
                sym = f"{str(r['symbol']).upper()}USDT"
            if sym:
                meta_map[sym] = r
        if meta_map:
            _MARKET_META_CACHE["ts"] = now
            _MARKET_META_CACHE["data"] = meta_map
    except Exception:
        pass
    return meta_map


async def _get_signal_runs_map(db, user_id: str) -> Dict[str, Dict[str, Any]]:
    """Batch-fetch this user's fresh Trade AI Intelligence signals in one query."""
    sig_map: Dict[str, Dict[str, Any]] = {}
    try:
        docs = await db.signal_runs.find({"user_id": user_id}, {"_id": 0}).sort("created_at", -1).limit(60).to_list(60)
        now = datetime.now(tz=timezone.utc)
        for doc in docs:
            sym = normalize_symbol(doc.get("symbol", ""))
            if not sym or sym in sig_map or not doc.get("results"):
                continue
            ts_str = doc.get("created_at")
            if ts_str:
                try:
                    age = (now - datetime.fromisoformat(ts_str.replace("Z", "+00:00"))).total_seconds()
                except Exception:
                    age = SIGNAL_CACHE_MAX_AGE_SECS + 1
                if age > SIGNAL_CACHE_MAX_AGE_SECS:
                    continue
            r0 = doc["results"][0]
            sig = r0.get("signal") or {}
            ti = r0.get("trade_intelligence") or {}
            sig_map[sym] = {
                "source": "website_trade_intelligence_cache",
                "model_display": r0.get("model_display", doc.get("model", "gemini")),
                "action": str(sig.get("action", "HOLD")).upper(),
                "confidence": round(float(sig.get("confidence", 0.65)) * 100, 1),
                "reasoning": sig.get("reasoning", ""),
                "trade_score": (ti.get("decision_engine") or {}).get("trade_score"),
                "verdict": (ti.get("decision_engine") or {}).get("verdict"),
                "created_at": ts_str,
            }
    except Exception:
        pass
    return sig_map


async def _get_latest_website_signal(
    db, user_id: str, symbol: str, indicators: Dict[str, Any], coin_meta: Dict[str, Any], use_llm: bool,
    signal_cache: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Fetch recent Trade AI Intelligence signal generated via website `/api/ai/signal`,
    or trigger a fresh AI signal if `use_llm` is enabled and no fresh signal exists.
    """
    latest = signal_cache.get(symbol) if signal_cache is not None else None
    if latest is None and signal_cache is None:
        batch = await _get_signal_runs_map(db, user_id)
        latest = batch.get(symbol)

    if latest is None and use_llm:
        try:
            r0 = await ai_signals.generate_signal(
                model_key="gemini",
                symbol=symbol,
                coin_meta=coin_meta,
                indicators=indicators,
                timeframe="1h",
                session_id=f"auto-trader-{symbol}-{uuid.uuid4().hex[:6]}",
            )
            sig = r0.get("signal") or {}
            ti = r0.get("trade_intelligence") or {}
            latest = {
                "source": "live_trade_intelligence_ai",
                "model_display": r0.get("model_display", "Gemini + Technical Engine"),
                "action": str(sig.get("action", "HOLD")).upper(),
                "confidence": round(float(sig.get("confidence", 0.65)) * 100, 1),
                "reasoning": sig.get("reasoning", ""),
                "trade_score": (ti.get("decision_engine") or {}).get("trade_score"),
                "verdict": (ti.get("decision_engine") or {}).get("verdict"),
                "created_at": _now_iso(),
            }
            await db.signal_runs.insert_one({
                "id": str(uuid.uuid4()),
                "user_id": user_id,
                "symbol": symbol,
                "timeframe": "1h",
                "model": "gemini",
                "kline_source": "ai_trader_engine",
                "indicators": indicators,
                "coin_meta": coin_meta,
                "results": [r0],
                "created_at": _now_iso(),
            })
        except Exception as e:
            logger.debug("Optional LLM signal skipped for %s: %s", symbol, e)
    return latest


def _compute_quant_signal(
    symbol: str,
    indicators: Dict[str, Any],
    coin_meta: Dict[str, Any],
    stop_loss_pct: float,
    take_profit_pct: float,
    min_entry_score: int = 65,
) -> Dict[str, Any]:
    """Score quantitative technicals, trend, volume, volatility & risk-to-reward."""
    price = float(indicators.get("price") or indicators.get("close") or 0.0)
    rsi = float(indicators.get("rsi") or 50.0)
    sma20 = float(indicators.get("sma_20") or price)
    sma50 = float(indicators.get("sma_50") or sma20 or price)
    ema12 = float(indicators.get("ema_12") or price)
    ema26 = float(indicators.get("ema_26") or price)
    macd_val = float(indicators.get("macd") or 0.0)
    macd_sig = float(indicators.get("macd_signal") or 0.0)
    macd_hist = float(indicators.get("macd_hist") or 0.0)
    bb_lower = float(indicators.get("bb_lower") or (price * 0.97))
    bb_upper = float(indicators.get("bb_upper") or (price * 1.03))
    vol_ratio = float(indicators.get("volume_ratio") or 1.0)
    volatility = float(indicators.get("volatility") or 0.025)
    atr_pct = float(indicators.get("atr_pct") or 1.5)
    pct_24h = float(coin_meta.get("price_change_percentage_24h") or indicators.get("pct_change_24h") or 0.0)
    vol_24h = float(coin_meta.get("total_volume") or indicators.get("volume_24h") or 0.0)

    bullish_pts = 0
    bearish_pts = 0
    factors: List[str] = []

    if price > sma20 > 0:
        bullish_pts += 16
        factors.append("Price above SMA20")
    else:
        bearish_pts += 14

    if ema12 > ema26:
        bullish_pts += 16
        factors.append("EMA12 > EMA26 bullish cross")
    else:
        bearish_pts += 16

    if sma20 > sma50:
        bullish_pts += 12
    else:
        bearish_pts += 10

    if macd_hist > 0 and macd_val >= macd_sig:
        bullish_pts += 18
        factors.append("Positive MACD momentum")
    elif macd_hist < 0:
        bearish_pts += 18
        factors.append("Bearish MACD histogram")

    if 42 <= rsi <= 66:
        bullish_pts += 16
        factors.append(f"Healthy RSI momentum ({rsi:.1f})")
    elif 28 <= rsi < 42:
        bullish_pts += 18
        factors.append(f"Oversold bounce zone (RSI {rsi:.1f})")
    elif rsi > 72:
        bearish_pts += 22
        factors.append(f"Overbought risk (RSI {rsi:.1f})")
    elif rsi < 28:
        bearish_pts += 12
        factors.append(f"Extreme weakness (RSI {rsi:.1f})")

    if vol_ratio >= 1.15:
        bullish_pts += 12 if macd_hist >= 0 else 4
        factors.append(f"Volume expansion ({vol_ratio:.2f}x avg)")
    elif vol_ratio >= 0.85:
        bullish_pts += 6

    if bb_lower > 0 and bb_upper > bb_lower:
        bb_pos = (price - bb_lower) / (bb_upper - bb_lower)
        if 0.15 <= bb_pos <= 0.72:
            bullish_pts += 10
        elif bb_pos > 0.95:
            bearish_pts += 10

    if volatility > 0.08 or atr_pct > 5.5:
        risk_level = "high"
        bearish_pts += 10
    elif volatility > 0.045 or atr_pct > 3.2:
        risk_level = "medium"
    else:
        risk_level = "low"

    quant_score = max(10, min(98, int(45 + bullish_pts - (0.55 * bearish_pts))))
    quant_buy_floor = min(64, max(45, int(min_entry_score or 65)))

    if quant_score >= quant_buy_floor and rsi <= 72:
        proposed_action = "BUY"
    elif quant_score <= 42 or rsi >= 75:
        proposed_action = "SELL"
    else:
        proposed_action = "HOLD"

    # Compute SL & TP respecting configured thresholds and ATR floor
    effective_sl_pct = max(stop_loss_pct, min(8.0, atr_pct * 1.25)) if atr_pct > 0 else stop_loss_pct
    effective_sl_pct = round(min(max(stop_loss_pct, 1.0), effective_sl_pct), 2) if stop_loss_pct else 2.5
    effective_tp_pct = max(take_profit_pct, round(effective_sl_pct * 1.8, 2))

    stop_loss = round(price * (1.0 - effective_sl_pct / 100.0), 8) if price > 0 else 0.0
    take_profit = round(price * (1.0 + effective_tp_pct / 100.0), 8) if price > 0 else 0.0
    rr_ratio = round(effective_tp_pct / max(effective_sl_pct, 0.1), 2)

    return {
        "symbol": symbol,
        "price": price,
        "quant_score": quant_score,
        "proposed_action": proposed_action,
        "risk_level": risk_level,
        "stop_loss": stop_loss,
        "take_profit": take_profit,
        "stop_loss_pct": effective_sl_pct,
        "take_profit_pct": effective_tp_pct,
        "rr_ratio": rr_ratio,
        "pct_change_24h": pct_24h,
        "volume_24h": vol_24h,
        "factors": factors[:5],
    }


async def _build_user_risk_context(
    db,
    user_id: str,
    cfg: Dict[str, Any],
    vault: Optional[Dict[str, Any]] = None,
    open_count: Optional[int] = None,
) -> Dict[str, Any]:
    """Build real per-user risk context from vault, positions, and risk_management settings."""
    mode = str(cfg.get("execution_mode", "PAPER")).upper()
    if vault is None:
        try:
            vault = await get_or_create_vault(db, user_id, mode)
        except Exception:
            vault = {}

    alloc = float(vault.get("allocated_capital_usdt") or 0.0)
    avail = float(vault.get("available_balance_usdt") or 0.0)

    if open_count is None:
        try:
            op = await db.ai_trader_positions.find(
                {"user_id": user_id, "mode": mode, "status": "OPEN"}, {"_id": 0}
            ).to_list(100)
            open_count = sum(1 for p in op if float(p.get("quantity", 0)) > 1e-8)
        except Exception:
            open_count = 0

    rm: Dict[str, Any] = {}
    try:
        us = await user_settings_service.get_user_settings(db, user_id)
        rm = us.get("risk_management") or {}
    except Exception:
        pass

    max_risk_pct = max(0.25, float(rm.get("risk_per_trade_pct") or 2.0))
    daily_max_loss_pct = float(rm.get("daily_max_loss_pct") or 5.0)
    max_pos_pct = max(1.0, min(100.0, float(cfg.get("max_position_pct") or 40.0)))
    max_open = max(1, int(cfg.get("max_open_positions") or rm.get("max_open_positions") or 4))
    min_order = MIN_PAPER_TRADE_USDT if mode == "PAPER" else MIN_LIVE_TRADE_USDT

    # Match actual per-coin order sizing instead of hardcoded $1,000 / $100 defaults
    acct_bal = alloc if alloc > 0 else 1000.0
    max_per_coin = round(acct_bal * (max_pos_pct / 100.0), 4)
    if alloc > 0 and avail >= min_order:
        proposed_size = max(min_order, min(avail, max_per_coin))
    else:
        proposed_size = max(min_order, max_per_coin)

    daily_loss_hit = False
    if alloc > 0 and daily_max_loss_pct > 0:
        try:
            today_prefix = _today_utc()
            txs = await db.ai_trader_transactions.find(
                {"user_id": user_id, "mode": mode}, {"_id": 0}
            ).to_list(500)
            daily_realized = sum(
                float(t.get("realized_pnl_usdt") or 0.0)
                for t in txs
                if t.get("type") == "SELL" and str(t.get("created_at") or "").startswith(today_prefix)
            )
            if daily_realized <= -(alloc * daily_max_loss_pct / 100.0):
                daily_loss_hit = True
        except Exception:
            pass

    return {
        "account_balance": round(acct_bal, 2),
        "available_balance": round(avail if alloc > 0 else acct_bal, 2),
        "max_risk_pct": round(max_risk_pct, 2),
        "proposed_size_usd": round(proposed_size, 2),
        "open_positions": open_count,
        "max_open_positions": max_open,
        "max_exposure_pct": 100.0,
        "min_required_margin": min_order if alloc > 0 else 0.0,
        "min_required_score": int(cfg.get("min_entry_score") or 65),
        "daily_loss_limit_reached": daily_loss_hit,
    }


async def evaluate_coin_opportunity(
    db,
    user_id: str,
    symbol: str,
    cfg: Dict[str, Any],
    meta_map: Optional[Dict[str, Dict[str, Any]]] = None,
    signal_cache: Optional[Dict[str, Dict[str, Any]]] = None,
    risk_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Analyze a coin using live OHLCV market data, multi-factor technical indicators,
    Trade AI Intelligence (5-Agent + Regime + Circuit Breaker), and website AI signals.
    """
    symbol = normalize_symbol(symbol)
    meta_map = meta_map if meta_map is not None else await _get_market_meta_map()

    try:
        df, data_source = await md.get_klines(symbol, "1h", 120)
        if df is None or len(df) < 25:
            return {
                "symbol": symbol,
                "action": "SKIP",
                "opportunity_score": 0,
                "reason": "Insufficient live candle data",
            }
        indicators = compute_indicators(df)
    except Exception as e:
        return {
            "symbol": symbol,
            "action": "ERROR",
            "opportunity_score": 0,
            "reason": f"Market feed error: {e}",
        }

    base, quote = md.parse_symbol_parts(symbol)
    cg_row = meta_map.get(f"{base}USDT") or meta_map.get(symbol) or {}
    ind_vol = float(indicators.get("volume_24h") or 0.0)
    usd_vol = (ind_vol / INR_PER_USDT) if quote == "INR" else ind_vol
    coin_meta = {
        "name": cg_row.get("name", base),
        "symbol": symbol,
        "market_cap_rank": cg_row.get("market_cap_rank"),
        "current_price": _quote_price_to_usdt(float(indicators.get("price") or 0), symbol),
        "price_change_percentage_24h": cg_row.get("price_change_percentage_24h")
        if cg_row.get("price_change_percentage_24h") is not None
        else indicators.get("pct_change_24h", 0.0),
        "total_volume": cg_row.get("total_volume") or usd_vol or 0.0,
    }

    min_entry_score = int(cfg.get("min_entry_score", 65))
    quant = _compute_quant_signal(
        symbol,
        indicators,
        coin_meta,
        stop_loss_pct=float(cfg.get("stop_loss_pct", 2.5)),
        take_profit_pct=float(cfg.get("take_profit_pct", 5.0)),
        min_entry_score=min_entry_score,
    )

    use_ti = cfg.get("use_trade_intelligence", True) is not False
    website_signal = None
    if use_ti or bool(cfg.get("use_llm_signals", False)):
        website_signal = await _get_latest_website_signal(
            db, user_id, symbol, indicators, coin_meta, bool(cfg.get("use_llm_signals", False)),
            signal_cache=signal_cache,
        )

    # Blend website Trade AI Intelligence action only when Use Trade AI Intelligence is ON
    directional_action = quant["proposed_action"]
    website_veto_reason = None
    if use_ti and website_signal:
        ws_act = website_signal["action"]
        ws_conf = float(website_signal.get("confidence", 0))
        ws_verdict = str(website_signal.get("verdict") or "").upper()
        ws_score = website_signal.get("trade_score")
        if ws_act == "SELL" and ws_conf >= 65:
            directional_action = "SELL"
            website_veto_reason = f"Website Trade AI Intelligence signal is SELL ({ws_conf:.0f}% confidence)"
        elif ws_verdict == "NO TRADE" and (
            ws_act == "SELL"
            or (ws_score is not None and float(ws_score) < 55 and quant["quant_score"] < 80)
        ):
            website_veto_reason = "Website Trade AI Intelligence verdict is NO TRADE"
        elif directional_action == "HOLD" and ws_act == "BUY" and ws_conf >= 72:
            directional_action = "BUY"

    eval_price = float(quant["price"] or 0.0)
    eval_sl = float(quant["stop_loss"] or 0.0)
    eval_tp = float(quant["take_profit"] or 0.0)
    if directional_action == "SELL" and eval_price > 0:
        sl_pct_eff = float(quant.get("stop_loss_pct") or cfg.get("stop_loss_pct", 2.5))
        tp_pct_eff = float(quant.get("take_profit_pct") or cfg.get("take_profit_pct", 5.0))
        eval_sl = round(eval_price * (1.0 + sl_pct_eff / 100.0), 8)
        eval_tp = round(eval_price * (1.0 - tp_pct_eff / 100.0), 8)

    signal_dict = {
        "action": directional_action,
        "entry_price": quant["price"],
        "stop_loss": eval_sl,
        "take_profit": eval_tp,
        "risk_level": quant["risk_level"],
    }
    eff_risk_ctx = risk_context if risk_context is not None else await _build_user_risk_context(db, user_id, cfg)
    trade_intel = build_full_trade_intelligence(signal_dict, indicators, coin_meta, risk_context=eff_risk_ctx)
    dec = trade_intel.get("decision_engine", {})
    ti_score = int(dec.get("trade_score") or 50)
    ti_verdict = dec.get("verdict", "WAIT")
    cb_tripped = bool(dec.get("circuit_breaker_tripped", False))
    regime = (trade_intel.get("regime_detector") or {}).get("regime", "RANGING")
    strategy = (trade_intel.get("strategy_selector") or {}).get("strategy", "Momentum")
    uncertainty = (trade_intel.get("uncertainty_gauge") or {}).get("uncertainty", "MEDIUM")

    # Respect Use Trade AI Intelligence toggle strictly
    if use_ti:
        base_score = 0.50 * quant["quant_score"] + 0.50 * ti_score
        if website_signal:
            ws_act = website_signal.get("action")
            ws_conf = float(website_signal.get("confidence", 60))
            if ws_act == "BUY" and directional_action == "BUY":
                base_score += 5.0 if ws_conf >= 75 else 2.5
            elif ws_act == "SELL":
                # Strong SELL already sets directional_action="SELL"; weak unconfirmed SELL only applies mild caution on strong quant setups
                base_score -= 15.0 if ws_conf >= 65 else (5.0 if quant["quant_score"] >= 68 else 10.0)
    else:
        base_score = float(quant["quant_score"])
        if website_signal and bool(cfg.get("use_llm_signals", False)):
            ws_act = website_signal.get("action")
            ws_conf = float(website_signal.get("confidence", 60))
            if ws_act == "BUY" and directional_action == "BUY":
                base_score += 4.0 if ws_conf >= 75 else 2.0
            elif ws_act == "SELL" and ws_conf >= 68:
                base_score -= 10.0

    opportunity_score = max(0, min(100, int(round(base_score))))
    ti_min_floor = min(60, max(45, min_entry_score))
    risk_engine_failed = str((trade_intel.get("risk_engine") or {}).get("status") or "").upper() != "APPROVED"

    if use_ti and website_veto_reason and directional_action != "SELL":
        final_signal = "NO_TRADE"
        summary_reason = website_veto_reason
    elif use_ti and (cb_tripped or ti_verdict == "NO TRADE"):
        final_signal = "NO_TRADE"
        summary_reason = dec.get("circuit_breaker_reason") or dec.get("reason") or "Blocked by Trade Intelligence Risk Gate"
    elif (not use_ti) and risk_engine_failed:
        final_signal = "NO_TRADE"
        summary_reason = f"Blocked by Vault Risk Limit ({(trade_intel.get('risk_engine') or {}).get('reason', 'risk limit reached')})"
    elif directional_action == "SELL":
        final_signal = "SELL"
        summary_reason = website_veto_reason or f"Bearish momentum / Trade Intelligence SELL (Score {opportunity_score}/100, RSI {indicators.get('rsi')})"
    elif (
        directional_action == "BUY"
        and opportunity_score >= min_entry_score
        and (
            not use_ti
            or (ti_verdict in {"TRADE", "WAIT"} and ti_score >= ti_min_floor)
        )
    ):
        final_signal = "BUY"
        summary_reason = (
            f"Quant {quant['quant_score']}/100"
            + (f" + Trade Intelligence {ti_score}/100 ({regime} / {strategy})" if use_ti else f" ({regime} Quant-Only mode)")
            + f" | R:R 1:{quant['rr_ratio']:.1f} | Factors: {', '.join(quant['factors']) or 'Bullish confluence'}"
        )
    else:
        final_signal = "HOLD"
        if opportunity_score < min_entry_score:
            summary_reason = f"Waiting for setup strength (Score {opportunity_score}/100 < threshold {min_entry_score}, Regime: {regime})"
        elif indicators.get("rsi") and float(indicators.get("rsi")) > 72:
            summary_reason = f"Holding off BUY: RSI {indicators.get('rsi'):.1f} overbought (> 72) despite score {opportunity_score}/100"
        else:
            summary_reason = f"Holding off BUY: waiting for directional BUY alignment (Score {opportunity_score}/100, Regime: {regime})"

    return {
        "symbol": symbol,
        "quote": quote,
        "scope": "NATIONAL" if quote == "INR" else "INTERNATIONAL",
        "name": coin_meta["name"],
        "price": quant["price"],
        "price_usdt": _quote_price_to_usdt(quant["price"], symbol),
        "price_inr": _quote_price_to_inr(quant["price"], symbol),
        "pct_change_24h": round(float(coin_meta["price_change_percentage_24h"] or 0.0), 2),
        "volume_24h": round(float(coin_meta["total_volume"] or 0.0), 2),
        "volatility": indicators.get("volatility"),
        "atr_pct": indicators.get("atr_pct"),
        "rsi": indicators.get("rsi"),
        "macd_hist": indicators.get("macd_hist"),
        "volume_ratio": indicators.get("volume_ratio"),
        "quant_score": quant["quant_score"],
        "trade_intel_score": ti_score,
        "opportunity_score": opportunity_score,
        "signal": final_signal,
        "ti_verdict": ti_verdict,
        "circuit_breaker_tripped": cb_tripped,
        "regime": regime,
        "strategy": strategy,
        "uncertainty": uncertainty,
        "rr_ratio": quant["rr_ratio"],
        "stop_loss": eval_sl,
        "take_profit": eval_tp,
        "website_signal": website_signal,
        "five_agents": trade_intel.get("five_agents"),
        "refusal_reasons": trade_intel.get("refusal_reasons", []),
        "factors": quant["factors"],
        "reason": summary_reason,
        "data_source": data_source,
        "evaluated_at": _now_iso(),
    }


async def analyze_and_rank_universe(
    db, user_id: str, cfg: Dict[str, Any], symbols: Optional[List[str]] = None
) -> List[Dict[str, Any]]:
    """Evaluate candidate cryptocurrencies with bounded concurrency and rank best opportunities."""
    universe = [normalize_symbol(s) for s in (symbols or SUPPORTED_COINS)]
    meta_map, signal_cache, risk_ctx = await asyncio.gather(
        _get_market_meta_map(),
        _get_signal_runs_map(db, user_id),
        _build_user_risk_context(db, user_id, cfg),
    )
    sem = asyncio.Semaphore(6)

    async def _eval_bounded(sym: str):
        async with sem:
            return await evaluate_coin_opportunity(
                db, user_id, sym, cfg, meta_map=meta_map, signal_cache=signal_cache, risk_context=risk_ctx
            )

    evals = await asyncio.gather(*[_eval_bounded(sym) for sym in universe], return_exceptions=True)
    cleaned: List[Dict[str, Any]] = []
    for res in evals:
        if isinstance(res, dict) and res.get("symbol"):
            cleaned.append(res)

    def _sort_key(item: Dict[str, Any]) -> Tuple[int, int, int, float]:
        sig = item.get("signal", "HOLD")
        sig_rank = 3 if sig == "BUY" else (2 if sig == "HOLD" else (1 if sig == "SELL" else 0))
        not_cb = 1 if not item.get("circuit_breaker_tripped") else 0
        return (not_cb, sig_rank, int(item.get("opportunity_score") or 0), float(item.get("rr_ratio") or 0.0))

    cleaned.sort(key=_sort_key, reverse=True)
    return cleaned


# ── Audit Decision Logging ────────────────────────────────────────────────────

def _should_log_rejection(user_id: str, mode: str, symbol: str, tag: str = "") -> bool:
    rkey = f"{user_id}:{mode}:{symbol}:{tag[:48]}"
    now = time.time()
    if now - _REJECTION_COOLDOWN.get(rkey, 0.0) > REJECTION_LOG_COOLDOWN_SECS:
        _REJECTION_COOLDOWN[rkey] = now
        return True
    return False


async def _record_ai_decision(
    db,
    user_id: str,
    mode: str,
    symbol: str,
    decision: str,
    score: int,
    confidence: float,
    regime: str,
    entry_price: Optional[float],
    target_price: Optional[float],
    stop_loss: Optional[float],
    risk_verdict: str,
    risk_reason: str,
    reason: str,
    order_id: str = "",
    rr_ratio: float = 0.0,
) -> None:
    rec = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "mode": mode,
        "symbol": symbol,
        "decision": decision,
        "confidence": round(float(confidence), 2),
        "score": int(score),
        "market_regime": regime,
        "entry_price": round(float(entry_price), 8) if entry_price else None,
        "target_price": round(float(target_price), 8) if target_price else None,
        "stop_loss": round(float(stop_loss), 8) if stop_loss else None,
        "risk_reward": rr_ratio,
        "risk_verdict": risk_verdict,
        "risk_rejection_reason": risk_reason,
        "strategy": "AI_TRADING_ENGINE_V3",
        "reason": reason,
        "order_id": order_id,
        "created_at": _now_iso(),
    }
    try:
        await db.ai_decisions.insert_one(rec)
    except Exception as e:
        logger.debug("ai_decisions insert failed: %s", e)

    if str(risk_verdict or "").upper() in ("REJECTED", "BLOCKED", "CIRCUIT_BREAKER"):
        try:
            rej_doc = {
                "id": str(uuid.uuid4()),
                "user_id": user_id,
                "symbol": str(symbol).upper(),
                "timeframe": "1h",
                "source": f"auto_ai_trader:{mode.lower()}",
                "direction": str(decision).upper(),
                "current_price": round(float(entry_price), 8) if entry_price else None,
                "ai_confidence": round(float(confidence), 2),
                "trade_quality_score": int(score),
                "min_required_score": 65,
                "market_regime": regime or "UNKNOWN",
                "selected_strategy": "AI_TRADING_ENGINE_V3",
                "risk_assessment": "REJECTED",
                "primary_rejection_code": "RISK_ENGINE_REJECTED",
                "primary_rejection_reason": risk_reason or reason or "Rejected by Auto AI Trader risk engine",
                "primary_rejection": {
                    "code": "RISK_ENGINE_REJECTED",
                    "category": "RISK",
                    "title": "Auto Trader Pre-Trade Rejection",
                    "passed": False,
                    "severity": "HIGH",
                    "actual": str(risk_verdict),
                    "threshold": "APPROVED",
                    "detail": risk_reason or reason,
                    "required_improvement": "Resolve the reported capital, venue, or risk rule violation before retrying.",
                    "agent": "Risk Agent",
                },
                "secondary_rejections": [],
                "failed_conditions": [{
                    "code": "RISK_ENGINE_REJECTED",
                    "category": "RISK",
                    "title": "Auto Trader Pre-Trade Rejection",
                    "passed": False,
                    "severity": "HIGH",
                    "detail": risk_reason or reason,
                    "agent": "Risk Agent",
                }],
                "successful_conditions": [],
                "required_improvements": ["Resolve reported risk/budget constraint before re-evaluating."],
                "rejection_severity": "HIGH",
                "rejecting_agents": ["Risk Agent"],
                "final_decision": "REJECTED",
                "statuses": {
                    "ai_recommendation": str(decision).upper() if str(decision).upper() in ("BUY", "SELL") else "WAIT",
                    "strategy_validation": "PASSED" if int(score) >= 65 else "FAILED",
                    "risk_validation": "REJECTED",
                    "execution_status": "FAILED" if order_id else "NOT SUBMITTED",
                    "final_decision": "REJECTED",
                },
                "agent_summary": [],
                "score_breakdown": {},
                "counterfactual_engine": {},
                "reevaluate_triggers": {"min_quality_score": 65},
                "reevaluation_status": "PENDING",
                "reevaluated_at": None,
                "reevaluation_summary": None,
                "created_at": _now_iso(),
            }
            await db.trade_rejections.insert_one(rej_doc)
        except Exception as e:
            logger.debug("trade_rejections insert from auto trader failed: %s", e)


# ── Exchange Credential Lookup (Live Execution) ───────────────────────────────

def _normalize_adapter_name(venue: str) -> str:
    v = str(venue or "binance_testnet").strip().lower()
    return "binance_spot" if v == "binance_live" else v


async def _get_exchange_credentials_for_venue(
    db, user_id: str, venue: str
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Lookup encrypted exchange API key + metadata for a venue without leaking secrets."""
    doc = await db.exchange_settings.find_one(
        {"user_id": user_id, "exchange": venue}, {"_id": 0}
    )
    if not doc:
        adapter_name = _normalize_adapter_name(venue)
        all_keys = await db.exchange_api_keys.find({"user_id": user_id}, {"_id": 0}).to_list(25)
        for k in all_keys:
            if str(k.get("exchange") or "").lower() in {venue.lower(), adapter_name} and k.get("api_key_enc"):
                doc = {
                    "exchange": venue,
                    "api_key": k.get("api_key_enc"),
                    "api_secret": k.get("api_secret_enc"),
                    "passphrase": k.get("passphrase_enc", ""),
                    "enabled": k.get("enabled", True),
                    "last_test_status": k.get("last_test_status"),
                    "withdrawals_enabled": False if k.get("withdrawals_disabled") is True else (k.get("permissions") or {}).get("withdrawals_enabled"),
                    "permissions": k.get("permissions") or {},
                }
                break

    if not doc or not doc.get("api_key") or not doc.get("api_secret"):
        return None, f"Exchange '{venue}' API keys are not configured in Settings."
    if not doc.get("enabled"):
        return None, f"Exchange '{venue}' is disabled in Settings. Enable it before Live execution."
    plain_key = crypto_vault.decrypt_secret(doc["api_key"])
    plain_secret = crypto_vault.decrypt_secret(doc["api_secret"])
    plain_passphrase = crypto_vault.decrypt_secret(doc["passphrase"]) if doc.get("passphrase") else ""
    if not plain_key or not plain_secret:
        return None, f"Exchange '{venue}' API credentials could not be decrypted. Re-save them in Settings."

    return {
        "venue": venue,
        "adapter": _normalize_adapter_name(venue),
        "api_key": plain_key,
        "api_secret": plain_secret,
        "passphrase": plain_passphrase,
        "enabled": bool(doc.get("enabled")),
        "last_test_status": doc.get("last_test_status"),
        "withdrawals_enabled": doc.get("withdrawals_enabled"),
        "permissions": doc.get("permissions") or {},
    }, None


async def _get_binance_client_for_venue(db, user_id: str, venue: str) -> Tuple[Optional[BinanceClient], Optional[str]]:
    creds, err = await _get_exchange_credentials_for_venue(db, user_id, venue)
    if not creds:
        return None, err
    if creds.get("withdrawals_enabled") is True:
        return None, f"Security block: Withdrawals must be disabled on exchange '{venue}' API key."
    base_url = BINANCE_SPOT_BASE if venue == "binance_live" else BINANCE_TESTNET_BASE
    return BinanceClient(creds["api_key"], creds["api_secret"], base_url=base_url), None


# ── Order & Execution Engine (Strict Capital Protection) ──────────────────────

async def _execute_buy_order(
    db,
    user_id: str,
    cfg: Dict[str, Any],
    analysis: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Execute an AI BUY order strictly within allocated vault balance.
    Enforces duplicate/exposure guards and NEVER fakes live exchange fills.
    """
    mode = str(cfg.get("execution_mode", "PAPER")).upper()
    symbol = analysis["symbol"]
    price = float(analysis.get("price") or 0.0)
    score = int(analysis.get("opportunity_score") or 0)
    regime = analysis.get("regime", "RANGING")
    stop_loss = float(analysis.get("stop_loss") or 0.0)
    take_profit = float(analysis.get("take_profit") or 0.0)
    rr_ratio = float(analysis.get("rr_ratio") or 0.0)

    if price <= 0:
        return {"symbol": symbol, "action": "SKIP", "reason": "Invalid market price"}

    # Duplicate trade cooldown guard per symbol
    cd_key = f"{user_id}:{mode}:{symbol}:BUY"
    if time.time() - _RECENT_TRADE_TS.get(cd_key, 0.0) < DUPLICATE_BUY_COOLDOWN_SECS:
        return {"symbol": symbol, "action": "HOLD", "score": score, "reason": "Cooldown active to prevent duplicate entries"}

    vault = await get_or_create_vault(db, user_id, mode)
    vault = await _reconcile_vault_positions(db, user_id, mode, vault)

    allocated = float(vault.get("allocated_capital_usdt", 0.0))
    invested = float(vault.get("invested_capital_usdt", 0.0))
    avail = float(vault.get("available_balance_usdt", 0.0))
    strict_remaining = max(0.0, min(avail, round(allocated - invested, 6)))
    min_order = MIN_PAPER_TRADE_USDT if mode == "PAPER" else MIN_LIVE_TRADE_USDT

    if allocated <= 0 or strict_remaining < min_order:
        msg = (
            f"Allocated budget limit reached (₹{to_inr(allocated):,.2f} cap | "
            f"₹{to_inr(strict_remaining):,.2f} available). No additional funds can be drawn from wallet."
        )
        rkey = f"{user_id}:{mode}:{symbol}:cap"
        if time.time() - _REJECTION_COOLDOWN.get(rkey, 0.0) > REJECTION_LOG_COOLDOWN_SECS:
            _REJECTION_COOLDOWN[rkey] = time.time()
            await _record_ai_decision(
                db, user_id, mode, symbol, "BUY", score, score, regime, price, take_profit, stop_loss,
                "REJECTED", msg, msg, rr_ratio=rr_ratio,
            )
        return {"symbol": symbol, "action": "BUY_REJECTED", "score": score, "reason": msg, "budget_exhausted": True}

    # Maximum drawdown guardrail (protects allocated vault equity from cascading losses)
    max_dd_pct = float(cfg.get("max_drawdown_pct", 15.0) or 15.0)
    peak_eq = max(float(vault.get("peak_equity_usdt") or 0.0), allocated)
    cur_eq = allocated + float(vault.get("realized_pnl_usdt") or 0.0)
    if peak_eq > 0 and max_dd_pct > 0:
        dd_pct = ((peak_eq - cur_eq) / peak_eq) * 100.0
        if dd_pct >= max_dd_pct:
            dd_msg = f"Max drawdown limit hit ({dd_pct:.2f}% >= {max_dd_pct:.1f}%). New BUY entries blocked."
            if _should_log_rejection(user_id, mode, symbol, dd_msg):
                await _record_ai_decision(
                    db, user_id, mode, symbol, "BUY", score, score, regime, price, take_profit, stop_loss,
                    "REJECTED", dd_msg, dd_msg, rr_ratio=rr_ratio,
                )
            return {"symbol": symbol, "action": "BUY_REJECTED", "score": score, "reason": dd_msg}

    open_positions = await db.ai_trader_positions.find(
        {"user_id": user_id, "mode": mode, "status": "OPEN"}, {"_id": 0}
    ).to_list(50)
    active_open = [p for p in open_positions if float(p.get("quantity", 0)) > 1e-8]
    max_pos_count = int(cfg.get("max_open_positions", 4))

    existing_pos = next((p for p in active_open if p.get("symbol") == symbol), None)
    if existing_pos is not None:
        return {"symbol": symbol, "action": "HOLD", "score": score, "reason": f"Already holding {symbol} position"}
    if len(active_open) >= max_pos_count:
        msg = f"Max concurrent positions ({max_pos_count}) reached"
        return {"symbol": symbol, "action": "BUY_REJECTED", "score": score, "reason": msg}

    # Check if an unfilled pending BUY order already exists for this symbol
    pending_order = await db.ai_trader_orders.find_one(
        {"user_id": user_id, "mode": mode, "symbol": symbol, "side": "BUY", "status": "PENDING"}
    )
    if pending_order:
        return {"symbol": symbol, "action": "HOLD", "score": score, "reason": "Pending BUY order already in flight"}

    max_pos_pct = float(cfg.get("max_position_pct", 40.0)) / 100.0
    target_spend = allocated * max_pos_pct
    if strict_remaining - target_spend < min_order:
        target_spend = strict_remaining  # Deploy clean remainder without leaving unusable dust
    spend_usdt = round(min(strict_remaining, target_spend, round(allocated - invested, 6)), 4)

    # Respect user's configured max_investment_per_trade_usdt (strict in LIVE or when explicitly customized in Settings)
    try:
        u_settings = await user_settings_service.get_user_settings(db, user_id)
        rm_s = u_settings.get("risk_management") or {}
        max_per_trade = float(rm_s.get("max_investment_per_trade_usdt") or 0.0)
        enforce_cap = mode == "LIVE" or bool(rm_s.get("risk_customized"))
        if enforce_cap and max_per_trade > 0 and spend_usdt > max_per_trade:
            spend_usdt = round(max_per_trade, 4)
    except Exception:
        pass

    if spend_usdt < min_order:
        return {"symbol": symbol, "action": "HOLD", "score": score, "reason": "Remaining allocation below minimum trade size"}

    # Enforce Enterprise Settings risk limits, Emergency Stop, schedule & hourly order rate cap
    try:
        settings_ok, settings_reason = await user_settings_service.validate_trade_against_user_settings(
            db,
            user_id=user_id,
            mode=mode,
            quote_amount_usdt=spend_usdt,
            order_type="MARKET",
            open_positions_count=len(active_open),
            invested_usdt=invested,
            allocated_usdt=allocated,
            configured_max_positions=max_pos_count,
        )
        if not settings_ok:
            if _should_log_rejection(user_id, mode, symbol, settings_reason):
                await _record_ai_decision(
                    db, user_id, mode, symbol, "BUY", score, score, regime, price, take_profit, stop_loss,
                    "REJECTED", settings_reason, settings_reason, rr_ratio=rr_ratio,
                )
            return {"symbol": symbol, "action": "BUY_REJECTED", "score": score, "reason": settings_reason}
    except Exception:
        pass

    exchange_venue = "PAPER_SANDBOX" if mode == "PAPER" else cfg.get("exchange_venue", "binance_testnet")
    live_client = None
    if mode == "LIVE":
        from services.trading_account_service import check_live_trading_allowed
        kyc_ok, _kyc_st, kyc_reason = await check_live_trading_allowed(db, user_id)
        if not kyc_ok:
            if _should_log_rejection(user_id, mode, symbol, kyc_reason):
                await _record_ai_decision(
                    db, user_id, mode, symbol, "BUY", score, score, regime, price, take_profit, stop_loss,
                    "REJECTED", kyc_reason, kyc_reason, rr_ratio=rr_ratio,
                )
            return {"symbol": symbol, "action": "BUY_REJECTED", "score": score, "reason": kyc_reason}
        if symbol.endswith("INR"):
            err_msg = f"{symbol} is an INR quote pair; select a *USDT pair for Binance Live execution or run {symbol} in Paper Sandbox."
            if _should_log_rejection(user_id, mode, symbol, err_msg):
                await _record_ai_decision(
                    db, user_id, mode, symbol, "BUY", score, score, regime, price, take_profit, stop_loss,
                    "REJECTED", err_msg, err_msg, rr_ratio=rr_ratio,
                )
            return {"symbol": symbol, "action": "EXCHANGE_FAILED", "score": score, "reason": err_msg}
        live_client, err_msg = await _get_binance_client_for_venue(db, user_id, exchange_venue)
        if not live_client:
            if _should_log_rejection(user_id, mode, symbol, err_msg):
                await _record_ai_decision(
                    db, user_id, mode, symbol, "BUY", score, score, regime, price, take_profit, stop_loss,
                    "REJECTED", err_msg, err_msg, rr_ratio=rr_ratio,
                )
            return {"symbol": symbol, "action": "EXCHANGE_FAILED", "score": score, "reason": err_msg}

    client_order_id = f"sf_{mode.lower()}_{symbol[:6]}_{uuid.uuid4().hex[:10]}"
    order_id = str(uuid.uuid4())
    order_doc = {
        "id": order_id,
        "client_order_id": client_order_id,
        "user_id": user_id,
        "mode": mode,
        "symbol": symbol,
        "side": "BUY",
        "requested_quote_usdt": spend_usdt,
        "status": "PENDING",
        "exchange_order_id": "",
        "error": "",
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
    }
    await db.ai_trader_orders.insert_one(dict(order_doc))

    fill_price = price
    qty = 0.0
    fee_usdt = 0.0
    actual_spend = spend_usdt
    exchange_order_id = ""

    if mode == "LIVE":
        client = live_client
        try:
            # Verify live exchange account has enough USDT free balance
            ex_usdt = await client.get_asset_balance("USDT")
            if ex_usdt["free"] < spend_usdt:
                err = f"Exchange spot USDT free ({ex_usdt['free']:.2f}) < order amount ({spend_usdt:.2f})"
                await db.ai_trader_orders.update_one(
                    {"id": order_id}, {"$set": {"status": "FAILED", "error": err, "updated_at": _now_iso()}}
                )
                return {"symbol": symbol, "action": "EXCHANGE_FAILED", "score": score, "reason": err}

            raw_resp = await client.market_order(
                symbol, "BUY", quote_amount=spend_usdt, new_client_order_id=client_order_id
            )
            verified = await client.verify_order_execution(symbol, raw_resp)
            if not verified["verified"]:
                err = f"Exchange order not filled (status={verified['status']})"
                await db.ai_trader_orders.update_one(
                    {"id": order_id}, {"$set": {"status": "FAILED", "error": err, "updated_at": _now_iso()}}
                )
                return {"symbol": symbol, "action": "EXCHANGE_FAILED", "score": score, "reason": err}

            fill_price = verified["avg_price"] or price
            qty = verified["executed_qty"]
            actual_spend = min(strict_remaining, verified["cummulative_quote_qty"] or spend_usdt)
            fee_usdt = verified["fee_usdt"] or round(actual_spend * FEE_RATE, 8)
            exchange_order_id = verified["exchange_order_id"]
        except (GeoRestrictedError, BinanceError) as e:
            err = f"Live exchange order rejected/failed (no simulated fill created): {e}"
            await db.ai_trader_orders.update_one(
                {"id": order_id}, {"$set": {"status": "FAILED", "error": err, "updated_at": _now_iso()}}
            )
            await _record_ai_decision(
                db, user_id, mode, symbol, "BUY", score, score, regime, price, take_profit, stop_loss,
                "REJECTED", err, err, order_id=order_id, rr_ratio=rr_ratio,
            )
            return {"symbol": symbol, "action": "EXCHANGE_FAILED", "score": score, "reason": err}
    else:
        fee_usdt = round(spend_usdt * FEE_RATE, 8)
        fill_price_usdt = _quote_price_to_usdt(fill_price, symbol)
        qty = round((spend_usdt - fee_usdt) / fill_price_usdt, 8)

    # Atomic vault update within strict cap
    new_avail = max(0.0, round(avail - actual_spend, 6))
    new_invested = round(invested + actual_spend, 6)
    new_fees = round(float(vault.get("total_fees_usdt", 0.0)) + fee_usdt, 6)
    await db.ai_trader_vaults.update_one(
        {"user_id": user_id, "mode": mode},
        {"$set": {
            "available_balance_usdt": new_avail,
            "invested_capital_usdt": new_invested,
            "total_fees_usdt": new_fees,
            "updated_at": _now_iso(),
        }},
    )

    sl_price = round(fill_price * (1.0 - float(cfg.get("stop_loss_pct", 2.5)) / 100.0), 8)
    tp_price = round(fill_price * (1.0 + float(cfg.get("take_profit_pct", 5.0)) / 100.0), 8)

    pos_doc = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "mode": mode,
        "exchange_venue": exchange_venue,
        "symbol": symbol,
        "quantity": qty,
        "average_entry_price": round(fill_price, 8),
        "highest_price": round(fill_price, 8),
        "total_invested_usdt": actual_spend,
        "buy_fee_usdt": fee_usdt,
        "stop_loss": sl_price,
        "take_profit": tp_price,
        "entry_score": score,
        "entry_regime": regime,
        "entry_reason": analysis.get("reason", ""),
        "entry_order_id": order_id,
        "exchange_order_id": exchange_order_id,
        "status": "OPEN",
        "opened_at": _now_iso(),
        "updated_at": _now_iso(),
    }
    await db.ai_trader_positions.update_one(
        {"user_id": user_id, "mode": mode, "symbol": symbol},
        {"$set": pos_doc},
        upsert=True,
    )

    await db.ai_trader_orders.update_one(
        {"id": order_id},
        {"$set": {
            "status": "FILLED",
            "filled_quantity": qty,
            "filled_price": fill_price,
            "filled_quote_usdt": actual_spend,
            "fee_usdt": fee_usdt,
            "exchange_order_id": exchange_order_id,
            "updated_at": _now_iso(),
        }},
    )

    await _record_vault_tx(
        db, user_id, mode, "BUY", actual_spend,
        symbol=symbol, price=fill_price, quantity=qty, fee_usdt=fee_usdt,
        cost_basis_usdt=actual_spend, order_id=order_id,
        exchange_order_id=exchange_order_id,
        reason=analysis.get("reason", "AI BUY signal"),
        trade_intelligence_score=score,
    )

    await db.trades.insert_one({
        "id": order_id,
        "user_id": user_id,
        "environment": mode,
        "is_simulated": mode == "PAPER",
        "symbol": symbol,
        "side": "BUY",
        "quantity": qty,
        "price": round(fill_price, 8),
        "fee": fee_usdt,
        "realized_pnl": 0.0,
        "cash_after": new_avail,
        "created_at": _now_iso(),
        "source": f"AI_TRADER_{mode}",
    })

    await _record_ai_decision(
        db, user_id, mode, symbol, "BUY", score, score, regime, fill_price, tp_price, sl_price,
        "APPROVED", "", analysis.get("reason", ""), order_id=order_id, rr_ratio=rr_ratio,
    )
    _RECENT_TRADE_TS[cd_key] = time.time()

    try:
        from services.notifications import emit_notification
        qsym = "₹" if str(symbol).upper().endswith("INR") else "$"
        px_disp = f"{qsym}{to_inr(fill_price):,.2f}" if qsym == "₹" else f"{qsym}{fill_price:,.4f}"
        await emit_notification(
            db,
            user_id=user_id,
            kind="bot_trade",
            event_type="ORDER_FILLED",
            category="EXECUTED",
            symbol=symbol,
            title=f"[ORDER EXECUTED] BUY {symbol}",
            body=f"Mode: {mode} · Status: FILLED · Qty: {qty:.6f} · Avg Fill: {px_disp} · Order: {exchange_order_id or order_id[:8]}",
            confidence=score,
            setup_quality=int(round(float(score))),
            order_id=exchange_order_id or order_id,
            risk_assessment="APPROVED",
            status="SUCCESS",
            payload={"mode": mode, "side": "BUY", "qty": qty, "fill_price": fill_price, "sl": sl_price, "tp": tp_price},
        )
    except Exception:
        pass

    return {
        "symbol": symbol,
        "action": "BUY",
        "mode": mode,
        "price": fill_price,
        "quantity": qty,
        "amount_usdt": actual_spend,
        "amount_inr": to_inr(actual_spend),
        "fee_usdt": fee_usdt,
        "stop_loss": sl_price,
        "take_profit": tp_price,
        "score": score,
        "order_id": order_id,
        "exchange_order_id": exchange_order_id,
        "reason": analysis.get("reason", ""),
    }


async def _execute_sell_order(
    db,
    user_id: str,
    cfg: Dict[str, Any],
    pos: Dict[str, Any],
    current_price: float,
    exit_reason: str,
    score: int = 50,
    regime: str = "RANGING",
) -> Dict[str, Any]:
    """Close an open AI position, return principal to vault cap, and store realized profit separately."""
    mode = str(pos.get("mode") or cfg.get("execution_mode", "PAPER")).upper()
    symbol = pos["symbol"]
    qty = float(pos.get("quantity", 0.0))
    cost_basis = float(pos.get("total_invested_usdt", 0.0))
    entry_price = float(pos.get("average_entry_price", current_price))

    if qty <= 1e-8 or pos.get("status") == "CLOSED":
        return {"symbol": symbol, "action": "NO_POSITION", "reason": "Position already closed"}

    pending_sell = await db.ai_trader_orders.find_one(
        {"user_id": user_id, "mode": mode, "symbol": symbol, "side": "SELL", "status": "PENDING"}
    )
    if pending_sell:
        return {"symbol": symbol, "action": "HOLD", "reason": "Pending SELL order already in flight"}

    client_order_id = f"sf_{mode.lower()}_{symbol[:6]}_S_{uuid.uuid4().hex[:8]}"
    order_id = str(uuid.uuid4())
    await db.ai_trader_orders.insert_one({
        "id": order_id,
        "client_order_id": client_order_id,
        "user_id": user_id,
        "mode": mode,
        "symbol": symbol,
        "side": "SELL",
        "requested_quantity": qty,
        "status": "PENDING",
        "exchange_order_id": "",
        "error": "",
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
    })

    sell_price = float(current_price)
    sold_qty = qty
    sell_fee = 0.0
    exchange_order_id = ""
    exchange_venue = cfg.get("exchange_venue", "binance_testnet")

    if mode == "LIVE":
        if symbol.endswith("INR"):
            err_msg = f"{symbol} is an INR quote pair; select a *USDT pair for Binance Live execution or run {symbol} in Paper Sandbox."
            await db.ai_trader_orders.update_one(
                {"id": order_id}, {"$set": {"status": "FAILED", "error": err_msg, "updated_at": _now_iso()}}
            )
            return {"symbol": symbol, "action": "EXCHANGE_FAILED", "score": score, "reason": err_msg}
        client, err_msg = await _get_binance_client_for_venue(db, user_id, exchange_venue)
        if not client:
            await db.ai_trader_orders.update_one(
                {"id": order_id}, {"$set": {"status": "FAILED", "error": err_msg, "updated_at": _now_iso()}}
            )
            return {"symbol": symbol, "action": "EXCHANGE_FAILED", "reason": err_msg}
        try:
            raw_resp = await client.market_order(
                symbol, "SELL", quantity=qty, new_client_order_id=client_order_id
            )
            verified = await client.verify_order_execution(symbol, raw_resp)
            if not verified["verified"]:
                err = f"Exchange SELL not filled (status={verified['status']})"
                await db.ai_trader_orders.update_one(
                    {"id": order_id}, {"$set": {"status": "FAILED", "error": err, "updated_at": _now_iso()}}
                )
                return {"symbol": symbol, "action": "EXCHANGE_FAILED", "reason": err}
            sold_qty = verified["executed_qty"]
            sell_price = verified["avg_price"] or current_price
            gross_proceeds = verified["cummulative_quote_qty"] or round(sold_qty * sell_price, 8)
            sell_fee = verified["fee_usdt"] or round(gross_proceeds * FEE_RATE, 8)
            exchange_order_id = verified["exchange_order_id"]
        except (GeoRestrictedError, BinanceError) as e:
            err = f"Live exchange SELL rejected/failed (no simulated fill created): {e}"
            await db.ai_trader_orders.update_one(
                {"id": order_id}, {"$set": {"status": "FAILED", "error": err, "updated_at": _now_iso()}}
            )
            return {"symbol": symbol, "action": "EXCHANGE_FAILED", "reason": err}
    else:
        sell_price_usdt = _quote_price_to_usdt(sell_price, symbol)
        gross_proceeds = round(sold_qty * sell_price_usdt, 8)
        sell_fee = round(gross_proceeds * FEE_RATE, 8)

    net_proceeds = round(gross_proceeds - sell_fee, 8)
    realized_pnl = round(net_proceeds - cost_basis, 8)

    vault = await get_or_create_vault(db, user_id, mode)
    allocated = float(vault.get("allocated_capital_usdt", 0.0))
    invested = float(vault.get("invested_capital_usdt", 0.0))
    avail = float(vault.get("available_balance_usdt", 0.0))
    profit_vault = float(vault.get("profit_vault_usdt", 0.0))
    cum_realized = float(vault.get("realized_pnl_usdt", 0.0))
    cum_fees = float(vault.get("total_fees_usdt", 0.0))

    new_invested = max(0.0, round(invested - cost_basis, 6))
    # Return principal (up to cost_basis; losses reduce principal pool honestly; profit separated into profit_vault)
    principal_returned = min(cost_basis, max(0.0, net_proceeds))
    profit_added = max(0.0, round(net_proceeds - cost_basis, 6))
    max_cap_avail = max(0.0, round(allocated - new_invested, 6))
    new_avail = min(max_cap_avail, round(avail + principal_returned, 6))
    new_profit_vault = round(profit_vault + profit_added, 6)
    new_realized_pnl = round(cum_realized + realized_pnl, 6)
    new_fees = round(cum_fees + sell_fee, 6)

    await db.ai_trader_vaults.update_one(
        {"user_id": user_id, "mode": mode},
        {"$set": {
            "invested_capital_usdt": new_invested,
            "available_balance_usdt": new_avail,
            "profit_vault_usdt": new_profit_vault,
            "realized_pnl_usdt": new_realized_pnl,
            "total_fees_usdt": new_fees,
            "updated_at": _now_iso(),
        }},
    )

    await db.ai_trader_positions.update_one(
        {"user_id": user_id, "mode": mode, "symbol": symbol},
        {"$set": {
            "quantity": 0.0,
            "total_invested_usdt": 0.0,
            "close_price": round(sell_price, 8),
            "sell_fee_usdt": sell_fee,
            "realized_pnl_usdt": realized_pnl,
            "close_reason": exit_reason,
            "status": "CLOSED",
            "closed_at": _now_iso(),
            "updated_at": _now_iso(),
        }},
    )

    await db.ai_trader_orders.update_one(
        {"id": order_id},
        {"$set": {
            "status": "FILLED",
            "filled_quantity": sold_qty,
            "filled_price": sell_price,
            "filled_quote_usdt": net_proceeds,
            "fee_usdt": sell_fee,
            "exchange_order_id": exchange_order_id,
            "updated_at": _now_iso(),
        }},
    )

    await _record_vault_tx(
        db, user_id, mode, "SELL", net_proceeds,
        symbol=symbol, price=sell_price, entry_price=entry_price, quantity=sold_qty,
        fee_usdt=sell_fee, realized_pnl_usdt=realized_pnl, cost_basis_usdt=cost_basis,
        principal_returned_usdt=principal_returned, profit_to_vault_usdt=profit_added,
        order_id=order_id, exchange_order_id=exchange_order_id,
        reason=exit_reason, trade_intelligence_score=score,
    )

    await db.trades.insert_one({
        "id": order_id,
        "user_id": user_id,
        "environment": mode,
        "is_simulated": mode == "PAPER",
        "symbol": symbol,
        "side": "SELL",
        "quantity": sold_qty,
        "price": round(sell_price, 8),
        "fee": sell_fee,
        "realized_pnl": realized_pnl,
        "cash_after": new_avail,
        "created_at": _now_iso(),
        "source": f"AI_TRADER_{mode}",
    })

    await _record_ai_decision(
        db, user_id, mode, symbol, "SELL", score, score, regime, entry_price, sell_price,
        pos.get("stop_loss"), "APPROVED", "", exit_reason, order_id=order_id,
    )

    try:
        from services.notifications import emit_notification
        is_profit = realized_pnl >= 0
        reason_up = str(exit_reason or "").upper()
        ev = (
            "TAKE_PROFIT" if "TAKE" in reason_up or "TP" in reason_up
            else ("STOP_LOSS" if "STOP" in reason_up or "SL" in reason_up else ("PROFIT_ALERT" if is_profit else "LOSS_ALERT"))
        )
        cat = "PROFIT" if is_profit else "LOSS"
        await emit_notification(
            db,
            user_id=user_id,
            kind="bot_trade",
            event_type=ev,
            category=cat,
            symbol=symbol,
            title=f"[{'PROFIT' if is_profit else 'LOSS'}] Closed {symbol} ({mode})",
            body=f"Reason: {exit_reason} · Qty: {sold_qty:.6f} · Realized P&L: ${realized_pnl:+.2f} (₹{to_inr(realized_pnl):+,.2f})",
            confidence=score,
            setup_quality=int(round(float(score))),
            order_id=exchange_order_id or order_id,
            risk_assessment="CLOSED",
            status="SUCCESS" if is_profit else "ALERT",
            payload={"mode": mode, "side": "SELL", "realized_pnl_usdt": realized_pnl, "qty": sold_qty, "fill_price": sell_price},
        )
    except Exception:
        pass

    return {
        "symbol": symbol,
        "action": "SELL",
        "mode": mode,
        "price": sell_price,
        "entry_price": entry_price,
        "quantity": sold_qty,
        "net_proceeds_usdt": net_proceeds,
        "fee_usdt": sell_fee,
        "realized_pnl_usdt": realized_pnl,
        "realized_pnl_inr": to_inr(realized_pnl),
        "order_id": order_id,
        "exchange_order_id": exchange_order_id,
        "reason": exit_reason,
    }


# ── Trading Cycle, Exit Monitoring & Controls ─────────────────────────────────

async def close_position_manual(db, user_id: str, symbol: str, mode: Optional[str] = None) -> Dict[str, Any]:
    async with _get_user_lock(user_id):
        cfg = await get_or_create_config(db, user_id)
        active_mode = (mode or cfg.get("execution_mode", "PAPER")).upper()
        sym = normalize_symbol(symbol)
        pos = await db.ai_trader_positions.find_one(
            {"user_id": user_id, "mode": active_mode, "symbol": sym, "status": "OPEN"}, {"_id": 0}
        )
        if not pos or float(pos.get("quantity", 0)) <= 1e-8:
            raise ValueError(f"No open position for {sym} in {active_mode} mode")
        tickers, _ = await md.ticker_24hr([sym])
        live_price = float(tickers[0]["lastPrice"]) if tickers else float(pos.get("average_entry_price", 0))
        return await _execute_sell_order(
            db, user_id, cfg, pos, live_price,
            exit_reason="Manual position close requested by user",
        )


# ── Pre-Start Verification, 24/7 Worker Heartbeat & Launch Readiness ──────────

def _build_check(key: str, label: str, ok: bool, detail: str, required: bool = True) -> Dict[str, Any]:
    return {"key": key, "label": label, "ok": bool(ok), "required": bool(required), "detail": detail}


async def validate_pre_start(
    db, user_id: str, cfg: Dict[str, Any], vault: Dict[str, Any]
) -> Dict[str, Any]:
    """Step 6 pre-start gate: validate emergency switch, allocated funds, risk limits, KYC & exchange permissions."""
    mode = str(cfg.get("execution_mode", "PAPER")).upper()
    venue = str(cfg.get("exchange_venue", "binance_testnet"))
    checks: List[Dict[str, Any]] = []

    try:
        u_s = await user_settings_service.get_user_settings(db, user_id)
        if (u_s.get("risk_management") or {}).get("emergency_stop_active"):
            raise ValueError(
                "Global Emergency STOP is active. Clear the kill switch before starting AI trading."
            )
    except ValueError:
        raise
    except Exception:
        pass
    checks.append(_build_check("emergency_clear", "Emergency Stop Clear", True, "Kill switch inactive"))

    allocated = float(vault.get("allocated_capital_usdt", 0.0))
    if allocated <= 0:
        raise ValueError(
            f"Allocate trading capital (e.g. ₹2,000) in {mode} mode before starting AI trading."
        )

    avail = float(vault.get("available_balance_usdt", 0.0))
    min_order = MIN_PAPER_TRADE_USDT if mode == "PAPER" else MIN_LIVE_TRADE_USDT
    open_positions_count = await db.ai_trader_positions.count_documents(
        {"user_id": user_id, "mode": mode, "status": "OPEN"}
    )
    if avail < min_order and open_positions_count == 0:
        raise ValueError(
            f"Available balance (₹{to_inr(avail):,.2f}) is below minimum trade size in {mode} mode. Allocate more capital or adjust positions."
        )
    checks.append(
        _build_check(
            "funds_available",
            "Capital & Available Funds",
            True,
            f"₹{to_inr(allocated):,.2f} locked · ₹{to_inr(avail):,.2f} free · {open_positions_count} open",
        )
    )

    sl = float(cfg.get("stop_loss_pct") or 0)
    tp = float(cfg.get("take_profit_pct") or 0)
    max_pos = int(cfg.get("max_open_positions") or 0)
    if sl <= 0 or tp <= 0 or max_pos < 1:
        raise ValueError(
            "Configure valid risk guardrails (Stop-Loss %, Take-Profit %, and Max Open Positions >= 1) before starting."
        )
    sel_mode = str(cfg.get("selection_mode", "AUTO")).upper()
    manual_coins = cfg.get("manual_coins") or []
    if sel_mode == "MANUAL" and len(manual_coins) == 0:
        raise ValueError("Select at least 1 cryptocurrency in Manual mode before starting AI trading.")
    checks.append(
        _build_check(
            "risk_and_strategy",
            "Bot & Risk Guardrails",
            True,
            f"{sel_mode} selection · SL {sl}% / TP {tp}% · Max {max_pos} positions",
        )
    )

    if mode == "LIVE":
        from services.trading_account_service import check_live_trading_allowed

        kyc_ok, _kyc_st, kyc_reason = await check_live_trading_allowed(db, user_id)
        if not kyc_ok:
            raise ValueError(kyc_reason)
        checks.append(_build_check("kyc_verified", "Account KYC Verification", True, "Verified for Live trading"))

        creds, err_msg = await _get_exchange_credentials_for_venue(db, user_id, venue)
        if not creds:
            raise ValueError(err_msg or f"Exchange '{venue}' API keys are not connected.")
        if creds.get("withdrawals_enabled") is True:
            raise ValueError(
                f"Security block: Exchange '{venue}' key allows withdrawals. Disable withdrawal permissions before starting."
            )

        live_res = await exchange_adapters.test_exchange_credentials(
            creds["adapter"], creds["api_key"], creds["api_secret"], creds.get("passphrase", "")
        )
        if live_res.get("status") != "ok":
            raise ValueError(
                f"Exchange '{venue}' connection check failed ({live_res.get('status')}): {live_res.get('error') or 'Verify API keys and network access.'}"
            )
        perms = live_res.get("permissions") or {}
        if perms.get("withdrawals_enabled") is True:
            raise ValueError(
                f"Security block: Live exchange '{venue}' reported withdrawals enabled on API key. Disable withdrawals and retry."
            )
        if perms.get("spot_trade") is False:
            raise ValueError(
                f"Exchange permission error: Spot Trading permission is not enabled on your '{venue}' API key."
            )

        balances = (live_res.get("account") or {}).get("balances") or []
        free_usdt = 0.0
        for b in balances:
            if str(b.get("asset") or "").upper() == "USDT":
                free_usdt = float(b.get("free") or 0.0)
                break
        if open_positions_count == 0 and free_usdt < MIN_LIVE_TRADE_USDT:
            raise ValueError(
                f"Insufficient free USDT balance on '{venue}' ({free_usdt:.2f} USDT free; minimum {MIN_LIVE_TRADE_USDT:.2f} USDT needed)."
            )
        checks.append(
            _build_check(
                "exchange_live_verified",
                "Exchange Connection & Permissions",
                True,
                f"{venue} authenticated · Trade-only (withdrawals disabled) · {free_usdt:.2f} USDT free",
            )
        )
    else:
        checks.append(
            _build_check(
                "kyc_verified",
                "Account Verification",
                True,
                "Paper Sandbox enabled (KYC required only for Live Exchange mode)",
                required=False,
            )
        )
        checks.append(
            _build_check(
                "exchange_live_verified",
                "Execution Engine",
                True,
                "Simulated Paper Vault connected to live market price feeds",
                required=False,
            )
        )

    return {
        "status": "PASSED",
        "mode": mode,
        "venue": venue if mode == "LIVE" else "PAPER_SANDBOX",
        "validated_at": _now_iso(),
        "checks": checks,
    }


async def record_worker_heartbeat(
    db,
    *,
    worker_mode: str = "combined",
    worker_id: str = "primary",
    cycles_completed: int = 0,
    active_traders_count: int = 0,
    paused_monitored_count: int = 0,
    active_bots_count: int = 0,
    interval_seconds: int = 60,
    started_at: Optional[str] = None,
    last_error: Optional[str] = None,
) -> Dict[str, Any]:
    """Persist live 24/7 backend engine heartbeat so dashboards work across web/worker separation."""
    now = _now_iso()
    doc = {
        "id": "primary_worker",
        "worker_id": worker_id,
        "worker_mode": worker_mode,
        "host": socket.gethostname(),
        "pid": os.getpid(),
        "interval_seconds": int(interval_seconds),
        "cycles_completed": int(cycles_completed),
        "active_traders_count": int(active_traders_count),
        "paused_monitored_count": int(paused_monitored_count),
        "active_bots_count": int(active_bots_count),
        "started_at": started_at or now,
        "last_heartbeat_at": now,
        "last_error": str(last_error)[:300] if last_error else None,
        "updated_at": now,
    }
    try:
        await db.ai_worker_heartbeats.update_one(
            {"id": "primary_worker"}, {"$set": doc}, upsert=True
        )
    except Exception as e:
        logger.debug("Worker heartbeat persist skipped: %s", e)
    return doc


async def get_worker_status(db) -> Dict[str, Any]:
    """Compute live 24/7 worker availability, cloud deployment detection, and durable DB state."""
    hb = None
    try:
        hb = await db.ai_worker_heartbeats.find_one({"id": "primary_worker"}, {"_id": 0})
    except Exception:
        hb = None

    age_seconds: Optional[float] = None
    last_hb = (hb or {}).get("last_heartbeat_at")
    if last_hb:
        try:
            dt = datetime.fromisoformat(str(last_hb).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            age_seconds = max(0.0, round((datetime.now(tz=timezone.utc) - dt).total_seconds(), 1))
        except Exception:
            age_seconds = None

    interval_s = int((hb or {}).get("interval_seconds") or 60)
    online = bool(age_seconds is not None and age_seconds <= max(180, interval_s * 3))
    worker_mode = str((hb or {}).get("worker_mode") or os.environ.get("WORKER_MODE", "combined"))
    is_cloud_hosted = bool(
        os.environ.get("SIGNALFORGE_CLOUD_HOSTED", "").lower() == "true"
        or os.environ.get("RENDER")
        or os.environ.get("RAILWAY_ENVIRONMENT")
        or os.environ.get("FLY_APP_NAME")
        or os.environ.get("K_SERVICE")
    )

    use_supabase = os.environ.get("USE_SUPABASE", "false").lower() == "true"
    missing_tables: List[str] = []
    if use_supabase:
        try:
            from services import supabase_db
            expected = {
                "ai_trader_configs",
                "ai_trader_vaults",
                "ai_trader_positions",
                "ai_trader_orders",
                "ai_trader_transactions",
                "ai_worker_heartbeats",
            }
            missing_tables = sorted(t for t in expected if t in supabase_db._MISSING_REMOTE_TABLES)
        except Exception:
            missing_tables = []

    durable_persistence = (not use_supabase) or (len(missing_tables) == 0)

    if not online:
        summary = "Background AI trading worker has not reported a heartbeat recently."
    elif is_cloud_hosted and durable_persistence:
        summary = "24/7 Cloud Worker Active — trading continues even when you close the browser or shut down your laptop."
    elif is_cloud_hosted:
        summary = "Cloud Worker Online — apply migration 004_ai_auto_trader_24_7.sql in Supabase for full database durability across restarts."
    else:
        summary = "Backend Engine Active locally — continues while you close the browser tab; deploy backend/worker.py to a cloud host to keep running when your laptop is off."

    return {
        "online": online,
        "status_label": "ONLINE" if online else "WAITING",
        "age_seconds": age_seconds,
        "last_heartbeat_at": last_hb,
        "started_at": (hb or {}).get("started_at"),
        "worker_id": (hb or {}).get("worker_id"),
        "worker_mode": worker_mode,
        "interval_seconds": interval_s,
        "cycles_completed": int((hb or {}).get("cycles_completed") or 0),
        "active_traders_count": int((hb or {}).get("active_traders_count") or 0),
        "paused_monitored_count": int((hb or {}).get("paused_monitored_count") or 0),
        "active_bots_count": int((hb or {}).get("active_bots_count") or 0),
        "last_error": (hb or {}).get("last_error"),
        "is_cloud_hosted": is_cloud_hosted,
        "runtime_environment": os.environ.get("SIGNALFORGE_DEPLOY_ENV", "cloud" if is_cloud_hosted else "local"),
        "durable_persistence_ready": durable_persistence,
        "missing_supabase_tables": missing_tables,
        "safe_to_close_browser": online,
        "safe_when_laptop_off": bool(online and is_cloud_hosted and durable_persistence),
        "message": summary,
    }


async def build_launch_readiness(
    db,
    user_id: str,
    cfg: Dict[str, Any],
    vault: Dict[str, Any],
    ex_doc: Optional[Dict[str, Any]],
    worker_status: Dict[str, Any],
) -> Dict[str, Any]:
    """Assemble the 6-step user workflow readiness checklist for the Auto AI Trader dashboard."""
    mode = str(cfg.get("execution_mode", "PAPER")).upper()
    venue = str(cfg.get("exchange_venue", "binance_testnet"))
    allocated = float(vault.get("allocated_capital_usdt") or 0.0)
    avail = float(vault.get("available_balance_usdt") or 0.0)
    sl = float(cfg.get("stop_loss_pct") or 0.0)
    tp = float(cfg.get("take_profit_pct") or 0.0)
    max_pos = int(cfg.get("max_open_positions") or 0)
    sel_mode = str(cfg.get("selection_mode", "AUTO")).upper()
    coins = cfg.get("ai_selected_coins", []) if sel_mode == "AUTO" else (cfg.get("manual_coins") or [])
    last_val = cfg.get("last_validation") or {}

    kyc_ok = True
    kyc_detail = "Paper Sandbox active (KYC required for Live mode)"
    if mode == "LIVE":
        try:
            from services.trading_account_service import check_live_trading_allowed
            kyc_ok, kyc_st, kyc_reason = await check_live_trading_allowed(db, user_id)
            kyc_detail = f"KYC status: {kyc_st}" if kyc_ok else kyc_reason
        except Exception as e:
            kyc_ok = False
            kyc_detail = str(e)

    if mode == "LIVE":
        ex_ok = bool(
            ex_doc
            and ex_doc.get("api_key")
            and ex_doc.get("enabled")
            and ex_doc.get("withdrawals_enabled") is not True
        )
        if not ex_doc or not ex_doc.get("api_key"):
            ex_detail = f"Connect {venue} API key in Settings -> Exchanges"
        elif not ex_doc.get("enabled"):
            ex_detail = f"Enable {venue} connector in Settings"
        elif ex_doc.get("withdrawals_enabled") is True:
            ex_detail = "Security block: disable withdrawal permission on API key"
        else:
            ex_detail = f"{venue} connected (trade-only; withdrawals disabled)"
    else:
        ex_ok = True
        ex_detail = "Simulated Paper Engine using live market prices"

    cap_ok = allocated > 0
    cap_detail = (
        f"₹{to_inr(allocated):,.2f} locked · ₹{to_inr(avail):,.2f} free"
        if cap_ok
        else "Lock trading capital (e.g. ₹2,000)"
    )

    strat_ok = sl > 0 and tp > 0 and max_pos >= 1 and (sel_mode == "AUTO" or len(coins) > 0)
    strat_detail = f"{sel_mode} mode · SL {sl}% / TP {tp}% · Max {max_pos} open"

    val_ok = str(last_val.get("status") or "").upper() == "PASSED" and str(last_val.get("mode") or "").upper() == mode
    val_detail = (
        f"Validated {last_val.get('validated_at', '')[:19].replace('T', ' ')}"
        if val_ok
        else "Backend validates connection, permissions & funds on Start"
    )

    active_ok = str(cfg.get("status", "STOPPED")).upper() == "ACTIVE" and bool(worker_status.get("online"))
    active_detail = (
        "Running 24/7 loop independently in backend"
        if active_ok
        else "Click Start AI Trading to launch independent 24/7 loop"
    )

    steps = [
        {"key": "verification", "step": 1, "label": "Account Verification", "done": kyc_ok, "detail": kyc_detail},
        {"key": "exchange", "step": 2, "label": "Verified Exchange API", "done": ex_ok, "detail": ex_detail},
        {"key": "capital", "step": 3, "label": "Capital Allocated", "done": cap_ok, "detail": cap_detail},
        {"key": "risk", "step": 4, "label": "Bot & Risk Limits", "done": strat_ok, "detail": strat_detail},
        {"key": "validated", "step": 5, "label": "Pre-Start Validation", "done": val_ok, "detail": val_detail},
        {"key": "running", "step": 6, "label": "24/7 Autonomous Loop", "done": active_ok, "detail": active_detail},
    ]
    return {
        "mode": mode,
        "ready_to_start": bool(kyc_ok and ex_ok and cap_ok and strat_ok),
        "steps": steps,
    }


async def control_trader(
    db, user_id: str, action: str, close_positions: bool = False
) -> Dict[str, Any]:
    """Start (ACTIVE), Pause (PAUSED), or Stop (STOPPED) automated trading safely."""
    act = str(action or "").upper()
    if act not in {"START", "PAUSE", "STOP"}:
        raise ValueError("action must be START, PAUSE, or STOP")

    async with _get_user_lock(user_id):
        cfg = await get_or_create_config(db, user_id)
        mode = str(cfg.get("execution_mode", "PAPER")).upper()
        new_status = {"START": "ACTIVE", "PAUSE": "PAUSED", "STOP": "STOPPED"}[act]
        validation_result: Optional[Dict[str, Any]] = None

        if act == "START":
            vault = await get_or_create_vault(db, user_id, mode)
            vault = await _reconcile_vault_positions(db, user_id, mode, vault)
            validation_result = await validate_pre_start(db, user_id, cfg, vault)

        closed_results = []
        if act == "STOP" and close_positions:
            open_pos = await db.ai_trader_positions.find(
                {"user_id": user_id, "mode": mode, "status": "OPEN"}, {"_id": 0}
            ).to_list(50)
            active_open = [p for p in open_pos if float(p.get("quantity", 0)) > 1e-8]
            if active_open:
                syms = [p["symbol"] for p in active_open]
                tickers, _ = await md.ticker_24hr(syms)
                pmap = {t["symbol"]: float(t.get("lastPrice", 0)) for t in tickers}
                for pos in active_open:
                    lp = pmap.get(pos["symbol"]) or float(pos.get("average_entry_price", 0))
                    res = await _execute_sell_order(
                        db, user_id, cfg, pos, lp, exit_reason="Liquidated on AI Stop by user"
                    )
                    closed_results.append(res)

        await db.ai_trader_configs.update_one(
            {"user_id": user_id},
            {
                "$set": {
                    "status": new_status,
                    "updated_at": _now_iso(),
                    **({"last_validation": validation_result} if validation_result else {}),
                }
            },
            upsert=True,
        )
        cfg["status"] = new_status
        if validation_result:
            cfg["last_validation"] = validation_result
        try:
            from services.notifications import emit_notification
            await emit_notification(
                db,
                user_id=user_id,
                kind="system",
                event_type="BOT_STARTED" if act == "START" else "BOT_STOPPED",
                category="SYSTEM",
                title=f"[AI TRADER] {new_status} ({mode})",
                body=f"Automated AI trading status changed to {new_status} in {mode} mode.",
                status="INFO",
                payload={"mode": mode, "status": new_status},
            )
        except Exception:
            pass
        return {"status": new_status, "closed_positions": closed_results, "config": cfg}


async def run_trading_cycle(db, user_id: str, manual_trigger: bool = False) -> Dict[str, Any]:
    """
    Execute one automated analysis + exit monitor + entry cycle for a user.
    Respects ACTIVE / PAUSED / STOPPED state strictly.
    """
    async with _get_user_lock(user_id):
        cfg = await get_or_create_config(db, user_id)
        status = str(cfg.get("status", "STOPPED")).upper()
        mode = str(cfg.get("execution_mode", "PAPER")).upper()

        # Check Emergency Stop / Kill Switch persisted in user_settings
        try:
            u_settings = await user_settings_service.get_user_settings(db, user_id)
            if (u_settings.get("risk_management") or {}).get("emergency_stop_active"):
                return {
                    "status": "skipped",
                    "trader_status": "EMERGENCY_STOP",
                    "reason": "Emergency Stop is active. Resume trading in Settings to continue.",
                    "scanner": cfg.get("ai_scanner_snapshot", []),
                    "actions": [],
                }
        except Exception:
            pass

        can_open_new = status == "ACTIVE"
        can_monitor_exits = (
            status == "ACTIVE"
            or (status == "PAUSED" and bool(cfg.get("pause_exit_monitoring", True)))
            or (status == "STOPPED" and bool(cfg.get("stop_exit_monitoring", False)))
        )

        if not can_open_new and not can_monitor_exits:
            return {
                "status": "skipped",
                "trader_status": status,
                "reason": f"AI trader is {status}; automatic exits & entries are disabled.",
                "scanner": cfg.get("ai_scanner_snapshot", []),
                "actions": [],
            }

        selection_mode = str(cfg.get("selection_mode", "MANUAL")).upper()
        manual_coins = [normalize_symbol(s) for s in (cfg.get("manual_coins") or DEFAULT_MANUAL_COINS)]
        open_pos_list = await db.ai_trader_positions.find(
            {"user_id": user_id, "mode": mode, "status": "OPEN"}, {"_id": 0}
        ).to_list(50)
        active_open = [p for p in open_pos_list if float(p.get("quantity", 0)) > 1e-8]
        open_map = {p["symbol"]: p for p in active_open}

        # Determine universe to evaluate
        if selection_mode == "AUTO":
            scan_symbols = list(dict.fromkeys(SUPPORTED_COINS + list(open_map.keys())))
        else:
            scan_symbols = list(dict.fromkeys(manual_coins + list(open_map.keys())))

        ranked = await analyze_and_rank_universe(db, user_id, cfg, symbols=scan_symbols)
        eval_map = {r["symbol"]: r for r in ranked}

        max_pos_cfg = int(cfg.get("max_open_positions", 4))
        eligible: List[Dict[str, Any]] = []
        ai_picks = []
        if selection_mode == "AUTO":
            eligible = [r for r in ranked if not r.get("circuit_breaker_tripped") and r.get("signal") != "NO_TRADE"]
            ai_picks = [r["symbol"] for r in (eligible[:max_pos_cfg] if eligible else ranked[:max_pos_cfg])]
        else:
            ai_picks = manual_coins

        actions_taken: List[Dict[str, Any]] = []

        # 1. Monitor open positions for SL / TP / Trailing Stop / Trade Intelligence reversal exits
        if can_monitor_exits and active_open:
            sl_pct = float(cfg.get("stop_loss_pct", 2.5))
            tp_pct = float(cfg.get("take_profit_pct", 5.0))
            trail_pct = float(cfg.get("trailing_stop_pct", 0.0))

            for pos in active_open:
                sym = pos["symbol"]
                ev = eval_map.get(sym)
                if not ev or not ev.get("price"):
                    continue
                curr_p = float(ev["price"])
                entry_p = float(pos.get("average_entry_price", curr_p))
                high_p = max(float(pos.get("highest_price", entry_p)), curr_p)
                if high_p > float(pos.get("highest_price", 0)):
                    await db.ai_trader_positions.update_one(
                        {"user_id": user_id, "mode": mode, "symbol": sym},
                        {"$set": {"highest_price": round(high_p, 8), "updated_at": _now_iso()}},
                    )

                pnl_pct = ((curr_p - entry_p) / entry_p) * 100.0 if entry_p > 0 else 0.0
                drawdown_from_peak_pct = ((high_p - curr_p) / high_p) * 100.0 if high_p > 0 else 0.0

                exit_reason = None
                if pnl_pct <= -sl_pct:
                    exit_reason = f"Stop-Loss triggered at {pnl_pct:.2f}% (limit -{sl_pct:.1f}%)"
                elif pnl_pct >= tp_pct:
                    exit_reason = f"Take-Profit target reached at +{pnl_pct:.2f}% (target +{tp_pct:.1f}%)"
                elif trail_pct > 0 and pnl_pct > 0.8 and drawdown_from_peak_pct >= trail_pct:
                    exit_reason = f"Trailing Stop hit ({drawdown_from_peak_pct:.2f}% pullback from peak ${high_p:,.4f})"
                elif bool(cfg.get("ai_bearish_exit_enabled", False)) and ev.get("signal") == "SELL" and int(ev.get("opportunity_score") or 50) <= 42:
                    exit_reason = f"Trade AI Intelligence bearish exit ({ev.get('reason')})"

                if exit_reason:
                    res = await _execute_sell_order(
                        db,
                        user_id,
                        cfg,
                        pos,
                        curr_p,
                        exit_reason=exit_reason,
                        score=int(ev.get("opportunity_score") or 50),
                        regime=ev.get("regime", "RANGING"),
                    )
                    actions_taken.append(res)

        # 2. Evaluate new BUY entries strictly if status == ACTIVE (check all eligible ranked coins until max slots or budget cap reached)
        if can_open_new:
            candidate_syms = ([r["symbol"] for r in eligible] if eligible else [r["symbol"] for r in ranked]) if selection_mode == "AUTO" else manual_coins
            closed_syms = {a["symbol"] for a in actions_taken if a.get("action") == "SELL"}
            slots_used = len([s for s in open_map if s not in closed_syms])
            for sym in candidate_syms:
                if slots_used >= max_pos_cfg:
                    break
                if sym in open_map:
                    continue
                ev = eval_map.get(sym)
                if not ev:
                    continue
                if ev.get("signal") == "BUY":
                    res = await _execute_buy_order(db, user_id, cfg, ev)
                    actions_taken.append(res)
                    if res.get("action") == "BUY":
                        slots_used += 1
                    if res.get("budget_exhausted"):
                        break

        summary = {
            "ran_at": _now_iso(),
            "manual_trigger": manual_trigger,
            "trader_status": status,
            "mode": mode,
            "scanned": len(ranked),
            "buys": sum(1 for a in actions_taken if a.get("action") == "BUY"),
            "sells": sum(1 for a in actions_taken if a.get("action") == "SELL"),
            "rejected_or_failed": sum(
                1 for a in actions_taken if a.get("action") in {"BUY_REJECTED", "EXCHANGE_FAILED"}
            ),
        }

        await db.ai_trader_configs.update_one(
            {"user_id": user_id},
            {"$set": {
                "ai_selected_coins": ai_picks if selection_mode == "AUTO" else cfg.get("ai_selected_coins", []),
                "ai_scanner_snapshot": ranked,
                "last_cycle_at": _now_iso(),
                "last_cycle_summary": summary,
                "updated_at": _now_iso(),
            }},
        )

        return {
            "status": "ok",
            "summary": summary,
            "ai_selected_coins": ai_picks,
            "scanner": ranked,
            "actions": actions_taken,
        }


# ── Dashboard Aggregation & Paper Sandbox Reset ───────────────────────────────

async def reset_paper_sandbox(db, user_id: str) -> Dict[str, Any]:
    """Reset ONLY the current user's PAPER sandbox vault, positions, and orders."""
    async with _get_user_lock(user_id):
        old_v = await db.ai_trader_vaults.find_one({"user_id": user_id, "mode": "PAPER"}, {"_id": 0})
        if old_v and float(old_v.get("paper_cash_reserved_usdt") or 0.0) > 0:
            p_doc = await _ensure_paper_portfolio(db, user_id)
            p_cash = float(p_doc.get("cash") or 0.0)
            refund = float(old_v.get("paper_cash_reserved_usdt") or 0.0)
            await db.portfolios.update_one(
                {"user_id": user_id},
                {"$set": {"cash": round(p_cash + refund, 6), "environment": "PAPER"}},
            )
        await db.ai_trader_vaults.update_one(
            {"user_id": user_id, "mode": "PAPER"},
            {"$set": _default_vault(user_id, "PAPER")},
            upsert=True,
        )
        await db.ai_trader_positions.delete_many({"user_id": user_id, "mode": "PAPER"})
        await db.ai_trader_orders.delete_many({"user_id": user_id, "mode": "PAPER"})
        await db.ai_trader_transactions.delete_many({"user_id": user_id, "mode": "PAPER"})
        cfg = await get_or_create_config(db, user_id)
        if cfg.get("execution_mode") == "PAPER":
            await db.ai_trader_configs.update_one(
                {"user_id": user_id},
                {"$set": {"status": "STOPPED", "updated_at": _now_iso()}},
            )
        return {"status": "ok", "message": "Paper AI Trading Sandbox reset cleanly."}


async def get_dashboard_state(db, user_id: str, refresh_scanner: bool = False) -> Dict[str, Any]:
    """Return full real-time AI trading dashboard state in both INR (₹) and USDT ($)."""
    async with _get_user_lock(user_id):
        cfg = await get_or_create_config(db, user_id)
        mode = str(cfg.get("execution_mode", "PAPER")).upper()
        vault = await get_or_create_vault(db, user_id, mode)
        vault = await _reconcile_vault_positions(db, user_id, mode, vault)

    if refresh_scanner:
        syms = SUPPORTED_COINS if cfg.get("selection_mode") == "AUTO" else (cfg.get("manual_coins") or DEFAULT_MANUAL_COINS)
        scanner = await analyze_and_rank_universe(db, user_id, cfg, symbols=list(dict.fromkeys(SUPPORTED_COINS + syms)))
        await db.ai_trader_configs.update_one(
            {"user_id": user_id},
            {"$set": {"ai_scanner_snapshot": scanner, "updated_at": _now_iso()}},
        )
        cfg["ai_scanner_snapshot"] = scanner

    all_positions = await db.ai_trader_positions.find(
        {"user_id": user_id, "mode": mode}, {"_id": 0}
    ).sort("updated_at", -1).to_list(100)

    open_raw = [p for p in all_positions if p.get("status") == "OPEN" and float(p.get("quantity", 0)) > 1e-8]
    closed_raw = [p for p in all_positions if p.get("status") == "CLOSED"]

    price_map: Dict[str, float] = {}
    if open_raw:
        try:
            tickers, _ = await md.ticker_24hr([p["symbol"] for p in open_raw])
            for t in tickers:
                price_map[t["symbol"]] = float(t.get("lastPrice", 0))
        except Exception:
            pass
    for item in cfg.get("ai_scanner_snapshot") or []:
        if item.get("symbol") and item.get("price") and item["symbol"] not in price_map:
            price_map[item["symbol"]] = float(item["price"])

    active_positions = []
    total_unrealized_usdt = 0.0
    total_current_val_usdt = 0.0
    for pos in open_raw:
        sym = pos["symbol"]
        qty = float(pos.get("quantity", 0))
        entry_p = float(pos.get("average_entry_price", 0))
        live_p = price_map.get(sym) or entry_p
        live_p_usdt = _quote_price_to_usdt(live_p, sym)
        cost = float(pos.get("total_invested_usdt", qty * _quote_price_to_usdt(entry_p, sym)))
        curr_val = round(qty * live_p_usdt, 6)
        unreal = round(curr_val - cost, 6)
        pnl_pct = round((unreal / cost) * 100.0, 2) if cost > 0 else 0.0
        total_unrealized_usdt += unreal
        total_current_val_usdt += curr_val
        active_positions.append({
            **pos,
            "current_price": live_p,
            "current_price_inr": _quote_price_to_inr(live_p, sym),
            "entry_price_inr": _quote_price_to_inr(entry_p, sym),
            "cost_basis_usdt": round(cost, 4),
            "cost_basis_inr": to_inr(cost),
            "current_value_usdt": round(curr_val, 4),
            "current_value_inr": to_inr(curr_val),
            "unrealized_pnl_usdt": round(unreal, 4),
            "unrealized_pnl_inr": to_inr(unreal),
            "pnl_pct": pnl_pct,
        })

    txs = await db.ai_trader_transactions.find(
        {"user_id": user_id, "mode": mode}, {"_id": 0}
    ).sort("created_at", -1).limit(100).to_list(100)

    decisions = await db.ai_decisions.find(
        {"user_id": user_id, "mode": mode}, {"_id": 0}
    ).sort("created_at", -1).limit(60).to_list(60)

    today_prefix = _today_utc()
    daily_realized_usdt = round(
        sum(
            float(t.get("realized_pnl_usdt") or 0.0)
            for t in txs
            if t.get("type") == "SELL" and str(t.get("created_at", "")).startswith(today_prefix)
        ),
        6,
    )
    daily_pnl_usdt = round(daily_realized_usdt + total_unrealized_usdt, 6)
    realized_pnl_usdt = round(float(vault.get("realized_pnl_usdt", 0.0)), 6)
    total_pnl_usdt = round(realized_pnl_usdt + total_unrealized_usdt, 6)

    completed_trades = []
    total_sell_proceeds_usdt = 0.0
    total_recovered_to_avail_usdt = 0.0
    total_profit_to_vault_usdt = 0.0
    for t in txs:
        if t.get("type") == "SELL":
            net_p = float(t.get("amount_usdt") or 0.0)
            cost_b = float(t.get("cost_basis_usdt") or 0.0)
            p_ret = float(
                t["principal_returned_usdt"]
                if t.get("principal_returned_usdt") is not None
                else (min(cost_b, max(0.0, net_p)) if cost_b > 0 else max(0.0, net_p))
            )
            p_prof = float(
                t["profit_to_vault_usdt"]
                if t.get("profit_to_vault_usdt") is not None
                else (max(0.0, round(net_p - cost_b, 6)) if cost_b > 0 else 0.0)
            )
            t["principal_returned_usdt"] = round(p_ret, 6)
            t["principal_returned_inr"] = to_inr(p_ret)
            t["profit_to_vault_usdt"] = round(p_prof, 6)
            t["profit_to_vault_inr"] = to_inr(p_prof)
            total_sell_proceeds_usdt += net_p
            total_recovered_to_avail_usdt += p_ret
            total_profit_to_vault_usdt += p_prof
            completed_trades.append(t)

    trade_history = [t for t in txs if t.get("type") in {"BUY", "SELL"}]
    capital_ledger = [t for t in txs if t.get("type") in {"ALLOCATE", "WITHDRAW_CAPITAL", "WITHDRAW_PROFIT"}]

    # Check main SignalForge wallet + isolated Paper Sandbox cash + Exchange readiness
    try:
        main_wallet_usdt = await wallet_service.get_balance(db, user_id, "USDT")
    except Exception:
        main_wallet_usdt = {"available": 0.0, "locked": 0.0, "total": 0.0}

    try:
        p_doc = await _ensure_paper_portfolio(db, user_id)
        paper_cash_usdt = float(p_doc.get("cash") or 0.0)
    except Exception:
        paper_cash_usdt = _PAPER_STARTING_CASH_USDT

    venue = cfg.get("exchange_venue", "binance_testnet")
    ex_doc = await db.exchange_settings.find_one({"user_id": user_id, "exchange": venue}, {"_id": 0})
    if not ex_doc:
        adapter_name = _normalize_adapter_name(venue)
        all_keys = await db.exchange_api_keys.find({"user_id": user_id}, {"_id": 0}).to_list(25)
        for k in all_keys:
            if str(k.get("exchange") or "").lower() in {venue.lower(), adapter_name} and k.get("api_key_enc"):
                ex_doc = {
                    "exchange": venue,
                    "api_key": k.get("api_key_enc"),
                    "enabled": k.get("enabled", True),
                    "last_test_status": k.get("last_test_status"),
                    "withdrawals_enabled": False if k.get("withdrawals_disabled") is True else (k.get("permissions") or {}).get("withdrawals_enabled"),
                }
                break
    exchange_ready = bool(
        ex_doc
        and ex_doc.get("api_key")
        and ex_doc.get("enabled")
        and ex_doc.get("withdrawals_enabled") is not True
    )
    worker_status = await get_worker_status(db)
    readiness = await build_launch_readiness(db, user_id, cfg, vault, ex_doc, worker_status)

    allocated_usdt = float(vault.get("allocated_capital_usdt", 0.0))
    invested_usdt = float(vault.get("invested_capital_usdt", 0.0))
    available_usdt = float(vault.get("available_balance_usdt", 0.0))
    profit_vault_usdt = float(vault.get("profit_vault_usdt", 0.0))
    total_fees_usdt = float(vault.get("total_fees_usdt", 0.0))

    return {
        "status": "ok",
        "user_id": user_id,
        "inr_per_usdt": INR_PER_USDT,
        "supported_coins": SUPPORTED_COINS,
        "config": cfg,
        "vault": {
            "mode": mode,
            "allocated": _dual_amount(allocated_usdt),
            "invested": _dual_amount(invested_usdt),
            "available": _dual_amount(available_usdt),
            "profit_vault": _dual_amount(profit_vault_usdt),
            "withdrawable_total": _dual_amount(available_usdt + profit_vault_usdt),
            "realized_pnl": _dual_amount(realized_pnl_usdt),
            "unrealized_pnl": _dual_amount(total_unrealized_usdt),
            "total_pnl": _dual_amount(total_pnl_usdt),
            "daily_realized_pnl": _dual_amount(daily_realized_usdt),
            "daily_pnl": _dual_amount(daily_pnl_usdt),
            "total_fees": _dual_amount(total_fees_usdt),
            "sell_proceeds_total": _dual_amount(total_sell_proceeds_usdt),
            "sell_returned_to_available": _dual_amount(total_recovered_to_avail_usdt),
            "sell_profit_to_vault": _dual_amount(total_profit_to_vault_usdt),
            "current_positions_value": _dual_amount(total_current_val_usdt),
            "utilization_pct": min(100.0, round((invested_usdt / allocated_usdt) * 100.0, 1)) if allocated_usdt > 0 else 0.0,
        },
        "main_wallet_usdt": {
            **main_wallet_usdt,
            "available_inr": to_inr(main_wallet_usdt.get("available", 0.0)),
            "locked_inr": to_inr(main_wallet_usdt.get("locked", 0.0)),
        },
        "paper_wallet_usdt": {
            "available": round(paper_cash_usdt, 4),
            "available_inr": to_inr(paper_cash_usdt),
            "is_simulated": True,
        },
        "exchange_connection": {
            "venue": venue,
            "configured": bool(ex_doc and ex_doc.get("api_key")),
            "enabled": bool(ex_doc and ex_doc.get("enabled")),
            "withdrawals_disabled": ex_doc.get("withdrawals_enabled") is not True if ex_doc else False,
            "last_test_status": ex_doc.get("last_test_status") if ex_doc else None,
            "ready_for_live": exchange_ready,
        },
        "worker_status": worker_status,
        "readiness": readiness,
        "active_positions": active_positions,
        "closed_positions": closed_raw[:30],
        "completed_trades": completed_trades,
        "trade_history": trade_history,
        "capital_ledger": capital_ledger,
        "ai_decisions": decisions,
        "scanner": cfg.get("ai_scanner_snapshot", []),
        "selected_coins": cfg.get("ai_selected_coins", []) if cfg.get("selection_mode") == "AUTO" else cfg.get("manual_coins", []),
    }


async def run_all_active_scheduled_traders(db, *, return_stats: bool = False):
    """
    Scheduler entry point: finds every user with ACTIVE status (or PAUSED/STOPPED with open exit monitoring)
    and executes a cycle independently in the background without any open browser session.
    """
    configs = await db.ai_trader_configs.find({}, {"_id": 0}).to_list(500)
    ran = 0
    active_traders = 0
    paused_monitored = 0
    for cfg in configs:
        uid = cfg.get("user_id")
        if not uid:
            continue
        status = str(cfg.get("status", "STOPPED")).upper()
        if status == "ACTIVE":
            active_traders += 1
            try:
                await run_trading_cycle(db, uid, manual_trigger=False)
                ran += 1
            except Exception as e:
                logger.warning("Scheduled AI cycle failed for %s: %s", uid, e)
        elif (status == "PAUSED" and cfg.get("pause_exit_monitoring", True)) or (
            status == "STOPPED" and cfg.get("stop_exit_monitoring", False)
        ):
            mode = str(cfg.get("execution_mode", "PAPER")).upper()
            open_cnt = await db.ai_trader_positions.count_documents(
                {"user_id": uid, "mode": mode, "status": "OPEN"}
            )
            if open_cnt > 0:
                paused_monitored += 1
                try:
                    await run_trading_cycle(db, uid, manual_trigger=False)
                    ran += 1
                except Exception as e:
                    logger.warning("%s exit monitor failed for %s: %s", status, uid, e)
    if return_stats:
        return {
            "ran": ran,
            "active_traders": active_traders,
            "paused_monitored": paused_monitored,
        }
    return ran
